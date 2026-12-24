//! What becomes of a machine that did not come back, once nothing can run it
//! any more. The cluster is told that it is stopped, as of a machine that ends
//! by itself, and then why. Until the cluster has agreed that, it is only
//! asked for: a report may be refused, and it may never get there. So it is
//! written down before it is sent, and what this worker keeps of the machine
//! (its file, what the record says of it, its memory, its disks) is given up
//! only once the agreed state has the stop and the reason. Wherever this
//! worker ends in between, the next one goes on from what is written down.

use std::collections::BTreeSet;
use std::time::{Duration, Instant};

use super::raised::{Entry, Records, refusal};
use super::{Cluster, Held, HeldMachine, Processes, Worker, lock};
use crate::names::{MachineId, NodeName, RegionName};
use crate::state::{Change, Doing, Machine, Phase, State};
use crate::waiting;

/// How long a thing asked of the cluster has before the next one is asked for,
/// or the same one again. Whoever waits for a move reads in this time why it
/// was called off: the stop after it takes that away.
const ASKED_AGAIN: Duration = Duration::from_secs(5);

/// What is done for a machine that did not come back.
pub(super) enum Next {
    /// Nothing, and it is told this.
    Stands(String),
    /// Nothing, and whether it runs here cannot be told either.
    MayRun(String),
    /// A person stops it: that is done as of any machine.
    Stops,
    /// The cluster has it stopped, or as a person or another worker wants it
    /// since: what is kept of it here is given up.
    Free,
}

/// What is told of a machine that did not come back once the cluster has it
/// stopped: until it is started again, and that is the way out. It is on no
/// worker then, so the text names the one it was on.
fn lost(node: &NodeName, why: &str) -> String {
    format!(
        "it ran on {node} when the Linux of that server ended, and it did not come back: {why}. What it had in its memory is lost. It is not started by itself; a start is one from its disks"
    )
}

/// Whether no other machine of this worker's record has a memory region with
/// a name that one of `id` has: what goes with `id` is no other machine's.
fn shares_no_memory(held: &Held, id: &MachineId) -> bool {
    let regions = |machine: &HeldMachine| -> BTreeSet<RegionName> {
        let regions = machine.regions.iter();
        regions.map(|region| region.name.clone()).collect()
    };
    let its = held.0.get(id).map(regions).unwrap_or_default();
    let mut others = held.0.iter().filter(|(other, _)| *other != id);
    others.all(|(_, machine)| regions(machine).is_disjoint(&its))
}

impl<C: Cluster, P: Processes> Worker<C, P> {
    /// What is done next for `id`, whose file is `entry` and which did not come
    /// back, for `why`: `free` when a stop is enough to give it up, `may_come`
    /// while whoever brings it back has not said how that ended. `agreed` is
    /// what the cluster agreed, in a view that follows it, and `state` the
    /// same with this worker's own reports on their way.
    pub(super) fn next_for(
        &mut self,
        (records, id, entry): (&Records, &MachineId, &Entry),
        (free, may_come): (bool, bool),
        (agreed, state): (&State, &State),
        why: &str,
    ) -> Next {
        let node = self.shared.node();
        let stands = refusal(why, free);
        if !free {
            return Next::MayRun(stands);
        }
        let noted = self.noted(id);
        let at_rest = |machine: &Machine| (machine.phase, machine.wanted);
        let machine = match agreed.machines.get(id) {
            Some(machine) if machine.on.as_ref() == Some(&node) => machine,
            Some(machine)
                if machine.on.is_none()
                    && noted.said
                    && at_rest(machine) == (Phase::Stopped, Phase::Stopped) =>
            {
                return self.says_lost(id, lost(&node, why));
            }
            _ => return Next::Free,
        };
        if machine.wanted == Phase::Stopped {
            if machine.phase == Phase::Stopped {
                return Next::Free;
            }
            if let Err(why) = self.note(id, why, |noted| noted.stopped = true) {
                tracing::error!(%id, "a person stopped it, and that is not written down: {why}");
            }
            if let Some(silent) = self.silent() {
                return Next::MayRun(format!("{stands}. {silent}"));
            }
            return match Self::says_still(records, id, entry) {
                Ok(()) => Next::Stops,
                Err(why) => Next::MayRun(why),
            };
        }
        // Only a person's start has a machine that was stopped wanted again.
        if (noted.stopped || noted.said) && machine.phase == Phase::Stopped {
            return Next::Free;
        }
        // This worker's own stop of it is on its way otherwise.
        let as_agreed = state.machines.get(id).map(at_rest) == Some(at_rest(machine));
        if noted.stopped && machine.wanted == Phase::Running && as_agreed {
            return Next::Free;
        }
        if may_come {
            return Next::MayRun(stands);
        }
        if let Some(silent) = self.silent() {
            return Next::MayRun(format!("{stands}. {silent}"));
        }
        if at_rest(machine) != (Phase::Running, Phase::Running)
            || machine.arriving.is_some()
            || !shares_no_memory(&lock(&self.shared.held), id)
            || !as_agreed
            || !self.may_ask(id)
        {
            return Next::Stands(stands);
        }
        if machine.moving.is_some() {
            let moves = |machine: &Machine| machine.moving.is_some();
            if state.machines.get(id).is_some_and(moves) {
                self.calls_off(id, &node, why);
            }
            return Next::Stands(stands);
        }
        if let Err(error) = self.note(id, why, |noted| noted.said = true) {
            return Next::Stands(format!(
                "{stands}. The cluster is not told that it is stopped: {error}"
            ));
        }
        // Whoever writes the files may have refused it for more since.
        if let Err(why) = Self::says_still(records, id, entry) {
            return Next::MayRun(why);
        }
        tracing::warn!(%id, why, "a machine that did not come back is said to be stopped");
        // In this order: what frees a machine that stands is not told of one
        // that is stopped.
        waiting::says(id, waiting::Source::Raised, stands.clone());
        self.shared.report(id, Phase::Stopped);
        self.raised.asked.insert(id.clone(), Instant::now());
        Next::Stands(stands)
    }

    /// Has the move that `id` was on end with its reason, before the stop that
    /// would end it without one. The worker it was going to forgets it once the
    /// cluster no longer has it moving there.
    fn calls_off(&mut self, id: &MachineId, node: &NodeName, why: &str) {
        self.shared.parts.cluster.register(Change::Stayed {
            machine: id.clone(),
            why: format!("the Linux of {node} ended, and the machine did not come back: {why}"),
            doing: Doing::Move,
            point: None,
        });
        crate::metered::called_off(crate::metered::CalledOff::Move);
        self.raised.asked.insert(id.clone(), Instant::now());
    }

    /// The cluster has it stopped: it is given up once the cluster has `lost`,
    /// the reason, too.
    fn says_lost(&mut self, id: &MachineId, lost: String) -> Next {
        if self.shared.parts.cluster.tells(id, &lost) {
            return Next::Free;
        }
        if waiting::reason(id, waiting::Source::Raised).as_ref() != Some(&lost) {
            waiting::says(id, waiting::Source::Raised, lost.clone());
            self.raised.asked.insert(id.clone(), Instant::now());
        } else if self.may_ask(id) {
            waiting::found(id);
            self.raised.asked.insert(id.clone(), Instant::now());
        }
        Next::Stands(lost)
    }

    /// What is told of a machine without a known vmm while one here does not say
    /// which machine it has: it may be any of them.
    fn silent(&self) -> Option<String> {
        let sockets = self.unanswered.iter();
        let sockets: Vec<String> = sockets.map(|at| at.display().to_string()).collect();
        (!sockets.is_empty()).then(|| {
            format!(
                "A vmm here does not say which machine it has ({}), and it may be this one. Until it answers or has ended, no stop of this machine goes through and the cluster is not told that it is stopped",
                sockets.join(", ")
            )
        })
    }

    /// Logs which vmms do not say which machine they have, and which machines
    /// those may be, each time that changes.
    pub(super) fn log_silent(&mut self) {
        if self.unanswered == self.raised.silent {
            return;
        }
        self.raised.silent.clone_from(&self.unanswered);
        let known = |id: &MachineId| {
            let slot = self.slots.get(id);
            slot.is_some_and(|slot| slot.running.is_some())
        };
        let held = lock(&self.shared.held);
        let machines: Vec<&MachineId> = held.0.keys().filter(|id| !known(id)).collect();
        match self.unanswered.is_empty() {
            true => tracing::info!("every vmm here says which machine it has"),
            false => {
                tracing::warn!(vmms = ?self.unanswered, ?machines, "vmms here do not say which machine they have: it may be any of these, and nothing is done for them until the vmms answer or have ended");
            }
        }
    }

    /// Whether what was last asked of the cluster for `id` had its time.
    fn may_ask(&self, id: &MachineId) -> bool {
        let asked = self.raised.asked.get(id);
        asked.is_none_or(|asked| asked.elapsed() >= ASKED_AGAIN)
    }

    /// Gives up what keeps `id` from a start here: its file, if it still is as
    /// it was `judged`, and then what the record says of it. In this order a
    /// worker that ends in between leaves a record that says it was stopped.
    pub(super) fn give_up(
        &mut self,
        records: &Records,
        id: &MachineId,
        judged: &Entry,
    ) -> Result<(), String> {
        self.take_away(records, id, judged)?;
        self.raised.asked.remove(id);
        // The cluster has the last word on it: this worker says no more, and
        // does not take back what it said.
        if self.noted(id).said {
            waiting::forget(id);
        }
        self.not_ended(id)
    }
}
