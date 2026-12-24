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
        is_refused: gate.refused(),
        refused: why.refused.unwrap_or_default(),
        instant: gate.instant(),
        stands: gate.stands().unwrap_or(0),
        stood_us: 0,
        machine: gate.machine(),
        no_life: gate
            .no_life()
            .map(|why| why.to_string())
            .unwrap_or_default(),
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
                taken_to: lane.taken_to(),
                buffered_bytes: lane.buffered_bytes(),
                thrown_away: lane.thrown_away(),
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
    // A machine that an order paused has only its processors stopped: the threads of its queues run.
    // They are stopped here too, and waited for, so that nothing of the machine moves after the refusal
    // is answered: a queue that marked a frame used while the gate was refused has put it by then, and
    // the gate has thrown it away and counted it.
    if let (super::Phase::Paused, Some(vm)) = (held.phase, &held.vm)
        && let Err(error) = vm.save()
    {
        tracing::error!(
            error = format!("{error:#}"),
            "a refused machine's devices cannot all be made quiet"
        );
    }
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
    ///
    /// `new` is the folder in which the owner numbers given out are written
    /// down, when the setting says that the number is new: the word is taken
    /// for each machine only if the number is above the last one written
    /// there for it ([`hold::given`]).
    pub fn close_gate(&self, owner: u64, new: Option<hold::given::Given>) {
        if let Some(given) = new {
            // Once, before any machine is given: this vmm has one setting.
            drop(self.shared.given.set(given));
        }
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
        let proto::CloseRequest {
            owner,
            owner_is_new,
        } = request.into_inner();
        self.blocking(move |shared| {
            // A machine that runs already has sent what it sent: a gate closed
            // behind it would say more than is true.
            let holding = lock(&shared.holding);
            if !matches!(&*holding, Holding::Spare) {
                return Err(Status::failed_precondition(
                    "this vmm has a machine already: a gate is closed before the machine is given",
                ));
            }
            if owner == 0 {
                return Err(Status::invalid_argument(
                    "an owner number is above 0: with 0 nothing would tell a newer owner from none",
                ));
            }
            // A gate that is closed already is not given to a lower number, and the same number keeps
            // the gate it has: its instants and its places are not begun anew by an order that came twice.
            let mut closed = lock(&shared.gate);
            let gate = match closed.as_ref() {
                // A refused gate stays refused. Only an owner above every number that was seen at it can
                // close a gate after it: a lower one is the owner that the refusal was about, or older.
                Some(gate) if gate.refused() && gate.highest_seen() >= owner => {
                    return Err(Status::failed_precondition(format!(
                        "the gate is refused, and owner {} was seen at it: owner {owner} does not take it",
                        gate.highest_seen()
                    )));
                }
                Some(gate) if gate.refused() => hold::Gate::closed(owner),
                Some(gate) if gate.owner() == owner => Arc::clone(gate),
                Some(gate) if gate.owner() > owner => {
                    return Err(Status::failed_precondition(format!(
                        "the gate is closed under owner {}: owner {owner} does not take it",
                        gate.owner()
                    )));
                }
                _ => hold::Gate::closed(owner),
            };
            // Said by who gives the numbers out, who wrote the number down before saying so
            // ([`hold::given`] has the rule). It is not taken back: the same number that closes the gate a
            // second time without the word does not make it old.
            if owner_is_new {
                gate.owner_is_new();
            }
            *closed = Some(Arc::clone(&gate));
            drop(closed);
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
            instant,
            machine,
        } = request.into_inner();
        self.blocking(move |shared| {
            let Some(gate) = lock(&shared.gate).clone() else {
                return Err(not_strict());
            };
            // Whose word this is, and for which machine, is asked before anything else.
            if let Err(unopened) = gate.open(&machine, owner, instant) {
                stand_still(shared, &gate);
                return Err(Status::failed_precondition(unopened.to_string()));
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
            if let Err(unopened) = gate.wait(owner, &why) {
                stand_still(shared, &gate);
                return Err(Status::failed_precondition(unopened.to_string()));
            }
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
            // Refused under the lock that a close takes: the gate that is refused is the one that is there
            // now, and a close that comes at the same moment sees it refused or comes first.
            let gate = {
                let closed = lock(&shared.gate);
                let Some(gate) = closed.as_ref() else {
                    return Err(not_strict());
                };
                gate.refuse(seen, &why)
                    .map_err(|unopened| Status::failed_precondition(unopened.to_string()))?;
                Arc::clone(gate)
            };
            stand_still(shared, &gate);
            Ok(Response::new(standing(&gate)))
        })
        .await
    }

    async fn still(
        &self,
        request: Request<proto::StillRequest>,
    ) -> Result<Response<proto::Stilled>, Status> {
        let proto::StillRequest { owner, machine } = request.into_inner();
        self.blocking(move |shared| {
            let Some(gate) = lock(&shared.gate).clone() else {
                return Err(not_strict());
            };
            if let Err(unopened) = gate.is_for(&machine).and_then(|()| gate.word_of(owner)) {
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
            // Asked before the machine is touched: a gate without a life begins no instant, and neither
            // does one whose instants are used up.
            if let Err(none) = gate.can_begin_an_instant() {
                return Err(Status::failed_precondition(none.to_string()));
            }
            let started = std::time::Instant::now();
            *lock(&shared.stood_since) = Some(started);
            vm.pause();
            let pause_us = started.elapsed().as_micros();
            // The machine stands: the instant has its number before the first queue stops, so that a frame
            // that a queue takes from here on carries the number of the instant after this one.
            let instant = match gate.begin_instant() {
                Ok(instant) => instant,
                Err(none) => {
                    // Nothing else begins instants, and the question above was asked under the same lock.
                    if vm.go_on().is_err() {
                        held.phase = super::Phase::Paused;
                        shared.publish(&holding);
                    }
                    return Err(Status::failed_precondition(none.to_string()));
                }
            };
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
            // A queue of a strict net that a thread still serves is not quiet, whatever its driver's status
            // says of the device: that thread can take a frame and mark it used after the state was read,
            // and its copy would leave on the word for this instant. Such a state is not agreed on.
            let taken = taken.and_then(|taken| match hold::still_served(&gate) {
                None => Ok(taken),
                Some(why) => Err(super::cannot_save(why)),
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
        let proto::GoOnRequest {
            owner,
            instant,
            machine,
        } = request.into_inner();
        self.blocking(move |shared| {
            let Some(gate) = lock(&shared.gate).clone() else {
                return Err(not_strict());
            };
            if let Err(unopened) = gate.is_for(&machine).and_then(|()| gate.word_of(owner)) {
                // A word under a higher number refuses the gate: the machine is paused then, as it is
                // when that word comes with any other order.
                stand_still(shared, &gate);
                return Err(Status::failed_precondition(unopened.to_string()));
            }
            let stood_us;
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
                // The processors run again: so long the machine stood, measured here and not by the caller,
                // whose clock also counts the two orders' ways.
                let stood = lock(&shared.stood_since).take();
                stood_us = stood.map_or(0, |since| {
                    u64::try_from(since.elapsed().as_micros()).unwrap_or(u64::MAX)
                });
                held.phase = super::Phase::Running;
                gate.end_instant(instant);
                shared
                    .still
                    .store(0, std::sync::atomic::Ordering::Release);
                // `Still` did not say the pause to those who watch this vmm: an instant is no pause that an
                // order made. If something else said it meanwhile, they now hear that the machine runs.
                shared.publish(&holding);
            }
            Ok(Response::new(proto::Standing {
                stood_us,
                ..standing(&gate)
            }))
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
