//! Takes away what is kept of machines that are over. A vmm that keeps its
//! machine ([`super::protection::Keeps`]) takes the machine's folder away itself as
//! the machine ends. One that was killed does not, and a machine that did not
//! come back has none: their folders would take up the room of others on the
//! kept disk, and whoever counts the kept machines would count them.

use std::collections::{BTreeMap, BTreeSet};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use virtax_vmm::keep::{Whose, remove};

use super::{Cluster, Processes, Shared, Worker, lock};
use crate::names::MachineId;

/// How long a folder that stayed is left alone.
#[cfg(not(test))]
const AGAIN: Duration = Duration::from_secs(10);
#[cfg(test)]
const AGAIN: Duration = Duration::from_millis(100);

/// What is being cleared now, and what stayed.
#[derive(Default)]
pub(super) struct Clearing {
    now: Mutex<Now>,
    /// Told as one is through.
    through: tokio::sync::Notify,
}

#[derive(Default)]
struct Now {
    cleared: BTreeSet<MachineId>,
    /// Since when, and why where that is no usual thing.
    stayed: BTreeMap<MachineId, (Instant, Option<String>)>,
}

impl Clearing {
    /// Waits while what was kept of `id` is taken away. A vmm that is given
    /// the machine meanwhile could not keep it there.
    pub(super) async fn is_over(&self, id: &MachineId) {
        loop {
            let through = self.through.notified();
            tokio::pin!(through);
            through.as_mut().enable();
            if !lock(&self.now).cleared.contains(id) {
                return;
            }
            through.await;
        }
    }

    pub(super) fn ends(&self, id: &MachineId) {
        lock(&self.now).cleared.remove(id);
        self.through.notify_waiters();
    }

    /// Whether the folder of `id` was held, and left as it is.
    #[cfg(test)]
    pub(super) fn left(&self, id: &MachineId) -> bool {
        lock(&self.now).stayed.contains_key(id)
    }

    #[cfg(test)]
    pub(super) fn begins(&self, id: &MachineId) {
        lock(&self.now).cleared.insert(id.clone());
    }

    fn stays(&self, id: &MachineId, why: Option<String>) {
        let stayed = (Instant::now(), why.clone());
        let before = lock(&self.now).stayed.insert(id.clone(), stayed);
        if let Some(why) = why
            && before.is_none_or(|(_, before)| before.as_ref() != Some(&why))
        {
            tracing::warn!(%id, "what was kept of the machine, which is over, is not taken away: {why}");
        }
    }
}

/// One that is being cleared, until this is dropped.
struct Through<'a>(&'a Clearing, &'a MachineId);

impl Drop for Through<'_> {
    fn drop(&mut self) {
        self.0.ends(self.1);
    }
}

impl<C: Cluster, P: Processes> Shared<C, P> {
    /// Takes `folders` away, one after the other. Each is held as it is asked
    /// whether its machine is over: no vmm has it then, and none takes it.
    pub(super) fn clear(&self, folders: &BTreeMap<MachineId, PathBuf>) {
        for (id, folder) in folders {
            let _through = Through(&self.clearing, id);
            let mut anothers = None;
            let over = |whose: Option<&Whose>| match whose {
                Some(whose) if whose.machine != id.0 => {
                    anothers = Some(format!("the machine in it is {}", whose.machine));
                    false
                }
                _ => self.may_be_cleared(id),
            };
            match remove(folder, over) {
                Ok(true) => {
                    tracing::info!(%id, "what was kept of the machine, which is over, was taken away");
                    lock(&self.clearing.now).stayed.remove(id);
                }
                // A vmm has it, and takes it away as the machine ends, or the
                // machine is wanted again.
                Ok(false) => self.clearing.stays(id, anothers),
                Err(error) => self.clearing.stays(id, Some(error.to_string())),
            }
        }
    }

    /// Whether `id` is over here by what the cluster has agreed until now, and
    /// has no file: that one would say that it may come.
    pub(super) fn may_be_cleared(&self, id: &MachineId) -> bool {
        self.view().is_over(&self.node(), id)
            && self
                .raised
                .as_ref()
                .is_some_and(|files| !files.speak_of(id))
    }
}

impl<C: Cluster, P: Processes> Worker<C, P> {
    /// Takes away what is kept of each machine that is over here, but of none
    /// that this worker is at work on or has a vmm for: that one's end takes it
    /// away. To be called once whoever brings machines back has said of each
    /// how that ended.
    pub(super) fn clear_kept(&self) {
        let Some(keeps) = &self.shared.keeps else {
            return;
        };
        let is_free = |id: &MachineId| {
            let slot = self.slots.get(id);
            slot.is_none_or(|slot| slot.busy.is_none() && slot.running.is_none())
        };
        let mut now = lock(&self.shared.clearing.now);
        if !now.cleared.is_empty() {
            return;
        }
        let mut folders = keeps.machines();
        now.stayed.retain(|id, _| folders.contains_key(id));
        folders.retain(|id, _| {
            let stayed = now.stayed.get(id);
            stayed.is_none_or(|(since, _)| since.elapsed() >= AGAIN)
                && is_free(id)
                && self.shared.may_be_cleared(id)
        });
        if folders.is_empty() {
            return;
        }
        now.cleared = folders.keys().cloned().collect();
        drop(now);
        let shared = Arc::clone(&self.shared);
        tokio::task::spawn_blocking(move || shared.clear(&folders));
    }
}
