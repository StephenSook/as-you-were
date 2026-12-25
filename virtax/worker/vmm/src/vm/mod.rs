pub mod arch;
pub mod bus;
pub mod comeback;
pub mod hotplug;
pub mod interrupts;
pub mod memory;
pub mod pci;
pub mod processors;
pub mod serial;
pub mod vcpu;
pub mod virtio;

use std::fs::OpenOptions;
use std::os::fd::AsRawFd;
use std::path::Path;
use std::sync::{Arc, Mutex};

use anyhow::Context;
use kvm_ioctls::{Kvm, VmFd};
use tokio::sync::mpsc::UnboundedSender;
use virtax_machine::{Block, HostFile, Machine, Net};
use vm_memory::GuestMemoryBackend;
use vmm_sys_util::eventfd::{EFD_NONBLOCK, EventFd};

use crate::assets::Mapping;
use crate::fitting::{Fittings, Tap};
use crate::keep::access::Word;
use crate::keep::crash;
use crate::keep::{Keep, Part};
use crate::proto::{kept, saved};
use crate::storage::Storage;
use bus::{Bus, lock};
use hotplug::{Ejected, Hotplug};
use interrupts::Routes;
pub use memory::Backing;
use processors::{Presence, Removed};
use vcpu::{Buses, Gate, Processors, Wanted};
use virtio::mem::{BLOCK, Mem, Plugged};
use virtio::{Backend, Changes, Label, Transport, Windows};

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Ending {
    PowerOff,
    Reset,
    Crash(String),
    /// One of its disks was refused for good, so it must not run here.
    NotServed(String),
}

pub struct Setup<'a> {
    pub machine: &'a Machine,
    pub fittings: &'a Fittings,
    pub memory: &'a Backing,
    pub storage: &'a Storage,
    pub assets: Option<Arc<Mapping>>,
    pub out: UnboundedSender<Vec<u8>>,
    pub endings: UnboundedSender<Ending>,
}

pub enum Beginning<'a> {
    Boot,
    Carry(&'a saved::State),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Room {
    pub cpus: u8,
    pub memory: u64,
}

impl Room {
    pub fn none(cpus: u8) -> Self {
        Self { cpus, memory: 0 }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Size {
    pub cpus: u32,
    pub memory: u64,
}

#[derive(Debug, thiserror::Error)]
pub enum Unresizable {
    #[error(
        "the machine has no memory to grow into: the memory it was handed holds no more than its size"
    )]
    NoRoom,
    #[error(transparent)]
    Failed(#[from] std::io::Error),
}

pub struct Vm {
    processors: Processors,
    root: Arc<Mutex<pci::Root>>,
    serial: Arc<Mutex<serial::Port>>,
    clock: Arc<Mutex<arch::Clock>>,
    _buses: Arc<Buses>,
    _routes: Arc<Routes>,
    vm: Arc<VmFd>,
    irqchip: arch::Irqchip,
    _assets: Option<memory::Shown>,
    host: arch::Host,
    shown: arch::Shown,
    size: u64,
    room: Room,
    connector: virtio::vsock::Connector,
    maker: Arc<Maker>,
    hotplug: Arc<Hotplug>,
    presence: Arc<Presence>,
    /// The memory device's plugged memory; the device itself is found by its
    /// label, never by the slot it was made in (a restore may put it back in
    /// another).
    memory: Option<Arc<Plugged>>,
    told: tokio::sync::watch::Receiver<u64>,
    given: Arc<virtio::balloon::Given>,
    kernel: bool,
    reporting: bool,
    /// How long the last pause took, from the order until every processor
    /// was out of the machine, in microseconds.
    paused_us: std::sync::atomic::AtomicU64,
}

/// What each step of taking a machine's state took, in microseconds, in
/// order.
pub type Taken = Vec<(String, u128)>;

const BAR: u64 = 0x8000;
/// The name of the machine's memory device.
const MEMORY: &str = "memory";
pub const EJECT_PATIENCE: std::time::Duration = std::time::Duration::from_secs(10);

pub struct Maker {
    joins: Arc<Joins>,
    routes: Arc<Routes>,
    windows: Arc<Windows>,
    guest: vm_memory::GuestMemoryMmap,
    root: Arc<Mutex<pci::Root>>,
    cpus: u8,
    gate: Option<Arc<crate::hold::Gate>>,
    /// Where the machine is kept, for what its strict nets write down.
    keep: Option<Arc<Keep>>,
}

#[derive(Debug, thiserror::Error)]
pub enum Unplugging {
    #[error("the machine has no {0}")]
    Missing(String),
    #[error(transparent)]
    Failed(#[from] std::io::Error),
}

/// The waits between two tries to join again a device of a kept machine whose
/// link broke: for [`MEND_SOON`] these, as what serves it is mostly back in
/// moments and the machine's requests wait for it.
const MEND_SOON_FIRST: std::time::Duration = std::time::Duration::from_millis(5);
const MEND_SOON_MOST: std::time::Duration = std::time::Duration::from_millis(10);
const MEND_SOON: std::time::Duration = std::time::Duration::from_millis(200);
/// Then, and for any other machine, this, doubled after each try that fails
/// up to [`MEND_MOST`].
const MEND_FIRST: std::time::Duration = std::time::Duration::from_millis(50);
const MEND_MOST: std::time::Duration = std::time::Duration::from_secs(2);
/// The same for a device that came back before what serves it: that is being
/// started too.
const AWAY_MOST: std::time::Duration = std::time::Duration::from_millis(100);

/// Whether the machine's processors are held: a block whose link broke is
/// not joined again meanwhile, by the mend or by anything else, but at the
/// resume. A pause takes it at once, never waiting on a join in flight,
/// which an attach to a wedged storage server can make as long as it likes:
/// what that join opens, back while the machine is held, is let go again
/// and never started. A join back once the gate is open again is kept,
/// whatever holds came and went while it was out: its attach landed on this
/// worker's own storage server, which a move's receiving vmm never uses.
#[derive(Default)]
pub struct Joins(Mutex<bool>, Last);

/// The end of a machine whose disk is not this server's any more. It is one
/// only for a machine that came back after a crash: that one ran before the
/// worker could be asked where it belongs. Any other one was placed here by
/// the worker, which is asked again, and runs on without the disk meanwhile.
#[derive(Default)]
struct Last {
    came_back: std::sync::atomic::AtomicBool,
    end: std::sync::OnceLock<End>,
}

struct End {
    gate: Arc<Gate>,
    endings: UnboundedSender<Ending>,
    keep: Option<Arc<Keep>>,
}

impl Joins {
    fn hold(&self) {
        *lock(&self.0) = true;
    }

    fn let_go(&self) {
        *lock(&self.0) = false;
    }

    fn held(&self) -> bool {
        *lock(&self.0)
    }

    /// The machine ends once a disk of it is refused for good.
    fn end_when_refused(&self) {
        self.1
            .came_back
            .store(true, std::sync::atomic::Ordering::Release);
    }

    fn came_back(&self) -> bool {
        self.1.came_back.load(std::sync::atomic::Ordering::Acquire)
    }

    /// Ends the machine when a disk of it was refused for good, and answers
    /// whether it does. Nothing more leaves it once this returns.
    fn ends(&self, root: &mut pci::Root) -> bool {
        if !self.came_back() {
            return false;
        }
        let (Some(why), Some(end)) = (root.refused(), self.1.end.get()) else {
            return false;
        };
        end.gate.set(Wanted::Pause);
        root.cut_off();
        let ending = Ending::NotServed(why);
        if let Some(keep) = &end.keep {
            keep.ending(&ending);
        }
        let _ = end.endings.send(ending);
        true
    }

    /// Runs `keep` and answers true, unless the machine is held: then nothing
    /// runs.
    fn keep_if_open(&self, keep: &mut dyn FnMut()) -> bool {
        let held = lock(&self.0);
        if *held {
            return false;
        }
        keep();
        true
    }
}

/// What a device whose link broke does: one mend at a time, however many of
/// its link's threads say it broke. The mend runs on the thread of the old
/// link that saw it break, its hang-up watch or its listener for the storage
/// server's requests, which has nothing else to do: the other finds a mend
/// under way and ends.
fn mending(
    root: std::sync::Weak<Mutex<pci::Root>>,
    joins: Arc<Joins>,
    label: Label,
    rejoin: Option<virtio::Rejoin>,
) -> impl Fn() + Send + Sync + 'static {
    let mending = Arc::new(std::sync::atomic::AtomicBool::new(false));
    move || {
        if mending.swap(true, std::sync::atomic::Ordering::AcqRel) {
            return;
        }
        mend(&root, &joins, &label, rejoin.as_ref());
        mending.store(false, std::sync::atomic::Ordering::Release);
    }
}

/// Joins the device `label` again after its link broke, until it goes on, is
/// no longer in the machine, or the machine is held: then it is lost, and
/// the resume joins it. Its backend is joined off the PCI root's lock, which
/// the machine's processors take on every PCI access, and only the start of
/// its queues on the new link is done under it. Meanwhile the machine's
/// requests to the device wait in its queues, unanswered; once it goes on,
/// each queue starts from the last request the machine was answered.
fn mend(
    root: &std::sync::Weak<Mutex<pci::Root>>,
    joins: &Joins,
    label: &Label,
    rejoin: Option<&virtio::Rejoin>,
) {
    let began = std::time::Instant::now();
    let (mut soon, mut wait) = (MEND_SOON_FIRST, MEND_FIRST);
    let mut said = String::new();
    for tries in 1u64.. {
        if tries > 1 {
            let Some(root) = root.upgrade() else {
                return;
            };
            let root = lock(&root);
            match root.slot_of(label.kind, &label.name) {
                Some(slot) if root.lost_at(slot) => {}
                _ => return,
            }
        }
        let joined = match joins.held() {
            true => Err(virtio::Unjoined::Held),
            false => {
                let keep = |keep: &mut dyn FnMut()| joins.keep_if_open(keep);
                rejoin.map_or(Ok(()), |rejoin| rejoin(&keep))
            }
        };
        let Some(root) = root.upgrade() else {
            return;
        };
        let mut root = lock(&root);
        let Some(slot) = root.slot_of(label.kind, &label.name) else {
            return;
        };
        let lost = match joined {
            Ok(()) => root.repair(slot),
            Err(virtio::Unjoined::Gone) => return,
            Err(virtio::Unjoined::Held) => {
                // Lost before the gate is looked at again, under the root's
                // lock: a resume that let the gate go before this found the
                // device not lost and left it, so it is tried again here; one
                // after this finds it lost and joins it itself.
                root.lose(slot);
                if joins.held() {
                    tracing::info!(device = %label.name, "a device whose link broke while the machine is held is joined again at its resume");
                    return;
                }
                true
            }
            Err(virtio::Unjoined::Failed(error)) => {
                let error = format!("{error:#}");
                if said != error {
                    tracing::warn!(device = %label.name, error, "a device whose link broke cannot be joined again yet: it is lost, and tried again until it can be had, its requests waiting meanwhile");
                    said = error;
                }
                root.lose(slot);
                root.lost_at(slot)
            }
        };
        if lost && joins.ends(&mut root) {
            return;
        }
        let most = match root.away_at(slot) {
            true => AWAY_MOST,
            false => MEND_MOST,
        };
        let kept = root.is_kept();
        drop(root);
        if !lost {
            if tries > 1 {
                tracing::info!(device = %label.name, tries, took_ms = began.elapsed().as_millis(), "a device whose link broke is joined again");
            }
            return;
        }
        if kept && began.elapsed() < MEND_SOON {
            std::thread::sleep(soon);
            soon = MEND_SOON_MOST;
        } else {
            std::thread::sleep(wait);
            wait = (wait * 2).min(most);
        }
    }
}

impl Maker {
    fn queues(&self) -> u16 {
        u16::from(self.cpus)
    }

    fn place(&self, slot: usize, label: Label, mut device: Box<dyn Backend>) -> anyhow::Result<()> {
        let on = |act: fn(&mut pci::Root, usize)| {
            let root = Arc::downgrade(&self.root);
            let label = label.clone();
            move || {
                if let Some(root) = root.upgrade() {
                    let mut root = lock(&root);
                    if let Some(slot) = root.slot_of(label.kind, &label.name) {
                        act(&mut root, slot);
                    }
                }
            }
        };
        let rejoin = device.rejoiner();
        device.watch(Changes::with_broken(
            on(pci::Root::config_changed),
            mending(
                Arc::downgrade(&self.root),
                self.joins.clone(),
                label.clone(),
                rejoin,
            ),
        ));
        let bar = arch::bars() + (u64::try_from(slot)? - 1) * BAR;
        let transport = Transport::new(
            label,
            device,
            self.routes.clone(),
            self.windows.clone(),
            self.guest.clone(),
            bar,
            u32::try_from(slot)? << 3,
        )?;
        anyhow::ensure!(
            lock(&self.root).place(slot, Box::new(transport)),
            "the PCI slot {slot} is taken"
        );
        Ok(())
    }

    fn add(&self, label: Label, device: Box<dyn Backend>) -> anyhow::Result<usize> {
        let slot = {
            let root = lock(&self.root);
            root.free().with_context(|| root.no_free_slot())?
        };
        self.place(slot, label, device)?;
        Ok(slot)
    }

    fn block(
        &self,
        block: &Block,
        file: Option<&HostFile>,
        storage: &Storage,
        pending: Option<u16>,
        had: Option<&kept::Disk>,
    ) -> anyhow::Result<(Label, Box<dyn Backend>)> {
        let device: Box<dyn Backend> = match (file, pending) {
            (Some(path), _) => {
                let file = OpenOptions::new()
                    .read(true)
                    .write(true)
                    .open(path.as_path())
                    .with_context(|| format!("cannot open {path} for the block {}", block.name))?;
                Box::new(virtio::block::Block::new(&block.name, file, self.queues())?)
            }
            (None, Some(queues)) => Box::new(
                virtio::vhost_user::VhostUserBlock::pending(
                    storage.clone(),
                    block.volume.clone(),
                    block.name.clone(),
                    self.queues(),
                    queues,
                )
                .of_kept(self.keep.is_some())
                .had(had),
            ),
            (None, None) => {
                use virtio::vhost_user::{IN_FLIGHT, VhostUserBlock, attach};
                let kept = self.keep.is_some();
                let until = kept.then(|| std::time::Instant::now() + IN_FLIGHT);
                let lease = attach(storage, &block.volume, &block.name, until)?;
                Box::new(
                    VhostUserBlock::new(lease, block.name.clone(), self.queues(), until)
                        .with_context(|| {
                            format!(
                                "cannot take the block {} from the storage server",
                                block.name
                            )
                        })?
                        .had(had),
                )
            }
        };
        Ok((
            Label {
                kind: saved::Kind::Block,
                name: block.name.to_string(),
            },
            device,
        ))
    }

    /// The block of a machine that restarted itself, which had it as `was`,
    /// while its storage server is not there: it is joined once that is.
    fn block_away(
        &self,
        block: &Block,
        storage: &Storage,
        (was, disk): &(saved::Device, kept::Disk),
    ) -> anyhow::Result<(Label, Box<dyn Backend>)> {
        let queues = was.transport.as_ref().map_or(0, |it| it.queues.len());
        let queues = Some(u16::try_from(queues)?);
        let (label, mut device) = self.block(block, None, storage, queues, None)?;
        let disk = kept::Disk {
            spent: true,
            ..disk.clone()
        };
        device.recall(was, &disk)?;
        Ok((label, device))
    }

    fn net(&self, net: &Net, tap: &Tap) -> anyhow::Result<(Label, Box<dyn Backend>)> {
        let address = net.address.as_str().parse().with_context(|| {
            format!(
                "the net {} has the address {}, which is not an IPv4 address",
                net.name, net.address
            )
        })?;
        let device = virtio::net::Net::new(
            virtio::net::mac(address),
            tap.largest.bytes(),
            tap.tap.as_str(),
            usize::from(self.cpus),
        )
        .with_context(|| {
            format!(
                "cannot open the tap {} for the net {}",
                tap.tap.as_str(),
                net.name
            )
        })?;
        let device = match &self.gate {
            Some(gate) => {
                // None when it cannot be kept: the machine is noted as not protected there, and runs on.
                let sent = self
                    .keep
                    .as_ref()
                    .and_then(|keep| keep.sent(net.name.as_str(), device.pairs()));
                device
                    .held(net.name.as_str(), gate.clone(), sent)
                    .with_context(|| format!("the net {} cannot be held at the gate", net.name))?
            }
            None => device,
        };
        Ok((
            Label {
                kind: saved::Kind::Net,
                name: net.name.to_string(),
            },
            Box::new(device),
        ))
    }
}

/// Whether a disk that cannot be joined for `error` may be had later.
fn may_come(error: &anyhow::Error) -> bool {
    use crate::storage::Refused::{NoSuchVolume, NotServed, UnknownCaller};
    let refused = error.downcast_ref();
    !matches!(
        refused,
        Some(NoSuchVolume(_) | NotServed { .. } | UnknownCaller(_))
    )
}

fn replace_stale(
    maker: &Maker,
    hotplug: &Hotplug,
    slot: usize,
    net: &Net,
    tap: &Tap,
) -> anyhow::Result<()> {
    let ejected = hotplug.eject(slot, EJECT_PATIENCE)?;
    tracing::info!(net = %net.name, ?ejected, "the net the machine was saved with is gone");
    let (label, device) = maker.net(net, tap)?;
    let new = {
        let root = lock(&maker.root);
        root.free_but(slot).with_context(|| root.no_free_slot())?
    };
    maker.place(new, label, device)?;
    hotplug.plugged(new)?;
    tracing::info!(net = %net.name, address = %net.address, slot = new, "the net is plugged in again under its new address");
    Ok(())
}

fn present(state: &saved::State) -> Vec<usize> {
    if state.present.is_empty() {
        (0..state.processors.len()).collect()
    } else {
        state
            .present
            .iter()
            .map(|id| usize::try_from(*id).unwrap_or(usize::MAX))
            .collect()
    }
}

fn fits(state: &saved::State, most: u8, memory: &Backing) -> anyhow::Result<()> {
    fits_here(state, most)?;
    anyhow::ensure!(
        memory.keeps_contents(),
        "a machine carries on from a state only in memory that holds what it had then, and plain memory starts empty"
    );
    Ok(())
}

/// Whether `state` can be set into a machine with processors up to `most`
/// on this worker.
fn fits_here(state: &saved::State, most: u8) -> anyhow::Result<()> {
    anyhow::ensure!(
        state.architecture() == arch::ARCHITECTURE,
        "the state was taken on {:?}, and this worker is {:?}",
        state.architecture(),
        arch::ARCHITECTURE
    );
    let present = present(state);
    anyhow::ensure!(
        present.len() == state.processors.len() && !present.is_empty(),
        "the state names {} processors and holds {}",
        present.len(),
        state.processors.len()
    );
    anyhow::ensure!(
        present.iter().all(|id| *id < usize::from(most)),
        "the state is of a machine with processors up to {}, and this one has at most {most}",
        present.iter().max().copied().unwrap_or(0) + 1
    );
    Ok(())
}

fn reached(state: &saved::State) -> anyhow::Result<Room> {
    let possible = match state.possible {
        0 => present(state)
            .into_iter()
            .max()
            .map_or(state.processors.len(), |last| last + 1),
        possible => usize::try_from(possible)?,
    };
    let cpus = u8::try_from(possible)
        .ok()
        .filter(|cpus| *cpus > 0)
        .context("the state's machine has 1 to 255 processors")?;
    Ok(Room {
        cpus,
        memory: state.growth,
    })
}

fn room(machine: &Machine, size: u64) -> anyhow::Result<Room> {
    let most = machine.most.cpus.max(machine.cpus);
    let cpus = u8::try_from(most)
        .ok()
        .filter(|cpus| *cpus > 0)
        .context("a machine has 1 to 255 processors")?;
    let memory = machine.most.memory.0.saturating_sub(size) / BLOCK * BLOCK;
    Ok(Room { cpus, memory })
}

/// How long each step of making a machine took, said once it is made.
struct Steps {
    started: std::time::Instant,
    last: std::time::Instant,
    marks: Vec<(&'static str, u128)>,
}

impl Steps {
    fn new() -> Self {
        let now = std::time::Instant::now();
        Self {
            started: now,
            last: now,
            marks: Vec::new(),
        }
    }

    fn mark(&mut self, step: &'static str) {
        let now = std::time::Instant::now();
        self.marks
            .push((step, now.duration_since(self.last).as_micros()));
        self.last = now;
    }

    fn log(&self, how: &'static str) {
        let steps: Vec<String> = self
            .marks
            .iter()
            .map(|(step, us)| format!("{step}={us}"))
            .collect();
        tracing::info!(
            how,
            total_us = self.started.elapsed().as_micros(),
            steps_us = steps.join(" "),
            "the machine is made"
        );
    }
}

/// What a vmm builds a machine as, from the machine or from a state: a state
/// is restored only into a machine built the same.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Shape {
    pub size: u64,
    pub queues: u8,
    pub room: Room,
    pub present: Vec<bool>,
    pub reporting: bool,
    /// Each block's name and queue count, by name.
    pub blocks: Vec<(String, u16)>,
}

impl Shape {
    pub fn of_machine(machine: &Machine) -> anyhow::Result<Self> {
        let size = machine.memory.0;
        let queues = u8::try_from(machine.cpus)
            .ok()
            .filter(|cpus| *cpus > 0)
            .context("a machine has 1 to 255 processors")?;
        let room = room(machine, size)?;
        Ok(Self {
            size,
            queues,
            room,
            present: (0..room.cpus).map(|id| id < queues).collect(),
            reporting: true,
            blocks: Vec::new(),
        })
    }

    pub fn of_state(state: &saved::State) -> anyhow::Result<Self> {
        let queues = u8::try_from(if state.queues == 0 {
            state.cpus
        } else {
            state.queues
        })
        .ok()
        .filter(|cpus| *cpus > 0)
        .context("the state's devices have 1 to 255 queues")?;
        let room = reached(state)?;
        let present = present(state);
        Ok(Self {
            size: state.memory,
            queues,
            room,
            present: (0..usize::from(room.cpus))
                .map(|id| present.contains(&id))
                .collect(),
            reporting: state
                .devices
                .iter()
                .any(|device| device.kind() == saved::Kind::Balloon),
            blocks: {
                let mut blocks = state
                    .devices
                    .iter()
                    .filter(|device| device.kind() == saved::Kind::Block)
                    .map(|device| {
                        let queues = device
                            .transport
                            .as_ref()
                            .map_or(0, |transport| transport.queues.len());
                        Ok((device.name.clone(), u16::try_from(queues)?))
                    })
                    .collect::<anyhow::Result<Vec<_>>>()?;
                blocks.sort();
                blocks
            },
        })
    }

    fn cpus(&self) -> anyhow::Result<u8> {
        Ok(u8::try_from(
            self.present.iter().filter(|present| **present).count(),
        )?)
    }
}

/// How a machine came to run.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum How {
    Booted,
    Carried,
    Restored,
    /// From what is kept of it: the machine is not told.
    Back,
}

impl How {
    fn said(self) -> &'static str {
        match self {
            Self::Booted => "booted",
            Self::Carried => "carried on",
            Self::Restored => "restored",
            Self::Back => "come back",
        }
    }
}

/// A machine built with all but its state: its memory mapped, its devices
/// made and its processors created, none of them running.
struct Built {
    shape: Shape,
    machine: Machine,
    fittings: Fittings,
    kvm: Kvm,
    host: arch::Host,
    shown: arch::Shown,
    vm: Arc<VmFd>,
    guest: vm_memory::GuestMemoryMmap,
    routes: Arc<Routes>,
    assets: Option<memory::Shown>,
    serial: Arc<Mutex<serial::Port>>,
    interrupt: EventFd,
    out: UnboundedSender<Vec<u8>>,
    root: Arc<Mutex<pci::Root>>,
    maker: Arc<Maker>,
    connector: virtio::vsock::Connector,
    /// The memory device's plugged memory; the device itself is found by its
    /// label, never by the slot it was made in (a restore may put it back in
    /// another).
    memory: Option<Arc<Plugged>>,
    told: tokio::sync::watch::Receiver<u64>,
    given: Arc<virtio::balloon::Given>,
    hotplug: Arc<Hotplug>,
    presence: Arc<Presence>,
    clock: Arc<Mutex<arch::Clock>>,
    gate: Arc<Gate>,
    buses: Arc<Buses>,
    endings: UnboundedSender<Ending>,
    vcpus: Vec<kvm_ioctls::VcpuFd>,
    irqchip: arch::Irqchip,
    room: Room,
    giver: Arc<memory::Giver>,
    keep: Option<Arc<Keep>>,
    steps: Steps,
}

/// Makes the machine's processors and readies its interrupt controller for
/// them: last on x86-64, before any device on arm64, where KVM takes no irqfd
/// until its GIC is set up (virt/kvm/eventfd.c, kvm_irqfd_assign).
fn processors(
    vm: &VmFd,
    irqchip: &arch::Irqchip,
    cpus: u8,
) -> anyhow::Result<Vec<kvm_ioctls::VcpuFd>> {
    let vcpus = (0..cpus)
        .map(|id| {
            vm.create_vcpu(u64::from(id))
                .with_context(|| format!("cannot make processor {id}"))
        })
        .collect::<anyhow::Result<Vec<_>>>()?;
    arch::ready(vm, irqchip, &vcpus)?;
    Ok(vcpus)
}

impl Built {
    fn make(
        setup: Setup<'_>,
        shape: Shape,
        defer: bool,
        keep: Option<Arc<Keep>>,
        gate: Option<Arc<crate::hold::Gate>>,
    ) -> anyhow::Result<Self> {
        let Setup {
            machine,
            fittings,
            memory: backing,
            storage,
            assets,
            out,
            endings,
        } = setup;
        let size = shape.size;
        let queues = shape.queues;
        let mut room = shape.room;
        let present = shape.present.clone();
        let mut steps = Steps::new();
        let kvm = Kvm::new().context("cannot open KVM")?;
        let host = arch::Host::new(&kvm)?;
        let shown = arch::shown_here(&kvm, room.cpus)?;
        let vm = Arc::new(kvm.create_vm().context("cannot create a virtual machine")?);
        if !arch::aborts_to_vmm(&vm) && cfg!(target_arch = "aarch64") {
            tracing::debug!(
                "this host's KVM gives no aborts without a syndrome: cache maintenance on the assets ends the machine"
            );
        }
        let irqchip = arch::create(&vm, fittings.interrupt_controller, room.cpus)?;
        let early = match arch::PROCESSORS_FIRST {
            true => Some(processors(&vm, &irqchip, room.cpus)?),
            false => None,
        };
        let memory::Made {
            guest,
            growth,
            giver,
        } = memory::make(backing, size, room.memory)?;
        room.memory = growth.as_ref().map_or(0, |growth| growth.size);
        arch::fits(
            arch::address_bits(&kvm),
            size,
            room,
            assets.as_ref().map_or(0, |mapping| mapping.bytes()),
        )?;
        steps.mark("vm");
        memory::register(&vm, &guest)?;
        steps.mark("memory");
        let routes = Arc::new(Routes::new(vm.clone(), irqchip.messages())?);
        let mut readonly = Vec::new();
        let assets = match assets {
            Some(mapping) => {
                let at = arch::assets(size, room);
                let slot = u32::try_from(guest.iter().count())?;
                let bytes = mapping.bytes();
                let shown = memory::show_readonly(&vm, slot, mapping, at)?;
                readonly.push(at..at + bytes);
                Some((shown, virtio::pmem::Pmem::new(at, bytes)))
            }
            None => None,
        };

        let interrupt = EventFd::new(EFD_NONBLOCK)?;
        vm.register_irqfd(&interrupt, arch::SERIAL_INTERRUPT)?;
        let port = serial::Port::new(interrupt.try_clone()?, out.clone());
        let serial = Arc::new(Mutex::new(port));

        let windows = Arc::new(Windows(arch::windows(size, room)));
        let root = Arc::new(Mutex::new(match arch::host_bridge(&fittings.boot) {
            Some(identity) => pci::Root::with_host_bridge(&identity),
            None => pci::Root::new(),
        }));
        let maker = Arc::new(Maker {
            joins: Arc::default(),
            routes: routes.clone(),
            windows,
            guest: guest.clone(),
            root: root.clone(),
            cpus: queues,
            gate,
            keep: keep.clone(),
        });
        let add = |label: Label, device: Box<dyn Backend>| -> anyhow::Result<()> {
            maker.add(label, device).map(drop)
        };
        let mut blocks: Vec<_> = machine.blocks.iter().collect();
        blocks.sort_by_key(|block| block.name != machine.boot.block);
        for block in blocks {
            let pending = match defer {
                false => None,
                true => Some(
                    shape
                        .blocks
                        .iter()
                        .find(|(name, _)| name == block.name.as_str())
                        .map(|(_, queues)| *queues)
                        .with_context(|| {
                            format!("the shape has no queues for the block {}", block.name)
                        })?,
                ),
            };
            let file = fittings.files.get(&block.name);
            let had = keep.as_ref().and_then(|keep| keep.had(&block.volume));
            let disk = had.map(|(_, disk)| disk);
            let made = maker.block(block, file, storage, pending, disk);
            let (label, device) = match (made, had) {
                (Err(error), Some(had))
                    if keep.as_ref().is_some_and(|keep| keep.restarts()) && may_come(&error) =>
                {
                    tracing::warn!(block = %block.name, error = format!("{error:#}"), "the machine restarts before its disk can be had: the disk is joined as soon as it can");
                    maker.block_away(block, storage, had)?
                }
                (made, _) => made?,
            };
            add(label, device)?;
        }
        steps.mark("disks");
        for net in &machine.nets {
            let tap = fittings
                .taps
                .get(&net.name)
                .with_context(|| format!("the net {} has no tap", net.name))?;
            let (label, device) = maker.net(net, tap)?;
            add(label, device)?;
        }
        steps.mark("nets");
        let vsock = virtio::vsock::Vsock::new().context("cannot make the machine's vsock")?;
        let connector = vsock.connector();
        add(
            Label {
                kind: saved::Kind::Vsock,
                name: "vsock".to_string(),
            },
            Box::new(vsock),
        )?;

        let assets = match assets {
            Some((shown, device)) => {
                add(
                    Label {
                        kind: saved::Kind::Assets,
                        name: "assets".to_owned(),
                    },
                    Box::new(device),
                )?;
                Some(shown)
            }
            None => None,
        };

        let (telling, told) = tokio::sync::watch::channel(0u64);
        let memory = match growth {
            Some(region) => {
                let plugged = Arc::new(Plugged::new(region, telling.clone()));
                maker.add(
                    Label {
                        kind: saved::Kind::Memory,
                        name: MEMORY.to_owned(),
                    },
                    Box::new(Mem::new(plugged.clone())),
                )?;
                Some(plugged)
            }
            None => None,
        };

        let reporting = shape.reporting;
        let given = Arc::new(virtio::balloon::Given::default());
        if reporting {
            maker.add(
                Label {
                    kind: saved::Kind::Balloon,
                    name: "balloon".to_owned(),
                },
                Box::new(virtio::balloon::Balloon::new(given.clone(), giver.clone())),
            )?;
        }

        let hotplug = Arc::new(
            Hotplug::new(root.clone(), vm.clone(), arch::EVENT_INTERRUPT)
                .slots_on(arch::SLOTS_INTERRUPT, arch::TAKES_AWAY),
        );
        let gate = Arc::new(Gate::new(Wanted::Pause, present.clone()));
        let _ = maker.joins.1.end.set(End {
            gate: gate.clone(),
            endings: endings.clone(),
            keep: keep.clone(),
        });
        let presence = Arc::new(Presence::new(gate.clone(), hotplug.clone(), telling));
        let clock = Arc::new(Mutex::new(arch::Clock::default()));
        let mut ports = Bus::default();
        let mut mmio = Bus::default();
        arch::devices(
            &mut ports,
            &mut mmio,
            &maker.windows.0,
            serial.clone(),
            &root,
            clock.clone(),
            &endings,
            &irqchip,
            &vm,
        );
        arch::firmware_devices(&mut ports, &fittings.boot);
        mmio.insert(
            arch::HOTPLUG,
            hotplug::SIZE,
            Arc::new(Mutex::new(hotplug::Registers(hotplug.clone()))),
        );
        mmio.insert(
            arch::PROCESSORS,
            processors::SIZE,
            Arc::new(Mutex::new(processors::Registers(presence.clone()))),
        );
        arch::watch(&presence, &guest, &vm);
        let buses = Arc::new(Buses {
            ports,
            memory: mmio,
            psci: arch::Psci::new(&vm, room.cpus, presence.clone())?,
            readonly,
            keep: keep.clone(),
        });

        steps.mark("devices");
        let vcpus = match early {
            Some(vcpus) => vcpus,
            None => processors(&vm, &irqchip, room.cpus)?,
        };
        steps.mark("processors");
        Ok(Self {
            shape,
            machine: machine.clone(),
            fittings: fittings.clone(),
            kvm,
            host,
            shown,
            vm,
            guest,
            routes,
            assets,
            serial,
            interrupt,
            out,
            root,
            maker,
            connector,
            memory,
            told,
            given,
            hotplug,
            presence,
            clock,
            gate,
            buses,
            endings,
            vcpus,
            irqchip,
            room,
            giver,
            keep,
            steps,
        })
    }

    /// Has what changes of the machine written down from now on, before its
    /// processors run. This is asked twice: `early`, before a state is set,
    /// for what a device goes on from in a machine that comes back, for the
    /// disks, whose queues run from the moment their state is set, and for
    /// the memory device, which answers from then on.
    fn keep(&self, early: bool) -> anyhow::Result<()> {
        let Some(keep) = &self.keep else {
            return Ok(());
        };
        let back = keep.comes_back();
        if early && let Some(plugged) = &self.memory {
            plugged.keep(keep.plugged()?, back);
        }
        if early == back {
            self.connector.keep(keep.word(Word::VsockPort), back);
        }
        if early {
            // One that comes back has been told with what is kept of it.
            if !back {
                lock(&self.root).will_keep(keep.file_system()?);
            }
            return Ok(());
        }
        lock(&self.clock).keep(keep.word(Word::ClockIndex));
        let given = {
            let answers = keep.answers(Part::Processors)?;
            let before = back.then(|| keep.processors()).transpose()?;
            self.presence.keep(answers, before.as_ref())
        };
        if back {
            let unseen = lock(&self.root).unseen();
            self.hotplug
                .ask_again(&keep.hotplug()?, &unseen, given)
                .context("cannot ask the machine again to look at its slots")?;
        }
        self.hotplug.keep(keep.answers(Part::Hotplug)?);
        lock(&self.serial).keep(keep.answers(Part::Serial)?);
        let untold = lock(&self.root).keep(
            keep.answers(Part::Devices)?,
            keep.word(Word::PciAddress),
            keep.file_system()?,
        );
        for device in untold {
            keep.unprotected(&format!("nothing is written of its device {device}"), false);
        }
        if let Some(why) = arch::NOT_KEPT {
            keep.unprotected(why, false);
        }
        if let crate::fitting::Boot::Firmware { .. } = self.fittings.boot {
            keep.unprotected(
                "it was started by firmware, whose timer and host bridge are not written down",
                false,
            );
        }
        Ok(())
    }

    /// Sets the machine's devices, interrupt controllers, clock, serial port
    /// and processors from `state`.
    fn set(&mut self, state: &saved::State, how: How) -> anyhow::Result<()> {
        let legacy = state
            .legacy
            .as_ref()
            .context("the state has no legacy devices")?;
        let chips = state
            .chips
            .as_ref()
            .context("the state has no interrupt controllers")?;
        // Only on the server that crashed is its time counter of any meaning.
        let line = match &self.fittings.boot {
            crate::fitting::Boot::Kernel { command_line, .. } => Some(command_line.as_str()),
            crate::fitting::Boot::Firmware { .. } => None,
        };
        let crash = match how {
            How::Back => arch::Crash::of(state, &self.vcpus, line)?,
            _ => None,
        };
        let crash = crash.as_ref();
        if arch::CHIPS_BEFORE_DEVICES {
            arch::restore_chips(&self.vm, &self.irqchip, chips, crash)?;
        }
        {
            let mut root = lock(&self.root);
            root.restore_owing(&state.devices, &state.owed)?;
            root.set_address(legacy.pci_address);
        }
        lock(&self.clock).set_index(u8::try_from(legacy.clock_index)?);
        if !arch::CHIPS_BEFORE_DEVICES {
            arch::restore_chips(&self.vm, &self.irqchip, chips, crash)?;
        }
        let port = serial::Port::restore(
            legacy
                .serial
                .as_ref()
                .context("the state has no serial port")?,
            self.interrupt.try_clone()?,
            self.out.clone(),
        )?;
        *lock(&self.serial) = port;
        let saved: Vec<_> = self::present(state)
            .into_iter()
            .zip(&state.processors)
            .collect();
        if !saved.is_empty() {
            self.shown = arch::shown_saved(saved.iter().map(|(_, processor)| *processor))?;
        }
        for (id, vcpu) in self.vcpus.iter().enumerate() {
            match saved.iter().find(|(at, _)| *at == id) {
                Some((_, saved)) => arch::restore_processor(vcpu, saved, &self.host, crash)
                    .with_context(|| format!("processor {id}"))?,
                None => match saved.first() {
                    Some((_, first)) => {
                        arch::processor_as(vcpu, first, u8::try_from(id)?, self.room.cpus, crash)
                            .with_context(|| format!("processor {id}"))?;
                    }
                    None => arch::processor(
                        &self.kvm,
                        vcpu,
                        u8::try_from(id)?,
                        self.room.cpus,
                        arch::Entry::Later,
                    )?,
                },
            }
        }
        let mut root = lock(&self.root);
        if how == How::Back {
            root.configured_again();
        }
        root.announce();
        drop(root);
        self.steps.mark("set");
        Ok(())
    }

    /// Lets the processors run as `wanted`, tells the machine what `how`
    /// tells it, and hands the running machine over.
    fn finish(self, wanted: Wanted, how: How) -> anyhow::Result<Vm> {
        let Built {
            shape,
            machine,
            fittings,
            kvm: _,
            host,
            shown,
            vm,
            guest,
            routes,
            assets,
            serial,
            interrupt: _,
            out: _,
            root,
            maker,
            connector,
            memory,
            told,
            given,
            hotplug,
            presence,
            clock,
            gate,
            buses,
            endings,
            vcpus,
            irqchip,
            room,
            giver,
            keep,
            mut steps,
        } = self;
        giver.seal()?;
        let size = shape.size;
        let reporting = shape.reporting;
        let kernel = matches!(fittings.boot, crate::fitting::Boot::Kernel { .. });
        if how == How::Restored && kernel && comeback::resumed(&guest)? {
            arch::tell_module(&vm).context("cannot tell the machine it was moved")?;
        }
        if matches!(wanted, Wanted::Pause) {
            maker.joins.hold();
        }
        // Before the first of them runs, so that the machine has never been
        // without it when the host module is there.
        let ask_again = keep.and_then(|keep| {
            let files: Vec<_> = vcpus.iter().map(AsRawFd::as_raw_fd).collect();
            let one = |device: &_, name, id: usize| {
                crash::keep(device, name, files[id]).map_err(|not| not.to_string())
            };
            let taken = keep.write_down(Path::new(crash::CRASH), files.len(), one);
            (!taken).then_some((keep, files))
        });
        gate.set(wanted);
        let processors = Processors::start(gate, vcpus, buses.clone(), endings)?;
        if let Some((keep, files)) = ask_again {
            processors.ask_to_write_down(keep, files)?;
        }
        steps.mark("started");
        let away = lock(&root).away();
        for (label, rejoin) in away {
            let (root, joins) = (Arc::downgrade(&root), maker.joins.clone());
            std::thread::Builder::new()
                .name(format!("join-{}", label.name))
                .spawn(move || mend(&root, &joins, &label, rejoin.as_ref()))?;
        }
        if how == How::Carried {
            arch::tell(&vm, &hotplug, &fittings.boot, comeback::known(&guest)?)
                .context("cannot tell the machine it was carried on")?;
        }
        // A machine that comes back was told of every device in configured_again.
        if !matches!(how, How::Booted | How::Back) {
            let mut changed: Vec<usize> = lock(&root)
                .stale()
                .into_iter()
                .filter(|(_, label)| label.kind == saved::Kind::Block)
                .map(|(slot, _)| slot)
                .collect();
            // A state that still asked for less memory than it has is asked
            // for what it has: its guest, which read the lower ask, is told.
            if memory.as_ref().is_some_and(|plugged| plugged.take_raised())
                && let Some(slot) = lock(&root).slot_of(saved::Kind::Memory, MEMORY)
            {
                changed.push(slot);
            }
            if !changed.is_empty() {
                let root = root.clone();
                std::thread::Builder::new()
                    .name("virtax-grown".into())
                    .spawn(move || {
                        for _ in 0..5 {
                            for slot in &changed {
                                lock(&root).config_changed(*slot);
                            }
                            std::thread::sleep(std::time::Duration::from_millis(200));
                        }
                    })?;
            }
            let stale = match fittings.boot {
                crate::fitting::Boot::Firmware { .. } => lock(&root)
                    .stale()
                    .into_iter()
                    .filter(|(_, label)| label.kind == saved::Kind::Net)
                    .collect(),
                crate::fitting::Boot::Kernel { .. } => Vec::new(),
            };
            for (slot, label) in stale {
                let Some(net) = machine
                    .nets
                    .iter()
                    .find(|net| net.name.as_str() == label.name)
                else {
                    continue;
                };
                let Some(tap) = fittings.taps.get(&net.name) else {
                    continue;
                };
                let (maker, hotplug, net, tap) =
                    (maker.clone(), hotplug.clone(), net.clone(), tap.clone());
                std::thread::Builder::new()
                    .name("virtax-replug".into())
                    .spawn(move || {
                        if let Err(error) = replace_stale(&maker, &hotplug, slot, &net, &tap) {
                            tracing::error!(net = %net.name, error = format!("{error:#}"), "cannot plug the net in again");
                        }
                    })?;
            }
        }
        steps.mark("told");
        steps.log(how.said());
        Ok(Vm {
            paused_us: std::sync::atomic::AtomicU64::new(0),
            processors,
            root,
            serial,
            clock,
            _buses: buses,
            _routes: routes,
            vm,
            irqchip,
            _assets: assets,
            host,
            shown,
            size,
            room,
            connector,
            maker,
            hotplug,
            presence,
            memory,
            told,
            given,
            kernel,
            reporting,
        })
    }
}

/// A machine built with all but its state, held until it is restored: what a
/// vmm keeps for a machine on its way to it.
pub struct Prepared(Built);

/// Why a prepared machine was not restored.
pub enum NotRestored {
    /// The state is of a machine built otherwise than the one prepared.
    NotAsBuilt(Shape),
    Failed(anyhow::Error),
}

impl Prepared {
    pub fn shape(&self) -> &Shape {
        &self.0.shape
    }

    /// Has the machine end as soon as one of its disks is refused for good.
    pub fn end_when_refused(&self) {
        self.0.maker.joins.end_when_refused();
    }

    /// Sets the prepared machine from `state` and lets it run, or holds it
    /// paused; the machine is told as a resume tells it, and nothing is
    /// fetched, opened or allocated for it.
    pub fn restore(mut self, state: &saved::State, paused: bool) -> Result<Vm, NotRestored> {
        let theirs = Shape::of_state(state).map_err(NotRestored::Failed)?;
        if theirs != self.0.shape {
            return Err(NotRestored::NotAsBuilt(self.0.shape.clone()));
        }
        fits_here(state, self.0.shape.room.cpus).map_err(NotRestored::Failed)?;
        self.0.giver.seal().map_err(NotRestored::Failed)?;
        let how = match &self.0.keep {
            Some(keep) if keep.comes_back() => How::Back,
            _ => How::Restored,
        };
        let joined = match (how, &self.0.keep) {
            // A disk's storage server may come after the machine: it is
            // compared with what is kept of the disk once it is there.
            (How::Back, Some(keep)) => keep
                .devices()
                .map_err(anyhow::Error::from)
                .and_then(|kept| lock(&self.0.root).recall(&kept)),
            _ => lock(&self.0.root).join(),
        };
        if let Err(error) = joined {
            return Err(
                match error.downcast_ref::<virtio::vhost_user::OtherQueues>() {
                    Some(_) => NotRestored::NotAsBuilt(self.0.shape.clone()),
                    None => NotRestored::Failed(error),
                },
            );
        }
        self.0.steps.mark("joined");
        self.0.keep(true).map_err(NotRestored::Failed)?;
        self.0.set(state, how).map_err(NotRestored::Failed)?;
        self.0.keep(false).map_err(NotRestored::Failed)?;
        if let (How::Back, Some(keep)) = (how, &self.0.keep) {
            vcpu::come_back(&mut self.0.vcpus, &self.0.buses, keep).map_err(NotRestored::Failed)?;
            self.0.steps.mark("answered");
        }
        let wanted = match paused {
            true => Wanted::Pause,
            false => Wanted::Run,
        };
        self.0.finish(wanted, how).map_err(NotRestored::Failed)
    }
}

impl Vm {
    pub fn start(setup: Setup<'_>, beginning: Beginning<'_>) -> anyhow::Result<Self> {
        Self::start_as(setup, beginning, Wanted::Run, None, None)
    }

    pub fn start_paused(setup: Setup<'_>, beginning: Beginning<'_>) -> anyhow::Result<Self> {
        Self::start_as(setup, beginning, Wanted::Pause, None, None)
    }

    /// As [`Vm::start`], or held `paused`, with the machine kept in `keep`
    /// while it runs.
    pub fn start_kept(
        setup: Setup<'_>,
        beginning: Beginning<'_>,
        paused: bool,
        keep: Arc<Keep>,
    ) -> anyhow::Result<Self> {
        Self::start_gated(setup, beginning, paused, Some(keep), None)
    }

    /// As [`Vm::start`] or [`Vm::start_paused`], kept in `keep` if one is
    /// given; with a gate the machine is strict: what its nets send waits at
    /// the gate (`crate::hold`).
    pub fn start_gated(
        setup: Setup<'_>,
        beginning: Beginning<'_>,
        paused: bool,
        keep: Option<Arc<Keep>>,
        gate: Option<Arc<crate::hold::Gate>>,
    ) -> anyhow::Result<Self> {
        let wanted = match paused {
            true => Wanted::Pause,
            false => Wanted::Run,
        };
        Self::start_as(setup, beginning, wanted, keep, gate)
    }

    fn start_as(
        setup: Setup<'_>,
        beginning: Beginning<'_>,
        wanted: Wanted,
        keep: Option<Arc<Keep>>,
        gate: Option<Arc<crate::hold::Gate>>,
    ) -> anyhow::Result<Self> {
        match beginning {
            Beginning::Boot => {
                let shape = Shape::of_machine(setup.machine)?;
                let mut built = Built::make(setup, shape, false, keep, gate)?;
                comeback::booted(&built.guest)?;
                let entry = arch::boot(
                    &built.guest,
                    built.shape.size,
                    built.shape.cpus()?,
                    built.room,
                    &built.fittings.boot,
                    built.machine.id.as_str(),
                    &built.irqchip,
                )?;
                for (id, vcpu) in built.vcpus.iter().enumerate() {
                    arch::processor(&built.kvm, vcpu, u8::try_from(id)?, built.room.cpus, entry)?;
                }
                built.keep(true)?;
                built.keep(false)?;
                built.steps.mark("set");
                built.finish(wanted, How::Booted)
            }
            Beginning::Carry(state) => {
                let shape = Shape::of_state(state)?;
                fits(state, shape.room.cpus, setup.memory)?;
                let mut built = Built::make(setup, shape, false, keep, gate)?;
                comeback::carried(&built.guest)?;
                built.keep(true)?;
                built.set(state, How::Carried)?;
                built.keep(false)?;
                built.finish(wanted, How::Carried)
            }
        }
    }

    /// Builds a machine of `shape` with all but its state, to be restored
    /// from a state of a machine built the same.
    pub fn prepare(setup: Setup<'_>, shape: Shape) -> anyhow::Result<Prepared> {
        Self::prepare_gated(setup, shape, None, None)
    }

    /// As [`Vm::prepare`], for a machine that is kept in `keep` while it
    /// runs, or comes back from there.
    pub fn prepare_kept(
        setup: Setup<'_>,
        shape: Shape,
        keep: Arc<Keep>,
    ) -> anyhow::Result<Prepared> {
        Self::prepare_gated(setup, shape, Some(keep), None)
    }

    /// As [`Vm::prepare`], kept in `keep` if one is given; with a gate the
    /// machine is strict.
    pub fn prepare_gated(
        setup: Setup<'_>,
        shape: Shape,
        keep: Option<Arc<Keep>>,
        gate: Option<Arc<crate::hold::Gate>>,
    ) -> anyhow::Result<Prepared> {
        anyhow::ensure!(
            setup.memory.keeps_contents(),
            "a machine is restored only into memory that holds what was written into it, and plain memory starts empty"
        );
        let mut built = Built::make(setup, shape, true, keep, gate)?;
        built.steps.log("prepared");
        built.steps = Steps::new();
        Ok(Prepared(built))
    }

    /// What this machine is built as: what a machine prepared to be restored
    /// from its state must be built as.
    /// What the machine's processors show it, kept from where it started.
    pub fn shown(&self) -> &arch::Shown {
        &self.shown
    }

    pub fn shape(&self) -> Shape {
        Shape {
            size: self.size,
            queues: self.maker.cpus,
            room: self.room,
            present: self.processors.present(),
            reporting: self.reporting,
            blocks: lock(&self.root)
                .queues_of(saved::Kind::Block)
                .into_iter()
                .map(|(name, queues)| (name, u16::try_from(queues).unwrap_or(u16::MAX)))
                .collect(),
        }
    }

    pub fn size(&self) -> Size {
        Size {
            cpus: u32::try_from(self.presence.count()).unwrap_or(u32::MAX),
            memory: self.size + self.memory.as_ref().map_or(0, |plugged| plugged.plugged()),
        }
    }

    pub fn reach(&self) -> Size {
        Size {
            cpus: u32::from(self.room.cpus),
            memory: self.size + self.room.memory,
        }
    }

    pub fn given_back(&self) -> u64 {
        self.given.bytes()
    }

    pub fn press_power(&self) -> std::io::Result<()> {
        self.hotplug.raise(hotplug::Event::Power)
    }

    pub fn told(&self) -> tokio::sync::watch::Receiver<u64> {
        self.told.clone()
    }

    pub fn resize_processors(&self, cpus: u8) -> std::io::Result<()> {
        let present = self.processors.present();
        let mut count = present.iter().filter(|present| **present).count();
        let wanted = usize::from(cpus);
        if wanted > count {
            for id in (0..present.len()).filter(|id| !present[*id]) {
                if count == wanted {
                    break;
                }
                self.presence.add(id)?;
                count += 1;
            }
        } else {
            for id in (1..present.len()).rev().filter(|id| present[*id]) {
                if count <= wanted.max(1) {
                    break;
                }
                match self.presence.remove(id, EJECT_PATIENCE)? {
                    Removed::ByTheMachine => count -= 1,
                    Removed::Kept => {
                        tracing::warn!(
                            processor = id,
                            "the machine did not give up the processor in time; it keeps it"
                        );
                        break;
                    }
                }
            }
            self.processors.kick();
        }
        Ok(())
    }

    /// The memory the machine was asked to have last. It has another size for
    /// as long as it did not follow, and may still do so.
    pub fn memory_asked(&self) -> u64 {
        let more = self.memory.as_ref();
        self.size + more.map_or(0, |plugged| plugged.requested())
    }

    pub fn resize_memory(&self, memory: u64) -> Result<(), Unresizable> {
        let plugged = self.memory.as_ref().ok_or(Unresizable::NoRoom)?;
        plugged.request((memory.saturating_sub(self.size) / BLOCK * BLOCK).min(plugged.size()));
        self.memory_config_changed();
        plugged.settle(EJECT_PATIENCE);
        if plugged.keep_what_is_plugged() {
            tracing::info!(
                asked = memory,
                has = self.size + plugged.plugged(),
                "the machine's guest did not give up all the memory asked within the wait: it keeps what it holds"
            );
            self.memory_config_changed();
        }
        Ok(())
    }

    /// Tells the machine that its memory device's sizes changed.
    fn memory_config_changed(&self) {
        let mut root = lock(&self.root);
        if let Some(slot) = root.slot_of(saved::Kind::Memory, MEMORY) {
            root.config_changed(slot);
        }
    }

    pub fn plug_block(
        &self,
        block: &Block,
        file: Option<&HostFile>,
        storage: &Storage,
    ) -> anyhow::Result<()> {
        let (label, device) = self.maker.block(block, file, storage, None, None)?;
        let slot = self.maker.add(label, device)?;
        self.hotplug.plugged(slot)?;
        Ok(())
    }

    pub fn plug_net(&self, net: &Net, tap: &Tap) -> anyhow::Result<()> {
        let (label, device) = self.maker.net(net, tap)?;
        let slot = self.maker.add(label, device)?;
        self.hotplug.plugged(slot)?;
        Ok(())
    }

    /// Whether a device may be plugged into or taken from this machine while
    /// it runs: always on x86-64; on arm64 only while its guest module says,
    /// now, that it takes the slots' changes.
    pub fn plugs(&self) -> bool {
        arch::PLUGS || comeback::knows(&self.maker.guest, comeback::KNOWS_SLOTS).unwrap_or(false)
    }

    /// Has `late` told of each device the machine lets go of after its unplug
    /// was answered Kept: that unplug is done then.
    pub fn on_let_go_late(&self, late: hotplug::LetGoLate) {
        self.hotplug.on_let_go_late(late);
    }

    pub fn unplug(&self, kind: saved::Kind, name: &str) -> Result<Ejected, Unplugging> {
        let slot = lock(&self.maker.root)
            .slot_of(kind, name)
            .ok_or_else(|| Unplugging::Missing(name.to_owned()))?;
        Ok(self
            .hotplug
            .eject(slot, hotplug::patience(EJECT_PATIENCE))?)
    }

    pub fn pause(&self) {
        let started = std::time::Instant::now();
        self.maker.joins.hold();
        self.processors.pause();
        self.paused_us.store(
            u64::try_from(started.elapsed().as_micros()).unwrap_or(u64::MAX),
            std::sync::atomic::Ordering::Relaxed,
        );
    }

    /// Lets the machine's processors run only `share` of the time; 1 lets
    /// them run freely again.
    pub fn throttle(&self, share: f64) {
        self.processors.throttle(share);
    }

    /// Lets a paused machine's processors run again, once each block whose
    /// link went down meanwhile is joined again; the names of those that
    /// cannot be had back, and the machine stays paused.
    pub fn resume(&self) -> Result<(), Vec<String>> {
        self.resume_as(true)
    }

    /// As [`Vm::resume`], for a machine that stood still only for the
    /// instant of a save: it is not told that it was resumed, because no
    /// time is missing for it that it would have to make up for.
    pub fn go_on(&self) -> Result<(), Vec<String>> {
        self.resume_as(false)
    }

    fn resume_as(&self, told: bool) -> Result<(), Vec<String>> {
        self.maker.joins.let_go();
        let lost = {
            let mut root = lock(&self.root);
            // Its disks come first: no net goes on for a machine that must
            // not run here.
            if self.maker.joins.came_back() {
                root.repair_lost();
                if self.maker.joins.ends(&mut root) {
                    return Err(root.lost());
                }
            }
            root.thaw();
            root.repair_lost();
            root.lost()
        };
        if !lost.is_empty() {
            self.maker.joins.hold();
            return Err(lost);
        }
        if told
            && self.kernel
            && let Err(error) = self.tell_resumed()
        {
            tracing::warn!("the machine is resumed without its clock put right: {error:#}");
        }
        self.processors.resume();
        Ok(())
    }

    /// Has the machine end as soon as one of its disks is refused for good.
    pub fn end_when_refused(&self) {
        self.maker.joins.end_when_refused();
    }

    /// Why one of its disks is not this server's any more, if one is so.
    pub fn refused(&self) -> Option<String> {
        lock(&self.root).refused()
    }

    /// The blocks whose link went down and that could not be had back.
    pub fn lost(&self) -> Vec<String> {
        lock(&self.root).lost()
    }

    /// The devices the machine left needing a reset, each by its kind and
    /// name: it runs on without them until it resets them.
    pub fn reset(&self) -> Vec<String> {
        lock(&self.root).reset()
    }

    fn tell_resumed(&self) -> anyhow::Result<()> {
        if comeback::resumed(&self.maker.guest)? {
            arch::tell_module(&self.vm).context("cannot tell the machine it was resumed")?;
        }
        Ok(())
    }

    pub fn save(&self) -> anyhow::Result<saved::State> {
        self.save_timed().map(|(state, _)| state)
    }

    /// Takes the machine's state as [`Vm::save`] does, and says what each
    /// step took: the pause before it, each device, each processor, the
    /// interrupt controllers.
    pub fn save_timed(&self) -> anyhow::Result<(saved::State, Taken)> {
        let mut steps: Taken = vec![(
            String::from("pause"),
            u128::from(self.paused_us.load(std::sync::atomic::Ordering::Relaxed)),
        )];
        let (devices, pci_address, owed) = {
            let mut root = lock(&self.root);
            (root.save_timed(&mut steps)?, root.address(), root.owed())
        };
        let present = self.processors.present();
        let started = std::time::Instant::now();
        let mut processors = Vec::new();
        for (id, vcpu) in self
            .processors
            .vcpus()
            .iter()
            .enumerate()
            .filter(|(id, _)| present.get(*id).copied().unwrap_or(false))
        {
            let reading = std::time::Instant::now();
            processors.push(
                arch::save_processor(&lock(vcpu), &self.host)
                    .with_context(|| format!("cannot save processor {id}"))?,
            );
            steps.push((format!("cpu{id}"), reading.elapsed().as_micros()));
        }
        steps.push((String::from("processors"), started.elapsed().as_micros()));
        let started = std::time::Instant::now();
        let chips = arch::save_chips(&self.vm, &self.irqchip)?;
        steps.push((String::from("chips"), started.elapsed().as_micros()));
        let state = saved::State {
            architecture: arch::ARCHITECTURE.into(),
            cpus: u32::try_from(processors.len())?,
            memory: self.size,
            present: present
                .iter()
                .enumerate()
                .filter(|(_, present)| **present)
                .map(|(id, _)| u32::try_from(id))
                .collect::<Result<_, _>>()?,
            queues: u32::from(self.maker.cpus),
            possible: u32::from(self.room.cpus),
            growth: self.room.memory,
            processors,
            chips: Some(chips),
            legacy: Some(saved::Legacy {
                serial: Some(lock(&self.serial).save()),
                clock_index: u32::from(lock(&self.clock).index()),
                pci_address,
            }),
            devices,
            assets: String::new(),
            owed,
        };
        Ok((state, steps))
    }

    pub fn connector(&self) -> virtio::vsock::Connector {
        self.connector.clone()
    }

    pub fn type_in(&self, bytes: &[u8]) -> usize {
        lock(&self.serial).type_in(bytes)
    }
}

#[cfg(test)]
mod reached {
    use super::*;

    fn state(processors: usize, present: &[u32], possible: u32, growth: u64) -> saved::State {
        saved::State {
            processors: vec![saved::Processor::default(); processors],
            present: present.to_vec(),
            possible,
            growth,
            ..Default::default()
        }
    }

    #[test]
    fn an_old_state_reaches_only_what_it_had() {
        assert_eq!(
            reached(&state(1, &[], 0, 0)).unwrap(),
            Room { cpus: 1, memory: 0 }
        );
        assert_eq!(
            reached(&state(2, &[0, 3], 0, 0)).unwrap(),
            Room { cpus: 4, memory: 0 }
        );
    }

    #[test]
    fn a_new_state_reaches_what_its_machine_could() {
        assert_eq!(
            reached(&state(1, &[0], 4, 3 << 30)).unwrap(),
            Room {
                cpus: 4,
                memory: 3 << 30
            }
        );
    }
}

#[cfg(test)]
mod untouched_tests;

#[cfg(test)]
mod away_tests;

#[cfg(test)]
mod mend_tests;

#[cfg(test)]
mod refused_tests;
