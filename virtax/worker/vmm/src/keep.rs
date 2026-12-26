//! What a vmm writes beside a machine while it runs, so that a new vmm goes
//! on with the machine when this one ended without a save: by a kill, or with
//! the host's kernel.
//!
//! A machine's kept directory holds, each a record of its own (`record.rs`,
//! its body a message of `kept.proto`):
//!
//! - `order`: what the machine was started with, as a prepare takes it;
//! - `devices`: each PCI device, and the slots the machine owes an eject;
//! - `serial`: the serial port with its unread input;
//! - `hotplug`: the slots and events the machine has not read yet;
//! - `processors`: which processors the machine has, and what it is asked;
//! - `plugged`: the memory it grew into, with the last request for it;
//! - `access`: words that are whole with every write (`access.rs`): the
//!   processors' accesses, the PCI address, the clock's index, vsock's next
//!   port, and how the machine ended;
//! - `sent`: how far each net has sent whose frames the vmm sends itself
//!   (`sent.rs`); there only for a machine with such a net;
//! - `memory`: the machine's memory, unless it is the host module's.
//!
//! Each is written where the state changes, under the lock it changes under,
//! before the machine sees the change: before its access returns, before it
//! is answered through a queue, before it is interrupted. Nothing is stopped
//! for it. Not written, since it is had elsewhere:
//!
//! - where each queue stands: the used index in the machine's memory says it,
//!   and for a disk the storage server's table of requests in flight, of
//!   which it is written where it is;
//! - interrupts that were raised and not delivered, also those a mask held
//!   back: each queue's and each configuration's is raised at a comeback;
//! - connections through vsock: they end with the vmm, and the machine is
//!   told so, as after a move;
//! - how much memory the machine gave back: a count that is only shown.
//!
//! What KVM holds of it is not the vmm's to write: in a crash of the host's
//! kernel the host module does (`crash.rs`), after the end of the vmm alone
//! it can be asked of KVM.

pub mod access;
pub mod assets;
pub mod crash;
mod held;
#[cfg(test)]
pub use held::forget;
pub use held::{NotHeld, own};
pub mod plugged;
pub mod record;
pub mod sent;

use std::collections::BTreeMap;
use std::fs::File;
use std::path::{Path, PathBuf};
use std::sync::atomic::Ordering;
use std::sync::{Arc, Mutex, OnceLock};

use anyhow::Context;
use prost::Message;
use sha2::{Digest, Sha256};
use virtax_machine::{Blocks, VolumeName};

use crate::proto::kept::Exit;
use crate::proto::{self, kept, saved};
use crate::vm::Ending;
use crate::vm::bus::lock;
use crate::vm::processors::PRESENT;
use crate::vm::virtio::started;
use access::{Again, Answers, Numbers, Word};
use record::{Record, Unreadable};

const ORDER: &str = "order";
const ACCESS: &str = "access";
const PLUGGED: &str = "plugged";
const SENT: &str = "sent";
/// The machine's memory, when it is not the host module's.
pub const MEMORY: &str = "memory";

/// The most processors a machine has.
const PROCESSORS: usize = 255;

/// What a machine that is new here leaves free of the file system it is kept
/// on. After a crash the storage server and whoever brings the machines back
/// have to write there before any of them goes on: where nothing is free, all
/// are lost.
pub const STAYS_FREE: u64 = 64 << 20;

const LARGE: usize = 512 << 10;
const SMALL: usize = 32 << 10;

/// The bytes of a memory device's configuration that say how much is plugged
/// and how much is asked for.
const PLUGGED_SIZE: std::ops::Range<usize> = 40..48;
const REQUESTED_SIZE: std::ops::Range<usize> = 48..56;

/// The parts of a machine's state that a processor's access changes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Part {
    Devices,
    Serial,
    Hotplug,
    Processors,
}

impl Part {
    const ALL: [Self; 4] = [Self::Devices, Self::Serial, Self::Hotplug, Self::Processors];

    fn file(self) -> &'static str {
        match self {
            Self::Devices => "devices",
            Self::Serial => "serial",
            Self::Hotplug => "hotplug",
            Self::Processors => "processors",
        }
    }

    /// The field of the part's message that holds the accesses.
    fn answered(self) -> u32 {
        match self {
            Self::Devices => 3,
            Self::Serial | Self::Processors => 2,
            Self::Hotplug => 4,
        }
    }
}

/// Why a machine cannot go on from what is kept of it.
#[derive(Debug, thiserror::Error)]
pub enum Refused {
    #[error("no machine is kept in {0}")]
    Nothing(PathBuf),
    #[error("the machine was still being started")]
    Starting,
    #[error("the machine had ended itself: {0:?}")]
    Ended(Ending),
    #[error("the machine is not protected: {}", .0.join("; "))]
    NotProtected(Vec<String>),
    #[error("{file} cannot be read: {why}")]
    Unreadable { file: &'static str, why: String },
    #[error("{0} cannot be held: {1}")]
    Held(PathBuf, String),
    #[error("the machine went on, or began to, after it was read")]
    RanOn,
    #[error("what is said of its processors cannot be so: {0}")]
    NotItsExits(String),
}

/// What ended the vmm before.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum After {
    /// The vmm alone: the host's kernel, its page cache and its files are as
    /// they were.
    Vmm,
    /// The host's kernel.
    Panic,
}

/// A machine as its vmm left it.
#[derive(Debug, Clone)]
pub struct Kept {
    /// What a new vmm is asked to prepare: the machine, its fittings, and the
    /// shape it had when its vmm ended.
    pub prepare: proto::PrepareRequest,
    /// The machine's state without its processors and interrupt controllers,
    /// and with no queue's position: what KVM held is not the vmm's to keep.
    pub state: saved::State,
    /// Whether an order held the machine: it comes back held.
    pub paused: bool,
    /// Whether its state was handed out while it was held, so that it may run
    /// somewhere else: the new vmm has nothing of it move until an order lets
    /// it run.
    pub handed_out: bool,
    pub backing: kept::Backing,
    /// What the host module's record of a crash calls it; 0 when nothing of
    /// it is in there.
    pub crash: u64,
    /// What was read, as a number that goes with the exits to the vmm that
    /// takes the machine up: whatever is written since makes it another one.
    pub run: u64,
    /// The read-only files it was shown or started from, with their hashes.
    pub assets: Vec<kept::Asset>,
}

fn read<M: Message + Default>(directory: &Path, file: &'static str) -> Result<M, Refused> {
    read_as(directory, file, &mut Sha256::new())
}

/// The same, with the record that was read counted among `all`.
fn read_as<M: Message + Default>(
    directory: &Path,
    file: &'static str,
    all: &mut Sha256,
) -> Result<M, Refused> {
    let refused = |why: String| Refused::Unreadable { file, why };
    let (number, body) = record::newest(&directory.join(file))
        .map_err(|error| refused(error.to_string()))?
        .ok_or_else(|| refused(String::from("it holds no whole record")))?;
    all.update(number.to_le_bytes());
    all.update((body.len() as u64).to_le_bytes());
    all.update(&body);
    M::decode(&body[..]).map_err(|error| refused(error.to_string()))
}

/// The first bytes of `all` as a number that is not 0.
fn short(all: Sha256) -> u64 {
    let mut first = [0; 8];
    first.copy_from_slice(&all.finalize()[..8]);
    u64::from_le_bytes(first).max(1)
}

fn numbers(directory: &Path) -> Result<Numbers, Refused> {
    Numbers::open(&directory.join(ACCESS)).map_err(|error| Refused::Unreadable {
        file: ACCESS,
        why: error.to_string(),
    })
}

fn order(directory: &Path) -> Result<kept::Order, Refused> {
    order_as(directory, &mut Sha256::new())
}

fn order_as(directory: &Path, all: &mut Sha256) -> Result<kept::Order, Refused> {
    if !directory.join(ORDER).exists() {
        return Err(Refused::Nothing(directory.to_owned()));
    }
    read_as(directory, ORDER, all)
}

fn ended(word: u32) -> Option<Ending> {
    match word {
        0 => None,
        1 => Some(Ending::PowerOff),
        2 => Some(Ending::Reset),
        4 => Some(Ending::NotServed(String::from("its vmm had said why"))),
        _ => Some(Ending::Crash(String::from("its vmm had said why"))),
    }
}

/// Whether the host module writes all of its processors down as the host's
/// kernel ends. A name is there only once all of them are taken.
fn all_written(order: &kept::Order) -> bool {
    order.crash != 0 && order.written >= order.processors
}

/// Has `when` say since when something `is` so; 0 while it is not.
pub fn since(is: bool, when: &mut u64) {
    *when = match (is, *when) {
        (false, _) => 0,
        (true, 0) => std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_or(1, |now| u64::try_from(now.as_millis()).unwrap_or(u64::MAX)),
        (true, when) => when,
    };
}

/// The blocks that are files here.
fn file_blocks(order: &kept::Order) -> &[proto::File] {
    let prepare = order.prepare.as_ref();
    let fittings = prepare.and_then(|prepare| prepare.fittings.as_ref());
    fittings.map_or(&[], |fittings| &fittings.files)
}

/// Why a crash of the host's kernel would lose what the machine wrote last:
/// blocks that are files here, whose writes wait in the page cache. The
/// order names one before the machine has it.
fn own_files(order: &kept::Order) -> impl Iterator<Item = String> {
    file_blocks(order).iter().map(|file| {
        format!(
            "its block {} is a file its vmm writes by itself",
            file.block
        )
    })
}

/// The disks of a storage server that a driver has started, and of which
/// nothing says what they have in flight. One that no driver has started has
/// nothing there, and one that lacks its table says so itself.
fn unsaid(order: &kept::Order, devices: &kept::Devices) -> impl Iterator<Item = String> {
    let served = devices.devices.iter().filter(|device| {
        let of_file = file_blocks(order)
            .iter()
            .any(|file| file.block == device.name);
        device.kind() == saved::Kind::Block && !of_file && started(device)
    });
    let unsaid = served.filter(|device| {
        let mut disks = devices.disks.iter();
        let disk = disks.find(|disk| disk.slot == device.slot);
        disk.is_none_or(|disk| disk.table.is_none() && disk.lack.is_empty() && !disk.spent)
    });
    unsaid.map(|device| {
        format!(
            "block {}: nothing says which of its requests are in flight",
            device.name
        )
    })
}

/// Why the machine could not go on in a new vmm, by what is written of it.
fn lacks(order: &kept::Order, devices: &kept::Devices, after: After) -> Vec<String> {
    let known = order
        .unprotected
        .iter()
        .filter(|unprotected| after == After::Panic || !unprotected.by_panic)
        .map(|unprotected| &unprotected.why);
    let disks = devices.disks.iter().map(|disk| &disk.lack);
    let tables = devices.disks.iter().filter_map(|disk| {
        let (table, slot) = (disk.table.as_ref()?, disk.slot);
        let device = devices.devices.iter().find(|device| device.slot == slot);
        let name = device.map_or("", |device| &device.name);
        let why = table_is_there(table).err().filter(|_| !disk.spent)?;
        Some(format!("block {name}: {why}"))
    });
    let mut why: Vec<String> = known
        .chain(disks.filter(|lack| !lack.is_empty()))
        .cloned()
        .chain(tables)
        .chain(unsaid(order, devices))
        .chain(own_files(order).filter(|_| after == After::Panic))
        .collect();
    // Nothing was asked yet, or it was a vmm that does not ask.
    let said = why.iter().any(|why| why.starts_with(NOT_WRITTEN));
    if after == After::Panic && !all_written(order) && !said {
        why.push(NOT_WRITTEN.to_owned());
    }
    why
}

/// Whether the storage server's table of a disk's requests is the one that
/// was written down.
fn table_is_there(table: &kept::Table) -> Result<(), String> {
    use std::os::unix::fs::MetadataExt;
    let is = std::fs::metadata(&table.file)
        .map_err(|error| format!("its table of requests {}: {error}", table.file))?;
    match (is.ino(), is.len()) == (table.inode, table.bytes) {
        true => Ok(()),
        false => Err(format!(
            "{} is not its table of requests any more",
            table.file
        )),
    }
}

/// What is kept of a machine that may go on.
struct Standing {
    order: kept::Order,
    numbers: Numbers,
    devices: kept::Devices,
    serial: kept::SerialPort,
    processors: kept::Processors,
    plugged: Option<kept::PluggedMemory>,
    run: u64,
}

/// Reads what is kept in `directory`, and refuses a machine that may not go
/// on, or not as it was: it is asked by who reads the machine and, once no
/// other vmm can change the answer, by the vmm that takes it up. All that a
/// comeback opens is opened here, by what the machine has. Its assets are
/// read only `with_assets`: that takes longest, and a vmm checks the one it
/// opens.
fn standing(directory: &Path, after: After, with_assets: bool) -> Result<Standing, Refused> {
    let mut all = Sha256::new();
    let order = order_as(directory, &mut all)?;
    match order.phase() {
        kept::Phase::Starting => return Err(Refused::Starting),
        kept::Phase::Running | kept::Phase::Paused | kept::Phase::HandedOut => {}
    }
    let numbers = numbers(directory)?;
    if let Some(ending) = ended(numbers.word(Word::Ended).load(Ordering::Acquire)) {
        return Err(Refused::Ended(ending));
    }
    let port = numbers.word(Word::VsockPort).load(Ordering::Acquire);
    all.update(port.to_le_bytes());
    let devices: kept::Devices = read_as(directory, Part::Devices.file(), &mut all)?;
    let _: kept::Hotplug = read_as(directory, Part::Hotplug.file(), &mut all)?;
    let grows = |device: &saved::Device| device.kind() == saved::Kind::Memory;
    let plugged = match devices.devices.iter().any(grows) {
        true => Some(read_as(directory, PLUGGED, &mut all)?),
        false => None,
    };
    let refused = |file, why: String| Refused::Unreadable { file, why };
    if order.sent {
        sent::All::open(&directory.join(SENT)).map_err(|why| refused(SENT, why.to_string()))?;
    }
    if order.backing() == kept::Backing::File {
        let built = order.prepare.as_ref().and_then(|it| it.built.as_ref());
        let bytes = built.map_or(0, |built| built.memory + built.room_memory);
        let is = std::fs::metadata(directory.join(MEMORY))
            .map_err(|error| refused(MEMORY, error.to_string()))?;
        if is.len() != bytes {
            let why = format!("it has {} bytes, and the machine {bytes}", is.len());
            return Err(refused(MEMORY, why));
        }
    }
    let (serial, processors) = (
        read_as(directory, Part::Serial.file(), &mut all)?,
        read_as(directory, Part::Processors.file(), &mut all)?,
    );
    let assets = order.assets.iter().filter(|_| with_assets);
    let mut why = lacks(&order, &devices, after);
    why.extend(assets.filter_map(|asset| assets::check(asset).err()));
    if !why.is_empty() {
        return Err(Refused::NotProtected(why));
    }
    Ok(Standing {
        order,
        numbers,
        devices,
        serial,
        processors,
        plugged,
        run: short(all),
    })
}

/// Whether the machine kept in `directory` could go on in a new vmm, should
/// the host's kernel end now. Its vmm may run and write meanwhile: it is
/// read as after a crash, and nothing is changed.
pub fn protection(directory: &Path) -> Result<kept::Protection, Refused> {
    let mut read = load(directory, After::Panic);
    // A record that is written while it is read is not whole here.
    for _ in 0..3 {
        if matches!(read, Err(Refused::Unreadable { .. })) {
            read = load(directory, After::Panic);
        }
    }
    let lacks = match read {
        Ok(_) => Vec::new(),
        Err(Refused::NotProtected(why)) => why,
        Err(nothing @ Refused::Nothing(_)) => return Err(nothing),
        Err(other) => vec![other.to_string()],
    };
    let Ok(order) = order(directory) else {
        return Ok(kept::Protection {
            lacks,
            ..Default::default()
        });
    };
    let disks: Result<kept::Devices, _> = self::read(directory, Part::Devices.file());
    let records = Part::ALL
        .map(Part::file)
        .into_iter()
        .chain([ORDER, PLUGGED]);
    let fit = records.filter_map(|file| record::fits_since(&directory.join(file)).ok());
    let since = match lacks.is_empty() {
        true => fit
            .chain([order.since, disks.map_or(0, |disks| disks.since)])
            .max()
            .unwrap_or(0),
        false => 0,
    };
    Ok(kept::Protection {
        lacks,
        processors: order.processors,
        written: order.written,
        started: order.started,
        since,
        ended: String::new(),
    })
}

/// Leaves only the blocks, nets and fittings in the order that the machine has
/// a device for. The order is written before a device is put in the machine
/// and after it is taken out: what the machine has is what its devices say.
fn only_what_it_has(prepare: &mut proto::PrepareRequest, devices: &[saved::Device]) {
    let has = |kind, name: &str| {
        let mut devices = devices.iter();
        devices.any(|device| device.kind() == kind && device.name == name)
    };
    if let Some(machine) = &mut prepare.machine {
        machine
            .blocks
            .retain(|block| has(saved::Kind::Block, &block.name));
        machine.nets.retain(|net| has(saved::Kind::Net, &net.name));
    }
    if let Some(fittings) = &mut prepare.fittings {
        fittings.taps.retain(|tap| has(saved::Kind::Net, &tap.net));
        fittings
            .files
            .retain(|file| has(saved::Kind::Block, &file.block));
    }
}

/// The taps of the machine kept in `directory` that this order is of, for who
/// brings them back before the machine is read.
pub fn taps(order: kept::Order, directory: &Path) -> Result<Vec<String>, Refused> {
    let devices: kept::Devices = read(directory, Part::Devices.file())?;
    let mut prepare = order.prepare.unwrap_or_default();
    only_what_it_has(&mut prepare, &devices.devices);
    let taps = prepare.fittings.unwrap_or_default().taps;
    Ok(taps.into_iter().map(|tap| tap.tap).collect())
}

/// Reads the machine kept in `directory`, which must not run in any vmm.
pub fn load(directory: &Path, after: After) -> Result<Kept, Refused> {
    let Standing {
        order,
        numbers,
        devices,
        serial,
        processors,
        plugged,
        run,
    } = standing(directory, after, true)?;
    let word = |word| numbers.word(word).load(Ordering::Acquire);
    let handed_out = order.phase() == kept::Phase::HandedOut;
    let paused = handed_out || order.phase() == kept::Phase::Paused;
    let backing = order.backing();
    let crash = order.crash;
    let mut prepare = order.prepare.unwrap_or_default();
    let mut built = prepare.built.take().unwrap_or_default();

    let mut devices = kept::Devices {
        answered: Vec::new(),
        ..devices
    };
    for device in &mut devices.devices {
        match device.kind() {
            saved::Kind::Vsock => device.next_port = word(Word::VsockPort),
            saved::Kind::Memory => {
                if let Some(plugged) = plugged.as_ref().and_then(|kept| kept.plugged.clone()) {
                    let blocks: u64 = plugged
                        .blocks
                        .iter()
                        .map(|byte| u64::from(byte.count_ones()))
                        .sum();
                    let size = blocks * crate::vm::virtio::mem::BLOCK;
                    for (at, value) in [(PLUGGED_SIZE, size), (REQUESTED_SIZE, plugged.requested)] {
                        if let Some(bytes) = device.device_config.get_mut(at) {
                            bytes.copy_from_slice(&value.to_le_bytes());
                        }
                    }
                    device.plugged = Some(plugged);
                }
            }
            _ => {}
        }
    }
    let present: Vec<u32> = (0u32..)
        .zip(&processors.flags)
        .filter(|(_, flags)| *flags & PRESENT != 0)
        .map(|(id, _)| id)
        .collect();
    let state = saved::State {
        architecture: crate::vm::arch::ARCHITECTURE.into(),
        cpus: u32::try_from(present.len()).unwrap_or(u32::MAX),
        memory: built.memory,
        processors: Vec::new(),
        chips: None,
        legacy: Some(saved::Legacy {
            serial: serial.serial,
            clock_index: word(Word::ClockIndex),
            pci_address: word(Word::PciAddress),
        }),
        devices: devices.devices,
        present: present.clone(),
        queues: built.queues,
        possible: built.room_cpus,
        growth: built.room_memory,
        assets: built.assets.clone().unwrap_or_default(),
        owed: devices.owed,
    };
    only_what_it_has(&mut prepare, &state.devices);
    built.present = present;
    built.reporting = state
        .devices
        .iter()
        .any(|device| device.kind() == saved::Kind::Balloon && device.name == "balloon");
    built.blocks = state
        .devices
        .iter()
        .filter(|device| device.kind() == saved::Kind::Block)
        .map(|device| proto::BlockQueues {
            name: device.name.clone(),
            queues: device.transport.as_ref().map_or(0, |transport| {
                u32::try_from(transport.queues.len()).unwrap_or(u32::MAX)
            }),
        })
        .collect();
    built.blocks.sort_by(|one, other| one.name.cmp(&other.name));
    prepare.built = Some(built);
    Ok(Kept {
        prepare,
        state,
        paused,
        handed_out,
        backing,
        crash,
        run,
        assets: order.assets,
    })
}

/// A word of the file `access`, for the device whose state it is.
pub struct KeptWord(Arc<Numbers>, Word);

impl KeptWord {
    pub fn set(&self, value: u32) {
        self.0.word(self.1).store(value, Ordering::Release);
    }
}

struct Ordered {
    record: Record,
    order: kept::Order,
}

/// What a machine had when its last run in this vmm ended.
#[derive(Debug, Clone, Default)]
pub struct Had {
    /// Its disks by their volumes, each with the table of its requests in
    /// flight. These are void since, and only the machine's vmm knows that:
    /// the storage server hears it when the table comes back with none in it.
    pub disks: BTreeMap<VolumeName, (saved::Device, kept::Disk)>,
    /// Whether it starts again of its own, with no worker that could be told
    /// that its storage server is not there.
    pub restarts: bool,
}

/// What this vmm keeps of the machine it runs.
pub struct Keep {
    directory: PathBuf,
    numbers: Arc<Numbers>,
    order: Mutex<Ordered>,
    memory: Option<Arc<File>>,
    /// How its processors left KVM last, for a machine that comes back, and
    /// when the vmm before had it ready to run.
    back: Option<(Vec<kept::Exit>, u64)>,
    /// Open while the host module writes the processors down in a crash.
    crash: Mutex<Option<File>>,
    sent: Mutex<Option<sent::All>>,
    had: OnceLock<Had>,
    /// The files this vmm writes the machine in.
    files: Mutex<BTreeMap<&'static str, Id>>,
    /// No other vmm keeps a machine in the directory meanwhile.
    owned: Arc<File>,
}

/// The bytes that are free on the file system of `at`.
fn free(at: &Path) -> std::io::Result<u64> {
    let at = std::ffi::CString::new(at.as_os_str().as_encoded_bytes())?;
    // SAFETY: an all-zero statvfs is a valid value for the kernel to fill in.
    let mut seen: libc::statvfs = unsafe { std::mem::zeroed() };
    // SAFETY: the string ends with a zero, and both live through the call.
    if unsafe { libc::statvfs(at.as_ptr(), &raw mut seen) } != 0 {
        return Err(std::io::Error::last_os_error());
    }
    Ok(seen.f_bavail.saturating_mul(seen.f_frsize))
}

fn is_room(left: u64, takes: u64) -> bool {
    left.checked_sub(takes)
        .is_some_and(|rest| rest >= STAYS_FREE)
}

/// Whether a machine may take `takes` bytes more for `what` where the file
/// `at` is to be.
fn room(at: &Path, takes: u64, what: &str) -> anyhow::Result<()> {
    let left = free(at.parent().unwrap_or(at))?;
    anyhow::ensure!(
        is_room(left, takes),
        "no room in what is kept for {what}: {left} bytes are left, it takes {takes}, and {STAYS_FREE} have to stay free",
    );
    Ok(())
}

/// A file, whatever its name is: its file system and its inode.
type Id = (u64, u64);

/// Which file has the name `file` in `directory`.
fn id(directory: &Path, file: &str) -> std::io::Result<Id> {
    use std::os::unix::fs::MetadataExt;
    let is = std::fs::metadata(directory.join(file))?;
    Ok((is.dev(), is.ino()))
}

/// The files every kept machine has in `directory`, and its `memory`.
fn files(directory: &Path, memory: bool) -> std::io::Result<Mutex<BTreeMap<&'static str, Id>>> {
    let parts = Part::ALL.into_iter().map(Part::file);
    let all = parts.chain([ORDER, ACCESS]);
    let ids = all
        .chain(memory.then_some(MEMORY))
        .map(|file| Ok((file, id(directory, file)?)));
    ids.collect::<std::io::Result<_>>().map(Mutex::new)
}

impl std::fmt::Debug for Keep {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "Keep({})", self.directory.display())
    }
}

const NOT_KEPT: &str = "what is kept of it is not mapped straight from memory that outlives the host's kernel (a DAX file system)";
const NOT_BESIDE: &str = "its assets are not beside what is kept of it";
const GAINS: &str = "it sees a file it has gained that is not beside what is kept of it";
/// Where the host module says whether the memory it gives machines outlives
/// the host's kernel: `armed`, or why it does not. That stands from the
/// module's start to its end. A module from before it kept any has no such
/// file.
const REGION: &str = "/sys/module/virtax_host/parameters/keep_state";
const ENDS: &str = "its memory ends with the host's kernel";
/// Why the memory a machine has from the host module ends with the host's
/// kernel, by what that module says at [`REGION`]; none when it does not.
fn memory_ends(region: std::io::Result<String>) -> Option<String> {
    let why = match region.as_deref().map(str::trim_end) {
        Ok("armed") => return None,
        Ok(said) => format!("the host module's kept region: {said}"),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            String::from("the host module has no kept region")
        }
        Err(error) => format!("the host module does not say that it keeps it: {error}"),
    };
    Some(format!("{ENDS}: {why}"))
}

pub const NOT_WRITTEN: &str = "nothing writes its processors down as the host's kernel ends";

impl Keep {
    /// Begins to keep a new machine in `directory`, which is `owned`, in the
    /// place of what was there: `prepare` is what it is started with. With
    /// `memory` its memory is a file of that many bytes there.
    pub fn begin(
        directory: &Path,
        owned: Arc<File>,
        prepare: proto::PrepareRequest,
        memory: Option<u64>,
    ) -> anyhow::Result<Self> {
        let region = std::fs::read_to_string(REGION);
        Self::begin_told(directory, owned, prepare, memory, region)
    }

    /// [`Keep::begin`], with what the host module says at [`REGION`].
    fn begin_told(
        directory: &Path,
        owned: Arc<File>,
        prepare: proto::PrepareRequest,
        memory: Option<u64>,
        region: std::io::Result<String>,
    ) -> anyhow::Result<Self> {
        // What is half made would take the room there is.
        Self::begin_in(directory, owned, prepare, memory, region)
            .inspect_err(|_| drop(discard(directory)))
    }

    fn begin_in(
        directory: &Path,
        owned: Arc<File>,
        prepare: proto::PrepareRequest,
        memory: Option<u64>,
        region: std::io::Result<String>,
    ) -> anyhow::Result<Self> {
        // One that starts itself again takes no more than it had there, and
        // may have nobody who would start it later.
        let new = !directory.join(ORDER).try_exists()?;
        let room = |takes| match new {
            true => room(&directory.join(ORDER), takes, "its records"),
            false => Ok(()),
        };
        discard(directory)?;
        room(memory.unwrap_or(0))?;
        let order = kept::Order {
            prepare: Some(prepare),
            phase: kept::Phase::Starting.into(),
            backing: match memory {
                Some(_) => kept::Backing::File,
                None => kept::Backing::Module,
            }
            .into(),
            assets: Vec::new(),
            unprotected: Vec::new(),
            crash: 0,
            processors: 0,
            written: 0,
            started: 0,
            since: 0,
            sent: false,
        };
        let mut ordered = Ordered {
            record: Record::create(&directory.join(ORDER), LARGE)?,
            order,
        };
        if !ordered.record.survives() {
            ordered.order.unprotected.push(kept::Unprotected {
                why: NOT_KEPT.to_owned(),
                by_panic: true,
            });
        }
        if memory.is_none()
            && let Some(why) = memory_ends(region)
        {
            let by_panic = true;
            let lack = kept::Unprotected { why, by_panic };
            ordered.order.unprotected.push(lack);
        }
        ordered.record.put(&ordered.order.encode_to_vec());
        let numbers = Numbers::create(&directory.join(ACCESS), PROCESSORS)?;
        for part in Part::ALL {
            Record::create(&directory.join(part.file()), LARGE)?;
        }
        let memory = memory
            .map(|bytes| record::zeroes(&directory.join(MEMORY), bytes).map(Arc::new))
            .transpose()?;
        File::open(directory)?.sync_all()?;
        room(0)?;
        Ok(Self {
            files: files(directory, memory.is_some())?,
            directory: directory.to_owned(),
            numbers: Arc::new(numbers),
            order: Mutex::new(ordered),
            memory,
            back: None,
            crash: Mutex::new(None),
            sent: Mutex::new(None),
            had: OnceLock::new(),
            owned,
        })
    }

    /// Takes up what the vmm before kept in `directory`, for the machine to
    /// come back on it as `back` says its processors were.
    pub fn take_up(directory: &Path, back: kept::ComeBack) -> Result<Self, Refused> {
        order(directory)?;
        let owned = held::hold(directory)
            .map_err(|error| Refused::Held(directory.to_owned(), error.to_string()))?;
        // It may have gone on, and ended, after it was read last. From here
        // on nobody else writes it.
        let Standing {
            order,
            numbers,
            processors,
            run,
            ..
        } = standing(directory, After::Vmm, false)?;
        if run != back.run {
            return Err(Refused::RanOn);
        }
        let started = order.started;
        are_its(&back.exits, processors.flags.len()).map_err(Refused::NotItsExits)?;
        let refused = |file, why: String| Refused::Unreadable { file, why };
        let (record, _) = Record::open(&directory.join(ORDER))
            .map_err(|error: Unreadable| refused(ORDER, error.to_string()))?;
        let memory = match order.backing() {
            kept::Backing::File => Some(Arc::new(
                File::options()
                    .read(true)
                    .write(true)
                    .open(directory.join(MEMORY))
                    .map_err(|error| refused(MEMORY, error.to_string()))?,
            )),
            kept::Backing::Module => None,
        };
        let files = files(directory, memory.is_some())
            .map_err(|error| refused(ORDER, error.to_string()))?;
        Ok(Self {
            files,
            directory: directory.to_owned(),
            numbers: Arc::new(numbers),
            order: Mutex::new(Ordered { record, order }),
            memory,
            back: Some((back.exits, started)),
            crash: Mutex::new(None),
            sent: Mutex::new(None),
            had: OnceLock::new(),
            owned,
        })
    }

    pub fn directory(&self) -> &Path {
        &self.directory
    }

    /// What holds the directory for this vmm.
    pub fn owned(&self) -> Arc<File> {
        self.owned.clone()
    }

    /// The machine's memory, when it is a file of the kept directory.
    pub fn memory(&self) -> Option<Arc<File>> {
        self.memory.clone()
    }

    pub fn comes_back(&self) -> bool {
        self.back.is_some()
    }

    /// Whether the machine's state is handed out, as was written last.
    pub fn handed_out(&self) -> bool {
        lock(&self.order).order.phase() == kept::Phase::HandedOut
    }

    pub fn numbers(&self) -> &Arc<Numbers> {
        &self.numbers
    }

    pub fn word(&self, word: Word) -> KeptWord {
        KeptWord(self.numbers.clone(), word)
    }

    /// The record of `part` and the accesses that stand in it, for the
    /// devices whose state it is.
    pub fn answers(&self, part: Part) -> anyhow::Result<Answers> {
        let file = part.file();
        let (record, body) = Record::open(&self.directory.join(file))
            .with_context(|| format!("cannot keep the machine's {file}"))?;
        let answered = match body {
            Some(body) => answered(part, &body)?,
            None => Vec::new(),
        };
        Ok(Answers::new(record, part.answered(), answered))
    }

    /// Its devices, with what is kept beside each disk.
    pub fn devices(&self) -> Result<kept::Devices, Refused> {
        read(&self.directory, Part::Devices.file())
    }

    /// Its disks that have a table, of `blocks`.
    pub fn disks(&self, blocks: &Blocks) -> BTreeMap<VolumeName, (saved::Device, kept::Disk)> {
        let Ok(devices) = self.devices() else {
            return BTreeMap::new();
        };
        let tabled = devices.disks.iter().filter(|disk| disk.table.is_some());
        tabled
            .filter_map(|disk| {
                let device = devices.devices.iter().find(|it| it.slot == disk.slot)?;
                let block = blocks.iter().find(|it| it.name.as_str() == device.name)?;
                Some((block.volume.clone(), (device.clone(), disk.clone())))
            })
            .collect()
    }

    /// The machine had `had` before this run.
    pub fn starts_after(&self, had: Had) {
        let _ = self.had.set(had);
    }

    /// The disk on `volume` as it was before this run.
    pub fn had(&self, volume: &VolumeName) -> Option<&(saved::Device, kept::Disk)> {
        self.had.get()?.disks.get(volume)
    }

    pub fn restarts(&self) -> bool {
        self.had.get().is_some_and(|had| had.restarts)
    }

    /// The file system the machine is kept on.
    pub fn file_system(&self) -> std::io::Result<u64> {
        use std::os::unix::fs::MetadataExt;
        std::fs::metadata(&self.directory).map(|metadata| metadata.dev())
    }

    /// What the machine had not read yet of its slots and events.
    pub fn hotplug(&self) -> Result<kept::Hotplug, Refused> {
        read(&self.directory, Part::Hotplug.file())
    }

    /// Its processors' flags.
    pub fn processors(&self) -> Result<kept::Processors, Refused> {
        read(&self.directory, Part::Processors.file())
    }

    pub fn plugged(&self) -> anyhow::Result<plugged::Kept> {
        let path = self.directory.join(PLUGGED);
        let (record, before) = match self.comes_back() || path.exists() {
            true => Record::open(&path)?,
            false => (Record::create(&path, SMALL)?, None),
        };
        lock(&self.files).insert(PLUGGED, id(&self.directory, PLUGGED)?);
        let before = before
            .map(|body| kept::PluggedMemory::decode(&body[..]))
            .transpose()?;
        Ok(plugged::Kept::new(record, before))
    }

    /// Where `net` writes down how far each of its `queues` transmit queues
    /// has sent, for a net whose frames this vmm sends itself. None when that
    /// cannot be kept: the machine is not protected then, and runs on.
    pub fn sent(&self, net: &str, queues: u16) -> Option<sent::Sent> {
        let (mut has, mut there) = (Vec::new(), false);
        self.order(|order| {
            there = order.sent;
            let machine = order.prepare.as_ref().and_then(|it| it.machine.as_ref());
            let nets = machine.map_or(&[][..], |machine| &machine.nets);
            has.extend(nets.iter().map(|net| net.name.clone()));
        });
        let words = || {
            let mut all = lock(&self.sent);
            if all.is_none() {
                let path = self.directory.join(SENT);
                *all = Some(match there {
                    true => sent::All::open(&path)?,
                    false => {
                        let new = sent::All::create(&path)?;
                        File::open(&self.directory)?.sync_all()?;
                        self.order(|order| order.sent = true);
                        new
                    }
                });
                lock(&self.files).insert(SENT, id(&self.directory, SENT)?);
            }
            let all = all.as_mut().context("no words")?;
            Ok(all.of(net, queues, has.iter().map(String::as_str))?)
        };
        words()
            .inspect_err(|error: &anyhow::Error| {
                self.unprotected(&format!("what its nets send is not kept: {error:#}"), false);
            })
            .ok()
    }

    /// [`protection`] of the machine this vmm runs: nor could it go on when
    /// another file has the name of one that is written here.
    pub fn protection(&self) -> kept::Protection {
        let mut now = match protection(&self.directory) {
            Ok(now) => now,
            Err(why) => {
                return kept::Protection {
                    lacks: vec![format!("{ORDER} is gone: {why}")],
                    ..Default::default()
                };
            }
        };
        for (file, open) in &*lock(&self.files) {
            if id(&self.directory, file).is_ok_and(|named| named != *open) {
                now.lacks
                    .push(format!("{file} is not the file its vmm writes any more"));
                now.since = 0;
            }
        }
        now
    }

    /// Changes the machine's order as `change` says, and writes it when that
    /// changed it.
    pub fn order(&self, change: impl FnOnce(&mut kept::Order)) {
        let mut ordered = lock(&self.order);
        let mut order = ordered.order.clone();
        change(&mut order);
        let ready = order.phase() != kept::Phase::Starting;
        let protected = ready
            && order.unprotected.is_empty()
            && own_files(&order).next().is_none()
            && all_written(&order)
            && lock(&self.crash).is_some();
        since(ready, &mut order.started);
        since(protected, &mut order.since);
        if order != ordered.order {
            ordered.record.put(&order.encode_to_vec());
            ordered.order = order;
        }
    }

    /// The machine has `assets` beside what is kept of it from now on, and is
    /// started again with them as `prepare` says. `lack` is why one of them
    /// is not there.
    pub fn assets(
        &self,
        prepare: proto::PrepareRequest,
        assets: Vec<kept::Asset>,
        lack: Option<String>,
    ) {
        self.order_because(NOT_BESIDE, lack, |order| {
            order.unprotected.retain(|it| it.why != GAINS);
            order.prepare = Some(prepare);
            order.assets.clone_from(&assets);
        });
        // What it had before is let go only now that the order does not name
        // it.
        assets::let_go(&self.directory, &assets);
    }

    /// The machine is about to see a file that it gains, or it turned out that
    /// it does not. Until [`Self::assets`] has that file too, the next vmm
    /// would show it other files than it has seen. Says whether that was so
    /// before.
    pub fn gains(&self, sees: bool) -> bool {
        let mut before = false;
        self.order(|order| {
            before = order.unprotected.iter().any(|it| it.why == GAINS);
            order.unprotected.retain(|it| it.why != GAINS);
            order.unprotected.extend(sees.then(|| kept::Unprotected {
                why: GAINS.to_owned(),
                by_panic: false,
            }));
        });
        before
    }

    /// As [`Self::order`], with `why` in the place of all that was said
    /// `about` one thing a panic takes.
    fn order_because(
        &self,
        about: &str,
        why: Option<String>,
        change: impl FnOnce(&mut kept::Order),
    ) {
        let why = why.map(|why| format!("{about}: {why}"));
        let mut known = false;
        self.order(|order| {
            change(order);
            known = order
                .unprotected
                .iter()
                .any(|it| Some(&it.why) == why.as_ref());
            order.unprotected.retain(|it| !it.why.starts_with(about));
            order
                .unprotected
                .extend(why.clone().map(|why| kept::Unprotected {
                    why,
                    by_panic: true,
                }));
        });
        if let Some(why) = why.filter(|_| !known) {
            tracing::warn!(why, "the machine is not protected");
        }
    }

    /// The machine is not protected, because of `why`: with `by_panic`, only
    /// from a panic of the host's kernel.
    pub fn unprotected(&self, why: &str, by_panic: bool) {
        tracing::warn!(why, by_panic, "the machine is not protected");
        self.order(|order| {
            if !order.unprotected.iter().any(|known| known.why == why) {
                order.unprotected.push(kept::Unprotected {
                    why: why.to_owned(),
                    by_panic,
                });
            }
        });
    }

    /// Has the host module write the machine's `count` processors down in a
    /// crash: `one` gives it one of them. Whether it takes them all, and why
    /// not, is written down; only a machine with all of them has a name in
    /// the order. Until then the order is as it was: a machine that comes
    /// back goes on from what was written down before, and is in the run it
    /// was in.
    pub fn write_down(
        &self,
        at: &Path,
        count: usize,
        mut one: impl FnMut(&File, u64, usize) -> Result<(), String>,
    ) -> bool {
        let name = self.new_name();
        let taken = crash::open(at).and_then(|device| {
            for id in 0..count {
                one(&device, name, id).map_err(|why| {
                    format!("it takes {id} of {count} processors, and not processor {id}: {why}")
                })?;
            }
            Ok(device)
        });
        let all = u32::try_from(count).unwrap_or(u32::MAX);
        let (crash, written, why) = match taken {
            Ok(device) => {
                *lock(&self.crash) = Some(device);
                (name, all, None)
            }
            Err(why) => (0, 0, Some(why)),
        };
        let taken = why.is_none();
        let before = self.back.as_ref().map(|(_, started)| *started);
        self.order_because(NOT_WRITTEN, why, |order| {
            if before == Some(order.started) {
                order.started = 0;
            }
            order.processors = all;
            (order.crash, order.written) = (crash, written);
        });
        self.numbers.go_on();
        match taken {
            true => tracing::info!(processors = count, "a crash writes the processors down"),
            false => drop(lock(&self.crash).take()),
        }
        taken
    }

    /// A name for the machine that no other one has, nor itself before.
    fn new_name(&self) -> u64 {
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default();
        let name = Sha256::new()
            .chain_update(now.as_nanos().to_le_bytes())
            .chain_update(std::process::id().to_le_bytes())
            .chain_update(self.directory.as_os_str().as_encoded_bytes());
        short(name)
    }

    /// The machine asked to end, or cannot go on.
    pub fn ending(&self, ending: &Ending) {
        self.word(Word::Ended).set(match ending {
            Ending::PowerOff => 1,
            Ending::Reset => 2,
            Ending::Crash(_) => 3,
            Ending::NotServed(_) => 4,
        });
    }

    /// Nothing is left to come back to: the machine ended.
    pub fn end(&self) {
        lock(&self.crash).take();
        if let Err(error) = discard(&self.directory) {
            tracing::error!(directory = %self.directory.display(), %error, "what is kept of a machine that ended cannot be taken away");
        }
    }

    /// What is to be done about the access each processor was in: by its
    /// number, with how it left KVM.
    pub fn again(&self) -> anyhow::Result<Vec<(Exit, Again)>> {
        let mut recorded: BTreeMap<u32, kept::Access> = BTreeMap::new();
        for part in Part::ALL {
            let body = record::newest(&self.directory.join(part.file()))?;
            for access in body.map_or(Ok(Vec::new()), |(_, body)| answered(part, &body))? {
                let known = recorded.entry(access.processor).or_default();
                if access.number > known.number {
                    *known = access;
                }
            }
        }
        let exits = self.back.iter().flat_map(|(exits, _)| exits);
        exits
            .map(|exit| {
                let numbers = self
                    .numbers
                    .read(exit.processor as usize)
                    .with_context(|| format!("no processor has the number {}", exit.processor))?;
                let again = access::answer_again(numbers, recorded.get(&exit.processor), exit);
                Ok((exit.clone(), again))
            })
            .collect()
    }
}

/// Whether a machine of `processors` processors can have left `exits`: each
/// of them once, and each access whole. What is missing or twice would be an
/// access that is lost or made twice.
fn are_its(exits: &[Exit], processors: usize) -> Result<(), String> {
    let mut said = vec![false; processors];
    for exit in exits {
        let id = exit.processor;
        let said = said.get_mut(id as usize);
        let said = said.ok_or_else(|| format!("the machine has no processor {id}"))?;
        if std::mem::replace(said, true) {
            return Err(format!("processor {id} is said twice"));
        }
        access::whole(exit).map_err(|why| format!("processor {id} was in {why}"))?;
    }
    match said.iter().position(|said| !said) {
        Some(id) => Err(format!("nothing is said of processor {id}")),
        None => Ok(()),
    }
}

/// The accesses that stand in a record of `part`.
fn answered(part: Part, body: &[u8]) -> anyhow::Result<Vec<kept::Access>> {
    Ok(match part {
        Part::Devices => kept::Devices::decode(body)?.answered,
        Part::Serial => kept::SerialPort::decode(body)?.answered,
        Part::Hotplug => kept::Hotplug::decode(body)?.answered,
        Part::Processors => kept::Processors::decode(body)?.answered,
    })
}

/// What is kept in a directory, as its order says it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Whose {
    /// The machine's id.
    pub machine: String,
    /// As in [`kept::Protection`]: 0 of a machine whose start was not done.
    pub started: u64,
}

/// Of which machine something is kept in `directory`; none when it has no
/// order, or one that its vmm never got to write.
fn whose(directory: &Path) -> std::io::Result<Option<Whose>> {
    let path = directory.join(ORDER);
    let unread = |why: String| std::io::Error::other(format!("{ORDER} cannot be read: {why}"));
    let body = match record::newest(&path) {
        Ok(Some((_, body))) => body,
        Ok(None) => return Ok(None),
        Err(Unreadable::Io(error)) if error.kind() == std::io::ErrorKind::NotFound => {
            return Ok(None);
        }
        Err(Unreadable::Foreign) if !record::begun(&path)? => return Ok(None),
        Err(error) => return Err(unread(error.to_string())),
    };
    let order = kept::Order::decode(&body[..]).map_err(|error| unread(error.to_string()))?;
    let machine = order.prepare.and_then(|prepare| prepare.machine);
    let machine = machine.ok_or_else(|| unread(String::from("it names no machine")))?;
    Ok(Some(Whose {
        machine: machine.id,
        started: order.started,
    }))
}

/// Takes away what is kept in `directory` of a machine that is over. Whether
/// it is, `over` says: it is asked once at most, while the directory is held,
/// so that no vmm goes on with the machine meanwhile. It is told whose that
/// is, and `None` when there is no whole machine.
///
/// True when nothing is there any more. False when all of it still is, as a
/// vmm that lives has the machine or `over` said no.
///
/// The order goes first. Who is killed after that leaves a directory without
/// one: it is no machine, and the next call asks `over` with `None` and takes
/// the rest away.
pub fn remove(
    directory: &Path,
    over: impl FnOnce(Option<&Whose>) -> bool,
) -> std::io::Result<bool> {
    let owned = loop {
        match held::free(directory) {
            Ok(owned) => break owned,
            Err(NotHeld::ByAnother) => return Ok(false),
            Err(NotHeld::Nowhere(error) | NotHeld::Failed(error)) => match error.kind() {
                std::io::ErrorKind::NotFound if directory.try_exists()? => {}
                std::io::ErrorKind::NotFound => return Ok(true),
                _ => return Err(error),
            },
        }
    };
    if !over(whose(directory)?.as_ref()) {
        return Ok(false);
    }
    clear(directory)?;
    drop(owned);
    Ok(true)
}

/// Takes `directory`, which the caller holds, away with all that is kept
/// there, the directory last: wherever a crash comes meanwhile, there is the
/// whole machine or none.
pub(crate) fn clear(directory: &Path) -> std::io::Result<()> {
    discard(directory)?;
    assets::take_away(directory, &[])?;
    std::fs::remove_dir(directory).map_err(|error| {
        let left = std::fs::read_dir(directory)
            .ok()
            .and_then(|mut left| left.next()?.ok());
        match left {
            Some(left) => std::io::Error::new(
                error.kind(),
                format!(
                    "{:?} is there too, which is not known: {error}",
                    left.file_name()
                ),
            ),
            None => error,
        }
    })?;
    match directory.parent() {
        Some(all) => File::open(all)?.sync_all(),
        None => Ok(()),
    }
}

/// Takes what is kept in `directory` away, the order before all else: without
/// it nothing there is a machine.
fn discard(directory: &Path) -> std::io::Result<()> {
    let files = [ORDER, ACCESS, PLUGGED, SENT, MEMORY]
        .into_iter()
        .chain(Part::ALL.map(Part::file));
    for file in files {
        match std::fs::remove_file(directory.join(file)) {
            Err(error) if error.kind() != std::io::ErrorKind::NotFound => return Err(error),
            _ => {}
        }
        if file == ORDER {
            File::open(directory)?.sync_all()?;
        }
    }
    Ok(())
}

#[cfg(test)]
pub mod tests;
