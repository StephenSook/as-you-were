//! The machines that stand still because a save reads them. A look of the
//! worker lets every machine run that is paused here and wanted running, and
//! would do so in the middle of a save. So a save says so first, and says it
//! again at each step; a save that says nothing more is over, whatever became
//! of it, and its machine is not left standing for it.

use std::collections::BTreeMap;
use std::sync::Mutex;
use std::time::{Duration, Instant};

use super::lock;
use crate::names::MachineId;

/// How long after its save's last word a machine is left standing.
const LEFT: Duration = Duration::from_secs(10);

/// The machines that stand still for a save: the save, and its last word.
#[derive(Default)]
pub(super) struct Standing(Mutex<Saves>);

#[derive(Default)]
struct Saves {
    begun: u64,
    now: BTreeMap<MachineId, (u64, Instant)>,
}

/// A save for which its machine stands still. Dropped without
/// [`Standing::over`], it is one that said its last word.
#[derive(Debug)]
#[must_use = "its machine is left standing for it"]
pub(super) struct Still {
    id: MachineId,
    save: u64,
}

#[cfg_attr(not(test), expect(dead_code, reason = "no part saves yet"))]
impl Standing {
    /// Says, before it pauses the machine, that a save does. None while
    /// another save holds it still.
    pub(super) fn begin(&self, id: &MachineId) -> Option<Still> {
        let mut saves = lock(&self.0);
        if saves
            .now
            .get(id)
            .is_some_and(|(_, said)| said.elapsed() < LEFT)
        {
            return None;
        }
        saves.begun += 1;
        let save = saves.begun;
        saves.now.insert(id.clone(), (save, Instant::now()));
        Some(Still {
            id: id.clone(),
            save,
        })
    }

    /// Says that the save goes on. False when its machine may run already: it
    /// was let run or stopped meanwhile, and what the save read is of no one
    /// moment.
    pub(super) fn goes_on(&self, still: &Still) -> bool {
        match lock(&self.0).now.get_mut(&still.id) {
            Some((save, said)) if *save == still.save => {
                *said = Instant::now();
                true
            }
            _ => false,
        }
    }

    /// The save has let its machine run again. False as for
    /// [`Standing::goes_on`]: then the save counts for nothing.
    pub(super) fn over(&self, still: Still) -> bool {
        let stands = self.goes_on(&still);
        if stands {
            self.forget(&still.id);
        }
        stands
    }
}

impl Standing {
    /// Whether a save holds `id` still, as far as is known at `now`.
    pub(super) fn holds(&self, id: &MachineId, now: Instant) -> bool {
        lock(&self.0)
            .now
            .get(id)
            .is_some_and(|(_, said)| now.saturating_duration_since(*said) < LEFT)
    }

    /// Whether the machine, which is paused and wanted running, is left
    /// standing. When its save said nothing for too long, that save is over.
    pub(super) fn leaves(&self, id: &MachineId, now: Instant) -> bool {
        if self.holds(id, now) {
            return true;
        }
        if self.forget(id) {
            tracing::error!(%id, quiet_s = LEFT.as_secs(), "a save paused the machine and said nothing more: the machine is let run, and that save counts for nothing");
        }
        false
    }

    /// Has the save of `id` have said its last word `quiet` ago.
    #[cfg(test)]
    pub(super) fn quiet_for(&self, id: &MachineId, quiet: Duration) {
        let mut saves = lock(&self.0);
        let (_, said) = saves.now.get_mut(id).expect("a save of it");
        *said = said.checked_sub(quiet).expect("the host has run as long");
    }

    /// The machine is given up, or its save is over. Whether there was one.
    pub(super) fn forget(&self, id: &MachineId) -> bool {
        lock(&self.0).now.remove(id).is_some()
    }
}
