//! Whether the machines on a worker would go on should the Linux of its server
//! end now. The worker is asked when somebody asks, and nothing of its word is
//! kept. The control node that leads asks it, and the others ask that one: it
//! alone knows all that was agreed. A wrong yes is the worst answer: whoever
//! reads it leaves a machine where a crash ends it. So a yes needs every part
//! said in words, for this machine, this run and this server, after the last
//! change that the control node which leads knows. Everything else is not
//! known: never a yes, and never a plain no. Nothing here waits for a node
//! that is behind: then it is not known at once.

use std::collections::{BTreeMap, BTreeSet};
use std::time::{Duration, Instant};

use prost::Message;
use tonic::service::interceptor::InterceptedService;
use tonic::{Code, Request, Response, Status};
use virtax_cluster::proof::{Check, NodeProof};
use virtax_cluster::proto::{Health, Placed};
use virtax_cluster::state::{MachineOn, Machines, Members, State};
use virtax_control_api::cluster::{Protection, Unprotected, protection::Answer};
use virtax_machine::proto::Phase;

use crate::api::Api;
use crate::reach::proto::protecting_client::ProtectingClient;
use crate::reach::proto::{MachineProtection, ProtectionRequest, ProtectionSaid};
use crate::turns::{Turned, Turns};

mod proto {
    tonic::include_proto!("virtax.control.leading");
}

use proto::leading_client::LeadingClient;
use proto::leading_server::{Leading, LeadingServer};

/// How old by now what its machines told a worker may be: as old as what it
/// says of the networks.
const STALE: Duration = virtax_cluster::fabric::STALE;

/// Why it is not known of a worker whose word is as old as that.
const NOT_ASKED_LATELY: &str = "its machines were not asked in the last 30 s";

/// How long a worker may take to answer. One whose server just crashed says
/// nothing, and whoever asked waits for it no longer than this.
const PATIENCE: Duration = Duration::from_secs(1);

/// How long the control node that leads may take to say what a worker says: it
/// waits for that one itself.
const LEADERS_PATIENCE: Duration = Duration::from_secs(2);

/// How long this control node's own list of what changed may take to come as
/// far as its state: it is written a moment later, beside it. This is the one
/// thing here that is waited for besides the two answers.
const WRITTEN: Duration = Duration::from_millis(200);

/// The machines that a crash of `worker` would end or carry over: those that
/// the cluster has there and that hold their memory, or are to. One that is
/// being started can run for long before the cluster hears so: its worker says
/// it once the init of the machine has answered.
fn there<'a>(state: &'a State, worker: &str) -> Vec<&'a Placed> {
    let on = String::from(worker)..=String::from(worker);
    let on = state.table::<Machines>().by_in_order::<MachineOn>(on);
    let mut there = state.in_taken_order::<Machines>(on);
    let ends = |phase| {
        let phase = Phase::try_from(phase);
        matches!(phase, Ok(Phase::Stopped | Phase::Hibernated))
    };
    there.retain(|machine| !ends(machine.phase) || !ends(machine.wanted));
    there
}

/// Whether `worker` is alive for the cluster, in so many words: a health that
/// is not known here is none.
fn alive(state: &State, worker: &str) -> bool {
    let member = state.table::<Members>().get(&String::from(worker));
    member.is_some_and(|member| {
        virtax_cluster::fabric::is_alive_worker(member)
            && Health::try_from(member.health) == Ok(Health::Alive)
    })
}

/// What a worker answered, and how long ago it was asked; none from one that
/// does not know the question or does not keep its machines for a crash, and in
/// words why there is no answer.
type Heard = Result<Option<(ProtectionSaid, Duration)>, String>;

/// What this control node knows of the cluster as it answers.
pub struct Here<'a> {
    /// How far it has come.
    pub at: u64,
    /// What was agreed up to there.
    pub state: &'a State,
    /// What changed on the way.
    pub turns: &'a Turns,
    /// Whether it leads: another one does not know what it has not heard yet.
    pub leads: bool,
    /// Where the server is that whoever asked is shown beside the answer.
    pub shown: &'a str,
}

impl Api {
    /// Whether the machines on `worker`, as it stands in `state`, would go on
    /// after a crash, asked now. None for a node that is no worker, and for one
    /// of which nothing is said.
    pub async fn protection_of(&self, worker: &str, state: &State) -> Option<Protection> {
        let shown = crate::reach::worker_address(state, worker)?;
        if self.cluster.is_leader() {
            return self.protection_led(worker, &shown).await;
        }
        let began = Instant::now();
        let told = match self.cluster.leader() {
            Some(leader) => {
                let key = self.cluster.common().node_key.as_ref();
                ask_the_leader(leader.at.as_str(), &NodeProof::new(key), worker, &shown).await
            }
            None => Err("no control node leads".into()),
        };
        passed_on(told, began.elapsed(), there(state, worker).len())
    }

    /// The same as this control node knows it, which leads. Whoever asked is
    /// shown the server at `shown`.
    async fn protection_led(&self, worker: &str, shown: &str) -> Option<Protection> {
        let state = self.state();
        let address = crate::reach::worker_address(&state, worker)?;
        let began = Instant::now();
        let said = match alive(&state, worker) {
            true => self.ask(&address).await,
            false => Err("this worker is dead for the cluster".into()),
        };
        // Read after the word came: what was agreed since is in it, and how far
        // it goes is compared with the word.
        let agreed = || {
            let (at, state) = self.cluster.repository().agreed();
            (at.0, state)
        };
        let turns = &self.events.turns;
        let (at, state) = match said {
            Ok(Some(_)) => settled(turns, agreed).await,
            _ => agreed(),
        };
        let here = Here {
            at,
            state: &state,
            turns,
            leads: self.cluster.is_leader(),
            shown,
        };
        let heard = said.map(|said| said.map(|said| (said, began.elapsed())));
        of(worker, &here, heard)
    }

    /// Asks the worker at `address`, over a connection of its own: one that was
    /// kept can lead to the Linux that crashed.
    async fn ask(&self, address: &str) -> Result<Option<ProtectionSaid>, String> {
        let channel = virtax_program::tcp_channel(address, virtax_cluster::ports::WORKERS)
            .map_err(|error| format!("this server has no address to ask: {error:#}"))?;
        let proof = NodeProof::new(self.cluster.common().node_key.as_ref());
        let mut worker = ProtectingClient::with_interceptor(channel, proof.carry());
        let said = worker.protection(ProtectionRequest {});
        match tokio::time::timeout(PATIENCE, said).await {
            Err(_) => Err(format!(
                "this server did not answer within {} s",
                PATIENCE.as_secs()
            )),
            Ok(Err(status)) => match status.code() {
                Code::Unimplemented => Ok(None),
                Code::Unavailable => Err("this server does not answer".into()),
                _ => Err(format!("this server does not say: {}", status.message())),
            },
            Ok(Ok(said)) => Ok(Some(said.into_inner())),
        }
    }
}

/// What was `agreed` and how far, read at a moment at which `turns` have come
/// as far. It is read anew each time: while the turns were waited for, one more
/// machine can have started. After [`WRITTEN`] it is what it is then, and it is
/// not known what changed.
async fn settled<T>(turns: &Turns, agreed: impl Fn() -> (u64, T)) -> (u64, T) {
    let began = tokio::time::Instant::now();
    loop {
        let (at, state) = agreed();
        if turns.upto() >= at || began.elapsed() >= WRITTEN {
            return (at, state);
        }
        tokio::time::sleep(Duration::from_millis(1)).await;
    }
}

/// Asks the control node that leads, which is at `at`, what it says of
/// `worker`, over a connection of its own. Whoever asked is shown the server at
/// `shown`.
async fn ask_the_leader(
    at: &str,
    proof: &NodeProof,
    worker: &str,
    shown: &str,
) -> Result<Option<Protection>, String> {
    let channel = virtax_program::tcp_channel(at, virtax_cluster::ports::NODES)
        .map_err(|error| format!("the control node that leads has no address: {error:#}"))?;
    let mut leader = LeadingClient::with_interceptor(channel, proof.carry());
    let says = leader.protection(proto::ProtectionRequest {
        worker: worker.to_owned(),
        at: shown.to_owned(),
    });
    let said = match tokio::time::timeout(LEADERS_PATIENCE, says).await {
        Err(_) => {
            return Err(format!(
                "the control node that leads did not answer within {} s",
                LEADERS_PATIENCE.as_secs()
            ));
        }
        Ok(Err(status)) => {
            return Err(match status.code() {
                Code::Unimplemented => {
                    "the control node that leads is of a build that does not say it".into()
                }
                _ => format!(
                    "the control node that leads does not say: {}",
                    status.message()
                ),
            });
        }
        Ok(Ok(said)) => said.into_inner().protection,
    };
    let said = said.map(|said| Protection::decode(said.as_slice()));
    said.transpose().map_err(|error| {
        format!("the answer of the control node that leads does not read: {error}")
    })
}

/// The service of the control node that leads, for the others.
pub fn leading(api: Api) -> InterceptedService<LeadingServer<Leads>, Check> {
    let check = NodeProof::new(api.cluster.common().node_key.as_ref()).check();
    LeadingServer::with_interceptor(Leads(api), check)
}

pub struct Leads(Api);

#[tonic::async_trait]
impl Leading for Leads {
    async fn protection(
        &self,
        request: Request<proto::ProtectionRequest>,
    ) -> Result<Response<proto::ProtectionAnswer>, Status> {
        // It does not ask on: two that take each other for the one that leads
        // would never end.
        if !self.0.cluster.is_leader() {
            return Err(Status::unavailable("it does not lead any more"));
        }
        let asked = request.into_inner();
        let said = self.0.protection_led(&asked.worker, &asked.at).await;
        Ok(Response::new(proto::ProtectionAnswer {
            protection: said.map(|said| said.encode_to_vec()),
        }))
    }
}

/// What the one that leads told, which took `took`, as this control node
/// passes it on. It knows of `machines` on the worker itself.
fn passed_on(
    told: Result<Option<Protection>, String>,
    took: Duration,
    machines: usize,
) -> Option<Protection> {
    let machines = u32::try_from(machines).unwrap_or(u32::MAX);
    match told {
        Ok(None) => None,
        Err(why) => Some(Protection {
            machines,
            ..not_known(why)
        }),
        Ok(Some(said)) => {
            let ago = said
                .asked_ms_ago
                .map(|ago| Duration::from_millis(ago.into()));
            let ago = ago.map(|ago| ago.saturating_add(took));
            // What the server itself lacks was looked up as it was asked. The
            // rest is what its machines said then.
            let of_machines = match said.answer() {
                Answer::Yes => true,
                Answer::No => !said.unprotected.is_empty(),
                Answer::NotKnown => false,
            };
            let old = of_machines && ago.is_none_or(|ago| ago >= STALE);
            Some(Protection {
                asked_ms_ago: ago.map(ms),
                ..match old {
                    true => Protection {
                        machines: said.machines,
                        ..not_known(NOT_ASKED_LATELY.into())
                    },
                    false => said,
                }
            })
        }
    }
}

/// Rounded up, so that nothing is said to be younger than it is.
fn ms(ago: Duration) -> u32 {
    u32::try_from(ago.as_micros().div_ceil(1_000)).unwrap_or(u32::MAX)
}

/// What `heard` says of `worker` in the cluster as it is `here`. None when
/// there is nothing to say.
fn of(worker: &str, here: &Here<'_>, heard: Heard) -> Option<Protection> {
    let machines = there(here.state, worker);
    let mut answer = match heard {
        Ok(None) => return None,
        Err(why) => not_known(why),
        Ok(Some((said, took))) => {
            let ago = said.asked_ms_ago.map(Duration::from_millis);
            let ago = ago.map(|ago| ago.saturating_add(took));
            let answer = match speaks_of(worker, here, &said) {
                Err(why) => not_known(why),
                Ok(turned) => says(&said, ago, here.state, &machines, &turned),
            };
            Protection {
                asked_ms_ago: ago.map(ms),
                ..answer
            }
        }
    };
    answer.machines = u32::try_from(machines.len()).unwrap_or(u32::MAX);
    Some(answer)
}

fn not_known(why: String) -> Protection {
    Protection {
        because: vec![why],
        ..Default::default()
    }
}

/// What took a turn since `said` was asked for, or why it says nothing of
/// `worker` as the cluster has it now.
fn speaks_of(worker: &str, here: &Here<'_>, said: &ProtectionSaid) -> Result<Turned, String> {
    if !here.leads {
        return Err("the control node that was asked does not lead any more".into());
    }
    if said.worker != worker {
        return Err("another server answers at its address".into());
    }
    if !alive(here.state, worker) {
        return Err("this worker is dead for the cluster".into());
    }
    if crate::reach::worker_address(here.state, worker).as_deref() != Some(here.shown) {
        return Err("another server has this name by now".into());
    }
    let turned = turned(here, said.view, said.as_of)?;
    if turned.has_server(worker) {
        return Err("this server came into the cluster or changed there since it was asked".into());
    }
    Ok(turned)
}

/// What took a turn since the worker began to ask its machines `as_of`, or why
/// that is not known. A worker that has come further than this control node, up
/// to `view`, hears of another one that leads: this one does not know what it
/// does not know. That is also what stops one that takes itself for the one
/// that leads and is it no more: a machine that the new one had started runs on
/// this worker only once the worker has heard of it.
fn turned(here: &Here<'_>, view: Option<u64>, as_of: Option<u64>) -> Result<Turned, &'static str> {
    let as_of = as_of.ok_or("its machines were not all asked yet")?;
    let view = view.ok_or("the worker does not say how far it follows the cluster")?;
    if here.at < view.max(as_of) {
        return Err("this control node has not yet heard of all that the cluster agreed");
    }
    here.turns
        .between(as_of, here.at)
        .ok_or("this control node does not know what changed since this server was asked")
}

/// What a word says of a worker that is there and has not changed since, whose
/// machines began to be asked `ago`. A no needs one reason; a yes needs that
/// nothing is missing.
fn says(
    said: &ProtectionSaid,
    ago: Option<Duration>,
    state: &State,
    machines: &[&Placed],
    turned: &Turned,
) -> Protection {
    if !said.server_lacks.is_empty() {
        return Protection {
            answer: Answer::No.into(),
            because: said.server_lacks.clone(),
            ..Default::default()
        };
    }
    let asked: BTreeMap<&str, &MachineProtection> = said
        .machines
        .iter()
        .map(|machine| (machine.machine.as_str(), machine))
        .collect();
    let young = ago.is_some_and(|ago| ago < STALE);
    let mut unknown: Vec<String> = said.server_unknown.iter().cloned().collect();
    if unknown.is_empty() && !said.server_ready {
        unknown.push("the worker does not say in so many words that this server is ready".into());
    }
    if !young {
        unknown.push(NOT_ASKED_LATELY.into());
    }
    let mut unprotected = Vec::new();
    for machine in machines.iter().filter(|_| young) {
        let name = called(machine);
        match asked.get(machine.id.as_str()) {
            _ if machine.arriving.is_some() => {
                unknown.push(format!("{name} is still on its way to this server"));
            }
            _ if turned.has_machine(&machine.id) => {
                unknown.push(format!("{name} changed since it was asked"));
            }
            Some(asked) if !asked.lacks.is_empty() => unprotected.push(Unprotected {
                machine: machine.id.clone(),
                name: machine.name.clone(),
                because: asked.lacks.clone(),
            }),
            _ if Phase::try_from(machine.phase).is_err() => {
                unknown.push(format!("this control node does not know how {name} runs"));
            }
            _ if !matches!(machine.phase(), Phase::Running | Phase::Paused) => {
                unknown.push(format!(
                    "{name} is to run there, and the worker has not said yet that it does"
                ));
            }
            None => unknown.push(format!("{name} was not asked yet")),
            Some(MachineProtection {
                unknown: Some(why), ..
            }) => unknown.push(format!("of {name}, {why}")),
            Some(asked) if !asked.ready => unknown.push(format!(
                "of {name}, it is not said in so many words that it is protected"
            )),
            Some(_) => {}
        }
    }
    // A machine that was given to another worker or removed, and that this one
    // still held as it answered.
    let there: BTreeSet<&str> = machines.iter().map(|machine| &*machine.id).collect();
    let strange = asked.keys().filter(|id| young && !there.contains(*id));
    for id in strange {
        let machine = state.table::<Machines>().get(&String::from(*id));
        let name = machine.map_or(*id, called);
        unknown.push(format!(
            "the worker still holds {name}, which the cluster does not have there"
        ));
    }
    let answer = match (unprotected.is_empty(), unknown.is_empty()) {
        (false, _) => Answer::No,
        (true, false) => Answer::NotKnown,
        (true, true) => Answer::Yes,
    };
    Protection {
        answer: answer.into(),
        because: unknown,
        unprotected,
        ..Default::default()
    }
}

/// What a person knows `machine` by.
fn called(machine: &Placed) -> &str {
    match machine.name.as_str() {
        "" => &machine.id,
        name => name,
    }
}

#[cfg(test)]
mod tests;
