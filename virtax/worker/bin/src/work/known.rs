//! What has to be known of a machine before anything is done here that cannot
//! be undone: its vmm is ended, it is stopped or let run again, a device is
//! taken from it, a disk of it let go, its file or a record of it taken away,
//! or written that it is over.
//!
//! A worker that was started again knows two things only later. What the
//! cluster agreed meanwhile it knows once its view follows ([`Followed`]), and
//! what it said itself counts for nothing before the cluster took it. What
//! a vmm here holds it knows once that vmm said so or was seen to be gone:
//! that one does not answer says nothing. Whoever does such a step hands over a
//! [`Known`], and only this file makes one, from both. Without it nothing is
//! done, the machine says what is not known yet, and it is looked at again.
//!
//! In a worker that takes no machine back ([`super::raised`]) all of it counts
//! as known, as it always did.

use std::collections::{BTreeMap, BTreeSet, VecDeque};
use std::path::{Path, PathBuf};
use std::sync::Arc;

use super::raised::{Entry, WAITS_FOR_VIEW, another_ones};
use super::{
    Cluster, Expected, Hand, Holding, Job, Processes, Shared, Worker, durable, holding, lock,
};
use crate::names::{MachineId, NodeName, VolumeName};
use crate::state::{Machine, Phase, State};
use crate::vmm::Process;
use crate::waiting;

pub(crate) fn open(what: &str) -> bool {
    std::env::var("AYW_OPEN").is_ok_and(|open| open.split(',').any(|open| open == what))
}

/// What stands before what is not known.
const NOT_KNOWN: &str = "not known yet: ";
/// What is told of a machine whose start a worker began and none saw through,
/// until it is known whether its vmm is gone.
const BEGUN: &str = "whether it is still there after the worker that started it ended";

/// A state that is no older than what the cluster had agreed when this worker
/// started.
#[derive(Debug, Clone, Copy)]
pub(super) struct Followed(());

/// The cluster's state, read once for all that is decided from it.
pub(super) struct View {
    /// The generation of the view, and the position agreed, that it was read
    /// at or before.
    pub(super) seen: u64,
    pub(super) position: u64,
    /// The state as this worker has it. Once it follows the cluster, no machine
    /// is here by this worker's own word when the cluster agreed that another
    /// worker has it.
    pub(super) state: Arc<State>,
    pub(super) followed: Option<Followed>,
    /// What the cluster agreed, without what this worker said itself since.
    agreed: Arc<State>,
}

impl View {
    /// Whether the cluster agreed that `id` runs on `node` and did not only
    /// just come there: without that worker no other gets it from then on.
    pub(super) fn has_settled(&self, node: &NodeName, id: &MachineId) -> bool {
        let agreed = self.agreed.machines.get(id);
        if open("settled") {
            return self.followed.is_some();
        }
        self.followed.is_some()
            && agreed.is_some_and(|machine| {
                machine.on.as_ref() == Some(node)
                    && machine.arriving.is_none()
                    && matches!(machine.phase, Phase::Running | Phase::Paused)
            })
    }
}

/// `state`, but each machine that is on `node` by what this worker said itself
/// alone, and that the cluster `agreed` is another worker's, is as agreed, with
/// its disks. The cluster refuses such a word when its turn comes. Of a machine
/// on its way here it takes it.
fn without_own_word(mut state: Arc<State>, agreed: &State, node: &NodeName) -> Arc<State> {
    let as_agreed: Vec<(MachineId, Machine)> = state
        .here(node)
        .filter_map(|(id, _)| Some((id.clone(), agreed.machines.get(id)?)))
        .filter(|(_, machine)| {
            machine.on.as_ref().is_some_and(|on| on != node)
                && machine.moving.as_ref() != Some(node)
        })
        .map(|(id, machine)| (id, machine.clone()))
        .collect();
    if as_agreed.is_empty() {
        return state;
    }
    let all = Arc::make_mut(&mut state);
    for (id, machine) in as_agreed {
        for disk in &machine.disks {
            if let Some(volume) = agreed.volumes.get(&disk.volume) {
                all.volumes.insert(disk.volume.clone(), volume.clone());
            }
        }
        all.machines.insert(id, machine);
    }
    state
}

/// One machine of which enough is known. It is made of the state it is judged
/// by and of what its own vmm says; no vmm of another machine is waited for.
#[derive(Debug, Clone)]
pub(super) struct Known {
    machine: MachineId,
    vmm: Option<MayEnd>,
}

/// That no vmm here has a machine it did not say, in a view that follows: what
/// no machine known here uses is not used.
#[derive(Debug, Clone, Copy)]
pub(super) struct AllKnown(());

/// A vmm that is known to be the one that is meant.
#[derive(Debug, Clone)]
pub struct MayEnd {
    socket: PathBuf,
    /// None where nothing has asked for its process: it is the one that
    /// listens.
    process: Option<Arc<Process>>,
}

/// The vmms here, by their sockets.
#[derive(Debug, Default)]
pub(super) struct Vmms {
    /// Those that said which machine they have, each with it and its process:
    /// a vmm has one machine as long as it lives.
    said: BTreeMap<PathBuf, (MachineId, Arc<Process>)>,
    /// Those that are there and have not said what they hold.
    pub(super) silent: BTreeSet<PathBuf>,
}

impl MayEnd {
    pub fn socket(&self) -> &Path {
        &self.socket
    }

    pub fn process(&self) -> Option<&Arc<Process>> {
        self.process.as_ref()
    }

    #[cfg(test)]
    pub fn of_a_test(socket: &Path, process: Option<Process>) -> Self {
        Self {
            socket: socket.to_owned(),
            process: process.map(Arc::new),
        }
    }

    fn at(socket: &Path) -> Self {
        Self {
            socket: socket.to_owned(),
            process: None,
        }
    }

    /// The vmm at `socket`, when it says that it holds no machine that ran.
    pub(super) fn unused(socket: &Path, holds: &Holding) -> Option<Self> {
        let unused = matches!(
            holds,
            Holding::Nothing | Holding::Machine(_, _, _, _, _, _, true)
        );
        unused.then(|| Self::at(socket))
    }

    /// The one that was kept here for a machine that was to come: that one
    /// never ran in it.
    pub(super) fn kept_for(coming: &mut Expected) -> Option<Self> {
        coming.vmm.take().map(|socket| Self::at(&socket))
    }

    /// The one that a start took, and that is not a machine's own yet.
    pub(super) fn taken<P>(taken: &super::guard::Vmm<P>) -> Self {
        Self::at(taken.socket())
    }

    /// The one that `file` names for `id`, when the cluster does not have `id`
    /// on `node`. It is the one case in which a vmm is ended that does not say
    /// what it holds: whoever wrote the file says it, and a second copy of a
    /// machine is not left running for as long as its vmm keeps silent.
    pub(super) fn named(
        view: &View,
        node: &NodeName,
        id: &MachineId,
        file: &Entry,
    ) -> Option<Self> {
        if !open("named") {
            view.followed?;
        }
        let machine = view.state.machines.get(id);
        if machine.is_some_and(|machine| machine.on.as_ref() == Some(node)) {
            return None;
        }
        match file {
            Entry::Read(record) => record.socket.as_deref().map(Self::at),
            Entry::Unreadable(_) => None,
        }
    }
}

impl Known {
    /// Of a machine that a start gave to the vmm it `taken`, and that is in no
    /// other: the start began only once enough was known.
    pub(super) fn at_its_start<P>(id: &MachineId, taken: &super::guard::Vmm<P>) -> Self {
        Self {
            machine: id.clone(),
            vmm: Some(MayEnd::at(taken.socket())),
        }
    }

    /// The vmm this worker has for the machine, which may have ended by itself.
    pub(super) fn vmm(&self) -> Option<&MayEnd> {
        self.vmm.as_ref()
    }

    /// The vmm at `socket` too, when it says that it holds the same machine.
    pub(super) fn also(&self, socket: &Path, holds: &Holding) -> Option<MayEnd> {
        let same = matches!(holds, Holding::Machine(held, ..) if *held == self.machine);
        same.then(|| MayEnd::at(socket))
    }

    pub(super) fn is_of(&self, id: &MachineId) -> bool {
        self.machine == *id
    }
}

impl<C: Cluster, P: Processes> Shared<C, P> {
    /// The state of the cluster as this worker has it now.
    pub(super) fn view(&self) -> View {
        let cluster = &self.parts.cluster;
        // Asked before the state is read: that is then no older than this says.
        self.look_whether_it_follows();
        let (seen, position) = (cluster.generation(), cluster.position());
        let (state, followed) = (cluster.state(), self.followed(position));
        if self.raised.is_none() {
            return View {
                seen,
                position,
                agreed: Arc::clone(&state),
                state,
                followed,
            };
        }
        let agreed = cluster.agreed();
        View {
            seen,
            position,
            state: match followed {
                Some(_) if !open("ownword") => without_own_word(state, &agreed, &self.node()),
                _ => state,
            },
            followed,
            agreed,
        }
    }

    fn look_whether_it_follows(&self) {
        let mut since = lock(&self.follows_since);
        if since.is_none() && self.raised.is_some() && self.parts.cluster.follows_now() {
            *since = Some(self.parts.cluster.position());
        }
    }

    /// Whether a state read at `position` or later is of a view that follows.
    /// Once the view does it goes on to, so an answer holds for good.
    pub(super) fn followed(&self, position: u64) -> Option<Followed> {
        if self.raised.is_none() || open("view") {
            return Some(Followed(()));
        }
        let since = *lock(&self.follows_since);
        since
            .filter(|since| position >= *since)
            .map(|_| Followed(()))
    }

    /// What is known of `id`, for which this worker has the vmm at `had`, if
    /// it has one; or what is not, as it is told.
    pub(super) async fn known(
        &self,
        followed: Option<Followed>,
        id: &MachineId,
        had: Option<&Path>,
    ) -> Result<Known, String> {
        let known = |vmm| Known {
            machine: id.clone(),
            vmm,
        };
        if self.raised.is_none() {
            return Ok(known(had.map(MayEnd::at)));
        }
        if followed.is_none() {
            return Err(format!("{NOT_KNOWN}{WAITS_FOR_VIEW}"));
        }
        if let Some(on) = self
            .is_here_by_its_own_word(id)
            .filter(|_| !crate::work::known::open("arrived"))
        {
            return Err(format!(
                "{NOT_KNOWN}whether it is this server's. The cluster has it on its way here from {on}, and has not taken or refused yet what this server said of it"
            ));
        }
        let Some(socket) = had else {
            return self.nothing_has(id).map(|()| known(None));
        };
        if let Some(process) = self.said(id, socket) {
            return Ok(known(Some(MayEnd {
                socket: socket.to_owned(),
                process: Some(process),
            })));
        }
        if !crate::vmm::listened(socket) {
            return match self.without_file(socket) {
                Some(why) => Err(format!("{NOT_KNOWN}{why}")),
                None => Ok(known(Some(MayEnd::at(socket)))),
            };
        }
        match holding(&mut crate::vmm::orders(socket)).await {
            Ok(Holding::Machine(held, ..)) if held != *id => Err(another_ones(socket, &held)),
            Ok(holds) => {
                if matches!(holds, Holding::Machine(..)) {
                    self.says(id, socket);
                }
                let process = self.said(id, socket);
                Ok(known(Some(MayEnd {
                    socket: socket.to_owned(),
                    process,
                })))
            }
            Err(_) if open("silence") => Ok(known(Some(MayEnd::at(socket)))),
            Err(error) => {
                tracing::warn!(%id, vmm = %socket.display(), "{error:#}");
                Err(format!("{NOT_KNOWN}{}", silent(socket)))
            }
        }
    }

    /// Whether `volume` is not this worker's any more by what the cluster
    /// agreed: another one has it, or had it and let it go. What this server
    /// has of it is old then. A worker that takes no machine back finds no such
    /// disk.
    pub(super) fn is_elsewhere(&self, volume: &VolumeName) -> Result<bool, &'static str> {
        if self.raised.is_none() || open("diskelse") {
            return Ok(false);
        }
        let view = self.view();
        if view.followed.is_none() {
            return Err(WAITS_FOR_VIEW);
        }
        let agreed = self.parts.cluster.agreed();
        let Some(found) = agreed.volumes.get(volume) else {
            return Ok(false);
        };
        if let Some(holder) = found.held.as_ref().or(found.open.as_ref()) {
            return Ok(*holder != self.node());
        }
        // A machine that starts on another worker has its disks open there
        // only once that worker has said that it runs.
        let node = self.node();
        let has = |machine: &Machine| machine.disks.iter().any(|disk| disk.volume == *volume);
        let mut machines = agreed.machines.values();
        if !open("placed")
            && machines.any(|it| it.on.as_ref().is_some_and(|on| *on != node) && has(it))
        {
            return Ok(true);
        }
        // The record has it here only once the cluster took this worker's word
        // that its machine runs. Whoever had it since and let it go froze the
        // layer that is live here, and the record has a new one.
        let heard = &self.parts.link.heard;
        let here = heard.read(|heard| {
            let frozen = heard.frozen.get(volume);
            frozen.or_else(|| heard.lives.get(volume)).cloned()
        });
        if open("livelayer") {
            return Ok(false);
        }
        let live = |state: &State| state.volumes.get(volume).and_then(|it| it.live.clone());
        Ok(here.is_some_and(|here| ![live(&agreed), live(&view.state)].contains(&Some(here))))
    }

    /// The worker that `id` comes from by what the cluster agreed, where this
    /// worker's view has it here already: the view shows what this worker said
    /// as if it were agreed until the cluster has taken or refused it.
    fn is_here_by_its_own_word(&self, id: &MachineId) -> Option<NodeName> {
        let (cluster, node) = (&self.parts.cluster, self.node());
        let state = cluster.state();
        let here = state.machines.get(id)?.on.as_ref() == Some(&node);
        let agreed = cluster.agreed();
        let machine = agreed.machines.get(id)?;
        let on = machine.on.as_ref().filter(|on| **on != node)?;
        (here && machine.moving.as_ref() == Some(&node)).then(|| on.clone())
    }

    /// Writes down at once that `id` is over for good if its vmm at `socket`
    /// says that it ended it. That is so wherever the cluster has the machine
    /// by now, and it is known only as long as the vmm is there; what follows
    /// from it waits until enough is known.
    pub(super) async fn notes_what_ended_it(&self, id: &MachineId, socket: &Path) {
        let holds = holding(&mut crate::vmm::orders(socket)).await;
        if !matches!(holds, Ok(Holding::Machine(held, ..)) if held == *id) {
            return;
        }
        if let Ok(protection) = super::protection::asked(socket).await
            && !protection.ended.is_empty()
        {
            let known = Known {
                machine: id.clone(),
                vmm: None,
            };
            self.stands_for_good(id, super::protection::ended_it(&protection.ended), &known);
        }
    }

    /// Nothing unless a vmm here may have `id`, for which this worker knows
    /// none: one that has not said what it holds may, unless it is known in
    /// which one `id` was and that this one is gone.
    pub(super) fn nothing_has(&self, id: &MachineId) -> Result<(), String> {
        let Some(at) = lock(&self.vmms).silent.first().cloned() else {
            return Ok(());
        };
        if open("silence") {
            return Ok(());
        }
        if self.raised.is_some() {
            let held = lock(&self.held).0.get(id).cloned().unwrap_or_default();
            // Its memory is written down before a vmm takes it, and stays so
            // until that one has ended.
            if open("every") {
                return Err(format!("{NOT_KNOWN}{}", silent(&at)));
            }
            if held.regions.is_empty() && held.had.is_empty() {
                return Ok(());
            }
            let was = held
                .vmm
                .filter(|(memory, _)| held.regions.iter().any(|region| region.name == *memory));
            if let Some((_, was)) = was
                && !lock(&self.vmms).silent.contains(&was)
                && !self.is_there(&was)
            {
                return Ok(());
            }
        }
        Err(format!("{NOT_KNOWN}{}", silent(&at)))
    }

    /// The process that said that it has `id` and that listened on `socket`
    /// then, unless it has ended.
    fn said(&self, id: &MachineId, socket: &Path) -> Option<Arc<Process>> {
        let vmms = lock(&self.vmms);
        let (_, process) = vmms.said.get(socket).filter(|(held, _)| held == id)?;
        (!process.is_gone()).then(|| Arc::clone(process))
    }

    /// Notes that the vmm at `socket` has `id`, as it said just now.
    pub(super) fn says(&self, id: &MachineId, socket: &Path) {
        if self.raised.is_none() {
            return;
        }
        // One that listens from within this program is a test's, and the
        // program's own descriptor says nothing of it.
        let own = |process: &Process| u32::try_from(process.number()) == Ok(std::process::id());
        let process = crate::vmm::Process::on(socket);
        let process = process.ok().flatten().filter(|process| !own(process));
        let mut vmms = lock(&self.vmms);
        match process {
            Some(process) => drop(
                vmms.said
                    .insert(socket.to_owned(), (id.clone(), Arc::new(process))),
            ),
            None => drop(vmms.said.remove(socket)),
        }
        vmms.said.retain(|_, (_, process)| !process.is_gone());
    }

    /// Notes, and writes down for the worker after this one, that the vmm at
    /// `socket` has `id`. That worker does without it when it is not on disk.
    pub(super) fn notes_its_vmm(&self, id: &MachineId, socket: &Path) {
        if self.raised.is_none() {
            return;
        }
        self.says(id, socket);
        let noted = lock(&self.held).0.get_mut(id).is_some_and(|held| {
            let memory = held.regions.first().map(|region| region.name.clone());
            let vmm = memory.map(|memory| (memory, socket.to_owned()));
            let new = held.vmm != vmm;
            held.vmm = vmm;
            new
        });
        if noted {
            self.keep_held(durable::Keeping::InHeldStill);
        }
    }

    /// Whether a vmm is still there that listened on `socket`: its process,
    /// where that is known, or whatever listens there, also without the
    /// socket's file.
    pub(super) fn is_there(&self, socket: &Path) -> bool {
        let process = {
            let vmms = lock(&self.vmms);
            vmms.said.get(socket).map(|(_, process)| process.is_gone())
        };
        process == Some(false)
            || crate::vmm::listened(socket)
            || self.without_file(socket).is_some()
    }
}

impl<C: Cluster, P: Processes> Hand<C, P> {
    /// What is known of `id`, the machine of this work, by the state the work
    /// was handed out in.
    pub(super) async fn known(&self, id: &MachineId) -> anyhow::Result<Known> {
        let had = self
            .running
            .as_ref()
            .map(|running| running.socket.as_path());
        let followed = self.shared.followed(self.at);
        let known = self.shared.known(followed, id, had).await;
        known.map_err(|why| anyhow::anyhow!("{why}"))
    }
}

impl<C: Cluster, P: Processes> Worker<C, P> {
    /// What is known of `id` in `view`, whose own work has its vmm while it
    /// lasts.
    pub(super) async fn known(&self, view: &View, id: &MachineId) -> Result<Known, String> {
        let slot = self.slots.get(id);
        if slot.is_some_and(|slot| slot.busy.is_some()) {
            return Err(format!("{NOT_KNOWN}its own work goes on"));
        }
        if self.before.begun.contains(id) {
            return Err(format!("{NOT_KNOWN}{BEGUN}"));
        }
        let had = slot.and_then(|slot| slot.running.as_ref());
        let had = had.map(|running| running.socket.as_path());
        self.shared.known(view.followed, id, had).await
    }

    /// Why `id`, which has no vmm here, is not started: no machine is while a
    /// vmm here does not say what it holds. A worker that takes no machine back
    /// says so in its log alone.
    pub(super) fn is_held_up(&self, state: &State, id: &MachineId) -> Option<String> {
        self.shared.raised.as_ref()?;
        if open("heldup") {
            return None;
        }
        let at = self.unanswered.first()?;
        let machine = state.machines.get(id)?;
        let runs = |slot: &super::Slot| slot.running.is_some();
        let starts = machine.on.as_ref() == Some(&self.shared.node())
            && machine.wanted != Phase::Stopped
            && !self.slots.get(id).is_some_and(runs)
            && !self.send_again.contains_key(id);
        starts.then(|| {
            format!(
                "{NOT_KNOWN}the vmm at {} does not say which machine it has. It is asked again, and no machine is started here until it answers or has ended",
                at.display()
            )
        })
    }

    /// That every vmm here has said what it holds, in `view`.
    pub(super) fn all_known(&self, view: &View) -> Option<AllKnown> {
        view.followed?;
        let silent = self.shared.raised.is_some() && !lock(&self.shared.vmms).silent.is_empty();
        (!silent || open("silence") || open("idle")).then_some(AllKnown(()))
    }

    /// The pass in a view that may be older than what the cluster agreed
    /// before this worker started: what runs here runs on, and what does not is
    /// not started. No machine is started, stopped, changed, resumed, moved,
    /// hibernated or captured, and nothing is let go. Each machine here that is
    /// wanted otherwise than it is says that it waits. What other workers ask
    /// is answered: they say what it takes.
    pub(super) async fn pass_in_an_older_view(&mut self, view: &View) {
        let node = self.shared.node();
        let asked: Vec<MachineId> = self.asks.keys().cloned().collect();
        for id in asked {
            self.leaves_alone(&id);
            let busy = self.slots.get(&id).is_some_and(|slot| slot.busy.is_some());
            if !busy && let Some(asking) = self.asks.get_mut(&id).and_then(VecDeque::pop_front) {
                let ask = Job::Ask(Box::new(asking));
                self.hand_out(&id, ask, &view.state, view.position, view.seen);
            }
        }
        self.asks.retain(|_, asks| !asks.is_empty());
        for (id, slot) in &self.slots {
            if slot.busy.is_none() {
                self.ask_whether_over(id).await;
            }
        }
        for (id, machine) in view.state.here(&node) {
            let slot = self.slots.get(id);
            let is = slot
                .and_then(|slot| slot.seen.as_ref())
                .map(|seen| seen.phase);
            let as_wanted = is.unwrap_or(Phase::Stopped) == machine.wanted;
            if !as_wanted && !self.raised.alone.contains_key(id) {
                self.shared
                    .says_unknown(id, &format!("{NOT_KNOWN}{WAITS_FOR_VIEW}"));
            }
        }
        self.route();
    }

    /// Answers whoever asks something of `id` why nothing is done for it, if
    /// that is so.
    pub(super) fn leaves_alone(&mut self, id: &MachineId) {
        let Some(why) = self.raised.alone.get(id) else {
            return;
        };
        for asking in self.asks.remove(id).into_iter().flatten() {
            let _ = asking.answer.send(Err(why.clone()));
        }
    }
}

impl<C: Cluster, P: Processes> Shared<C, P> {
    /// Has `id` say what is not known of it, so that nothing is done for it.
    pub(super) fn says_unknown(&self, id: &MachineId, why: &str) {
        if waiting::reason(id, waiting::Source::Unknown).as_deref() != Some(why) {
            tracing::warn!(%id, "nothing is done for the machine for now, {why}");
        }
        waiting::says(id, waiting::Source::Unknown, why.to_owned());
    }
}

#[cfg(test)]
impl<C: Cluster, P: Processes> Shared<C, P> {
    /// As [`Self::says`], for a vmm that a test runs in its own process and
    /// that `process` stands for.
    pub(super) fn says_as(&self, id: &MachineId, socket: &Path, process: Process) {
        let said = (id.clone(), Arc::new(process));
        lock(&self.vmms).said.insert(socket.to_owned(), said);
    }

    /// Lets `volumes` go as the work for `id` does, in the view there is.
    pub(super) async fn drop_volumes(
        &self,
        id: &MachineId,
        volumes: &[VolumeName],
        removed: bool,
    ) -> anyhow::Result<Vec<VolumeName>> {
        let known = self.known(self.followed(u64::MAX), id, None).await;
        let known = known.map_err(|why| anyhow::anyhow!("{why}"))?;
        self.drop_known_volumes(id, volumes, removed, &known).await
    }
}

/// What is told of a machine that may be in the vmm `at`.
pub(super) fn silent(at: &Path) -> String {
    format!(
        "it may run in the vmm at {}, which does not say which machine it has. That vmm is asked again, and nothing is done for the machine until it answers or has ended",
        at.display()
    )
}
