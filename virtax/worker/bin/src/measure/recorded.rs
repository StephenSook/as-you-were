use std::sync::{Mutex, PoisonError};

use virtax_cluster::Usage;
use virtax_cluster::proto::{Capacity, Member};

/// So many steps a region has: the entry of a worker is right when it is off
/// by less than one of them.
const STEPS: u64 = 64;

/// The longest step, however large the region is.
const LONGEST: u64 = 1 << 30;

/// The memory that `told` has, for the cluster to write down, when `entry`,
/// the worker's own one there, says something else. Nothing but the size and
/// the use is in it, so whatever else the entry has stays as it is.
///
/// A region can be small, and each part of it counts then: an entry that is
/// off by the size of a machine keeps one out that has room. That a region is
/// empty is always said, for a machine may want all of it.
pub fn off(entry: &Member, told: &Usage) -> Option<Capacity> {
    let step = (told.memory_total / STEPS).min(LONGEST);
    let differs = |entry: Option<u64>, told: Option<u64>| match (entry, told) {
        (_, None) => false,
        (None, Some(_)) => true,
        (Some(entry), Some(told)) => {
            entry != told && (entry == 0 || told == 0 || entry.abs_diff(told) > step)
        }
    };
    let size = (told.cpus, told.memory_total);
    let sized = (entry.cpus.unwrap_or(0), entry.memory_total.unwrap_or(0)) != size;
    (sized
        || differs(entry.memory_in_use, told.memory_in_use)
        || differs(entry.memory_reclaimable, told.memory_reclaimable))
    .then(|| Capacity {
        cpus: told.cpus,
        memory_total: told.memory_total,
        memory_in_use: told.memory_in_use,
        memory_reclaimable: told.memory_reclaimable,
        ..Capacity::default()
    })
}

/// What the cluster took from this worker last, for as long as the worker's
/// own copy of the cluster's state does not show it.
#[derive(Debug, Default)]
pub struct Taken(Mutex<Option<Capacity>>);

impl Taken {
    /// `off`, unless the cluster took just that already. Then the copy is
    /// behind, or the cluster refused it, and the same once more would only
    /// make its log longer.
    pub fn due(&self, off: Option<Capacity>) -> Option<Capacity> {
        let mut taken = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        if off.is_none() {
            *taken = None;
        }
        off.filter(|off| taken.as_ref() != Some(off))
    }

    pub fn taken(&self, capacity: Capacity) {
        *self.0.lock().unwrap_or_else(PoisonError::into_inner) = Some(capacity);
    }
}

#[cfg(test)]
mod tests;
