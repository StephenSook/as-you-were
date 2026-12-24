//! The orders about a strict machine's gate (`crate::hold`).

use std::sync::Arc;

use tonic::{Request, Response, Status};

use super::{Holding, Orders, lock};
use crate::hold;
use crate::proto::gate as proto;

/// How long an order waits for the queues' threads to look at their rings
/// before it answers with what they saw last.
const LOOK: std::time::Duration = std::time::Duration::from_millis(50);

/// The gate as its queues' threads saw their rings last: for a machine that
/// stands still, whose threads have ended with a last look.
fn as_seen(gate: &hold::Gate) -> proto::Standing {
    let why = gate.why();
    proto::Standing {
        owner: gate.owner(),
        before: gate.before(),
        waiting: why.waiting,
        refused: why.refused.unwrap_or_default(),
        instant: gate.instant(),
        stands: gate.stands().unwrap_or(0),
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
                began: lane.began(),
                skipped: lane.skipped(),
            })
            .collect(),
    }
}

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
    as_seen(gate)
}

/// What follows a refusal, before the refusal is answered: the reason is
/// written into what is kept of the machine, so that a vmm that takes the
/// machine up after this one does not set it going, and a machine that runs
/// is paused at once and kept as it stood: nothing is taken down. A gate
/// that only waits changes nothing here.
fn stand_still(shared: &Arc<super::Shared>, gate: &hold::Gate) {
    if !gate.refused() {
        return;
    }
    let why = gate.why().refused.unwrap_or_default();
    let mut holding = lock(&shared.holding);
    let Holding::Busy(held) = &mut *holding else {
        return;
    };
    held.gate_refused(&why);
    if let (super::Phase::Running, Some(vm)) = (held.phase, &held.vm) {
        vm.pause();
        // Its devices are made quiet as for a state, which is thrown away: the queues' threads are stopped
        // and joined, and the kernel's vhost writes no frame into the machine any more. A frame that the
        // gate had let go before may still have left; nothing leaves after this returns.
        if let Err(error) = vm.save() {
            tracing::error!(
                error = format!("{error:#}"),
                "a refused machine's devices cannot all be made quiet"
            );
        }
        held.phase = super::Phase::Paused;
        tracing::error!(
            why,
            "the machine's gate is refused: the machine is paused and kept as it stood"
        );
        held.write_order();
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
        self.shared.gated.cancel();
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
            shared.gated.cancel();
            Ok(Response::new(standing(&gate)))
        })
        .await
    }

    async fn open(
        &self,
        request: Request<proto::OpenRequest>,
    ) -> Result<Response<proto::Standing>, Status> {
        let proto::OpenRequest {
            owner,
            upto,
            instant,
        } = request.into_inner();
        self.blocking(move |shared| {
            let Some(gate) = lock(&shared.gate).clone() else {
                return Err(not_strict());
            };
            for upto in upto {
                let queue = u16::try_from(upto.queue)
                    .map_err(|_| Status::invalid_argument("a net has no such queue"))?;
                if let Err(unopened) = gate.open(owner, instant, &upto.net, queue, upto.place) {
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

    async fn still(
        &self,
        request: Request<proto::StillRequest>,
    ) -> Result<Response<proto::Stilled>, Status> {
        let owner = request.into_inner().owner;
        self.blocking(move |shared| {
            let Some(gate) = lock(&shared.gate).clone() else {
                return Err(not_strict());
            };
            if let Err(unopened) = gate.word_of(owner) {
                stand_still(shared, &gate);
                return Err(Status::failed_precondition(unopened.to_string()));
            }
            let mut holding = lock(&shared.holding);
            let Holding::Busy(held) = &mut *holding else {
                return Err(super::unoccupied());
            };
            if held.ending {
                return Err(super::ending());
            }
            let (super::Phase::Running, Some(vm)) = (held.phase, &held.vm) else {
                return Err(super::wrong_phase(held.phase));
            };
            let started = std::time::Instant::now();
            vm.pause();
            let pause_us = started.elapsed().as_micros();
            // The machine stands: the instant has its number before the first queue stops, so that what
            // waits is copied under it.
            let instant = gate.begin_instant();
            let taking = std::time::Instant::now();
            let taken = vm
                .save_timed()
                .map_err(|error| super::cannot_save(format!("{error:#}")));
            // A disk whose queues could not be made quiet is marked lost, and virtax takes a state all the
            // same, with that disk's queues left out. Such a state is not the machine of this instant:
            // what the disk had begun is not in it. It is no state to agree on.
            let taken = taken.and_then(|taken| match vm.lost() {
                lost if lost.is_empty() => Ok(taken),
                lost => Err(super::cannot_save(format!(
                    "a disk could not be made quiet, and its state would not be whole: {}",
                    lost.join(", ")
                ))),
            });
            let taken = taken.and_then(|(mut state, steps)| {
                if let Some(shown) = held.shown(&shared.assets).map_err(super::unshown)? {
                    let (name, _) = shown.seen(&shared.assets).map_err(super::unseen)?;
                    state.assets = name.to_string();
                }
                Ok((crate::saved::encode(&state), steps))
            });
            let (bytes, steps) = match taken {
                Ok(taken) => taken,
                Err(status) => {
                    // A state that cannot be taken is no reason to leave the machine standing. If it
                    // cannot go on either, it is paused, and the phase says so.
                    gate.end_instant(instant);
                    if held.vm.as_ref().is_some_and(|vm| vm.go_on().is_err()) {
                        held.phase = super::Phase::Paused;
                        shared.publish(&holding);
                    }
                    return Err(status);
                }
            };
            let state_us = taking.elapsed().as_micros();
            held.phase = super::Phase::Paused;
            shared
                .still
                .store(instant, std::sync::atomic::Ordering::Release);
            Ok(Response::new(proto::Stilled {
                instant,
                state: bytes,
                standing: Some(as_seen(&gate)),
                pause_us: u64::try_from(pause_us).unwrap_or(u64::MAX),
                state_us: u64::try_from(state_us).unwrap_or(u64::MAX),
                steps: steps
                    .iter()
                    .map(|(step, us)| format!("{step}={us}"))
                    .collect::<Vec<_>>()
                    .join(" "),
            }))
        })
        .await
    }

    async fn go_on(
        &self,
        request: Request<proto::GoOnRequest>,
    ) -> Result<Response<proto::Standing>, Status> {
        let proto::GoOnRequest { owner, instant } = request.into_inner();
        self.blocking(move |shared| {
            let Some(gate) = lock(&shared.gate).clone() else {
                return Err(not_strict());
            };
            if let Err(unopened) = gate.word_of(owner) {
                // A word under a higher number refuses the gate: the machine is paused then, as it is
                // when that word comes with any other order.
                stand_still(shared, &gate);
                return Err(Status::failed_precondition(unopened.to_string()));
            }
            {
                let mut holding = lock(&shared.holding);
                let Holding::Busy(held) = &mut *holding else {
                    return Err(super::unoccupied());
                };
                // Asked again under the lock of the machine's phase: a refusal that came since the look
                // at the owner number must not be followed by a machine that runs.
                super::gate_not_refused(shared)?;
                // An instant ends by its own number, once. A word for an earlier instant that arrives
                // late must not end the one for which the machine stands now.
                match shared.still.load(std::sync::atomic::Ordering::Acquire) {
                    0 => {
                        return Err(Status::failed_precondition(
                            "the machine does not stand still for a save",
                        ));
                    }
                    stands if stands != instant => {
                        return Err(Status::failed_precondition(format!(
                            "the machine stands still for the instant {stands}, not for {instant}: it is not moved"
                        )));
                    }
                    _ => {}
                }
                let (super::Phase::Paused, Some(vm)) = (held.phase, &held.vm) else {
                    return Err(super::wrong_phase(held.phase));
                };
                if let Err(lost) = vm.go_on() {
                    // Its devices were started again before the lost disk was found, so it does not
                    // stand still for the instant any more: it is a paused machine with a lost disk, as
                    // virtax leaves one whose resume fails, and is resumed as such when the disk is back.
                    gate.end_instant(instant);
                    shared
                        .still
                        .store(0, std::sync::atomic::Ordering::Release);
                    shared.publish(&holding);
                    return Err(super::blocks_lost(&lost));
                }
                held.phase = super::Phase::Running;
                gate.end_instant(instant);
                shared
                    .still
                    .store(0, std::sync::atomic::Ordering::Release);
                // `Still` did not say the pause to those who watch this vmm: an instant is no pause that an
                // order made. If something else said it meanwhile, they now hear that the machine runs.
                shared.publish(&holding);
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
