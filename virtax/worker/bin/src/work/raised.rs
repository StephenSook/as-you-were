//! Machines that ran here when this host's Linux ended, and that go on in
//! the Linux after it without a start. Whoever brings them back writes one
//! file per machine before it tries the first: `<machine>.json` in the
//! folder [`FOLDER`] names. The file says that the machine is not to be
//! started from its disks, whatever becomes of its vmm, of this worker or of
//! its socket. This worker takes the file away in three cases only: it finds
//! the machine running, it is the one the file means and the cluster has
//! agreed that it runs here; the cluster has the machine on another worker,
//! and the vmm here is ended; or a person gave up what the machine had in its
//! memory by stopping it. Without [`FOLDER`] in its environment a worker does
//! none of this.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use anyhow::Context;
use serde::{Deserialize, Serialize};

use super::known::{Known, MayEnd, View, silent};
use super::{Cluster, Held, HeldMachine, HeldRegion, Listed, Processes, Shared, Whose, Worker};
use super::{durable, holding, lock, runs, whose};
use crate::memory::Memory;
use crate::names::{MachineId, MemoryLayerName, NodeName, RegionName};
use crate::state::{CalledOff, Phase};
use crate::waiting;

/// The environment variable that names the folder of the files.
pub const FOLDER: &str = "VIRTAX_RAISED_MACHINES";
/// The environment variable that names the file in which whoever could not go
/// on with the machines of a Linux says why. It outlives a reset, unlike
/// [`FOLDER`].
pub const ENDED: &str = "VIRTAX_RAISED_ENDED";
const BOOT: &str = "/proc/sys/kernel/random/boot_id";
/// Which loader started this Linux; only x86 tells.
const LOADER: &str = "/proc/sys/kernel/bootloader_type";
/// The loaders that the firmware starts, by their numbers there
/// (Documentation/arch/x86/boot.rst): Linux's own part for UEFI, Syslinux,
/// iPXE, ELILO, GRUB, U-Boot, QEMU and OVMF. A loader without a number says 15.
const BY_FIRMWARE: [u32; 8] = [0x2, 0x3, 0x4, 0x5, 0x7, 0x8, 0xb, 0x12];
/// How the name of a file ends while it is taken away.
const ASIDE: &str = "taking";
/// How the name of this worker's own note ends that the vmm of a file was
/// there. It holds the boot in which that was: another one's says nothing.
const CAME: &str = "came";
/// The ways of keeping a machine this worker knows.
const MODES: [&str; 2] = ["keep", "strict"];

/// What gives a machine that did not come back free for a start again.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Until {
    /// A person stops it.
    Stop,
    /// A person stops it, and the host has gone through a reset: a processor
    /// of the Linux that ended did not stop and may still run the machine.
    Reset,
}

/// A machine's file. One with a field this worker does not know is not read:
/// the field may be a condition.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub machine: String,
    pub mode: String,
    /// The boot id of the Linux that ended, and of the one that brings the
    /// machine back.
    pub from: String,
    pub boot: String,
    /// Which owner of the machine this host was, where owners are counted.
    pub owner: Option<u64>,
    pub until: Until,
    /// Why it was not brought back; none while that is not known to have
    /// failed.
    pub why: Option<String>,
    /// The socket of the vmm it is brought back in.
    pub socket: Option<PathBuf>,
    /// Whether its state was handed out for a move before its Linux ended, so
    /// that it may have run on another worker since.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub handed_out: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub(super) enum Entry {
    Read(Record),
    Unreadable(String),
}

impl Entry {
    fn until(&self) -> Until {
        match self {
            Self::Read(record) => record.until,
            Self::Unreadable(_) => Until::Reset,
        }
    }

    fn handed_out(&self) -> bool {
        matches!(self, Self::Read(record) if record.handed_out)
    }
}

/// The folder of the files, and what this Linux is.
#[derive(Debug, Clone)]
pub struct Records {
    folder: PathBuf,
    boot: String,
    /// Whether this Linux was started by the host's firmware, so that no
    /// processor runs anything from before.
    reset: bool,
    pub(super) ended: Option<PathBuf>,
    /// How long a vmm that waits for its machine's state is left alone once
    /// the machine is stopped.
    waits: Duration,
}

impl Records {
    pub fn new(folder: PathBuf, boot: String, reset: bool) -> Self {
        Self {
            folder,
            boot,
            reset,
            ended: None,
            waits: WAITS,
        }
    }

    #[cfg(test)]
    pub fn waiting_for(self, waits: Duration) -> Self {
        Self { waits, ..self }
    }

    /// Has why the machines of a Linux are gone read in this file.
    #[must_use]
    pub fn with_ended(mut self, file: Option<PathBuf>) -> Self {
        self.ended = file;
        self
    }

    pub(super) fn boot(&self) -> &str {
        &self.boot
    }

    /// Why the machine of this file did not come back. A file without a reason
    /// is of one that was not tried: then the reason is why all were given up.
    pub(super) fn why(&self, entry: &Entry) -> String {
        let record = match entry {
            Entry::Read(record) => record,
            Entry::Unreadable(why) => return why.clone(),
        };
        let why = record.why.clone();
        why.or_else(|| self.last_said(&record.from))
            .unwrap_or_else(|| {
                String::from(match record.boot == self.boot {
                    true => "no reason was written down",
                    false => "the Linux that was to go on with it ended as well",
                })
            })
    }

    pub fn from_environment() -> anyhow::Result<Option<Self>> {
        let Some(folder) = std::env::var_os(FOLDER) else {
            return Ok(None);
        };
        anyhow::ensure!(!folder.is_empty(), "{FOLDER} is set and names no folder");
        let boot =
            std::fs::read_to_string(BOOT).with_context(|| format!("{BOOT} does not read"))?;
        let loader = std::fs::read_to_string(LOADER).ok();
        let records = Self::new(
            folder.into(),
            boot.trim().to_owned(),
            loader.is_some_and(|loader| by_firmware(&loader)),
        );
        Ok(Some(
            records.with_ended(std::env::var_os(ENDED).map(PathBuf::from)),
        ))
    }

    /// Whether whoever brings the machine of `entry` back in this Linux has
    /// yet to say how that ended: its vmm may come. One that came and is gone
    /// comes no second time.
    fn may_come(&self, id: &MachineId, entry: &Entry) -> bool {
        matches!(entry, Entry::Read(record)
            if record.why.is_none()
                && record.boot == self.boot
                && self.last_said(&record.from).is_none())
            && !std::fs::read_to_string(self.came(id)).is_ok_and(|boot| boot == self.boot)
    }

    /// Whether there is a file of `id`, one that is being taken away too. Where
    /// that cannot be told there may be one.
    pub(super) fn speak_of(&self, id: &MachineId) -> bool {
        let files = [self.file(id), self.aside(id)];
        files.iter().any(|file| file.try_exists().unwrap_or(true))
    }

    fn came(&self, id: &MachineId) -> PathBuf {
        self.folder.join(format!("{id}.{CAME}"))
    }

    fn file(&self, id: &MachineId) -> PathBuf {
        self.folder.join(format!("{id}.json"))
    }

    /// The name a file has while it is taken away. Whoever writes the files
    /// does not write to it.
    fn aside(&self, id: &MachineId) -> PathBuf {
        self.folder.join(format!("{id}.{ASIDE}"))
    }

    /// Has a file that was not taken away in the end be the machine's again,
    /// unless a newer one is.
    fn put_back(&self, id: &MachineId) -> std::io::Result<()> {
        let aside = self.aside(id);
        match std::fs::hard_link(&aside, self.file(id)) {
            Err(error) if error.kind() != std::io::ErrorKind::AlreadyExists => Err(error),
            _ => std::fs::remove_file(aside),
        }
    }

    fn entry(&self, id: &MachineId) -> std::io::Result<Entry> {
        self.read(id, &self.file(id))
    }

    /// What the file of `id` says, as it is `at` now.
    fn read(&self, id: &MachineId, at: &Path) -> std::io::Result<Entry> {
        let (bytes, file) = (std::fs::read(at)?, self.file(id));
        let unreadable =
            |why: String| Entry::Unreadable(format!("{} does not read: {why}", file.display()));
        Ok(match serde_json::from_slice::<Record>(&bytes) {
            Ok(record) if record.machine == id.0 => Entry::Read(record),
            Ok(record) => unreadable(format!("it is of machine {}", record.machine)),
            Err(error) => unreadable(error.to_string()),
        })
    }

    /// Every machine that has a file, or why the folder does not say. A file
    /// that a worker before this one did not come to take away counts.
    pub(super) fn all(&self) -> Result<BTreeMap<MachineId, Entry>, String> {
        let failed = |error: std::io::Error| {
            format!(
                "{}, which names the machines that did not come back, does not read: {error}",
                self.folder.display()
            )
        };
        let mut all = BTreeMap::new();
        for file in std::fs::read_dir(&self.folder).map_err(failed)? {
            let file = file.map_err(failed)?.path();
            let Some(id) = file.file_stem().and_then(|stem| stem.to_str()) else {
                continue;
            };
            let id = MachineId::from(id);
            match file.extension().and_then(|extension| extension.to_str()) {
                Some("json") => {}
                Some(ASIDE) => self.put_back(&id).map_err(failed)?,
                _ => continue,
            }
            match self.entry(&id) {
                Ok(entry) => {
                    all.insert(id, entry);
                }
                Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
                Err(error) => {
                    all.insert(
                        id,
                        Entry::Unreadable(format!("{} does not read: {error}", file.display())),
                    );
                }
            }
        }
        Ok(all)
    }
}

/// Whether what `LOADER` says is a loader of the firmware's. One that is not
/// known here is none.
fn by_firmware(loader: &str) -> bool {
    loader
        .trim()
        .parse::<u32>()
        .is_ok_and(|loader| BY_FIRMWARE.contains(&(loader >> 4)))
}

/// Each region of `machine` with its own layer, as the record has them.
fn own_layers(machine: &HeldMachine) -> Vec<(RegionName, MemoryLayerName)> {
    let regions = machine.regions.iter();
    regions
        .map(|region| (region.name.clone(), region.own.clone()))
        .collect()
}

/// What a worker knows of the machines that have a file.
#[derive(Default)]
pub(super) struct Raised {
    /// The memory regions each machine had as this worker's record named them
    /// before the host module was asked, each with its own layer.
    had: BTreeMap<MachineId, Vec<(RegionName, MemoryLayerName)>>,
    /// The vmms a machine is being brought back in: they have none yet, or
    /// one that waits for its state.
    pub(super) awaited: BTreeMap<PathBuf, Option<MachineId>>,
    /// The vmms that a file which reads names: none of them is another
    /// machine's.
    named: BTreeSet<PathBuf>,
    /// Those of them whose machine is stopped, since when.
    in_vain: BTreeMap<MachineId, Instant>,
    /// The machines nothing is done for, each with the reason it is told.
    pub(super) alone: BTreeMap<MachineId, String>,
    /// Those that may run here all the same, and those that run here and are
    /// not known to be this worker's: whoever asks this worker whether it runs
    /// them is told that it cannot tell.
    pub(super) untold: BTreeSet<MachineId>,
    /// Those this worker's record or a vmm here has and its view does not have
    /// here, so that nothing of them is given up yet: a view that does not
    /// follow the cluster may be from before they came, and one of them may run
    /// in a vmm that has not said which machine it has.
    pub(super) unsure: BTreeSet<MachineId>,
    /// Those whose file means a vmm that this worker saw here.
    came: BTreeSet<MachineId>,
    /// Those a person stopped: a start asked for before the stop was seen to
    /// be over does not take that back.
    given_up: BTreeSet<MachineId>,
    /// Those that are this worker's again while its view does not follow the
    /// cluster yet, each with the file and the vmm it was judged by: their
    /// files stay until it does.
    taken_back: BTreeMap<MachineId, (Entry, PathBuf)>,
    /// Those found running that are not known to be this worker's, each with
    /// its vmm: they are not reached here, and nothing is told of them.
    pub(super) unreached: BTreeMap<MachineId, PathBuf>,
    /// Those that came back here and that the cluster has on another worker
    /// since, or wants stopped here: they are ended.
    pub(super) elsewhere: BTreeMap<MachineId, NodeName>,
}

impl Raised {
    /// The machines that had memory here when this worker started.
    pub(super) fn had_memory(&self) -> Vec<MachineId> {
        let had = self.had.iter().filter(|(_, regions)| !regions.is_empty());
        had.map(|(id, _)| id.clone()).collect()
    }

    pub(super) fn of(held: &Held) -> Self {
        let had = |machine: &HeldMachine| match machine.had.is_empty() {
            true => own_layers(machine),
            false => machine.had.clone(),
        };
        Self {
            had: held
                .0
                .iter()
                .map(|(id, machine)| (id.clone(), had(machine)))
                .collect(),
            ..Self::default()
        }
    }

    /// Has `held` say too what each machine had, where it says otherwise since
    /// the host module was asked. What the machine had by the record `before`
    /// under a name that is not its own any more does not count where it has
    /// another region in the same place: that name went with a module before,
    /// and what the machine ran on is the other one.
    pub(super) fn keep_had(&mut self, before: &BTreeMap<MachineId, HeldMachine>, held: &mut Held) {
        for (id, had) in &mut self.had {
            let Some(machine) = held.0.get_mut(id) else {
                continue;
            };
            let now = &machine.regions;
            let went = |region: &&HeldRegion| {
                now.iter().all(|now| now.name != region.name)
                    && now.iter().any(|now| now.at == region.at)
            };
            let went: BTreeSet<&RegionName> = before
                .get(id)
                .into_iter()
                .flat_map(|before| before.regions.iter().filter(went))
                .map(|region| &region.name)
                .collect();
            had.retain(|(name, _)| !went.contains(name));
            machine.had = match own_layers(machine) == *had {
                true => Vec::new(),
                false => had.clone(),
            };
        }
    }
}

/// What a machine waits for while this worker's view may be older than what
/// the cluster agreed.
pub(super) const WAITS_FOR_VIEW: &str =
    "it waits for this server's view of the cluster to catch up";

/// How long a machine that is being brought back is waited for once it is
/// stopped: far longer than it takes from its vmm's start to its state.
const WAITS: Duration = Duration::from_secs(30);

/// What is told of a machine that is being brought back in this Linux.
const COMES: &str = "it ran when this server's Linux ended, and is being brought back: how that ends has not been said yet. Nothing is done for it until then, no stop either. If it is never said, restart this server: what the machine had in its memory is gone then, and it is started from its disks, one that is kept strictly only once it was stopped";

/// What is told besides of a machine that a person stopped and that only a
/// reset frees, when a vmm here has it as well.
const LEFT_UNTIL_THEN: &str = "A vmm here has it too, and is left as it is until then";

/// Why a machine with this file does not run, and what a person can do;
/// `free` when a stop is enough. One that was only on its way here, `from`
/// another server, is told apart: that one may still have its memory, and gives
/// it up when a person stops the machine.
fn refusal(why: &str, free: bool, from: Option<&NodeName>) -> String {
    if let Some(from) = from {
        return format!(
            "it was on its way here from {from} when this server's Linux ended, and did not come back: {why}. Do not stop it: {from} may still have what it had in its memory, and a stop gives that up too. Nothing is done for it here until this server is restarted through its firmware, which ends whatever else runs here; after that {from} can send it again"
        );
    }
    let out = match free {
        true => {
            "to give up what it had in its memory, stop it: after that it can be started from its disks"
        }
        false => {
            "a processor of the system that ended may still run it, so to give up what it had in its memory, stop it and restart this server through its firmware, not from Linux into Linux: after that it can be started from its disks"
        }
    };
    format!(
        "it ran when this server's Linux ended and did not come back: {why}. It is not started from its disks by itself; {out}"
    )
}

impl<C: Cluster, P: Processes> Shared<C, P> {
    /// Why the vmm at `socket`, which cannot be asked, is not known to have
    /// ended: a program listens there still, though the file is gone. Looked
    /// at only where machines come back.
    pub(super) fn without_file(&self, socket: &Path) -> Option<String> {
        self.raised.as_ref()?;
        match without_socket(&self.parts.paths.vmms) {
            Ok(living) => living
                .into_iter()
                .find(|(at, _)| at == socket)
                .map(|(at, process)| not_reached(&at, process)),
            Err(why) => Some(format!("whether a vmm still runs it is not known: {why}")),
        }
    }

    /// Why `id` is not to be started here from its disks, as its file and its
    /// label say now.
    pub(super) fn not_from_disks(&self, id: &MachineId) -> Option<String> {
        self.not_started(id).or_else(|| self.stands_still(id))
    }

    /// Whether `id` may have come back here after this server's Linux ended,
    /// and where it belongs is not agreed since: it has its file still.
    pub(super) fn may_have_come_back(&self, id: &MachineId) -> bool {
        self.raised
            .as_ref()
            .is_some_and(|records| match records.entry(id) {
                Ok(_) => true,
                Err(error) => error.kind() != std::io::ErrorKind::NotFound,
            })
    }

    /// Whether `id` was on no other worker since its state was handed out for a
    /// move, before this server's Linux ended. Only then may what came back of it
    /// run: otherwise it may be older than the disks, and is ended. `None` while
    /// that is not known: this worker does not follow the cluster, or the
    /// cluster has it elsewhere.
    ///
    /// Once the cluster told it in a view that follows, it holds for good, also
    /// after the call-off: this worker has reported by then, and the cluster
    /// refuses a switch proposed before its worker's last report. This one
    /// proposes none for such a machine. The test for it, in
    /// `real_left_tests.rs`, is
    /// `no_switch_of_an_earlier_program_is_taken_once_its_worker_knows_that_a_machine_did_not_leave`.
    pub(super) fn never_left(&self, id: &MachineId) -> Option<bool> {
        let Some(records) = &self.raised else {
            return Some(true);
        };
        match records.entry(id) {
            Ok(entry) if !entry.handed_out() => return Some(true),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Some(true),
            Err(_) => return None,
            Ok(_) => self.followed(u64::MAX)?,
        };
        // Without this worker's own word, which may be a call-off that is not
        // agreed.
        let (node, agreed) = (self.node(), self.parts.cluster.agreed());
        let held = lock(&self.held).0.get(id).cloned();
        let noted = held.and_then(|held| held.called_off);
        let mut stay = lock(&self.stay);
        if stay.contains(id) {
            return Some(true);
        }
        let machine = agreed.machines.get(id)?;
        let never = machine.has_not_left(&node, noted.as_deref());
        if never {
            stay.insert(id.clone());
        }
        (machine.on.as_ref() == Some(&node)).then_some(never)
    }

    /// Writes down the last call-off of `id`, which runs here or stands here
    /// paused. After a crash in its next move it tells that no switch came in
    /// between: a switch takes the cluster's word of it away. Not while the
    /// machine has its file, since it may then be one that left.
    pub(super) fn notes_the_call_off(&self, id: &MachineId) {
        if self.raised.is_none() || self.followed(u64::MAX).is_none() || self.may_have_come_back(id)
        {
            return;
        }
        let agreed = self.parts.cluster.agreed();
        let here = agreed
            .machines
            .get(id)
            .filter(|machine| machine.on.as_ref() == Some(&self.node()) && machine.has_settled());
        let Some(CalledOff::At(at)) = here.map(|machine| &machine.called_off) else {
            return;
        };
        let anew = lock(&self.held).0.get_mut(id).is_some_and(|held| {
            let before = held.called_off.replace(at.clone());
            before.as_ref() != Some(at)
        });
        if anew {
            self.keep_held(durable::Keeping::Synced);
        }
    }

    /// Why `id` is not to be started here, as its file says now.
    pub(super) fn not_started(&self, id: &MachineId) -> Option<String> {
        let records = self.raised.as_ref()?;
        let file = records.file(id);
        match records.entry(id) {
            Ok(entry) => {
                let state = self.parts.cluster.state();
                let machine = state.machines.get(id);
                Some(refusal(
                    &records.why(&entry),
                    entry.until() == Until::Stop,
                    machine.and_then(|machine| machine.arriving.as_ref()),
                ))
            }
            Err(error)
                if error.kind() == std::io::ErrorKind::NotFound && records.folder.is_dir() =>
            {
                None
            }
            Err(error) => Some(format!(
                "whether it is to be started from its disks is not known: {} does not read: {error}",
                file.display()
            )),
        }
    }

    /// Whether a vmm at `socket` that has no machine yet is one a machine is
    /// being brought back in. While one of the files does not read, any may be,
    /// but for those that a worker started, as their names tell. Once the
    /// host's firmware started this Linux, nobody brings a machine back in it.
    pub(super) fn brings_back_at(&self, socket: &Path) -> bool {
        self.raised
            .as_ref()
            .is_some_and(|records| match records.all() {
                Ok(all) => all.values().any(|entry| match entry {
                    Entry::Read(record) => record.socket.as_deref() == Some(socket),
                    Entry::Unreadable(_) => !records.reset && !super::is_a_workers(socket),
                }),
                Err(_) => true,
            })
    }
}

impl<C: Cluster, P: Processes> Worker<C, P> {
    /// Looks at every machine that has a file. The ones found running that
    /// are the ones their files mean are this worker's from now on, as after
    /// its own restart, and are answered; for the others nothing is done but
    /// a stop, and they are told why. No file is taken away and no stop is a
    /// person's while this worker's view does not follow the cluster: the view
    /// may be from before the machine came here or was started.
    ///
    /// Answers the state that all of it was judged by.
    pub(super) async fn take_back(&mut self) -> View {
        let Some(records) = self.shared.raised.clone() else {
            return self.shared.view();
        };
        let all = records.all();
        if let Ok(all) = &all {
            self.forget_had(all);
            self.raised.came.retain(|id| all.contains_key(id));
            self.raised.in_vain.retain(|id, _| all.contains_key(id));
            let named = all.values().filter_map(|entry| match entry {
                Entry::Read(record) => record.socket.clone(),
                Entry::Unreadable(_) => None,
            });
            self.raised.named = named.collect();
        }
        let awaited = std::mem::take(&mut self.raised.awaited);
        let mut look_at: BTreeSet<PathBuf> = awaited.into_keys().collect();
        look_at.extend(self.brought_back_since(all.as_ref()));
        if !look_at.is_empty() {
            self.take_all_in(look_at).await;
        }
        let view = self.shared.view();
        self.look_back(&records, &view).await;
        let (state, follows) = (&view.state, view.followed.is_some());
        let node = self.shared.node();
        let (mut alone, mut untold) = (BTreeMap::new(), BTreeSet::new());
        let mut elsewhere = BTreeMap::new();
        let here = |id: &MachineId| {
            let machine = state.machines.get(id);
            machine.filter(|machine| machine.on.as_ref() == Some(&node))
        };
        let stopping =
            |id: &MachineId| here(id).is_none_or(|machine| machine.wanted == Phase::Stopped);
        let reads = all.is_ok();
        let all = all.unwrap_or_else(|why| {
            for (id, machine) in state.here(&node) {
                let slot = self.slots.get(id);
                if (machine.wanted, machine.phase) != (Phase::Stopped, Phase::Stopped)
                    && slot.is_none_or(|slot| slot.busy.is_none() && slot.running.is_none())
                {
                    alone.insert(
                        id.clone(),
                        format!("{why}. No machine is started here until it does"),
                    );
                    untold.insert(id.clone());
                }
            }
            if !follows {
                let runs = |slot: &super::Slot| slot.busy.is_none() && slot.running.is_some();
                for (id, _) in self.slots.iter().filter(|(_, slot)| runs(slot)) {
                    if stopping(id) {
                        alone.insert(id.clone(), format!("{why}. It runs, and {WAITS_FOR_VIEW}"));
                    }
                }
            }
            BTreeMap::new()
        });
        for (id, entry) in &all {
            if self.slots.get(id).is_some_and(|slot| slot.busy.is_some()) {
                continue;
            }
            let stopping = stopping(id);
            let from = here(id).and_then(|machine| machine.arriving.as_ref());
            let was_reset = records.reset
                && match entry {
                    Entry::Read(record) => record.boot != records.boot,
                    Entry::Unreadable(_) => true,
                };
            let free = entry.until() == Until::Stop || was_reset;
            let runs = self.runs_still(id);
            let known = self.known(&view, id).await;
            if runs {
                let at = self.socket_of(id);
                self.has_come(&records, id, entry, at.as_deref());
                if stopping {
                    if !follows {
                        alone.insert(id.clone(), format!("it runs, and {WAITS_FOR_VIEW}"));
                        if self.is_the_one(&records, entry, id).is_err() {
                            untold.insert(id.clone());
                        }
                    } else if !free && here(id).is_some() {
                        // To end the vmm would let go of the disks and have
                        // the cluster start it elsewhere.
                        let why = refusal(&self.why_not_back(&records, id, entry), free, from);
                        alone.insert(id.clone(), format!("{why}. {LEFT_UNTIL_THEN}"));
                        untold.insert(id.clone());
                    } else if let Some(on) = state.machines.get(id).and_then(|it| it.on.clone()) {
                        if on != node && self.raised.elsewhere.get(id) != Some(&on) {
                            tracing::error!(%id, %on, "a machine that came back here is another worker's since: it is ended here. What it answered in between cannot be called back");
                        }
                        elsewhere.insert(id.clone(), on);
                    }
                    continue;
                }
                // The worker before did not come to end it: its next work here
                // does.
                if follows
                    && self.phase_of(id) != Some(Phase::Stopped)
                    && self.shared.over_for_good(id).is_some()
                {
                    continue;
                }
                let judged = self.socket_of(id).map(|socket| (entry.clone(), socket));
                let judged_so =
                    judged.is_some() && self.raised.taken_back.get(id) == judged.as_ref();
                let one = match judged_so {
                    true => Ok(()),
                    false => self.is_the_one(&records, entry, id),
                };
                match (&one, &known) {
                    // Ended for what it lacks it would lose what it came back
                    // with.
                    (Ok(()), Ok(known)) => self.shared.strict_start_ends(id, known),
                    (Err(_), _) => self.ask_whether_over(id).await,
                    (Ok(()), Err(_)) => {}
                }
                match one {
                    // Where it belongs the cluster has agreed only then. Until
                    // then the file is what tells that it came back.
                    Ok(())
                        if !view.has_settled(&node, id)
                            || self.stands_in_a_move(id, &view)
                            || (self.phase_of(id) == Some(Phase::Paused)
                                && self.shared.never_left(id) != Some(true)) =>
                    {
                        if let Some(judged) = judged {
                            self.raised.taken_back.insert(id.clone(), judged);
                        }
                    }
                    Ok(()) => match self.give_up_the_file(&records, id, entry, known) {
                        Ok(()) => {
                            tracing::info!(%id, "a machine that ran when this host's Linux ended runs here: it is this worker's again, and was not started");
                            self.raised.taken_back.remove(id);
                        }
                        Err(why) => {
                            // A file that was written since may refuse it.
                            if Self::says_still(&records, id, entry).is_err() {
                                untold.insert(id.clone());
                            }
                            alone.insert(id.clone(), why);
                        }
                    },
                    Err(why) => {
                        let but = match free {
                            true => "nothing is done for it but a stop",
                            false => {
                                "nothing is done for it, no stop either, until this server was restarted through its firmware"
                            }
                        };
                        alone.insert(
                            id.clone(),
                            format!(
                                "a vmm here has it, and this worker does not take it back: {why}. It is left as it is, and {but}"
                            ),
                        );
                        untold.insert(id.clone());
                    }
                }
                continue;
            }
            if let Some(vmm) = MayEnd::named(&view, &node, id, entry) {
                self.end_silent(&records, entry, id, &vmm).await;
            }
            match follows && free && stopping {
                true => self.end_awaited(&records, entry, id).await,
                false => drop(self.raised.in_vain.remove(id)),
            }
            if let Some(why) = self.may_live(&records, entry, id) {
                alone.insert(id.clone(), why);
                untold.insert(id.clone());
                continue;
            }
            if !self.raised.came.contains(id) && records.may_come(id, entry) {
                alone.insert(id.clone(), String::from(COMES));
                untold.insert(id.clone());
                continue;
            }
            let not_back = self.why_not_back(&records, id, entry);
            if !follows {
                let why = match stopping {
                    true => format!("it did not come back: {not_back}, and {WAITS_FOR_VIEW}"),
                    false => refusal(&not_back, free, from),
                };
                alone.insert(id.clone(), why);
                if !free {
                    untold.insert(id.clone());
                }
                continue;
            }
            // Its move was undone, or it was over on the other worker and is
            // to start here. The first is no word of a person that a machine
            // which stands still without its memory may start without it. One
            // that is to move again starts here first: it has no memory to send.
            let returns = here(id).is_some_and(|machine| {
                !machine.has_settled() || !self.shared.parts.cluster.kept_strictly(id)
            });
            if free && returns && self.shared.never_left(id) == Some(false) {
                tracing::warn!(%id, "a machine that this server's Linux held for a move when it ended is this worker's, and may have been on another one since: what it had in its memory here is given up, and it may be started from its disks");
                if let Err(why) = self.give_up_the_file(&records, id, entry, known) {
                    alone.insert(id.clone(), why);
                }
                continue;
            }
            // The host's firmware started this Linux, after the one that was
            // to bring it back ended as well: nothing is left of the machine
            // that only a person may give up, and of one that was on its way
            // here nothing was here alone.
            let waits = from.is_none() && self.waits_for_a_person(id, entry);
            if was_reset && !stopping && !waits {
                let why = records.why(entry);
                tracing::warn!(%id, why, "a machine did not come back, and the Linux that was to bring it back is gone too: it is started from its disks");
                if let Err(why) = self.is_lost(&records, id, entry, known) {
                    alone.insert(id.clone(), why);
                }
                continue;
            }
            if free && stopping {
                self.raised.given_up.insert(id.clone());
            }
            let over = here(id).is_none_or(|machine| machine.phase == Phase::Stopped);
            if !free || !(stopping || (over && self.raised.given_up.contains(id))) {
                alone.insert(id.clone(), refusal(&not_back, free, from));
                if !free {
                    untold.insert(id.clone());
                }
                continue;
            }
            if over {
                tracing::warn!(%id, why = not_back, "a machine that did not come back was stopped: what it had in its memory is given up, and it may be started from its disks");
                match self.give_up_the_file(&records, id, entry, known) {
                    Ok(()) => {
                        self.raised.given_up.remove(id);
                    }
                    Err(why) => {
                        alone.insert(id.clone(), why);
                    }
                }
            } else if let Err(why) = Self::says_still(&records, id, entry) {
                alone.insert(id.clone(), why);
                untold.insert(id.clone());
            }
        }
        let standing = self.ended_before(&view, &all, &alone, &mut elsewhere).await;
        alone.extend(standing);
        for id in self.raised.alone.keys() {
            if !alone.contains_key(id) {
                waiting::over(id, waiting::Source::Raised);
            }
        }
        for (id, why) in &alone {
            if self.raised.alone.get(id) != Some(why) {
                tracing::error!(%id, "{why}");
            }
            if waiting::reason(id, waiting::Source::Worker).as_ref() == Some(why) {
                waiting::over(id, waiting::Source::Worker);
            }
            // Of one that is on another worker, that one speaks.
            let runs = |slot: &super::Slot| slot.running.is_some();
            if here(id).is_some() || self.slots.get(id).is_some_and(runs) {
                waiting::says(id, waiting::Source::Raised, why.clone());
            }
        }
        for id in self.raised.untold.symmetric_difference(&untold) {
            let unsettled = lock(&self.shared.unsettled).contains(id);
            runs::opening(&self.shared.runs, id, unsettled || untold.contains(id));
        }
        // A vmm that has not said which machine it has may have any that this
        // worker knows no vmm of.
        let silent = !self.unanswered.is_empty();
        let known = |id: &MachineId| {
            let slot = self.slots.get(id);
            slot.is_some_and(|slot| slot.running.is_some())
        };
        self.raised.unsure = lock(&self.shared.held)
            .0
            .keys()
            .chain(self.slots.keys())
            .filter(|id| here(id).is_none() && (!follows || (silent && !known(id))))
            .cloned()
            .collect();
        // One that was taken back in a view that did not follow yet can be
        // reached: no longer, when its file refuses it since.
        for id in &untold {
            if let Some(socket) = self.shared.sockets_remove(id) {
                self.raised.unreached.insert(id.clone(), socket);
            }
        }
        self.raised.alone = alone;
        self.raised.untold = untold;
        self.raised.elsewhere = elsewhere;
        let comes = |(id, entry)| !self.raised.came.contains(id) && records.may_come(id, entry);
        if reads && !all.iter().any(comes) {
            self.clear_kept();
        }
        let mut noted = false;
        for (id, socket) in std::mem::take(&mut self.raised.unreached) {
            if self.socket_of(&id).as_ref() != Some(&socket) {
                continue;
            }
            let busy = self.slots.get(&id).is_some_and(|slot| slot.busy.is_some());
            match busy
                || self.raised.alone.contains_key(&id)
                || self.raised.elsewhere.contains_key(&id)
            {
                true => drop(self.raised.unreached.insert(id, socket)),
                false => noted |= self.shared.sockets_insert(&id, &socket),
            }
        }
        if noted {
            self.shared.keep_held(durable::Keeping::Synced);
        }
        view
    }

    /// Takes the file of `id` away once enough is `known` of the machine, and
    /// what else kept it from being started from its disks.
    fn give_up_the_file(
        &mut self,
        records: &Records,
        id: &MachineId,
        judged: &Entry,
        known: Result<Known, String>,
    ) -> Result<(), String> {
        let known = known?;
        self.not_ended(id, &known)?;
        self.take_away(records, id, judged, &known)
    }

    /// Has `id` be one that ended with a Linux before this one, as those
    /// without a file are, and takes its file away. That it ended is written
    /// down before.
    fn is_lost(
        &mut self,
        records: &Records,
        id: &MachineId,
        judged: &Entry,
        known: Result<Known, String>,
    ) -> Result<(), String> {
        let known = known?;
        self.did_not_come_back(id, &records.why(judged))?;
        self.take_away(records, id, judged, &known)
    }

    /// Notes, also for the worker after this one, that the vmm which the file
    /// of `id` means was seen here `at` its socket: once it is gone, the
    /// machine does not come back any more.
    fn has_come(&mut self, records: &Records, id: &MachineId, entry: &Entry, at: Option<&Path>) {
        let Entry::Read(record) = entry else {
            return;
        };
        let named = record.socket.as_deref();
        if record.boot != records.boot
            || named.is_some_and(|named| Some(named) != at)
            || !self.raised.came.insert(id.clone())
        {
            return;
        }
        if let Err(error) = std::fs::write(records.came(id), &records.boot) {
            tracing::warn!(%id, "that the machine's vmm was here is not written down, and a worker after this one waits for it: {error}");
        }
    }

    /// Asks the vmm of `id`, for which nothing else is done now, whether it
    /// ended the machine for good: that is told also once the vmm is gone.
    pub(super) async fn ask_whether_over(&self, id: &MachineId) {
        let running = self.slots.get(id).and_then(|slot| slot.running.as_ref());
        if let Some(running) = running.filter(|running| running.phase == Phase::Stopped)
            && self.shared.over_for_good(id).is_none()
        {
            self.shared.notes_what_ended_it(id, &running.socket).await;
        }
    }

    /// Why `id` did not come back, as its file says, or as its vmm said.
    fn why_not_back(&self, records: &Records, id: &MachineId, entry: &Entry) -> String {
        match entry {
            Entry::Read(record) if record.why.is_none() => self.shared.over_for_good(id),
            _ => None,
        }
        .unwrap_or_else(|| records.why(entry))
    }

    /// What a machine without a file had before is asked no more: it is this
    /// worker's as it is.
    fn forget_had(&self, all: &BTreeMap<MachineId, Entry>) {
        let mut forgot = false;
        for (id, machine) in &mut lock(&self.shared.held).0 {
            forgot |= !all.contains_key(id) && !std::mem::take(&mut machine.had).is_empty();
        }
        if forgot {
            self.shared.keep_held(durable::Keeping::Synced);
        }
    }

    /// The vmms the files name that listen by now and that this worker does not
    /// know: they were started after it looked for the ones there are.
    fn brought_back_since(
        &self,
        all: Result<&BTreeMap<MachineId, Entry>, &String>,
    ) -> BTreeSet<PathBuf> {
        let known = self.shared.parts.sockets.read();
        let known = known.expect("the sockets are not poisoned");
        let spares = lock(&self.shared.spares);
        all.into_iter()
            .flatten()
            .filter(|(id, _)| {
                let slot = self.slots.get(id);
                slot.is_none_or(|slot| slot.busy.is_none() && slot.running.is_none())
            })
            .filter_map(|(_, entry)| match entry {
                Entry::Read(record) => record.socket.as_ref(),
                Entry::Unreadable(_) => None,
            })
            .filter(|socket| {
                socket.parent() == Some(&self.shared.parts.paths.vmms)
                    && !known.values().any(|known| known == *socket)
                    && !self.unanswered.contains(*socket)
                    && !spares.contains(socket)
                    && crate::vmm::listened(socket)
            })
            .cloned()
            .collect()
    }

    /// An error unless the file of `id` is still as it was `judged`, or gone.
    /// Whoever writes these files may have refused the machine since.
    fn says_still(records: &Records, id: &MachineId, judged: &Entry) -> Result<(), String> {
        match records.entry(id) {
            Ok(entry) if entry == *judged => Ok(()),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
            _ => Err(written_anew(&records.file(id))),
        }
    }

    /// Takes the file of `id` away if it is still as it was `judged`. It is
    /// read under a name that is written to no more, so that what goes is what
    /// was read. One that was written meanwhile speaks for the machine.
    fn take_away(
        &self,
        records: &Records,
        id: &MachineId,
        judged: &Entry,
        known: &Known,
    ) -> Result<(), String> {
        debug_assert!(known.is_of(id), "it is known of {id}");
        let (file, aside) = (records.file(id), records.aside(id));
        let steps = &*self.shared.steps;
        let stays = |error: &dyn std::fmt::Display| {
            format!(
                "{}, which keeps it from being started from its disks, cannot be taken away: {error}",
                file.display()
            )
        };
        match steps.rename(&file, &aside) {
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(()),
            moved => moved.map_err(|error| stays(&error))?,
        }
        if records.read(id, &aside).is_ok_and(|entry| entry == *judged) {
            durable::remove(steps, &aside, durable::Keeping::Synced)
                .map_err(|error| stays(&error))?;
            // One that is left says nothing in another boot, and nothing
            // without the machine's file.
            let _ = std::fs::remove_file(records.came(id));
            return match std::fs::symlink_metadata(&file) {
                Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
                _ => Err(written_anew(&file)),
            };
        }
        records.put_back(id).map_err(|error| stays(&error))?;
        Err(written_anew(&file))
    }

    /// Whether the vmm known here for `id` is still there; one that ended is
    /// forgotten.
    pub(super) fn runs_still(&mut self, id: &MachineId) -> bool {
        let Some(slot) = self.slots.get_mut(id) else {
            return false;
        };
        let Some(running) = &slot.running else {
            return false;
        };
        if self.shared.is_there(&running.socket) {
            return true;
        }
        slot.running = None;
        slot.seen = None;
        false
    }

    /// Whether `id` stands still here while the cluster has it on its way to
    /// another worker: whether it moved is agreed only with the next word.
    fn stands_in_a_move(&self, id: &MachineId, view: &View) -> bool {
        let machine = view.state.machines.get(id);
        let to = machine.and_then(|machine| machine.moving.as_ref());
        to.is_some_and(|to| *to != self.shared.node()) && self.phase_of(id) == Some(Phase::Paused)
    }

    /// Whether the machine found running as `id` is the one `entry` means,
    /// with the memory this worker's own record has for it.
    fn is_the_one(&self, records: &Records, entry: &Entry, id: &MachineId) -> Result<(), String> {
        let record = match entry {
            Entry::Read(record) => record,
            Entry::Unreadable(why) => return Err(why.clone()),
        };
        if !MODES.contains(&record.mode.as_str()) {
            return Err(format!(
                "it was kept in the mode {}, which this worker does not know",
                record.mode
            ));
        }
        if record.boot != records.boot || record.from == record.boot || record.from.is_empty() {
            return Err(format!(
                "its file says that boot {} brought it back from boot {}, and this is boot {}",
                record.boot, record.from, records.boot
            ));
        }
        if let Some(why) = &record.why {
            return Err(format!("its file says that it did not come back: {why}"));
        }
        let at = self.socket_of(id);
        if let Some(named) = &record.socket
            && at.as_ref() != Some(named)
        {
            return Err(format!(
                "its file names the vmm at {}, and it runs in the one at {}",
                named.display(),
                at.unwrap_or_default().display()
            ));
        }
        if let Some(owner) = record.owner {
            return Err(format!(
                "its file has the owner number {owner}, and this worker knows of none"
            ));
        }
        let phase = self
            .slots
            .get(id)
            .and_then(|slot| slot.running.as_ref())
            .map(|running| running.phase);
        if !matches!(phase, Some(Phase::Running | Phase::Paused)) {
            return Err(String::from("its vmm says that it does not run any more"));
        }
        same_memory(
            &self.raised.had,
            self.shared.parts.memory.as_ref(),
            &lock(&self.shared.held),
            id,
        )
    }

    /// Ends the vmm that the file of `id` names if it does not say which
    /// machine it has: the cluster does not have the machine here any more, and
    /// what may be a second copy of it is not left running until it answers.
    /// Whether it is gone shows as for any vmm whose socket's file is gone.
    async fn end_silent(
        &mut self,
        records: &Records,
        judged: &Entry,
        id: &MachineId,
        vmm: &MayEnd,
    ) {
        let socket = vmm.socket();
        let names_it = records.entry(id).is_ok_and(|entry| entry == *judged);
        if !self.unanswered.contains(socket) || !names_it {
            return;
        }
        // Before it is ended: a worker after this one would wait for it.
        self.has_come(records, id, judged, Some(socket));
        let ended = match self.shared.gate.may_end() {
            Ok(()) => {
                let processes = &self.shared.parts.processes;
                processes.end(vmm, crate::vmm::ENDING).await
            }
            Err(why) => Err(why),
        };
        match ended {
            Ok(()) => {
                tracing::error!(%id, vmm = %socket.display(), "the machine that came back in this vmm is not this worker's any more, and the vmm does not say which machine it has: it is ended. What the machine answered in between cannot be called back");
                self.unanswered.remove(socket);
                lock(&self.shared.vmms).silent.remove(socket);
            }
            Err(error) => {
                tracing::error!(%id, vmm = %socket.display(), "a vmm that does not say which machine it has, and that may run one that is not this worker's any more, is not ended: {error:#}");
            }
        }
    }

    /// The vmm that `id` is being brought back in and that waits for what the
    /// machine was.
    fn awaited(&self, entry: &Entry, id: &MachineId) -> Option<&PathBuf> {
        let socket = match entry {
            Entry::Read(record) => record.socket.as_deref(),
            Entry::Unreadable(_) => None,
        };
        let mut awaited = self.raised.awaited.iter();
        let found = awaited.find(|(at, of)| match (of, socket) {
            (Some(of), _) => of == id,
            (None, Some(socket)) => *at == socket,
            (None, None) => {
                matches!(entry, Entry::Unreadable(_)) && !self.raised.named.contains(*at)
            }
        });
        found.map(|(at, _)| at)
    }

    /// Ends the vmm that waits for what `id` was, a while after the machine
    /// was stopped: whoever was to bring it back may have ended, and then
    /// nothing else ends that vmm. No machine ever ran in it, as it says once
    /// more just before. If the machine's state comes in between, the machine
    /// is ended as it begins to run: it is stopped by then either way.
    async fn end_awaited(&mut self, records: &Records, judged: &Entry, id: &MachineId) {
        let at = match judged {
            Entry::Read(_) => self.awaited(judged, id).cloned(),
            Entry::Unreadable(_) => None,
        };
        let Some(at) = at else {
            self.raised.in_vain.remove(id);
            return;
        };
        let since = self.raised.in_vain.entry(id.clone());
        if since.or_insert_with(Instant::now).elapsed() < records.waits {
            return;
        }
        let holds = holding(&mut crate::vmm::orders(&at)).await;
        let vmm = holds.ok().and_then(|holds| MayEnd::unused(&at, &holds));
        let Some(vmm) = vmm else {
            return;
        };
        // Before it is ended: a worker after this one would wait for it.
        self.has_come(records, id, judged, Some(&at));
        let ended = match self.shared.gate.may_end() {
            Ok(()) => {
                let processes = &self.shared.parts.processes;
                processes.end(&vmm, crate::vmm::ENDING).await
            }
            Err(why) => Err(why),
        };
        match ended {
            Ok(()) => {
                tracing::warn!(%id, vmm = %at.display(), "the vmm that waited for what the machine was is ended: the machine was stopped, and nothing came");
                self.raised.awaited.remove(&at);
                self.raised.in_vain.remove(id);
            }
            Err(error) => {
                tracing::error!(%id, vmm = %at.display(), "the vmm that waits for what the stopped machine was is not ended: {error:#}");
            }
        }
    }

    /// Why `id`, which no vmm known here has, may run all the same.
    fn may_live(&mut self, records: &Records, entry: &Entry, id: &MachineId) -> Option<String> {
        let socket = match entry {
            Entry::Read(record) => record.socket.as_deref(),
            Entry::Unreadable(_) => None,
        };
        if let Some(at) = self.awaited(entry, id) {
            let has_it = matches!(self.raised.awaited.get(at), Some(Some(_)));
            return Some(match entry {
                Entry::Read(_) => format!(
                    "it is being brought back: its vmm waits for what the machine was. If that does not come, a stop gives the machine up after {} s",
                    records.waits.as_secs()
                ),
                Entry::Unreadable(why) => format!(
                    "{why}, and {}. Nothing is done for it, no stop either, until the file reads or this server was restarted through its firmware, not from Linux into Linux",
                    match has_it {
                        true => "its vmm waits for what the machine was",
                        false => "a vmm here waits for a machine, which may be this one",
                    }
                ),
            });
        }
        let may = |at: &&PathBuf| match (socket, entry) {
            (Some(socket), _) => socket == at.as_path(),
            (None, Entry::Read(record)) => record.why.is_none(),
            (None, Entry::Unreadable(_)) => true,
        };
        if let Some(at) = self.unanswered.iter().find(may) {
            return Some(silent(at));
        }
        let known: BTreeSet<&Path> = self
            .slots
            .values()
            .filter_map(|slot| Some(slot.running.as_ref()?.socket.as_path()))
            .collect();
        let (at, process) = match without_socket(&self.shared.parts.paths.vmms) {
            Ok(living) => living.into_iter().find(|(at, _)| {
                socket.map_or_else(|| !known.contains(at.as_path()), |socket| socket == at)
            })?,
            Err(why) => return Some(format!("whether a vmm still runs it is not known: {why}")),
        };
        if socket.is_some() {
            self.has_come(records, id, entry, Some(&at));
        }
        Some(not_reached(&at, process))
    }
}

fn written_anew(file: &Path) -> String {
    format!(
        "{} was written anew while this worker looked at the machine: it is looked at again",
        file.display()
    )
}

/// Whether the memory regions this worker's record had for `id` are the
/// machine's still: the host module has each under its name with the own
/// layer it had, and no other machine here has one of that name.
fn same_memory(
    had: &BTreeMap<MachineId, Vec<(RegionName, MemoryLayerName)>>,
    memory: &dyn Memory,
    held: &Held,
    id: &MachineId,
) -> Result<(), String> {
    let regions = had
        .get(id)
        .filter(|regions| !regions.is_empty())
        .ok_or("this worker's own record has no memory of it")?;
    let listed: Listed = memory
        .regions()
        .map_err(|error| format!("the host module does not list its memory regions: {error:#}"))?
        .ok_or("the host module cannot list its memory regions")?
        .into_iter()
        .collect();
    for (name, own) in regions {
        if let Some((other, _)) = held.0.iter().find(|(other, machine)| {
            *other != id && machine.regions.iter().any(|region| region.name == *name)
        }) {
            return Err(format!(
                "its memory region {name} is machine {other}'s in this worker's record"
            ));
        }
        match whose(id, name, &listed) {
            // A freeze cut off by the end of the Linux before leaves the own
            // layer it froze right under a new one: that layer is there still.
            Whose::Its(now) if now == own || memory.held(own).is_ok() => {}
            Whose::Its(now) | Whose::Anothers(now) => {
                return Err(format!(
                    "the memory region {name} is not the one it had: its own layer is {now}, and was {own}"
                ));
            }
            Whose::Nothing => {
                let refused = memory.refused().map_err(|error| {
                    format!("the host module does not say what became of region {name}: {error:#}")
                })?;
                let why = |of: Option<&RegionName>| {
                    refused
                        .iter()
                        .find(|(region, _)| region.as_ref() == of)
                        .map(|(_, why)| why)
                };
                let why = match (why(Some(name)), why(None)) {
                    (Some(why), _) => why.clone(),
                    (None, Some(why)) => format!(
                        "the host module does not have it, and of a region whose name does not read it says: {why}"
                    ),
                    (None, None) => "the host module does not have it".to_owned(),
                };
                return Err(format!("its memory region {name} did not come back: {why}"));
            }
        }
    }
    Ok(())
}

/// What is told of a machine at whose socket the vmm of the machine `other`
/// answers. A vmm is ended by its socket: that one would be.
pub(super) fn another_ones(socket: &Path, other: &MachineId) -> String {
    format!(
        "what became of it is not known: the vmm that listens on {} has the machine {other} now. Neither is ended, and it is not started a second time",
        socket.display()
    )
}

/// What is told of a machine whose vmm may be the one that `process` is.
fn not_reached(at: &Path, process: Option<u32>) -> String {
    let process = process.map_or_else(
        || String::from("a process that is not known"),
        |process| format!("process {process}"),
    );
    format!(
        "it may run in a vmm this worker cannot reach: {process} listens on {}, whose file is gone. It is neither ended nor started a second time; once that process has ended it can be stopped",
        at.display()
    )
}

/// The sockets in `folder` that a program listens on though their files are
/// gone, each with the program's process when it can be told.
fn without_socket(folder: &Path) -> Result<Vec<(PathBuf, Option<u32>)>, String> {
    const SOCKETS: &str = "/proc/net/unix";
    const LISTENS: u32 = 1 << 16;
    let listed = std::fs::read_to_string(SOCKETS).map_err(|error| format!("{SOCKETS}: {error}"))?;
    Ok(listed
        .lines()
        .skip(1)
        .filter_map(|line| {
            let mut words = line.split_whitespace();
            let flags = u32::from_str_radix(words.nth(3)?, 16).ok()?;
            let inode = words.nth(2)?;
            let at = Path::new(words.next()?);
            (flags & LISTENS != 0 && at.starts_with(folder) && !at.exists())
                .then(|| (at.to_owned(), process_of(inode)))
        })
        .collect())
}

/// The process that has the socket `inode`.
fn process_of(inode: &str) -> Option<u32> {
    let socket = format!("socket:[{inode}]");
    std::fs::read_dir("/proc")
        .ok()?
        .filter_map(|entry| entry.ok()?.file_name().to_str()?.parse::<u32>().ok())
        .find(|process| {
            std::fs::read_dir(format!("/proc/{process}/fd")).is_ok_and(|files| {
                files
                    .filter_map(Result::ok)
                    .filter_map(|file| std::fs::read_link(file.path()).ok())
                    .any(|to| to.as_os_str() == socket.as_str())
            })
        })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 33 is what Linux's own part for UEFI puts there, 114 is GRUB 2, 208
    /// kexec, and 255 a loader without a number. Nobody has 96, and 256 is
    /// kept free.
    #[test]
    fn only_a_loader_of_the_firmware_shows_that_no_processor_runs_on() {
        assert!(by_firmware("33\n"));
        assert!(by_firmware("114\n"));
        for other in [
            "208\n", "209", "255\n", "240", "96", "256", "0", "7", "", "x",
        ] {
            assert!(!by_firmware(other), "{other:?}");
        }
    }

    /// A socket that a program listens on is found when its file is gone,
    /// with its process, and only then.
    #[test]
    fn a_socket_is_found_that_lost_its_file() {
        let folder = tempfile::tempdir().unwrap();
        let (kept, lost) = (
            folder.path().join("kept.sock"),
            folder.path().join("lost.sock"),
        );
        let listening =
            [&kept, &lost].map(|at| std::os::unix::net::UnixListener::bind(at).unwrap());
        let _called = std::os::unix::net::UnixStream::connect(&lost).unwrap();
        assert_eq!(without_socket(folder.path()).unwrap(), []);
        std::fs::remove_file(&lost).unwrap();
        assert_eq!(
            without_socket(folder.path()).unwrap(),
            [(lost, Some(std::process::id()))]
        );
        drop(listening);
        assert_eq!(without_socket(folder.path()).unwrap(), []);
    }
}
