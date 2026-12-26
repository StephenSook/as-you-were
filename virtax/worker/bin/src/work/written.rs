//! The one place that asks the host module which pages of a machine were
//! written. The module tells each written page once: whoever asks takes its
//! mark, and nothing tells it again. A move and a save of the same machine
//! each need every page written since their own last ask, so every answer goes
//! onto the list of each of them here, before anyone is told it.

use std::collections::BTreeMap;
use std::sync::{Arc, Mutex};

use anyhow::{Context, bail};

use super::module_calls::Placed;
use super::straight::Run;
use super::{blocking, lock};
use crate::memory::Memory;
use crate::names::MachineId;

/// Who brings a copy of a machine's memory elsewhere up to date.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub(super) enum Target {
    /// The move of the machine to another worker.
    Move,
    /// The saves of a machine that stands still at each of them.
    #[cfg_attr(not(test), expect(dead_code, reason = "no part saves yet"))]
    Save,
}

/// What a target has still to bring over.
#[derive(Debug, Default)]
struct List {
    /// Told to it, and not said to be in its copy yet.
    told: Vec<Run>,
    /// Written since it was last told.
    fresh: Vec<Run>,
    /// Why some of what was written is known to no one any more.
    lost: Option<String>,
}

type Lists = BTreeMap<Target, List>;

/// The lists of every machine.
#[derive(Default)]
pub(super) struct Written {
    lists: Mutex<BTreeMap<MachineId, Arc<Mutex<Lists>>>>,
    /// The lists of each forgotten machine, as they were then.
    #[cfg(test)]
    forgotten: Mutex<BTreeMap<MachineId, Lists>>,
}

impl Written {
    fn of(&self, id: &MachineId) -> Arc<Mutex<Lists>> {
        Arc::clone(lock(&self.lists).entry(id.clone()).or_default())
    }

    /// Begins the list of `target`: from now on it is told what is written.
    /// What was written before is not on it, so the target reads all of the
    /// machine's memory after this.
    pub(super) async fn begin(
        &self,
        memory: &Arc<dyn Memory>,
        id: &MachineId,
        target: Target,
        regions: Vec<Placed>,
    ) -> anyhow::Result<()> {
        let (memory, lists) = (Arc::clone(memory), self.of(id));
        blocking(move || {
            let mut lists = lock(&lists);
            // Without its list while it asks: a begin that fails leaves none.
            lists.remove(&target);
            ask(memory.as_ref(), &mut lists, &regions)?;
            lists.insert(target, List::default());
            Ok(())
        })
        .await
    }

    /// Every page of `regions` written since `target` began its list and not
    /// said to be in its copy ([`Written::brought`]), each run placed in the
    /// machine's memory. After an error the target begins again: the module
    /// may have taken marks that it could not tell.
    ///
    /// The answer is on every list before this waits for anything, so a
    /// caller that is dropped meanwhile loses nothing for anyone.
    pub(super) async fn written_for(
        &self,
        memory: &Arc<dyn Memory>,
        id: &MachineId,
        target: Target,
        regions: Vec<Placed>,
    ) -> anyhow::Result<Vec<Run>> {
        let (memory, lists) = (Arc::clone(memory), self.of(id));
        blocking(move || {
            let mut lists = lock(&lists);
            if !lists.contains_key(&target) {
                bail!("what the machine wrote was not listed for it from its begin on");
            }
            ask(memory.as_ref(), &mut lists, &regions)?;
            let list = lists.get_mut(&target).context("its list is gone")?;
            if let Some(why) = &list.lost {
                bail!("some of what the machine wrote is not known any more: {why}");
            }
            let fresh = std::mem::take(&mut list.fresh);
            list.told = match list.told.is_empty() {
                true => fresh,
                false => merged(std::mem::take(&mut list.told), fresh),
            };
            Ok(list.told.clone())
        })
        .await
    }

    /// Says that all `target` was told is in its copy.
    pub(super) fn brought(&self, id: &MachineId, target: Target) {
        if let Some(list) = lock(&self.of(id)).get_mut(&target) {
            list.told = Vec::new();
        }
    }

    /// Ends the list of `target`.
    pub(super) fn over(&self, id: &MachineId, target: Target) {
        lock(&self.of(id)).remove(&target);
    }

    /// Forgets a machine whose memory is given up: whoever still asks for it
    /// has no list any more.
    pub(super) fn forget(&self, id: &MachineId) {
        let lists = lock(&self.lists).remove(id);
        if let Some(lists) = lists {
            let lists = std::mem::take(&mut *lock(&lists));
            #[cfg(test)]
            lock(&self.forgotten).insert(id.clone(), lists);
            #[cfg(not(test))]
            drop(lists);
        }
    }

    /// Whether `target` has a list of `id`.
    #[cfg(test)]
    pub(super) fn lists(&self, id: &MachineId, target: Target) -> bool {
        lock(&self.of(id)).contains_key(&target)
    }

    /// What `target` had still to bring over of a machine as it was forgotten,
    /// or else has now; or why that is not known.
    #[cfg(test)]
    pub(super) fn left_for(&self, id: &MachineId, target: Target) -> Result<Vec<Run>, String> {
        let forgotten = lock(&self.forgotten).remove(id);
        let mut lists = forgotten.unwrap_or_else(|| std::mem::take(&mut *lock(&self.of(id))));
        let list = lists.remove(&target).ok_or("it has no list")?;
        match list.lost {
            Some(why) => Err(why),
            None => Ok(merged(list.told, list.fresh)),
        }
    }
}

/// Asks the host module for each of `regions`, and puts what it tells onto
/// every list.
fn ask(memory: &dyn Memory, lists: &mut Lists, regions: &[Placed]) -> anyhow::Result<()> {
    let mut runs = Vec::new();
    let mut failed = None;
    for (region, at, size) in regions {
        match memory.written(region, *size) {
            Ok(told) => runs.extend(
                told.into_iter()
                    .map(|(from, len)| Run { at: at + from, len }),
            ),
            Err(error) => {
                failed = Some(error);
                break;
            }
        }
    }
    for list in lists.values_mut() {
        list.fresh = match list.fresh.is_empty() {
            true => runs.clone(),
            false => merged(std::mem::take(&mut list.fresh), runs.clone()),
        };
        if let Some(error) = &failed {
            list.lost = Some(format!("{error:#}"));
        }
    }
    failed.map_or(Ok(()), Err)
}

/// The pages of both, each once: a list never grows past what the machine's
/// memory has pages.
fn merged(mut runs: Vec<Run>, more: Vec<Run>) -> Vec<Run> {
    runs.extend(more);
    runs.sort_unstable_by_key(|run| run.at);
    let mut merged: Vec<Run> = Vec::with_capacity(runs.len());
    for run in runs {
        match merged.last_mut() {
            Some(last) if run.at <= last.at + last.len => {
                last.len = last.len.max(run.at + run.len - last.at);
            }
            _ => merged.push(run),
        }
    }
    merged
}
