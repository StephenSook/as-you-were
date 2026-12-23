//! The orders about a strict machine's gate (`crate::hold`).

use std::sync::Arc;

use tonic::{Request, Response, Status};

use super::{Holding, Orders, lock};
use crate::hold;
use crate::proto::gate as proto;

fn standing(gate: &hold::Gate) -> proto::Standing {
    proto::Standing {
        owner: gate.owner(),
        lanes: gate
            .lanes()
            .iter()
            .map(|lane| proto::Lane {
                net: lane.net().to_owned(),
                queue: u32::from(lane.queue()),
                next: lane.next(),
                waiting_to: lane.waiting_to(),
                open_to: lane.open_to(),
                lost: lane.lost(),
            })
            .collect(),
    }
}

fn not_strict() -> Status {
    Status::failed_precondition("this vmm's machine is not strict: it has no gate")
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
                gate.open(owner, &upto.net, queue, upto.place)
                    .map_err(|unopened| Status::failed_precondition(unopened.to_string()))?;
            }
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
