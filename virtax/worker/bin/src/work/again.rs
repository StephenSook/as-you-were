//! Machines whose memory went with the Linux they ran in: this host started
//! anew, or its next Linux did not bring them back, and no file of
//! [`super::raised`] speaks of them. An ordinary machine is started again
//! from its disks, as it always was, and says so for as long as it runs. One
//! kept strictly ([`Cluster::kept_strictly`]) is not: it stands still until a
//! person stops it, which gives up what it had in its memory. The worker sees
//! this by itself, from its own record of what it held and of the Linux it
//! ran in last.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};
use std::sync::atomic::Ordering;

use serde::{Deserialize, Serialize};

use super::known::{Known, View};
use super::protection::UNPROTECTED;
use super::raised::{Entry, Records, WAITS_FOR_VIEW};
use super::{Cluster, Held, HeldMachine, Processes, Shared, Worker, durable, lock};
use crate::names::{MachineId, NodeName};
use crate::state::{Machine, Phase};
use crate::waiting;

/// What is told of every machine that ended with its host's Linux.
const NOT_BACK: &str = "this server's Linux ended and the machine was not brought back";
/// What is told of one that had memory here and does not run, when this
/// worker's file of the Linux before is missing or does not read.
const NOT_KNOWN: &str = "the machine does not run, and whether this server's Linux ended meanwhile is not known: the worker's record of it is missing or does not read";
/// What is told of one whose start a worker began and none saw through, and
/// whose vmm is gone.
const BEGUN: &str = "the machine does not run, and it may have been ended after it had begun to run: the worker that started it ended before the machine was seen protected";
/// The most that is told of a reason somebody else wrote down.
const LONGEST: usize = 400;

/// The machines this worker had in the Linux before this one, kept in a file
/// beside its other records.
#[derive(Debug, Default, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Past {
    /// The boot id of the Linux this worker ran in last.
    boot: String,
    /// The machines that ended with a Linux before this one and were neither
    /// started nor given up since.
    ended: BTreeMap<MachineId, Ended>,
    /// The machines started again from their disks after that.
    again: BTreeMap<MachineId, Again>,
    /// What each machine that runs unprotected shows of it.
    unprotected: BTreeMap<MachineId, String>,
}

#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Ended {
    why: String,
    /// It was kept strictly at any time since it ended.
    strict: bool,
    /// A person stopped it since.
    pub(super) stopped: bool,
    /// Its vmm ended it for good, or its start was refused after it had begun
    /// to run: whatever its label, it stands still until a person stops it.
    #[serde(default)]
    for_good: bool,
    /// The cluster had it arriving here when that was found, and has since: it
    /// is not one that went elsewhere and comes here again. Not known until a
    /// view follows the cluster: an older one may not show it arriving yet.
    #[serde(default, rename = "came")]
    arriving: Option<bool>,
    /// The same, as a worker wrote it that did not ask whether its view
    /// follows: it is read and not taken for known.
    #[serde(default, rename = "arriving", skip_serializing)]
    _arriving: Option<bool>,
    /// This worker says to the cluster that it is stopped, or was about to: it
    /// is written down before it is said. A stop that a person did not order is
    /// this one, and a start after it is a new order.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(super) said: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Again {
    says: String,
    /// The vmm it was started in: in another one it is another start.
    socket: PathBuf,
}

/// What a worker knows of the machines whose memory is gone.
#[derive(Default)]
pub(super) struct Before {
    past: Option<Past>,
    /// Whether the file has yet to be written as `past` is.
    unwritten: bool,
    /// The machines whose start no worker saw through and of which it is not
    /// known yet whether their vmm is gone: none of them is started.
    pub(super) begun: BTreeSet<MachineId>,
}

/// What the last who could not go on with the machines of a Linux left: the
/// boot id of that Linux, and why.
#[derive(Deserialize)]
struct Last {
    boot: String,
    why: String,
}

fn path(held: &Path) -> PathBuf {
    held.with_file_name("ended.json")
}

/// Why `file` does not say on disk what is asked with `whether`. A write that
/// failed was logged only, and so was a sync.
pub(super) fn says(file: &Path, whether: impl Fn(&[u8]) -> bool) -> Option<String> {
    let synced = std::fs::File::open(file).and_then(|file| file.sync_all());
    match synced.and_then(|()| std::fs::read(file)) {
        Ok(bytes) if whether(&bytes) => None,
        Ok(_) => Some(format!("{} does not say it", file.display())),
        Err(error) => Some(format!("{} does not read: {error}", file.display())),
    }
}

/// Whether what a worker holds, as `bytes` has it, has `id` so that `is` holds.
pub(super) fn held_as(bytes: &[u8], id: &MachineId, is: impl Fn(&HeldMachine) -> bool) -> bool {
    let held = serde_json::from_slice::<Held>(bytes);
    held.is_ok_and(|held| held.0.get(id).is_some_and(is))
}

fn now() -> String {
    let mut now = prost_types::Timestamp::from(std::time::SystemTime::now());
    now.nanos = 0;
    now.to_string()
}

impl Past {
    /// Takes `id` off those that ended, once enough is `known` of it: it came
    /// back, a person gave it up, or it is another worker's.
    fn is_over(&mut self, id: &MachineId, known: &Known) -> Option<Ended> {
        debug_assert!(known.is_of(id), "it is known of {id}");
        self.ended.remove(id)
    }
}

impl Records {
    /// Why the machines of the Linux with the boot id `boot` are gone; none
    /// is one that is not known.
    fn why_ended(&self, boot: &str) -> String {
        if boot.is_empty() {
            return String::from(NOT_KNOWN);
        }
        match self.last_said(boot) {
            Some(said) => format!("{NOT_BACK}: {said}"),
            None => String::from(NOT_BACK),
        }
    }

    /// What whoever gave up on the machines of the Linux `boot` left, as one
    /// line.
    pub(super) fn last_said(&self, boot: &str) -> Option<String> {
        let file = self.ended.as_ref()?;
        let last: Last = serde_json::from_slice(&std::fs::read(file).ok()?).ok()?;
        let said = last.why.lines().next()?.trim();
        (last.boot == boot && !said.is_empty()).then(|| said.chars().take(LONGEST).collect())
    }
}

#[cfg(test)]
impl Ended {
    pub(super) fn because(why: &str) -> Self {
        Self {
            why: why.into(),
            ..Self::default()
        }
    }
}

impl<C: Cluster, P: Processes> Shared<C, P> {
    /// Why `id`, which ended with a Linux before this one, is not to be
    /// started from its disks here, as the cluster has it labelled now.
    pub(super) fn stands_still(&self, id: &MachineId) -> Option<String> {
        if let Some(why) = self.over_for_good(id) {
            return Some(format!(
                "{why}. It is not started again by itself; to give up what it had in its memory, stop it: after that it can be started from its disks"
            ));
        }
        let ended = lock(&self.ended).get(id).cloned()?;
        (ended.strict || self.parts.cluster.kept_strictly(id)).then(|| {
            format!(
                "{}. It has the label recovery=strict, so it is not started from its disks by itself; to give up what it had in its memory, stop it: after that it can be started from its disks",
                ended.why
            )
        })
    }

    /// Has `id` stand still until a person stops it, whatever becomes of its
    /// vmm and of this worker, and answers what it is told. It is written down
    /// before this returns: the vmm is ended after it.
    pub(super) fn stands_for_good(&self, id: &MachineId, why: String, known: &Known) -> String {
        debug_assert!(known.is_of(id), "it is known of {id}");
        if self.raised.is_some() {
            let mut over = lock(&self.over);
            over.insert(id.clone(), why.clone());
            let here = lock(&self.held).0.get_mut(id).map(|held| {
                held.over = Some(why.clone());
            });
            drop(over);
            if here.is_some() {
                self.keep_held(durable::Keeping::Synced);
            }
        }
        self.stands_still(id).unwrap_or(why)
    }

    /// The record of the machines that ended is written: what it says of one
    /// that is over for good need not be kept beside its memory any more.
    fn over_is_kept(&self) {
        let over = lock(&self.over);
        let mut changed = false;
        for (id, held) in &mut lock(&self.held).0 {
            changed |= !over.contains_key(id) && held.over.take().is_some();
        }
        drop(over);
        if changed {
            self.keep_held(durable::Keeping::Synced);
        }
    }

    /// Why `id` is over for good, if it is.
    pub(super) fn over_for_good(&self, id: &MachineId) -> Option<String> {
        let over = lock(&self.over).get(id).cloned();
        over.or_else(|| {
            let ended = lock(&self.ended).get(id).cloned()?;
            ended.for_good.then_some(ended.why)
        })
    }

    /// Why the worker after the end of this host's Linux would not know that
    /// `id` had memory here, as this worker's files are now. It is what keeps
    /// that worker from starting the machine from its disks.
    pub(super) fn would_not_be_known(&self, id: &MachineId) -> Option<String> {
        let records = self.raised.as_ref()?;
        let held = &self.parts.paths.held;
        let is_of_this_boot = |bytes: &[u8]| {
            serde_json::from_slice::<Past>(bytes).is_ok_and(|past| past.boot == records.boot())
        };
        says(held, |bytes| held_as(bytes, id, |held| !held.regions.is_empty()))
            .or_else(|| says(&path(held), is_of_this_boot))
            .map(|why| {
                format!("after the end of this server's Linux it would not be known that the machine ran here: {why}")
            })
    }
}

impl<C: Cluster, P: Processes> Worker<C, P> {
    /// Reads, once, what this worker kept of the Linux it ran in last. When
    /// that was another one, every machine it held then and that does not run
    /// ended with it.
    pub(super) async fn look_back(&mut self, records: &Records, view: &View) {
        if self.before.past.is_none() {
            let file = path(&self.shared.parts.paths.held);
            let read = match std::fs::read(&file) {
                Ok(bytes) => serde_json::from_slice(&bytes).map_err(|error| error.to_string()),
                // Without the file only a worker that held nothing is known to
                // be the first one here.
                Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
                    let boot = match self.raised.had_memory().is_empty() {
                        true => records.boot().to_owned(),
                        false => String::new(),
                    };
                    Ok(Past {
                        boot,
                        ..Past::default()
                    })
                }
                Err(error) => Err(error.to_string()),
            };
            let mut past: Past = read.unwrap_or_else(|why| {
                tracing::error!(file = %file.display(), "what this worker had in the Linux before does not read: a machine it held that does not run counts as ended with that one: {why}");
                Past::default()
            });
            if past.boot != records.boot() {
                let why = records.why_ended(&past.boot);
                for id in self.raised.had_memory() {
                    if !self.runs_still(&id) {
                        let why = match past.unprotected.get(&id) {
                            Some(says) => {
                                let at = says.find(UNPROTECTED).unwrap_or(0);
                                format!("{why}; it was {}", &says[at..])
                            }
                            None => why.clone(),
                        };
                        past.ended.entry(id).or_insert_with(|| Ended {
                            why,
                            ..Ended::default()
                        });
                    }
                }
                records.boot().clone_into(&mut past.boot);
            }
            let over = lock(&self.shared.over).clone();
            let spoken_for = |id: &MachineId| past.ended.contains_key(id) || over.contains_key(id);
            self.before.begun = lock(&self.shared.held)
                .0
                .iter()
                .filter(|(_, held)| held.strict_start && !held.regions.is_empty())
                .map(|(id, _)| id.clone())
                .filter(|id| !spoken_for(id))
                .collect();
            self.before.past = Some(past);
            self.before.unwritten = true;
        }
        self.begun_and_gone(view).await;
        if self.before.unwritten
            && let Err(why) = self.keep_past()
        {
            tracing::error!("{why}");
        }
        if !self.before.unwritten {
            self.shared.over_is_kept();
        }
        if self.shared.start_unsaid.load(Ordering::Relaxed) {
            self.shared.write_starts();
        }
    }

    /// Looks at the machines here whose start no worker saw through. One whose
    /// vmm is known to be gone is over for good: the worker before may have
    /// ended it after it began to run, and may not have come to write that
    /// down. One that runs still is this worker's to go on with.
    async fn begun_and_gone(&mut self, view: &View) {
        for id in std::mem::take(&mut self.before.begun) {
            if self.runs_still(&id) {
                continue;
            }
            match self.known(view, &id).await {
                Ok(known) => drop(self.shared.stands_for_good(&id, BEGUN.into(), &known)),
                Err(why) => {
                    tracing::warn!(%id, "whether a machine at its start is over is not known: {why}");
                    self.before.begun.insert(id);
                }
            }
        }
    }

    fn keep_past(&mut self) -> Result<(), String> {
        let file = path(&self.shared.parts.paths.held);
        self.before.unwritten = true;
        if let Some(past) = &self.before.past {
            lock(&self.shared.ended).clone_from(&past.ended);
        }
        serde_json::to_vec(&self.before.past)
            .map_err(|error| error.to_string())
            .and_then(|bytes| {
                durable::replace(
                    &*self.shared.steps,
                    &file,
                    &bytes,
                    durable::Keeping::Synced,
                )
                .map_err(|error| error.to_string())
            })
            .map_err(|error| {
                format!(
                    "{}, which says what ended with the Linux before this one, is not kept: {error}",
                    file.display()
                )
            })?;
        self.before.unwritten = false;
        Ok(())
    }

    /// Keeps what the machines that run unprotected show of it, for when this
    /// host's Linux ends.
    pub(super) fn keep_unprotected(&mut self, unprotected: BTreeMap<MachineId, String>) {
        let Some(past) = &mut self.before.past else {
            return;
        };
        if past.unprotected != unprotected {
            past.unprotected = unprotected;
            if let Err(why) = self.keep_past() {
                tracing::error!("{why}");
            }
        }
    }

    /// What the record says of `id`, which did not come back.
    pub(super) fn noted(&self, id: &MachineId) -> Ended {
        let past = self.before.past.as_ref();
        let ended = past.and_then(|past| past.ended.get(id));
        ended.cloned().unwrap_or_default()
    }

    /// Has the record say `what` of `id`, which did not come back for `why`. An
    /// error unless it is on disk when this returns.
    pub(super) fn note(
        &mut self,
        id: &MachineId,
        why: &str,
        what: impl FnOnce(&mut Ended),
    ) -> Result<(), String> {
        let past = self.before.past.get_or_insert_default();
        let mut ended = past.ended.get(id).cloned().unwrap_or_else(|| Ended {
            why: format!("{NOT_BACK}: {why}"),
            ..Ended::default()
        });
        let was = (ended.stopped, ended.said);
        what(&mut ended);
        if (ended.stopped, ended.said) == was && !self.before.unwritten {
            return Ok(());
        }
        past.ended.insert(id.clone(), ended);
        self.keep_past()
    }

    /// `id` came back, or a person gave it up: it did not end with the Linux
    /// before, whatever else becomes of it.
    pub(super) fn not_ended(&mut self, id: &MachineId, known: &Known) -> Result<(), String> {
        let past = self.before.past.as_mut();
        match past.and_then(|past| past.is_over(id, known)) {
            Some(_) => self.keep_past(),
            None => Ok(()),
        }
    }

    /// Whether `id`, which did not come back as its file says, is started from
    /// its disks only once a person stopped it: it was kept strictly when it
    /// ended or is since, or it is over for good.
    pub(super) fn waits_for_a_person(&self, id: &MachineId, file: &Entry) -> bool {
        let past = self.before.past.as_ref();
        let ended = past.and_then(|past| past.ended.get(id));
        self.shared.over_for_good(id).is_some()
            || self.shared.parts.cluster.kept_strictly(id)
            || ended.is_some_and(|ended| ended.strict)
            || matches!(file, Entry::Read(record) if record.mode == "strict")
    }

    /// Writes down that `id` ended with a Linux before this one, for `why`.
    pub(super) fn did_not_come_back(&mut self, id: &MachineId, why: &str) -> Result<(), String> {
        if let Some(past) = &mut self.before.past {
            past.ended.entry(id.clone()).or_default().why = format!("{NOT_BACK}: {why}");
        }
        self.keep_past()
    }

    /// Looks at each machine that ended with a Linux before this one and has
    /// no file, and at each that was started again since. Answers those that
    /// stand still, each with what it is told. The ones with a file, and those
    /// in `alone`, are spoken for already. Where a machine is, how it is
    /// labelled and whether a person stopped it are judged only when `view`
    /// follows the cluster, and none is taken off before enough is known of it.
    ///
    /// One that is over for good and runs all the same is one that the worker
    /// before did not come to end: it is not forgotten for that, and is ended
    /// by its next work here, or as one of `elsewhere`.
    pub(super) async fn ended_before(
        &mut self,
        view: &View,
        files: &BTreeMap<MachineId, Entry>,
        alone: &BTreeMap<MachineId, String>,
        elsewhere: &mut BTreeMap<MachineId, NodeName>,
    ) -> BTreeMap<MachineId, String> {
        let (state, follows) = (&view.state, view.followed.is_some());
        let node = self.shared.node();
        if self.before.past.is_none() {
            return BTreeMap::new();
        }
        let ended = self.before.past.iter().flat_map(|past| past.ended.keys());
        let ended: BTreeSet<MachineId> = ended
            .chain(lock(&self.shared.over).keys())
            .cloned()
            .collect();
        let mut known = BTreeMap::new();
        for id in ended {
            let it = self.known(view, &id).await;
            known.insert(id, it);
        }
        let Some(mut past) = self.before.past.take() else {
            return BTreeMap::new();
        };
        let (mut stand, mut standing, mut changed) = (BTreeMap::new(), Vec::new(), false);
        let arrives = |machine: &Machine| machine.arriving.is_some();
        {
            let mut over = lock(&self.shared.over);
            let mut shared = lock(&self.shared.ended);
            for (id, why) in std::mem::take(&mut *over) {
                let ended = past.ended.entry(id.clone()).or_default();
                (ended.why, ended.for_good, ended.stopped) = (why, true, false);
                ended.arriving = None;
                shared.insert(id, ended.clone());
                changed = true;
            }
        }
        for (id, known) in &known {
            let Some(mut ended) = past.ended.get(id).cloned() else {
                continue;
            };
            let was = ended.clone();
            let machine = state.machines.get(id);
            if follows && ended.arriving.is_none() {
                ended.arriving = Some(ended.for_good && machine.is_some_and(arrives));
            }
            let busy = self.slots.get(id).is_some_and(|slot| slot.busy.is_some());
            let file = files.get(id);
            let records = self.shared.raised.as_ref();
            let why = file
                .filter(|_| !ended.for_good)
                .zip(records)
                .map(|(entry, records)| format!("{NOT_BACK}: {}", records.why(entry)));
            if let Some(why) = why {
                ended.why = why;
            }
            let mut stays = |ended: Ended| {
                changed |= ended != was;
                past.ended.insert(id.clone(), ended);
            };
            if file.is_some() || alone.contains_key(id) || busy {
                stays(ended);
                continue;
            }
            let there = self.runs_still(id);
            let runs = there && self.phase_of(id) != Some(Phase::Stopped);
            if there && !ended.for_good {
                let Ok(known) = known else {
                    stays(ended);
                    continue;
                };
                // A strict one is never started from its disks: it came here
                // with its memory.
                if !ended.strict
                    && let Some(socket) = self.socket_of(id)
                {
                    let says = format!("started again from its disks: {}, {}", ended.why, now());
                    tracing::warn!(%id, "{says}");
                    past.again.insert(id.clone(), Again { says, socket });
                }
                past.is_over(id, known);
                changed = true;
                continue;
            }
            let here = machine.filter(|machine| machine.on.as_ref() == Some(&node));
            if !follows {
                let strict = ended.strict || self.shared.parts.cluster.kept_strictly(id);
                if here.is_some() && (strict || ended.for_good) {
                    let why = match (ended.for_good, runs) {
                        (true, true) => format!(
                            "{}. It is still there and is to be ended: {WAITS_FOR_VIEW}",
                            ended.why
                        ),
                        (true, false) => {
                            format!("{}. It stands still, and {WAITS_FOR_VIEW}", ended.why)
                        }
                        (false, _) => format!(
                            "{}. It has the label recovery=strict, and {WAITS_FOR_VIEW}",
                            ended.why
                        ),
                    };
                    stand.insert(id.clone(), why);
                }
                stays(ended);
                continue;
            }
            let Some(here) = here else {
                let on = machine.and_then(|machine| machine.on.clone());
                match (on, known) {
                    (Some(on), _) if runs => {
                        elsewhere.insert(id.clone(), on);
                        stays(ended);
                    }
                    (_, Ok(known)) => {
                        past.is_over(id, known);
                        changed = true;
                    }
                    // It may run in a vmm that has not said which machine it
                    // has.
                    (_, Err(_)) => stays(ended),
                }
                continue;
            };
            let strict = ended.strict || self.shared.parts.cluster.kept_strictly(id);
            let arriving = ended.arriving == Some(true) && arrives(here);
            ended.arriving = Some(arriving);
            if arrives(here) && !arriving {
                // It comes here with its memory. The last step of its start
                // refuses a strict one that comes without.
                match (strict, known) {
                    (false, Ok(known)) => {
                        past.is_over(id, known);
                        changed = true;
                    }
                    (false, Err(_)) => stays(ended),
                    (true, _) => {
                        (ended.strict, ended.for_good) = (true, false);
                        stays(ended);
                    }
                }
                continue;
            }
            ended.stopped |= here.wanted == Phase::Stopped;
            ended.strict = strict;
            if let Ok(known) = known
                && (ended.stopped || ended.said)
                && here.phase == Phase::Stopped
            {
                past.is_over(id, known);
                changed = true;
                continue;
            }
            let stands = (strict || ended.for_good) && here.wanted != Phase::Stopped && !runs;
            stays(ended);
            if stands {
                standing.push(id.clone());
            }
        }
        lock(&self.shared.ended).clone_from(&past.ended);
        for id in standing {
            if let Some(why) = self.shared.stands_still(&id) {
                stand.insert(id, why);
            }
        }
        for (id, again) in std::mem::take(&mut past.again) {
            let slot = self.slots.get(&id);
            let running = slot.and_then(|slot| slot.running.as_ref());
            let same = running.map(|running| running.socket == again.socket);
            let looking = slot.is_some_and(|slot| slot.busy.is_some())
                || !self.unanswered.is_empty()
                || (!state.machines.contains_key(&id) && !follows);
            if same == Some(false) || (same.is_none() && !looking) {
                waiting::over(&id, waiting::Source::Again);
                changed = true;
                continue;
            }
            if same == Some(true) {
                waiting::says(&id, waiting::Source::Again, again.says.clone());
            }
            past.again.insert(id, again);
        }
        self.before.past = Some(past);
        if changed && let Err(why) = self.keep_past() {
            tracing::error!("{why}");
        }
        stand
    }

    pub(super) fn phase_of(&self, id: &MachineId) -> Option<Phase> {
        Some(self.slots.get(id)?.running.as_ref()?.phase)
    }

    pub(super) fn socket_of(&self, id: &MachineId) -> Option<PathBuf> {
        let running = self.slots.get(id)?.running.as_ref()?;
        Some(running.socket.clone())
    }
}
