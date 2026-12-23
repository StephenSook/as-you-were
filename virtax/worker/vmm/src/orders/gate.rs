//! The orders about a strict machine's gate (`crate::hold`).

use std::sync::Arc;

use tonic::{Request, Response, Status};

use super::{Holding, Orders, lock};
use crate::hold;
use crate::proto::gate as proto;

/// How long an order waits for the queues' threads to look at their rings
/// before it answers with what they saw last.
const LOOK: std::time::Duration = std::time::Duration::from_millis(50);

/// The gate after each queue's thread has looked at its ring once more, so
/// that the answer counts the frames that wait now. A thread that is stopped
/// around a pause does not look: then the answer is what it saw last.
fn standing(gate: &hold::Gate) -> proto::Standing {
    let lanes = gate.lanes();
    let before: Vec<u64> = lanes.iter().map(|lane| lane.looks()).collect();
    for lane in &lanes {
        lane.look();
    }
    let asked = std::time::Instant::now();
    while asked.elapsed() < LOOK
        && lanes
            .iter()
            .zip(&before)
            .any(|(lane, before)| lane.looks() == *before)
    {
        std::thread::sleep(std::time::Duration::from_micros(200));
    }
    let why = gate.why();
    proto::Standing {
        owner: gate.owner(),
        before: gate.before(),
        waiting: why.waiting,
        refused: why.refused.unwrap_or_default(),
        lanes: lanes
            .iter()
            .map(|lane| proto::Lane {
                net: lane.net().to_owned(),
                queue: u32::from(lane.queue()),
                next: lane.next(),
                waiting_to: lane.waiting_to(),
                open_to: lane.open_to(),
                lost: lane.lost(),
                began: lane.began(),
                skipped: lane.skipped(),
            })
            .collect(),
    }
}

/// Pauses the machine of a gate that is refused, at once, and keeps it as it
/// stood: nothing is taken down. A gate that only waits changes nothing here.
fn stand_still(shared: &Arc<super::Shared>, gate: &hold::Gate) {
    if !gate.refused() {
        return;
    }
    let mut holding = lock(&shared.holding);
    if let Holding::Busy(held) = &mut *holding
        && let (super::Phase::Running, Some(vm)) = (held.phase, &held.vm)
    {
        vm.pause();
        held.phase = super::Phase::Paused;
        tracing::error!(
            why = gate.why().refused.unwrap_or_default(),
            "the machine's gate is refused: the machine is paused and kept as it stood"
        );
        shared.publish(&holding);
    }
}

fn not_strict() -> Status {
    Status::failed_precondition("this vmm's machine is not strict: it has no gate")
}

impl Orders {
    /// Closes the gate of the machine this vmm is given next: for a vmm that
    /// is told by its environment and not by its worker (`hold::STRICT_OWNER`).
    pub fn close_gate(&self, owner: u64) {
        *lock(&self.shared.gate) = Some(hold::Gate::closed(owner));
    }
}

#[tonic::async_trait]
impl proto::gate_server::Gate for Orders {
    async fn close(
        &self,
        request: Request<proto::CloseRequest>,
    ) -> Result<Response<proto::Standing>, Status> {
        let owner = request.into_inner().owner;
        self.blocking(move |shared| {
            // A machine that runs already has sent what it sent: a gate closed
            // behind it would say more than is true.
            let holding = lock(&shared.holding);
            if !matches!(&*holding, Holding::Spare) {
                return Err(Status::failed_precondition(
                    "this vmm has a machine already: a gate is closed before the machine is given",
                ));
            }
            let gate = hold::Gate::closed(owner);
            *lock(&shared.gate) = Some(Arc::clone(&gate));
            Ok(Response::new(standing(&gate)))
        })
        .await
    }

    async fn open(
        &self,
        request: Request<proto::OpenRequest>,
    ) -> Result<Response<proto::Standing>, Status> {
        let proto::OpenRequest { owner, upto } = request.into_inner();
        self.blocking(move |shared| {
            let Some(gate) = lock(&shared.gate).clone() else {
                return Err(not_strict());
            };
            for upto in upto {
                let queue = u16::try_from(upto.queue)
                    .map_err(|_| Status::invalid_argument("a net has no such queue"))?;
                if let Err(unopened) = gate.open(owner, &upto.net, queue, upto.place) {
                    stand_still(shared, &gate);
                    return Err(Status::failed_precondition(unopened.to_string()));
                }
            }
            Ok(Response::new(standing(&gate)))
        })
        .await
    }

    async fn wait(
        &self,
        request: Request<proto::WaitRequest>,
    ) -> Result<Response<proto::Standing>, Status> {
        let proto::WaitRequest { owner, why } = request.into_inner();
        self.blocking(move |shared| {
            let Some(gate) = lock(&shared.gate).clone() else {
                return Err(not_strict());
            };
            gate.wait(owner, &why)
                .map_err(|unopened| Status::failed_precondition(unopened.to_string()))?;
            Ok(Response::new(standing(&gate)))
        })
        .await
    }

    async fn refuse(
        &self,
        request: Request<proto::RefuseRequest>,
    ) -> Result<Response<proto::Standing>, Status> {
        let proto::RefuseRequest { seen, why } = request.into_inner();
        self.blocking(move |shared| {
            let Some(gate) = lock(&shared.gate).clone() else {
                return Err(not_strict());
            };
            gate.refuse(seen, &why)
                .map_err(|unopened| Status::failed_precondition(unopened.to_string()))?;
            stand_still(shared, &gate);
            Ok(Response::new(standing(&gate)))
        })
        .await
    }

    async fn look(
        &self,
        _request: Request<proto::LookRequest>,
    ) -> Result<Response<proto::Standing>, Status> {
        self.blocking(|shared| {
            let gate = lock(&shared.gate).clone();
            match gate {
                Some(gate) => Ok(Response::new(standing(&gate))),
                None => Err(not_strict()),
            }
        })
        .await
    }
}
