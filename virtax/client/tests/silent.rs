use std::net::{Ipv4Addr, SocketAddr};
use std::time::Duration;

use tokio::net::{TcpListener, TcpStream};
use tokio::sync::oneshot;
use tokio_stream::wrappers::TcpListenerStream;
use tonic::codegen::BoxStream;
use tonic::transport::Server;
use tonic::{Request, Response, Status};
use virtax_client::api::cluster::cluster_server::{Cluster, ClusterServer};
use virtax_client::api::cluster::{LeadershipAnswer, LeadershipRequest, NodesAnswer, NodesRequest};
use virtax_client::reach_addresses;

/// A control node that has nothing to tell.
struct Quiet;

#[tonic::async_trait]
impl Cluster for Quiet {
    async fn nodes(&self, _: Request<NodesRequest>) -> Result<Response<NodesAnswer>, Status> {
        Ok(Response::new(NodesAnswer::default()))
    }

    async fn leadership(
        &self,
        _: Request<LeadershipRequest>,
    ) -> Result<Response<BoxStream<LeadershipAnswer>>, Status> {
        Ok(Response::new(Box::pin(tokio_stream::pending())))
    }
}

/// A way to `to` that passes everything on until it is told to be silent: then its connections stay open and nothing
/// more passes, as when the server at the other end stops.
async fn through(to: SocketAddr) -> (SocketAddr, oneshot::Sender<()>) {
    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0))
        .await
        .expect("a port");
    let at = listener.local_addr().expect("its address");
    let (silent, told) = oneshot::channel();
    tokio::spawn(async move {
        let (mut near, _) = listener.accept().await.expect("a connection");
        let mut far = TcpStream::connect(to).await.expect("the control node");
        tokio::select! {
            _ = tokio::io::copy_bidirectional(&mut near, &mut far) => {}
            _ = told => std::future::pending().await,
        }
    });
    (at, silent)
}

#[tokio::test]
async fn an_answer_ends_when_its_control_node_goes_silent_and_not_when_it_is_only_quiet() {
    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0))
        .await
        .expect("a port");
    let node = listener.local_addr().expect("its address");
    tokio::spawn(
        Server::builder()
            .add_service(ClusterServer::new(Quiet))
            .serve_with_incoming(TcpListenerStream::new(listener)),
    );
    let ((between, silent), (quiet, _open)) = (through(node).await, through(node).await);
    let mut answers = Vec::new();
    for at in [between, quiet] {
        let mut services = reach_addresses(vec![at], None);
        let answer = services.cluster.leadership(LeadershipRequest {}).await;
        answers.push((answer.expect("an answer begins").into_inner(), services));
    }
    silent.send(()).expect("the way listens");
    let [(cut, _), (kept, _)] = &mut answers[..] else {
        unreachable!()
    };
    let end = tokio::time::timeout(Duration::from_secs(35), cut.message())
        .await
        .expect("the answer of a silent control node ends");
    assert!(end.is_err(), "it ends with an error: {end:?}");
    assert!(
        tokio::time::timeout(Duration::from_secs(5), kept.message())
            .await
            .is_err(),
        "the answer of a quiet control node stays open"
    );
}
