//! Whether the machines on a worker would go on after a crash of its server,
//! asked of control nodes: the one that leads asks the worker while it is
//! asked itself, and says nothing that the worker did not just say. The others
//! ask the one that leads.

use std::net::{IpAddr, Ipv4Addr, SocketAddr};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use tokio_stream::StreamExt;
use tonic::transport::{Channel, Server};
use tonic::{Request, Response, Status};
use virtax_cluster::proto::{Learner, Worker, learner};
use virtax_cluster::{configuration::NodeKey, ports, proof::NodeProof};
use virtax_control_api::cluster::cluster_client::ClusterClient;
use virtax_control_api::cluster::protection::Answer;
use virtax_control_api::cluster::{self, Protection};
use virtax_control_api::{PORT, proof::Proof};
use virtax_program::testing::{Running, loopback, tcp};

mod common;

#[expect(
    dead_code,
    reason = "the whole worker protocol is generated, and this test serves a part of it"
)]
mod worker {
    tonic::include_proto!("virtax.worker");
}

mod leading {
    tonic::include_proto!("virtax.control.leading");
}

use worker::protecting_server::{Protecting, ProtectingServer};
use worker::{ProtectionRequest, ProtectionSaid};

const PATIENCE: Duration = Duration::from_secs(30);

struct Node {
    name: String,
    at: Ipv4Addr,
    running: Option<Running>,
    api: Channel,
}

/// `count` control nodes of one cluster, and the operator's proof. A worker
/// that never reports counts as alive for longer than a test takes.
async fn controls(directory: &Path, count: usize) -> (Vec<Node>, Proof) {
    let named: Vec<(String, Ipv4Addr)> = (0..count)
        .map(|n| (format!("ctl-{n}"), loopback()))
        .collect();
    let all: Vec<String> = named
        .iter()
        .map(|(name, at)| format!("{{ name = \"{name}\", at = \"{at}\" }}"))
        .collect();
    let all = all.join(", ");
    let configs: Vec<PathBuf> = named
        .iter()
        .map(|(name, at)| {
            let config = directory.join(format!("{name}.toml"));
            let keep = directory.join(name);
            let text = format!(
                r#"
                [common]
                controls = [{all}]
                kek = "kek"
                node_key = "node-key"
                dead_after = 600

                [own]
                name = "{name}"
                at = "{at}"
                listen = "{at}"
                keep = "{keep}"
                "#,
                keep = keep.display()
            );
            std::fs::write(&config, text).expect("the configuration is written");
            config
        })
        .collect();
    let mut nodes = Vec::new();
    for ((name, at), config) in named.into_iter().zip(&configs) {
        let config = config.to_str().expect("UTF-8");
        let mut running =
            Running::start(env!("CARGO_BIN_EXE_virtax-control"), &["--config", config]);
        let api = tcp(&mut running, SocketAddr::new(at.into(), PORT)).await;
        nodes.push(Node {
            name,
            at,
            running: Some(running),
            api,
        });
    }
    let proof = common::operator(&configs[0]).await;
    (nodes, proof)
}

/// The control node that leads, by its place.
async fn leader(nodes: &[Node], proof: &Proof) -> usize {
    let mut asked = ClusterClient::with_interceptor(nodes[0].api.clone(), proof.clone());
    tokio::time::timeout(PATIENCE, async {
        loop {
            if let Ok(answer) = asked.nodes(cluster::NodesRequest {}).await
                && let Some(leader) = answer.into_inner().leader
                && let Some(at) = nodes.iter().position(|node| node.name == leader)
            {
                return at;
            }
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
    })
    .await
    .expect("a leader is elected in time")
}

/// A cluster as the one asked, `node`, answers for it.
struct Asked {
    cluster: ClusterClient<tonic::service::interceptor::InterceptedService<Channel, Proof>>,
}

impl Asked {
    fn new(node: &Node, proof: &Proof) -> Self {
        Self {
            cluster: ClusterClient::with_interceptor(node.api.clone(), proof.clone()),
        }
    }

    async fn joins(&mut self, worker: &str, at: Ipv4Addr) {
        let node = Learner {
            kind: Some(learner::Kind::Worker(Worker {
                name: worker.to_owned(),
                at: at.to_string(),
            })),
        };
        let joins = cluster::JoinRequest {
            node: Some(node),
            applies: Some(virtax_cluster::APPLIES),
        };
        self.cluster.join(joins).await.expect("the worker joins");
    }

    /// How far the cluster had agreed at the last thing that happened in it.
    async fn position(&mut self) -> u64 {
        let all = cluster::EventsRequest {
            after: Some(0),
            follow: Some(false),
            ..Default::default()
        };
        let events = self.cluster.events(all).await.expect("events");
        let mut events = events.into_inner();
        let mut last = 0;
        while let Some(event) = events.next().await {
            last = event.expect("an event").at;
        }
        last
    }

    /// What is said of `worker`, and how long that took.
    async fn protection(&mut self, worker: &str) -> (Option<Protection>, Duration) {
        let node = worker.to_owned();
        let began = Instant::now();
        let answer = self.cluster.node(cluster::NodeRequest { node }).await;
        let took = began.elapsed();
        let answer = answer.expect("the node is there").into_inner();
        assert!(matches!(
            answer.node,
            Some(cluster::node_answer::Node::Member(_))
        ));
        (answer.protection, took)
    }

    /// Holds that it is not known of worker-0, for `why`.
    async fn does_not_know(&mut self, why: &str) -> Duration {
        let (said, took) = self.protection("worker-0").await;
        let said = said.expect("it says so");
        assert_eq!(said.answer(), Answer::NotKnown, "{said:?}");
        assert!(
            said.because.iter().any(|because| because.contains(why)),
            "{why}: {said:?}"
        );
        took
    }
}

/// A worker's word, as it is now; without one it takes the question and never
/// answers.
#[derive(Clone, Default)]
struct Word(Arc<Mutex<Option<ProtectionSaid>>>);

impl Word {
    fn is(&self, said: Option<ProtectionSaid>) {
        *self.0.lock().expect("not poisoned") = said;
    }
}

#[tonic::async_trait]
impl Protecting for Word {
    async fn protection(
        &self,
        _request: Request<ProtectionRequest>,
    ) -> Result<Response<ProtectionSaid>, Status> {
        let said = self.0.lock().expect("not poisoned").clone();
        match said {
            Some(said) => Ok(Response::new(said)),
            None => std::future::pending().await,
        }
    }
}

fn node_key() -> NodeKey {
    let key = toml::Value::String("node-key".to_owned());
    key.try_into().expect("a key")
}

/// Serves `word` where a worker at `at` is asked, to nodes of the cluster.
async fn serve(at: Ipv4Addr, word: Word) {
    let check = NodeProof::new(Some(&node_key())).check();
    let at = SocketAddr::new(IpAddr::V4(at), ports::WORKERS);
    let listener = tokio::net::TcpListener::bind(at).await.expect("it is free");
    let incoming = tokio_stream::wrappers::TcpListenerStream::new(listener);
    tokio::spawn(
        Server::builder()
            .add_service(ProtectingServer::with_interceptor(word, check))
            .serve_with_incoming(incoming),
    );
}

/// What the control node at `control` tells another one, which has worker-0 at
/// `at`, or the code of its refusal.
async fn tells(control: Ipv4Addr, at: Ipv4Addr) -> Result<Protection, tonic::Code> {
    let channel = virtax_program::tcp_channel(&control.to_string(), ports::NODES);
    let proof = NodeProof::new(Some(&node_key())).carry();
    let channel = channel.expect("an address");
    let mut asked = leading::leading_client::LeadingClient::with_interceptor(channel, proof);
    let request = leading::ProtectionRequest {
        worker: "worker-0".to_owned(),
        at: at.to_string(),
    };
    let said = asked.protection(request).await.map_err(|no| no.code())?;
    let said = said.into_inner().protection.expect("there is something");
    Ok(<Protection as prost::Message>::decode(said.as_slice()).expect("it reads"))
}

/// The word of a server that is ready and has no machine, which follows the
/// cluster up to `at`.
fn ready(at: u64) -> ProtectionSaid {
    ProtectionSaid {
        worker: "worker-0".to_owned(),
        server_ready: true,
        asked_ms_ago: Some(1_200),
        as_of: Some(at),
        view: Some(at),
        ..Default::default()
    }
}

#[tokio::test(flavor = "multi_thread")]
async fn every_control_node_says_what_the_worker_says_as_it_is_asked() {
    tokio::time::timeout(Duration::from_secs(150), async {
        let directory = tempfile::tempdir().expect("a directory");
        let (mut nodes, proof) = controls(directory.path(), 2).await;
        let led = leader(&nodes, &proof).await;
        let mut leads = Asked::new(&nodes[led], &proof);
        let mut follows = Asked::new(&nodes[1 - led], &proof);
        let (at, word) = (loopback(), Word::default());
        serve(at, word.clone()).await;
        leads.joins("worker-0", at).await;
        let joined = leads.position().await;

        word.is(Some(ready(joined)));
        let (said, _) = leads.protection("worker-0").await;
        let said = said.expect("it is told");
        assert_eq!(said.answer(), Answer::Yes, "{said:?}");
        assert!(said.because.is_empty(), "{said:?}");
        // Rounded up, and the way here took some time.
        assert!(said.asked_ms_ago.is_some_and(|ago| ago > 1_200));

        // The other one has the worker too, and may know less of it.
        tokio::time::timeout(PATIENCE, async {
            while follows.position().await < joined {
                tokio::time::sleep(Duration::from_millis(50)).await;
            }
        })
        .await
        .expect("it follows");
        let (said, _) = follows.protection("worker-0").await;
        let said = said.expect("it is told");
        assert_eq!(said.answer(), Answer::Yes, "{said:?}");
        assert!(said.asked_ms_ago.is_some_and(|ago| ago > 1_200));

        // The one that leads is asked for the server that is shown, and one
        // that does not lead asks nobody on.
        let (first, other) = (nodes[led].at, nodes[1 - led].at);
        let said = tells(first, at).await.expect("it leads");
        assert_eq!(said.answer(), Answer::Yes, "{said:?}");
        let said = tells(first, other).await.expect("it leads");
        assert_eq!(said.answer(), Answer::NotKnown, "{said:?}");
        assert!(said.because[0].contains("another server has this name"));
        assert_eq!(tells(other, at).await, Err(tonic::Code::Unavailable));

        // Its server does not answer: whoever asks waits for a second.
        word.is(None);
        let second = Duration::from_secs(1);
        for asked in [&mut leads, &mut follows] {
            let took = asked.does_not_know("did not answer within 1 s").await;
            assert!((second..3 * second).contains(&took), "{took:?}");
        }

        word.is(Some(ProtectionSaid {
            worker: "worker-1".to_owned(),
            ..ready(joined)
        }));
        leads.does_not_know("another server answers").await;
        word.is(Some(ready(joined + 1_000_000)));
        leads.does_not_know("not yet heard of all").await;

        // What it was asked before the drain says nothing of it after.
        let drain = cluster::DrainRequest {
            node: "worker-0".to_owned(),
        };
        leads.cluster.drain(drain).await.expect("it is drained");
        word.is(Some(ready(joined)));
        leads
            .does_not_know("changed there since it was asked")
            .await;
        let drained = leads.position().await;
        assert!(drained > joined);
        word.is(Some(ready(drained)));
        let (said, _) = leads.protection("worker-0").await;
        assert_eq!(said.map(|said| said.answer()), Some(Answer::Yes));

        // Without the one that leads, the other one does not say what it was
        // told before.
        drop(nodes[led].running.take());
        let took = follows.does_not_know("").await;
        assert!(took < 4 * second, "{took:?}");
    })
    .await
    .expect("the test ends in time");
}

/// A worker of virtax serves its own services there and not this one, and a
/// worker of ours that does not keep its machines for a crash neither: of both
/// there is nothing to say, and that is no error. Of one that is not there it
/// is not known.
#[tokio::test(flavor = "multi_thread")]
async fn of_a_worker_that_does_not_know_the_question_nothing_is_said() {
    tokio::time::timeout(Duration::from_secs(150), async {
        let directory = tempfile::tempdir().expect("a directory");
        let (nodes, proof) = controls(directory.path(), 1).await;
        let led = leader(&nodes, &proof).await;
        let mut leads = Asked::new(&nodes[led], &proof);
        let (older, gone) = (loopback(), loopback());
        let listener = tokio::net::TcpListener::bind((older, ports::WORKERS))
            .await
            .expect("it is free");
        tokio::spawn(
            Server::builder()
                .add_routes(tonic::service::Routes::default())
                .serve_with_incoming(tokio_stream::wrappers::TcpListenerStream::new(listener)),
        );
        leads.joins("worker-1", older).await;
        leads.joins("worker-0", gone).await;
        let (said, took) = leads.protection("worker-1").await;
        assert_eq!(said, None);
        assert!(took < Duration::from_secs(1), "{took:?}");
        let took = leads.does_not_know("does not answer").await;
        assert!(took < Duration::from_secs(3), "{took:?}");
    })
    .await
    .expect("the test ends in time");
}
