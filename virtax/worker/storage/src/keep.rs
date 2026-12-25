//! What this storage server keeps in a folder whose bytes outlive a crash of
//! the server's Linux: for each disk open here, the worker's last answer
//! about it with every place its layers were granted or gave back since. The
//! Linux started by a crash serves the disk from it before any worker runs.
//! An answer that is missing, damaged or not of this very crash is refused,
//! never guessed.

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fs::{self, File};
use std::io::{self, Write as _};
use std::mem::Discriminant;
use std::os::fd::AsRawFd as _;
use std::os::unix::fs::{DirBuilderExt as _, OpenOptionsExt as _};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, MutexGuard, OnceLock, PoisonError};
use std::time::{Duration, Instant};

use nix::sys::statfs::{TMPFS_MAGIC, statfs};
use prost::Message as _;
use sha2::{Digest, Sha256};
use virtax_host_module::MemoryLayerName;
use virtax_machine::VolumeName;

use crate::compared::Compared;
use crate::engine::{
    AnyLayer, Asking, Chain, Cluster, EngineError, LayerName, LiveLeft, NoSuchDiskLayer,
    NoSuchLayer, NoSuchPoint, NoSuchVolume, NodeName, PointId, PoolFull, PoolName, Segment, Told,
    Use, Volume,
};
use crate::mark::Mark;
use crate::vhost::Owed;

/// The boot id of the Linux whose answers the folder holds.
const LIFE: &str = "life";
const ANSWER: &str = "answer";
/// What the pool volumes were.
const POOLS: &str = "pools";
/// Where what another life of the server left is put aside, until the next is.
const BEFORE: &str = "before";
/// The directory of the marks of lost disks, in that of the local store.
const LOST: &str = "lost";
const MAGIC: [u8; 8] = *b"ayw-ans1";
/// The folder of the marks, by layer.
const MARKS: &str = "marks";
/// The end of the name of a file that is being written.
const ASIDE: &str = "next";
/// What the folder must have left for a disk it does not hold yet: two
/// copies of a large disk's answer, its request table and its marks.
pub const RESERVE: u64 = 16 << 20;
/// How long until what could not be kept is tried again, and a word the
/// worker could not give yet asked for again.
pub const AGAIN: Duration = Duration::from_secs(1);
/// How long a withheld disk is tried each time its vmm asks for it, from the
/// first refusal or the worker's last word on it.
const SOON: Duration = Duration::from_secs(30);
/// How long after a try the next one is, then: until the worker gives a word
/// on it the disk can be refused for good, and a try costs its neighbours.
const LATER: Duration = Duration::from_secs(5);

/// Why a disk is not served from what was kept of it.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum Refusal {
    #[error("no answer of the worker about it was kept")]
    Missing,
    #[error("the kept answer about it is damaged")]
    Damaged,
    #[error("the table of its open requests is not there")]
    NoTable,
    #[error("the kept answer about it is of server {0}")]
    OtherNode(String),
    #[error("the kept answer about it is of local store {0}")]
    OtherStore(String),
    #[error("it was on its way to another server")]
    Moving,
    #[error("server {0} has it open")]
    Elsewhere(String),
    #[error("the cluster has it open nowhere, or no such disk")]
    Gone,
    #[error("another server had it since it was open here, and what is here of it is old")]
    Old,
    #[error(
        "the worker said that it is not this server's, which could not be kept with its answer"
    )]
    Lost,
    #[error(
        "its layer {0} was opened here before the worker said whose the disk is, and the places known of it can be another disk's by now: start the storage server again"
    )]
    Outdated(String),
    #[error("what was kept is of boot {kept}, and boot {crashed} crashed")]
    OtherLife { kept: String, crashed: String },
    #[error("{left} bytes are left for what a crash must not lose, and {needed} are needed")]
    NoRoom { left: u64, needed: u64 },
    #[error(
        "the log of its layer {layer} ends after {drive} batches on this server's drive and after {pool} in the pool, and nothing tells which end is the true one. To open it with what the drive has, as plain virtax does: touch '{}'",
        word.display()
    )]
    TwoEnds {
        layer: String,
        drive: u64,
        pool: u64,
        /// The file that says that the drive's end counts.
        word: PathBuf,
    },
}

impl Refusal {
    /// Whether a machine from before the crash is over by it: the disk is
    /// another server's or can be by now, or what the machine has open in it
    /// is not known here any more. After any other nothing serves the disk,
    /// and it can be this server's still: the machine asks for it again.
    pub fn is_final(&self) -> bool {
        match self {
            Self::Elsewhere(_)
            | Self::Gone
            | Self::Old
            | Self::Lost
            | Self::Moving
            | Self::OtherNode(_)
            | Self::OtherStore(_)
            // Put aside with all else, the table of its open requests too.
            | Self::OtherLife { .. } => true,
            Self::Missing
            | Self::Damaged
            | Self::NoTable
            | Self::Outdated(_)
            | Self::NoRoom { .. }
            | Self::TwoEnds { .. } => false,
        }
    }
}

#[derive(Clone, PartialEq, prost::Message)]
struct Saved {
    #[prost(string, tag = "1")]
    volume: String,
    #[prost(string, tag = "2")]
    node: String,
    #[prost(string, tag = "3")]
    store: String,
    #[prost(uint64, tag = "4")]
    size: u64,
    #[prost(string, repeated, tag = "5")]
    frozen: Vec<String>,
    #[prost(string, optional, tag = "6")]
    live: Option<String>,
    #[prost(string, optional, tag = "7")]
    open: Option<String>,
    #[prost(message, optional, tag = "8")]
    left: Option<SavedLeft>,
    #[prost(message, repeated, tag = "9")]
    places: Vec<SavedPlace>,
    #[prost(bool, tag = "10")]
    moving: bool,
    #[prost(bool, tag = "11")]
    froze: bool,
}

impl Saved {
    /// What the `bytes` of a file say, if they are whole.
    fn checked(bytes: &[u8]) -> Result<Self, Refusal> {
        let body = bytes
            .strip_prefix(&MAGIC)
            .and_then(|rest| rest.split_at_checked(32))
            .and_then(|(sum, body)| (Sha256::digest(body).as_slice() == sum).then_some(body))
            .ok_or(Refusal::Damaged)?;
        Self::decode(body).map_err(|_| Refusal::Damaged)
    }
}

#[derive(Clone, PartialEq, prost::Message)]
struct SavedLeft {
    #[prost(string, tag = "1")]
    layer: String,
    #[prost(uint64, tag = "2")]
    end: u64,
    #[prost(uint64, tag = "3")]
    sequence: u64,
}

#[derive(Clone, PartialEq, prost::Message)]
struct SavedPlace {
    #[prost(string, tag = "1")]
    pool: String,
    #[prost(uint64, tag = "2")]
    at: u64,
    #[prost(string, tag = "3")]
    layer: String,
    /// The server it is held by; none for a place sealed.
    #[prost(string, optional, tag = "4")]
    by: Option<String>,
}

type Place = (PoolName, u64);

#[derive(Debug, Clone, PartialEq, Eq)]
struct Record {
    volume: Volume,
    places: BTreeMap<(String, u64), Use>,
    /// Let go for a switch, or taken over and not resumed yet.
    moving: bool,
    /// Its live layer was frozen here since the worker's answer, which the
    /// cluster may not have heard.
    froze: bool,
}

/// What became of places since an answer was asked for.
#[derive(Debug, Clone)]
enum Change {
    Granted(AnyLayer, Vec<Segment>),
    GivenBack(AnyLayer, Vec<Place>),
    /// The layer is whole in the pool, made of these places alone.
    Whole(AnyLayer, Vec<Place>),
}

impl Change {
    fn layer(&self) -> &AnyLayer {
        match self {
            Self::Granted(layer, _) | Self::GivenBack(layer, _) | Self::Whole(layer, _) => layer,
        }
    }
}

fn key((pool, at): &Place) -> (String, u64) {
    (pool.as_str().to_owned(), *at)
}

fn layer_of(usage: &Use) -> Option<&AnyLayer> {
    match usage {
        Use::Free => None,
        Use::Held { layer, .. } | Use::Sealed { layer } => Some(layer),
    }
}

impl Record {
    fn of(volume: Volume, segments: Vec<Segment>) -> Self {
        Self {
            volume,
            places: segments
                .into_iter()
                .map(|segment| (key(&(segment.on, segment.at)), segment.usage))
                .collect(),
            moving: false,
            froze: false,
        }
    }

    fn layers(&self) -> impl Iterator<Item = &LayerName> {
        let chain = &self.volume.chain;
        chain.frozen.iter().chain(&chain.live)
    }

    fn has(&self, layer: &AnyLayer) -> bool {
        self.layers()
            .any(|name| matches!(layer, AnyLayer::Disk(layer) if layer == name))
    }

    /// What of this disk, served as this record says since a crash, the
    /// cluster `says` is not its own. A place that is not can be granted to
    /// another disk. It has not heard of the last freeze here, if one `froze`.
    fn at_odds(&self, says: &Self) -> Option<String> {
        let lacks = |layer: &&LayerName| !says.has(&AnyLayer::Disk((*layer).clone()));
        if !self.froze
            && let Some(layer) = self.layers().find(lacks)
        {
            return Some(format!(
                "the cluster does not have layer {layer} of the disk"
            ));
        }
        self.places.iter().find_map(|(place, usage)| {
            let layer = layer_of(usage)?;
            let known = says.has(layer) && says.places.get(place).and_then(layer_of) != Some(layer);
            let (pool, at) = place;
            known.then(|| format!("the cluster does not have place {pool}:{at} as one of {layer}"))
        })
    }

    /// Whether another server had this disk since this record of it, by what
    /// the cluster `says`, which has it open here or nowhere. An error as long
    /// as it cannot be told. Here `batches` of its live layer are written.
    fn had_since(&self, says: &Self, batches: Option<u64>) -> Result<bool, String> {
        let chain = &says.volume.chain;
        let known = |layer: &&LayerName| says.has(&AnyLayer::Disk((*layer).clone()));
        let Some(top) = self.layers().filter(known).last() else {
            return Ok(false);
        };
        if chain.live.as_ref() == Some(top) {
            // Where the last one that had it let it go: here it was written so
            // far at least, if this server is that one or took it from there.
            let left = says.volume.left.as_ref().filter(|left| left.layer == *top);
            return Ok(left
                .zip(batches)
                .is_some_and(|(left, here)| left.sequence > here));
        }
        // It is frozen, by a freeze that is not carried out here yet or by the
        // one that had it since: that one makes it whole.
        let layer = AnyLayer::Disk(top.clone());
        for (place, usage) in &says.places {
            match usage {
                Use::Sealed { layer: of } if *of == layer => return Ok(true),
                Use::Held { by, layer: of }
                    if *of == layer
                        && by.as_str()
                            != self.volume.open.as_ref().map_or("", NodeName::as_str)
                        && !self.places.contains_key(place) =>
                {
                    return Err(format!(
                        "its layer {top} is frozen, and not whole yet at server {by}"
                    ));
                }
                _ => {}
            }
        }
        Ok(false)
    }

    /// Answers whether the record is another now.
    fn apply(&mut self, change: &Change) -> bool {
        if !self.has(change.layer()) {
            return false;
        }
        match change {
            Change::Granted(_, segments) => {
                for segment in segments {
                    self.places.insert(
                        key(&(segment.on.clone(), segment.at)),
                        segment.usage.clone(),
                    );
                }
                !segments.is_empty()
            }
            Change::GivenBack(layer, places) => {
                let before = self.places.len();
                for place in places {
                    let key = key(place);
                    if self.places.get(&key).and_then(layer_of) == Some(layer) {
                        self.places.remove(&key);
                    }
                }
                self.places.len() != before
            }
            Change::Whole(layer, of) => {
                let before = self.places.len();
                self.places.retain(|(pool, at), usage| {
                    layer_of(usage) != Some(layer)
                        || of
                            .iter()
                            .any(|(name, place)| name.as_str() == pool && place == at)
                });
                self.places.len() != before
            }
        }
    }

    /// Its writes go on at server `node`, which holds the places of its live
    /// layer from now on.
    fn goes_on_at(&mut self, node: &str) {
        let node = NodeName::from(node);
        self.volume.open = Some(node.clone());
        let live = self.volume.chain.live.clone().map(AnyLayer::Disk);
        for usage in self.places.values_mut() {
            if let Use::Held { by, layer } = usage
                && Some(&*layer) == live.as_ref()
            {
                *by = node.clone();
            }
        }
    }

    fn segments(&self) -> Vec<Segment> {
        self.places
            .iter()
            .map(|((pool, at), usage)| Segment {
                on: PoolName::from(pool.as_str()),
                at: *at,
                usage: usage.clone(),
            })
            .collect()
    }

    fn encode(&self, node: &str, store: &str) -> Vec<u8> {
        let volume = &self.volume;
        let body = Saved {
            volume: volume.name.as_str().to_owned(),
            node: node.to_owned(),
            store: store.to_owned(),
            size: volume.size,
            frozen: volume
                .chain
                .frozen
                .iter()
                .map(|layer| layer.as_str().to_owned())
                .collect(),
            live: volume.chain.live.clone().map(String::from),
            open: volume.open.clone().map(String::from),
            left: volume.left.as_ref().map(|left| SavedLeft {
                layer: left.layer.as_str().to_owned(),
                end: left.end,
                sequence: left.sequence,
            }),
            places: self
                .places
                .iter()
                .filter_map(|((pool, at), usage)| {
                    let (layer, by) = match usage {
                        Use::Held {
                            by,
                            layer: AnyLayer::Disk(layer),
                        } => (layer, Some(by.as_str().to_owned())),
                        Use::Sealed {
                            layer: AnyLayer::Disk(layer),
                        } => (layer, None),
                        // A disk's answer names places of its own layers alone.
                        Use::Free | Use::Held { .. } | Use::Sealed { .. } => return None,
                    };
                    Some(SavedPlace {
                        pool: pool.clone(),
                        at: *at,
                        layer: layer.as_str().to_owned(),
                        by,
                    })
                })
                .collect(),
            moving: self.moving,
            froze: self.froze,
        }
        .encode_to_vec();
        let mut bytes = Vec::with_capacity(MAGIC.len() + 32 + body.len());
        bytes.extend_from_slice(&MAGIC);
        bytes.extend_from_slice(&Sha256::digest(&body));
        bytes.extend_from_slice(&body);
        bytes
    }

    fn decode(bytes: &[u8], volume: &VolumeName, node: &str, store: &str) -> Result<Self, Refusal> {
        let saved = Saved::checked(bytes)?;
        if saved.volume != volume.as_str() {
            return Err(Refusal::Damaged);
        }
        if saved.node != node {
            return Err(Refusal::OtherNode(saved.node));
        }
        if saved.store != store {
            return Err(Refusal::OtherStore(saved.store));
        }
        let places = saved
            .places
            .into_iter()
            .map(|place| {
                let layer = AnyLayer::Disk(LayerName::from(place.layer));
                let usage = match place.by {
                    Some(by) => Use::Held {
                        by: NodeName::from(by),
                        layer,
                    },
                    None => Use::Sealed { layer },
                };
                ((place.pool, place.at), usage)
            })
            .collect();
        Ok(Self {
            volume: Volume {
                name: volume.clone(),
                size: saved.size,
                chain: Chain {
                    frozen: saved.frozen.into_iter().map(LayerName::from).collect(),
                    live: saved.live.map(LayerName::from),
                },
                open: saved.open.map(NodeName::from),
                left: saved.left.map(|left| LiveLeft {
                    layer: LayerName::from(left.layer),
                    end: left.end,
                    sequence: left.sequence,
                }),
            },
            places,
            moving: saved.moving,
            froze: saved.froze,
        })
    }
}

/// By whose answer a disk is opened.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum By {
    Worker,
    /// The one kept of it, while no worker is there.
    Kept,
}

/// A disk of which an answer is in the folder.
struct Held {
    /// What its file says, or has to say once it can be written.
    record: Record,
    /// Whether the engine has it open. This alone decides what a word of the
    /// worker does to it, never whether somebody asked for it.
    open: bool,
    /// Whether it was kept by a server before this one, or opened from that,
    /// and the worker has not said since whose it is.
    unsure: bool,
    /// Whether its file is older than the record.
    stale: bool,
    /// Why it is not this server's, by the worker's last word.
    word: Option<Refusal>,
    /// Whether that word ended its serving here, until it is dropped.
    lost: bool,
}

impl Held {
    /// Whether the worker's word is one after which nothing of the disk is
    /// left for a crash to find.
    fn leaves_no_file(&self) -> bool {
        matches!(self.word, Some(Refusal::Gone | Refusal::Old))
    }
}

/// A question about a volume that the worker has not answered yet.
struct Question {
    of: VolumeName,
    /// What changed since it was asked: its answer can be older than that.
    since: Vec<Change>,
    /// Whether the worker has said since that the volume is not open here.
    void: bool,
}

/// A disk that a machine asked for in vain and asks for again.
struct Withheld {
    /// What its vmm was told last.
    why: Arc<EngineError>,
    /// Whether a worker ordered the disk opened since.
    ordered: bool,
    /// When it was refused first, or when the worker last gave a word on it.
    since: Instant,
    tried: Instant,
}

/// What kind of refusal it is: none for a log that is not as answered.
fn kind(error: &EngineError) -> Option<Discriminant<Refusal>> {
    match error {
        EngineError::Refused { why, .. } => Some(std::mem::discriminant(why)),
        _ => None,
    }
}

#[derive(Default)]
struct Records {
    /// The last answer about each volume asked for.
    asked: HashMap<VolumeName, Record>,
    held: HashMap<VolumeName, Held>,
    asking: BTreeMap<u64, Question>,
    questions: u64,
    withheld: HashMap<VolumeName, Withheld>,
    /// Whether a worker opened the link since this server started.
    back: bool,
}

impl Records {
    fn no_disk_has(&self, layer: &LayerName) -> bool {
        let any = AnyLayer::Disk(layer.clone());
        let ours = |held: &Held| held.word.is_none() && held.record.has(&any);
        !self.held.values().any(ours)
    }

    /// Whether another server had `volume` since it was open here.
    fn is_old(&self, volume: &VolumeName) -> bool {
        let held = self.held.get(volume);
        held.is_some_and(|held| held.word == Some(Refusal::Old))
    }

    fn still_ours(&self, volume: &VolumeName) -> Result<(), EngineError> {
        match self.held.get(volume) {
            Some(Held {
                lost: true,
                word: Some(why),
                ..
            }) => Err(Keep::refused(volume, why.clone())),
            _ => Ok(()),
        }
    }
}

/// The vmm that had a disk last, and what a crash left open in the disk's
/// request table.
struct LastOf {
    pid: i32,
    owed: Arc<Mutex<Owed>>,
}

pub struct Keep {
    root: PathBuf,
    node: String,
    /// The local store: its id and its directory.
    store: OnceLock<(String, PathBuf)>,
    /// The file by which the second Linux allows the answers of the one that
    /// crashed: its boot id. It is next to the sockets, so it is gone with
    /// this Linux.
    permission: PathBuf,
    /// Whether this Linux was started by a crash and no worker has opened the
    /// link since.
    raised: AtomicBool,
    reserve: u64,
    /// Whether this server started with what a crash left.
    adopted: bool,
    other_life: Option<Refusal>,
    records: Mutex<Records>,
    /// The layers of disks opened from what was kept, whose places in the pool
    /// are not touched until the worker agrees that they are still ours.
    unagreed: Mutex<HashSet<LayerName>>,
    tables: Mutex<HashMap<VolumeName, LastOf>>,
    pub(crate) compared: Compared,
    /// The time, where a test says it.
    #[cfg(test)]
    clock: Mutex<Option<Instant>>,
    /// Runs before a drop is tried again, for a test.
    #[cfg(test)]
    before_again: Mutex<Option<Box<dyn Fn() + Send>>>,
}

fn sync_dir(dir: &Path) -> io::Result<()> {
    File::open(dir)?.sync_all()
}

pub(crate) fn write_whole(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let aside = path.with_extension(ASIDE);
    let mut file = File::create(&aside)?;
    file.write_all(bytes)?;
    file.sync_all()?;
    drop(file);
    fs::rename(&aside, path)?;
    path.parent().map_or(Ok(()), sync_dir)
}

/// The boot that the file at `path` names. An error of the kind `InvalidData`
/// if it names none, as one that was cut off.
fn boot(path: &Path) -> io::Result<Option<String>> {
    match fs::read(path) {
        Ok(bytes) => match std::str::from_utf8(&bytes).map(str::trim) {
            Ok(id) if is_boot_id(id) => Ok(Some(id.to_owned())),
            _ => Err(io::Error::new(
                io::ErrorKind::InvalidData,
                format!("{} does not hold the id of a boot", path.display()),
            )),
        },
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(error) => Err(error),
    }
}

fn free(dir: &Path) -> io::Result<u64> {
    let of = nix::sys::statvfs::statvfs(dir)?;
    Ok(of.blocks_available() * of.fragment_size())
}

/// Whether files in `root` are memory itself (DAX): what is stored to a
/// mapped page of them is there after a crash. On a drive it is in the page
/// cache of the Linux that crashed.
fn is_memory(root: &Path) -> io::Result<bool> {
    let file = match File::options()
        .read(true)
        .write(true)
        .custom_flags(libc::O_TMPFILE)
        .open(root)
    {
        Err(error) if error.raw_os_error() == Some(libc::EOPNOTSUPP) => return Ok(false),
        file => file?,
    };
    // SAFETY: zeroes are a valid value of this plain structure.
    let mut about: libc::statx = unsafe { std::mem::zeroed() };
    // SAFETY: an open file, an ended empty name, and room for the answer.
    let done = unsafe {
        libc::statx(
            file.as_raw_fd(),
            c"".as_ptr(),
            libc::AT_EMPTY_PATH,
            0,
            &mut about,
        )
    };
    match done {
        0 => Ok(about.stx_attributes & libc::STATX_ATTR_DAX as u64 != 0),
        _ => Err(io::Error::last_os_error()),
    }
}

/// An error unless disks can be kept through a crash in the folder `root`, or
/// the file `unprotected` says that this Linux has only ordinary memory there.
/// All goes on as with one that is kept, so each write is on the drive before
/// its answer, and the next Linux finds there what the pool has.
pub fn fit(root: &Path, unprotected: &Path) -> io::Result<()> {
    if !root.is_dir() {
        return Err(io::Error::new(
            io::ErrorKind::NotFound,
            format!(
                "{} is not there: it is where this server keeps what a crash of its Linux must not lose; mount it and make the directory, or run without VIRTAX_KEEP_STORAGE",
                root.display()
            ),
        ));
    }
    #[cfg(feature = "testing")]
    if std::env::var_os("VIRTAX_TEST_KEEP_ON_A_DRIVE").is_some() {
        return Ok(());
    }
    if is_memory(root)? {
        return Ok(());
    }
    let tmpfs = statfs(root)?.filesystem_type() == TMPFS_MAGIC;
    if tmpfs && boot(unprotected)? == Some(boot_id()?) {
        tracing::error!(root = %root.display(), word = %unprotected.display(), "a crash of this server's Linux ends its machines this time: what is kept for them is in ordinary memory, as that file says");
        return Ok(());
    }
    Err(io::Error::other(format!(
        "{} is not on memory that a crash of this server's Linux leaves as it is: it takes a file system mounted there with dax=always",
        root.display()
    )))
}

/// A UUID as the kernel writes it.
fn is_boot_id(id: &str) -> bool {
    id.len() == 36
        && id.bytes().enumerate().all(|(at, byte)| match at {
            8 | 13 | 18 | 23 => byte == b'-',
            _ => byte.is_ascii_hexdigit(),
        })
}

/// The boot whose answers the file `permission` allows to use.
pub fn permission(permission: &Path) -> io::Result<Option<String>> {
    boot(permission)
}

/// What the pool volumes were when a server had them last, as `root` says.
pub fn pools(root: &Path) -> io::Result<crate::pools::Known> {
    crate::pools::Known::of(root.join(POOLS))
}

/// An error if `root` holds an answer in a form that this build does not
/// read: its disk would be refused here.
pub fn is_of_this_build(root: &Path) -> io::Result<()> {
    for (path, bytes) in answers(root)? {
        if !bytes.starts_with(&MAGIC) {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                format!(
                    "{} was kept by another build of the storage server, and this one does not read it",
                    path.display()
                ),
            ));
        }
    }
    Ok(())
}

/// An error if a server of `node` with the local store `store` that starts now
/// would not serve each disk that the one before it keeps in `root`: that one
/// still does, and stops only for one that will. `crashed` is the Linux that
/// crashed into this one, if one did.
pub fn serves_the_same(
    root: &Path,
    crashed: Option<&str>,
    node: &str,
    store: &str,
) -> io::Result<()> {
    let bad = |path: &Path, why: String| {
        let what = format!("{}: {why}", path.display());
        io::Error::new(io::ErrorKind::InvalidData, what)
    };
    let life = root.join(LIFE);
    let of = boot(&life)?;
    // Of the crashed one still, if the one before has only now started.
    let ours = of.is_some() && (of.as_deref() == crashed || of == Some(boot_id()?));
    if !ours {
        // Put aside unread, unless this Linux serves from it.
        return match crashed {
            Some(_) => Err(bad(&life, "what is kept here is not of this boot".into())),
            None => Ok(()),
        };
    }
    for (path, bytes) in answers(root)? {
        Saved::checked(&bytes)
            .map(|saved| VolumeName::from(saved.volume))
            .and_then(|volume| Record::decode(&bytes, &volume, node, store))
            .map_err(|why| bad(&path, why.to_string()))?;
    }
    let marks = match fs::read_dir(root.join(MARKS)) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(()),
        marks => marks?,
    };
    for mark in marks {
        let path = mark?.path();
        // One that is being written is not in its place yet.
        if path.extension().is_none_or(|end| end != ASIDE) {
            Mark::read(&path).map_err(|error| bad(&path, error.to_string()))?;
        }
    }
    Ok(())
}

/// What the pool volumes are opened after, in a Linux that a crash started if
/// it is `raised`, with the local store `store`.
pub fn after(root: &Path, raised: bool, store: &str) -> io::Result<crate::pools::After> {
    use crate::pools::After;
    let answers = answers(root)?;
    let ours = |bytes: &Vec<u8>| Saved::checked(bytes).is_ok_and(|answer| answer.store == store);
    Ok(match raised {
        true => After::Crash {
            disks: !answers.is_empty(),
        },
        false if answers.iter().any(|(_, bytes)| ours(bytes)) => After::Restart,
        false => After::Nothing,
    })
}

/// The bytes of each answer in `root`.
fn answers(root: &Path) -> io::Result<Vec<(PathBuf, Vec<u8>)>> {
    let mut answers = Vec::new();
    for entry in fs::read_dir(root)? {
        let path = entry?.path().join(ANSWER);
        match fs::read(&path) {
            Ok(bytes) => answers.push((path, bytes)),
            Err(error)
                if matches!(
                    error.kind(),
                    io::ErrorKind::NotFound | io::ErrorKind::NotADirectory
                ) => {}
            Err(error) => {
                let what = format!("{} cannot be read: {error}", path.display());
                return Err(io::Error::new(error.kind(), what));
            }
        }
    }
    Ok(answers)
}

/// The id the kernel gave this boot.
pub fn boot_id() -> io::Result<String> {
    boot(Path::new("/proc/sys/kernel/random/boot_id"))?.ok_or(io::ErrorKind::NotFound.into())
}

impl Keep {
    /// Opens the folder `root` in the Linux of boot `now`. What a Linux that
    /// did not crash into this one left is put aside, not used.
    pub fn open(root: &Path, permission: &Path, node: &str, now: &str) -> io::Result<Self> {
        // First: nothing is put aside by a word that is cut off.
        let crashed = self::permission(permission)?;
        let kept = match boot(&root.join(LIFE)) {
            Err(error) if error.kind() == io::ErrorKind::InvalidData => {
                tracing::error!(%error, "what is kept here is of a life that is not known");
                None
            }
            kept => kept?,
        };
        let ours = kept
            .as_ref()
            .is_some_and(|kept| kept == now || crashed.as_ref() == Some(kept));
        let other_life = crashed
            .as_ref()
            .filter(|_| !ours)
            .map(|crashed| Refusal::OtherLife {
                kept: kept.clone().unwrap_or_else(|| "none".to_owned()),
                crashed: crashed.clone(),
            });
        if !ours {
            put_aside(root)?;
        }
        if kept.as_deref() != Some(now) {
            // From here on they are this Linux's own, for the next crash.
            write_whole(&root.join(LIFE), format!("{now}\n").as_bytes())?;
        }
        if let Some(crashed) = &crashed {
            tracing::warn!(%crashed, now, ours, "this Linux was started by a crash: disks are served from what was kept, until a worker opens the link");
        }
        Ok(Self {
            root: root.to_owned(),
            node: node.to_owned(),
            store: OnceLock::new(),
            permission: permission.to_owned(),
            raised: AtomicBool::new(crashed.is_some()),
            reserve: RESERVE,
            adopted: ours && crashed.is_some(),
            other_life,
            records: Mutex::default(),
            unagreed: Mutex::default(),
            tables: Mutex::default(),
            compared: Compared::default(),
            #[cfg(test)]
            clock: Mutex::default(),
            #[cfg(test)]
            before_again: Mutex::default(),
        })
    }

    /// Takes the local store's id, as an answer is used with that store alone,
    /// and reads what is kept of each disk. The store is at `local`. An error
    /// when it cannot be read: a disk could then be served without anything
    /// that is known of it.
    pub fn with_store(&self, id: String, local: &Path) -> io::Result<()> {
        let _ = self.store.set((id, local.to_owned()));
        let mut records = self.records();
        for volume in self.kept()? {
            // One that cannot be used is refused when it is opened.
            let _ = self.held(&mut records, &volume);
        }
        Ok(())
    }

    fn store(&self) -> &str {
        self.store.get().map_or("", |(id, _)| id)
    }

    /// Where it says that the answer kept of `volume` is not to be used, as it
    /// could be neither written nor removed when the disk was lost. It is with
    /// the local store, which need not fail together with the folder.
    fn lost(&self, volume: &VolumeName) -> Option<PathBuf> {
        let (_, local) = self.store.get()?;
        Some(crate::kept_disk(&local.join(LOST), volume.as_str()))
    }

    fn mark_lost(&self, volume: &VolumeName) -> io::Result<()> {
        let mark = self.lost(volume).ok_or(io::ErrorKind::NotFound)?;
        if let Some(marks) = mark.parent()
            && !marks.exists()
        {
            fs::create_dir(marks)?;
            marks.parent().map_or(Ok(()), sync_dir)?;
        }
        write_whole(&mark, b"")
    }

    /// The file of `volume` says what is so again, or is gone.
    fn no_longer_lost(&self, volume: &VolumeName) {
        let Some(mark) = self.lost(volume) else {
            return;
        };
        match fs::remove_file(&mark) {
            Err(error) if error.kind() != io::ErrorKind::NotFound => {
                tracing::error!(%volume, %error, mark = %mark.display(), "a mark that the disk was lost here stays: it is refused after the next crash");
            }
            _ => {}
        }
    }

    fn records(&self) -> MutexGuard<'_, Records> {
        self.records.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// Whether disks are served from what was kept.
    pub fn raised(&self) -> bool {
        self.raised.load(Ordering::Acquire)
    }

    /// What the pool volumes were when this server had them last, and what
    /// they are opened after.
    pub fn pools(&self) -> io::Result<(crate::pools::Known, crate::pools::After)> {
        let after = after(&self.root, self.raised(), self.store())?;
        Ok((pools(&self.root)?, after))
    }

    /// The folder of `volume`.
    pub fn disk(&self, volume: &VolumeName) -> PathBuf {
        crate::kept_disk(&self.root, volume.as_str())
    }

    /// Where the open requests of `volume` are kept, for the vmm `pid`.
    pub fn table(&self, volume: &VolumeName, pid: i32) -> crate::vhost::Table {
        let dir = self.disk(volume);
        let mut all = self.tables.lock().unwrap_or_else(PoisonError::into_inner);
        let owed = match all.get(volume) {
            // Only a worker starts a machine anew.
            Some(last) if last.pid == pid || self.raised() => last.owed.clone(),
            // Also with no table there: that says nothing of what was open.
            _ => Arc::new(Mutex::new(match self.adopted {
                true if self.raised() => Owed::Open,
                true => Owed::Unsaid,
                false => Owed::Nothing,
            })),
        };
        let last = LastOf {
            pid,
            owed: owed.clone(),
        };
        all.insert(volume.clone(), last);
        crate::vhost::Table { dir, owed }
    }

    /// An error while disks are served to machines that went on after a crash
    /// and the table of what `volume`'s has still open is not there.
    pub fn has_table(&self, volume: &VolumeName) -> Result<(), EngineError> {
        if !self.raised() {
            return Ok(());
        }
        let table = self.disk(volume).join("inflight");
        match fs::symlink_metadata(&table) {
            Ok(_) => Ok(()),
            Err(error) if error.kind() == io::ErrorKind::NotFound => {
                Err(Self::refused(volume, Refusal::NoTable))
            }
            Err(source) => Err(EngineError::Io {
                what: format!("looking for {}", table.display()),
                source,
            }),
        }
    }

    /// What the disk was open with when the Linux before this one crashed; none
    /// where the worker is there to be asked.
    pub fn saved(
        &self,
        volume: &VolumeName,
    ) -> Option<Result<(Volume, Vec<Segment>), EngineError>> {
        let mut records = self.records();
        self.raised().then(|| {
            let held = self.held(&mut records, volume)?;
            match &held.word {
                Some(why) => Err(Self::refused(volume, why.clone())),
                None => Ok((held.record.volume.clone(), held.record.segments())),
            }
        })
    }

    fn refused(volume: &VolumeName, why: Refusal) -> EngineError {
        EngineError::Refused {
            volume: volume.clone(),
            why,
        }
    }

    /// What is held of `volume`, read from its file where it is not yet.
    fn held<'a>(
        &self,
        records: &'a mut Records,
        volume: &VolumeName,
    ) -> Result<&'a mut Held, EngineError> {
        if !records.held.contains_key(volume) {
            let record = self.read(volume)?;
            if self.raised() {
                self.unagreed().extend(record.layers().cloned());
            }
            let held = Held {
                record,
                open: false,
                unsure: true,
                stale: false,
                word: None,
                lost: false,
            };
            records.held.insert(volume.clone(), held);
        }
        Ok(records.held.get_mut(volume).expect("just put there"))
    }

    fn read(&self, volume: &VolumeName) -> Result<Record, EngineError> {
        let refused = |why| Self::refused(volume, why);
        if let Some(why) = &self.other_life {
            return Err(refused(why.clone()));
        }
        if let Some(mark) = self.lost(volume)
            && mark.try_exists().map_err(|source| EngineError::Io {
                what: format!("looking for {}", mark.display()),
                source,
            })?
        {
            return Err(refused(Refusal::Lost));
        }
        let path = self.disk(volume).join(ANSWER);
        let bytes = match fs::read(&path) {
            Ok(bytes) => bytes,
            Err(error) if error.kind() == io::ErrorKind::NotFound => {
                return Err(refused(Refusal::Missing));
            }
            Err(source) => {
                return Err(EngineError::Io {
                    what: format!("reading {}", path.display()),
                    source,
                });
            }
        };
        let record = Record::decode(&bytes, volume, &self.node, self.store()).map_err(refused)?;
        match &record.volume.open {
            _ if record.moving => Err(refused(Refusal::Moving)),
            Some(on) if on.as_str() != self.node => {
                Err(refused(Refusal::Elsewhere(on.as_str().to_owned())))
            }
            _ => Ok(record),
        }
    }

    fn unagreed(&self) -> MutexGuard<'_, HashSet<LayerName>> {
        self.unagreed.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// Whether the places of `layer` in the pool are left as they are until
    /// the worker has said that its disk is still this server's.
    pub fn waits_for_word(&self, layer: &LayerName) -> bool {
        self.unagreed().contains(layer)
    }

    /// How many batches of `layer` were written before a machine was told so.
    /// None when nothing has to say so: the worker gave its disk to another
    /// server since, or no answer that can be read has the layer and it has no
    /// mark. One that is `whole` in the pool can have lost its mark by that.
    pub fn answered(&self, layer: &LayerName, whole: bool) -> Result<Option<u64>, EngineError> {
        let any = AnyLayer::Disk(layer.clone());
        let (mut kept, mut ours) = (false, false);
        for held in self.records().held.values() {
            let has = held.record.has(&any);
            kept |= has;
            ours |= has && held.word.is_none();
        }
        if kept && !ours {
            return Ok(None);
        }
        let unsure = |why: &str| EngineError::NotAsAnswered {
            layer: layer.clone(),
            why: format!("how much of it was answered is not known: {why}"),
        };
        let path = self.mark_of(layer);
        match Mark::read(&path) {
            // It was put there before the answer that names the layer.
            Ok(None) if ours && !whole => Err(unsure("its mark is missing")),
            Ok(batches) => Ok(batches),
            Err(error) if error.kind() == io::ErrorKind::InvalidData => {
                Err(unsure("its mark is damaged"))
            }
            Err(source) => Err(EngineError::Io {
                what: format!("reading {}", path.display()),
                source,
            }),
        }
    }

    /// Marks that `layer` has `batches`, before a machine is told of the next.
    pub fn mark(&self, layer: &LayerName, batches: u64) -> Result<Mark, EngineError> {
        let marks = self.root.join(MARKS);
        fs::DirBuilder::new()
            .recursive(true)
            .mode(0o700)
            .create(&marks)
            .and_then(|()| sync_dir(&self.root))
            .and_then(|()| Mark::put(&self.mark_of(layer), batches))
            .map_err(|source| EngineError::Io {
                what: format!("marking how much of layer {layer} is answered"),
                source,
            })
    }

    /// The log of `layer` is not read again: it is whole in the pool, or gone.
    pub fn unmark(&self, layer: &LayerName) {
        match fs::remove_file(self.mark_of(layer)) {
            Err(error) if error.kind() != io::ErrorKind::NotFound => {
                tracing::warn!(%layer, %error, "the mark of a layer that is done with stays");
            }
            _ => {}
        }
    }

    /// Whether no disk that is kept, and can be this server's, has `layer`.
    pub fn has_no_disk(&self, layer: &LayerName) -> bool {
        self.records().no_disk_has(layer)
    }

    /// The marks of `layers`, of a disk that is not here any more, count no
    /// longer, but for those of a layer that another disk here has too.
    fn unmark_all<'a>(&self, records: &Records, layers: impl Iterator<Item = &'a LayerName>) {
        for layer in layers {
            if records.no_disk_has(layer) {
                self.unmark(layer);
            }
        }
    }

    fn mark_of(&self, layer: &LayerName) -> PathBuf {
        crate::kept_disk(&self.root.join(MARKS), layer.as_str())
    }

    /// The live layer of a disk just opened from what was kept, when its
    /// freeze is one the cluster may not have heard of.
    pub fn unheard_freeze(&self, volume: &VolumeName) -> Option<LayerName> {
        let records = self.records();
        let held = records.held.get(volume).filter(|held| held.record.froze)?;
        held.record.volume.chain.live.clone()
    }

    fn write(&self, volume: &VolumeName, record: &Record) -> io::Result<()> {
        let dir = self.disk(volume);
        if !dir.exists() {
            fs::DirBuilder::new().mode(0o700).create(&dir)?;
            sync_dir(&self.root)?;
        }
        write_whole(&dir.join(ANSWER), &record.encode(&self.node, self.store()))?;
        self.no_longer_lost(volume);
        Ok(())
    }

    fn cannot_keep(volume: &VolumeName, source: io::Error) -> EngineError {
        EngineError::Io {
            what: format!("keeping the worker's answer about volume {volume}"),
            source,
        }
    }

    /// An error when there is no room to keep `volume` once it is open.
    pub fn has_room(&self, volume: &VolumeName) -> Result<(), EngineError> {
        if self.disk(volume).exists() {
            return Ok(());
        }
        let left = free(&self.root).map_err(|error| Self::cannot_keep(volume, error))?;
        match left < self.reserve {
            true => Err(Self::refused(
                volume,
                Refusal::NoRoom {
                    left,
                    needed: self.reserve,
                },
            )),
            false => Ok(()),
        }
    }

    /// The engine is about to have the disk open as `disk` says, by whose
    /// answer, `moving` while it is taken over and not resumed: kept before
    /// the first request. Refused when the worker said in the meantime that
    /// it is another server's or nobody's.
    pub fn opened(&self, disk: &Volume, by: By, moving: bool) -> Result<(), EngineError> {
        let volume = &disk.name;
        let mut records = self.records();
        let refused = |why| Err(Self::refused(volume, why));
        let (mut record, unsure) = match by {
            By::Kept => {
                let held = self.held(&mut records, volume)?;
                if let Some(why) = &held.word {
                    return refused(why.clone());
                }
                if !held.unsure && held.record.layers().any(|it| self.waits_for_word(it)) {
                    let why = "the worker has other places for the disk than were kept, and it is opened again with those";
                    return Err(EngineError::Unanswered(why.to_owned()));
                }
                (held.record.clone(), held.unsure)
            }
            By::Worker => {
                let Some(asked) = records.asked.get(volume) else {
                    return refused(Refusal::Missing);
                };
                if let Some(on) = &asked.volume.open
                    && !moving
                    && on.as_str() != self.node
                    && asked.volume.open != disk.open
                {
                    return refused(Refusal::Elsewhere(on.as_str().to_owned()));
                }
                (asked.clone(), false)
            }
        };
        if by == By::Worker {
            self.has_room(volume)?;
        }
        record.froze |= record.volume.chain != disk.chain;
        record.volume.chain = disk.chain.clone();
        record.volume.size = disk.size;
        record.moving = moving;
        if !moving {
            record.goes_on_at(&self.node);
        }
        self.write(volume, &record)
            .map_err(|error| Self::cannot_keep(volume, error))?;
        if !unsure {
            self.no_longer_wait(record.layers());
        }
        let held = Held {
            record,
            open: true,
            unsure,
            stale: false,
            word: None,
            lost: false,
        };
        records.held.insert(volume.clone(), held);
        Ok(())
    }

    /// The engine is about to take the disk out of what it has open: from here
    /// on it can be told as dropped, until it is opened again.
    pub fn closed(&self, volume: &VolumeName) {
        if let Some(held) = self.records().held.get_mut(volume) {
            held.open = false;
        }
    }

    /// Changes what is kept of an open disk and writes it before answering;
    /// nothing is changed when it cannot be written, or when the disk is not
    /// this server's any more.
    fn change(
        &self,
        volume: &VolumeName,
        change: impl FnOnce(&mut Record),
    ) -> Result<(), EngineError> {
        let mut records = self.records();
        records.still_ours(volume)?;
        let Some(held) = records.held.get_mut(volume) else {
            return Ok(());
        };
        let mut next = held.record.clone();
        change(&mut next);
        // Of a disk that is gone no file is written.
        if !held.leaves_no_file() {
            self.write(volume, &next)
                .map_err(|error| Self::cannot_keep(volume, error))?;
            held.stale = false;
        }
        held.record = next;
        Ok(())
    }

    /// The disk's writes are about to go to `live`, its live layer until now
    /// frozen.
    pub fn freezes(&self, volume: &VolumeName, live: &LayerName) -> Result<(), EngineError> {
        self.change(volume, |record| {
            let chain = &mut record.volume.chain;
            chain.frozen.extend(chain.live.replace(live.clone()));
            record.froze = true;
        })
    }

    /// The machine is about to see the disk at `size`.
    pub fn grows(&self, volume: &VolumeName, size: u64) -> Result<(), EngineError> {
        self.change(volume, |record| record.volume.size = size)
    }

    /// The disk is let go for a switch: not to be served here after a crash.
    pub fn released(&self, volume: &VolumeName) -> Result<(), EngineError> {
        self.change(volume, |record| record.moving = true)
    }

    /// The worker ordered the disk to go on here, which is its word as well,
    /// but for the places of one served since a crash.
    pub fn resumed(&self, volume: &VolumeName) -> Result<(), EngineError> {
        let mut records = self.records();
        records.still_ours(volume)?;
        let Some(held) = records.held.get_mut(volume) else {
            return Ok(());
        };
        let mut next = held.record.clone();
        next.moving = false;
        next.goes_on_at(&self.node);
        self.write(volume, &next)
            .map_err(|error| Self::cannot_keep(volume, error))?;
        if !held.unsure {
            self.no_longer_wait(next.layers());
        }
        (held.record, held.stale) = (next, false);
        held.word = None;
        Ok(())
    }

    /// Nothing of the disk is kept any more, and then `tell` says so: in one,
    /// so that no opening comes in between. One opened again since it was let
    /// go stays, and is not told of.
    fn dropped(&self, volume: &VolumeName, tell: impl FnOnce()) -> io::Result<()> {
        let mut records = self.records();
        if records.held.get(volume).is_some_and(|held| held.open) {
            tracing::warn!(%volume, "the volume is open here again: the worker is not told that it was dropped");
            return Ok(());
        }
        // First: a crash in between must not find it without the rest.
        self.forget(volume)?;
        match fs::remove_dir_all(self.disk(volume)) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error),
            Ok(()) => sync_dir(&self.root)?,
        }
        records.asked.remove(volume);
        if let Some(held) = records.held.remove(volume) {
            // Those of its layers that wait still do: one can be open yet, with
            // the places it had.
            self.unmark_all(&records, held.record.layers());
        }
        self.tables
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .remove(volume);
        tell();
        Ok(())
    }

    /// No answer about `volume` is there for a crash to find.
    fn forget(&self, volume: &VolumeName) -> io::Result<()> {
        let dir = self.disk(volume);
        match fs::remove_file(dir.join(ANSWER)) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error),
            Ok(()) => sync_dir(&dir)?,
        }
        self.no_longer_lost(volume);
        Ok(())
    }

    /// Keeps `record`. One that cannot be written is forgotten: no answer is
    /// refused after a crash, a stale one is served. An error when it cannot
    /// be forgotten either.
    fn write_or_forget(&self, volume: &VolumeName, record: &Record) -> io::Result<()> {
        let Err(error) = self.write(volume, record) else {
            return Ok(());
        };
        tracing::error!(%volume, %error, "what is known of the volume cannot be kept: a crash now has it refused");
        self.forget(volume)
    }

    /// Brings the file of `volume` to what is known of it. An error when a
    /// stale one is left there.
    fn settle(&self, volume: &VolumeName, held: &mut Held) -> io::Result<()> {
        held.stale = true;
        match &held.word {
            Some(Refusal::Gone | Refusal::Old) => self.forget(volume),
            _ => self.write_or_forget(volume, &held.record),
        }
        .inspect_err(|_| {
            if held.word.is_some()
                && let Err(error) = self.mark_lost(volume)
            {
                tracing::error!(%volume, %error, "the disk is not this server's any more, and neither the folder nor the local store can say so: until one can, a crash has it served here again");
            }
        })?;
        held.stale = false;
        Ok(())
    }

    /// Keeps `change` for each disk it is of, and then lets `tell` say it.
    /// `again`, one that could not be kept before: the disks it is of can be
    /// dropped since, and the cluster let go of all their places with them.
    fn note(&self, change: &Change, again: bool, tell: impl FnOnce()) -> io::Result<()> {
        if !matches!(change.layer(), AnyLayer::Disk(_)) {
            tell();
            return Ok(());
        }
        let mut records = self.records();
        let records = &mut *records;
        if again
            && !records
                .held
                .values()
                .any(|held| held.record.has(change.layer()))
        {
            return Ok(());
        }
        for question in records.asking.values_mut() {
            question.since.push(change.clone());
        }
        for record in records.asked.values_mut() {
            record.apply(change);
        }
        let mut lacks_these_alone = HashSet::new();
        for (volume, held) in &mut records.held {
            let was_stale = held.stale;
            held.stale |= held.record.apply(change);
            if matches!(change, Change::Granted(..)) && !was_stale && !held.leaves_no_file() {
                lacks_these_alone.insert(volume.clone());
            }
        }
        for (volume, held) in &mut records.held {
            if !held.stale || !held.record.has(change.layer()) {
                continue;
            }
            // Places granted and not kept are not used, and what the file
            // says stays true without them.
            if lacks_these_alone.contains(volume) {
                self.write(volume, &held.record)?;
                held.stale = false;
            } else {
                self.settle(volume, held)?;
            }
        }
        tell();
        Ok(())
    }

    /// The number of a question about `volume` that goes to the worker now.
    fn asks(&self, volume: &VolumeName) -> u64 {
        let mut records = self.records();
        records.questions += 1;
        let number = records.questions;
        let question = Question {
            of: volume.clone(),
            since: Vec::new(),
            void: false,
        };
        records.asking.insert(number, question);
        number
    }

    /// The answer to `question`: kept as the worker's word on whose the
    /// volume is, and as what an opening goes by. Whether it counts: one that
    /// lets this server have the volume does not when another word came since
    /// it was asked for, as it can be older than that, whichever of the two
    /// was asked for first.
    fn heard(
        &self,
        question: u64,
        volume: &VolumeName,
        answer: &Result<(Volume, Vec<Segment>), Asking<NoSuchVolume>>,
    ) -> io::Result<bool> {
        let mut records = self.records();
        let records = &mut *records;
        let question = records.asking.remove(&question).expect("asked");
        let word = match answer {
            Ok((found, _)) => Some(found),
            Err(Asking::No(_)) => None,
            Err(Asking::Unanswered(_)) => return Ok(true),
        };
        let on = word.map(|found| found.open.as_ref().map(NodeName::as_str));
        let ours = on == Some(Some(&self.node));
        // A word against this server counts at once, however old it is.
        if question.void && (ours || on == Some(None)) {
            return Ok(false);
        }
        if !ours {
            for other in records.asking.values_mut() {
                other.void |= other.of == *volume;
            }
        }
        let said = answer.as_ref().ok().map(|(found, segments)| {
            let mut record = Record::of(found.clone(), segments.clone());
            for change in &question.since {
                record.apply(change);
            }
            record
        });
        // Nothing is opened by the answer before this one, also when this one
        // cannot be kept.
        let before = records.asked.remove(volume);
        self.word(records, volume, said.as_ref())?;
        if before != said
            && let Some(withheld) = records.withheld.get_mut(volume)
        {
            withheld.since = self.now();
        }
        if let Some(record) = said {
            records.asked.insert(volume.clone(), record);
        }
        Ok(true)
    }

    /// The worker's word on whose `volume` is, or that there is `None`. One
    /// that is not this server's any more is kept as that before anything
    /// else is done about it: else the next crash has it served here beside
    /// its new owner. As long as the file says something else than the word,
    /// the disk stays unsure.
    fn word(
        &self,
        records: &mut Records,
        volume: &VolumeName,
        said: Option<&Record>,
    ) -> io::Result<()> {
        let answer = said.map(|said| &said.volume);
        let on = answer.and_then(|answer| answer.open.as_ref());
        let ours = on.is_some_and(|on| on.as_str() == self.node);
        let held = match self.held(records, volume) {
            Ok(held) => held,
            Err(EngineError::Io { source, .. }) => return Err(source),
            // Nothing usable is kept of it: it is refused already.
            Err(_) => {
                if let Some(said) = said.filter(|_| on.is_some() && !ours) {
                    self.unmark_all(records, said.layers());
                }
                return Ok(());
            }
        };
        // A move keeps by its own steps whose it is, and what it kept is
        // refused after a crash. One lost stays so, whatever comes later, and
        // of one that was another's in between what was kept is old.
        if held.record.moving || held.lost || (ours && !held.open && held.word.is_some()) {
            if held.stale {
                self.settle(volume, held)?;
            }
            held.unsure &= held.record.moving;
            return Ok(());
        }
        let had_since = match said {
            Some(said) if (ours || on.is_none()) && held.unsure => {
                let live = held.record.volume.chain.live.as_ref();
                let batches = match live {
                    Some(live) => Mark::read(&self.mark_of(live))?,
                    None => None,
                };
                let had = held.record.had_since(said, batches);
                let had = had.map_err(io::Error::other)?;
                if had {
                    tracing::error!(%volume, ?live, ?batches, "another server had the disk since it was open here: what was written here and is not in the pool, up to this many batches of its log, is no part of it any more");
                }
                had
            }
            _ => false,
        };
        let why = match (answer, on) {
            (Some(_), _) if had_since => Refusal::Old,
            (Some(answer), Some(on)) if ours => {
                // While they wait: from then on the cluster is told of each.
                let waits = held.record.layers().any(|it| self.waits_for_word(it));
                let odds = said
                    .filter(|_| waits)
                    .and_then(|said| held.record.at_odds(said));
                if let Some(why) = &odds
                    && held.open
                {
                    return Err(io::Error::other(why.clone()));
                }
                if held.word.take().is_some() || held.stale {
                    held.record.volume.open = Some(on.clone());
                    self.settle(volume, held)?;
                }
                held.unsure = false;
                // One that is not open yet is opened with what the worker says.
                if odds.is_none() {
                    self.no_longer_wait(held.record.layers());
                    self.no_longer_wait(answer.chain.frozen.iter().chain(&answer.chain.live));
                }
                return Ok(());
            }
            // Its machine can have started here a moment before the crash,
            // and the cluster not heard of it yet.
            (Some(_), None) if held.open => return Ok(()),
            (_, Some(on)) => Refusal::Elsewhere(on.as_str().to_owned()),
            (_, None) => Refusal::Gone,
        };
        held.record.volume.open = on.cloned();
        held.word = Some(why);
        // One the worker had agreed to is let go of by its orders.
        held.lost = held.open && held.unsure;
        // First: a crash in between has it refused either way.
        let layers: Vec<LayerName> = held.record.layers().cloned().collect();
        self.unmark_all(records, layers.iter());
        let held = records.held.get_mut(volume).expect("held above");
        self.settle(volume, held)?;
        held.unsure = false;
        Ok(())
    }

    fn now(&self) -> Instant {
        #[cfg(test)]
        if let Some(now) = *self.clock.lock().unwrap_or_else(PoisonError::into_inner) {
            return now;
        }
        Instant::now()
    }

    /// A machine asked for `volume` in vain, for `why`, and will ask again.
    /// Answers whether that was not so yet, for this reason.
    pub fn withholds(&self, volume: &VolumeName, why: &Arc<EngineError>) -> bool {
        let now = self.now();
        let mut records = self.records();
        let before = records.withheld.get(volume);
        let new = before.is_none_or(|before| kind(&before.why) != kind(why));
        let withheld = Withheld {
            why: why.clone(),
            ordered: false,
            since: before.map_or(now, |before| before.since),
            tried: now,
        };
        records.withheld.insert(volume.clone(), withheld);
        new
    }

    /// The time is `now` until it is said anew.
    #[cfg(test)]
    pub(crate) fn at(&self, now: Instant) {
        *self.clock.lock().unwrap() = Some(now);
    }

    /// Why `volume` was refused at the last try, when it is not tried again
    /// yet.
    pub fn not_yet(&self, volume: &VolumeName) -> Option<Arc<EngineError>> {
        let now = self.now();
        let records = self.records();
        let withheld = records.withheld.get(volume)?;
        let waits = now.duration_since(withheld.since) >= SOON
            && now.duration_since(withheld.tried) < LATER;
        waits.then(|| withheld.why.clone())
    }

    /// Whether a machine asked for `volume` in vain, and no worker has ordered
    /// it opened since. Such a machine can be one that the cluster gave up: it
    /// gets the disk only as one that is open here.
    pub fn is_withheld(&self, volume: &VolumeName) -> bool {
        let records = self.records();
        records.withheld.get(volume).is_some_and(|it| !it.ordered)
    }

    /// The worker orders `volume` opened, and knows for which machine.
    pub fn ordered(&self, volume: &VolumeName) {
        if let Some(withheld) = self.records().withheld.get_mut(volume) {
            withheld.ordered = true;
            withheld.since = self.now();
        }
    }

    /// A machine has `volume` now.
    pub fn no_longer_withheld(&self, volume: &VolumeName) {
        self.records().withheld.remove(volume);
    }

    /// Whether the worker has still to say whose `volume` is, or what it said
    /// is not kept yet.
    pub fn unsure(&self, volume: &VolumeName) -> bool {
        let records = self.records();
        records.held.get(volume).is_some_and(|held| held.unsure)
    }

    /// Whether the worker's word was that another server had `volume` since.
    pub fn is_old(&self, volume: &VolumeName) -> bool {
        self.records().is_old(volume)
    }

    /// Nothing of the old `volume` is here any more: it is opened next by what
    /// the worker says of it.
    pub fn forget_old(&self, volume: &VolumeName) {
        let mut records = self.records();
        if !records.is_old(volume) {
            return;
        }
        if let Some(held) = records.held.remove(volume) {
            self.no_longer_wait(held.record.volume.chain.live.iter());
        }
        self.tables
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .remove(volume);
    }

    /// Whether another server had `volume`, open here and to be dropped, since,
    /// by the answer about it. If not, it is this server's also when the
    /// cluster has it open nowhere: the worker orders the drop, and nothing
    /// more is heard of a disk whose machine has stopped.
    pub fn had_since(
        &self,
        volume: &VolumeName,
        found: Volume,
        segments: Vec<Segment>,
    ) -> Result<bool, String> {
        let mut records = self.records();
        let Some(held) = records.held.get_mut(volume) else {
            return Ok(false);
        };
        let said = Record::of(found, segments);
        let live = held.record.volume.chain.live.as_ref();
        let batches = match live.filter(|_| held.unsure) {
            Some(live) => Mark::read(&self.mark_of(live)).map_err(|error| error.to_string())?,
            None => None,
        };
        if held.record.had_since(&said, batches)? {
            return Ok(true);
        }
        if held.unsure && said.volume.open.is_none() {
            if let Some(why) = held.record.at_odds(&said) {
                return Err(why);
            }
            held.unsure = false;
            self.no_longer_wait(held.record.layers());
        }
        Ok(false)
    }

    /// Whether `volume` is open here, agreed to by the worker and not held for
    /// a move.
    pub fn goes_on_here(&self, volume: &VolumeName) -> bool {
        self.records().held.get(volume).is_some_and(|held| {
            held.open && !held.unsure && !held.record.moving && held.word.is_none()
        })
    }

    /// An error once the worker said that `volume`, open here, is not this
    /// server's any more.
    pub fn still_ours(&self, volume: &VolumeName) -> Result<(), EngineError> {
        self.records().still_ours(volume)
    }

    /// A worker opened the link: the disks opened next are asked of it.
    /// Answers each disk that is unsure, open here or not, for the worker to
    /// be asked whose it is by now; none when a worker had opened the link
    /// before. An error, and disks are still served from what was kept, while
    /// the file that allows it cannot be removed.
    pub fn worker_is_back(&self) -> io::Result<Vec<VolumeName>> {
        // With the records held, so that a disk is opened wholly before or after.
        let mut records = self.records();
        if self.raised() {
            // First: a server that starts later in this Linux takes the kept
            // answers as long as this is there.
            match fs::remove_file(&self.permission) {
                Err(error) if error.kind() != io::ErrorKind::NotFound => return Err(error),
                _ => self.permission.parent().map_or(Ok(()), sync_dir)?,
            }
            self.raised.store(false, Ordering::Release);
        }
        for withheld in records.withheld.values_mut() {
            withheld.since = self.now();
        }
        if std::mem::replace(&mut records.back, true) {
            return Ok(Vec::new());
        }
        let unsure = records.held.iter().filter(|(_, held)| held.unsure);
        let volumes: BTreeSet<VolumeName> = unsure.map(|(volume, _)| volume.clone()).collect();
        Ok(volumes.into_iter().collect())
    }

    /// Each disk that was open when it was last kept here, as far as it can be
    /// read.
    pub fn volumes(&self) -> Vec<VolumeName> {
        self.records().held.keys().cloned().collect()
    }

    /// Each disk of which an answer is in the folder.
    fn kept(&self) -> io::Result<Vec<VolumeName>> {
        // A damaged one is refused as it is.
        let of = |(_, bytes): (_, Vec<u8>)| {
            let saved = Saved::checked(&bytes).ok()?;
            Some(VolumeName::from(saved.volume.as_str()))
        };
        Ok(answers(&self.root)?.into_iter().filter_map(of).collect())
    }

    fn no_longer_wait<'a>(&self, layers: impl Iterator<Item = &'a LayerName>) {
        let mut unagreed = self.unagreed();
        for layer in layers {
            unagreed.remove(layer);
        }
    }
}

/// Moves all that `root` holds into its `before`, in place of what an earlier
/// call moved there.
fn put_aside(root: &Path) -> io::Result<()> {
    let left: Vec<_> = fs::read_dir(root)?
        .collect::<io::Result<Vec<_>>>()?
        .into_iter()
        .map(|entry| entry.file_name())
        .filter(|name| name != BEFORE && name != "lost+found")
        .collect();
    if left.is_empty() {
        return Ok(());
    }
    let before = root.join(BEFORE);
    match fs::remove_dir_all(&before) {
        Err(error) if error.kind() != io::ErrorKind::NotFound => return Err(error),
        _ => {}
    }
    fs::DirBuilder::new().mode(0o700).create(&before)?;
    for name in &left {
        fs::rename(root.join(name), before.join(name))?;
    }
    sync_dir(&before)?;
    sync_dir(root)?;
    tracing::warn!(kept = left.len(), aside = %before.display(), "what an earlier Linux of this server kept is put aside and not used");
    Ok(())
}

/// The worker as `link` asks it, with every answer and change about a disk
/// kept on its way: a place before the engine gets it, and one given back,
/// or a volume dropped, before the worker is told.
#[derive(Clone)]
pub struct Kept {
    pub keep: Arc<Keep>,
    pub link: Arc<dyn Cluster>,
}

impl Kept {
    /// Keeps what the worker is about to be told and tells it; `again`, as it
    /// could not be kept before.
    fn keeps(&self, told: &Told, again: bool) -> io::Result<()> {
        let tell = || {
            if let Told::Whole {
                layer: AnyLayer::Disk(layer),
                ..
            } = told
            {
                self.keep.unmark(layer);
            }
            self.link.tell(told.clone());
        };
        match told {
            Told::GivenBack { layer, segments } => {
                let change = Change::GivenBack(layer.clone(), segments.clone());
                self.keep.note(&change, again, tell)
            }
            Told::Whole {
                layer,
                of: Some(of),
            } => {
                let change = Change::Whole(layer.clone(), of.clone());
                self.keep.note(&change, again, tell)
            }
            Told::Dropped(volume) | Told::LetGo(volume) => self.keep.dropped(volume, tell),
            _ => {
                tell();
                Ok(())
            }
        }
    }

    /// Tells the worker `told`, which could not be kept, once it can.
    fn tells_later(&self, told: &Told) {
        loop {
            std::thread::sleep(AGAIN);
            #[cfg(test)]
            if let Some(before) = &*self.keep.before_again.lock().unwrap() {
                before();
            }
            if self.keeps(told, true).is_ok() {
                return;
            }
        }
    }

    fn granted(&self, layer: &AnyLayer, segments: &[Segment]) -> bool {
        match self.keep.note(
            &Change::Granted(layer.clone(), segments.to_vec()),
            false,
            || {},
        ) {
            Ok(()) => true,
            Err(error) => {
                tracing::error!(%layer, %error, "places granted cannot be kept, and are not used");
                false
            }
        }
    }
}

impl Cluster for Kept {
    fn volume(&self, volume: &VolumeName) -> Result<(Volume, Vec<Segment>), Asking<NoSuchVolume>> {
        loop {
            let question = self.keep.asks(volume);
            let answer = self.link.volume(volume);
            match self.keep.heard(question, volume, &answer) {
                Ok(true) => return answer,
                Ok(false) => {}
                Err(error) => {
                    return Err(Asking::Unanswered(format!(
                        "its answer cannot be kept or used: {error}"
                    )));
                }
            }
        }
    }

    fn segment(&self, layer: AnyLayer) -> Result<Segment, Asking<PoolFull>> {
        let segment = self.link.segment(layer.clone())?;
        match self.granted(&layer, std::slice::from_ref(&segment)) {
            true => Ok(segment),
            false => Err(Asking::Unanswered(
                "the place it granted cannot be kept".to_owned(),
            )),
        }
    }

    fn lend(&self, layer: AnyLayer, count: u32, returns: u32) -> Vec<Segment> {
        let lent = self.link.lend(layer.clone(), count, returns);
        match lent.is_empty() || self.granted(&layer, &lent) {
            true => lent,
            false => Vec::new(),
        }
    }

    fn room(&self) -> Option<(u64, u64)> {
        self.link.room()
    }

    fn layer(&self, layer: &MemoryLayerName) -> Result<Vec<Segment>, Asking<NoSuchLayer>> {
        self.link.layer(layer)
    }

    fn disk_layer(&self, layer: &LayerName) -> Result<Vec<Segment>, Asking<NoSuchDiskLayer>> {
        self.link.disk_layer(layer)
    }

    fn state(&self, point: &PointId) -> Result<Vec<Segment>, Asking<NoSuchPoint>> {
        self.link.state(point)
    }

    fn layer_to_write(&self, layer: &MemoryLayerName) -> Result<Vec<Segment>, Asking<NoSuchLayer>> {
        self.link.layer_to_write(layer)
    }

    fn state_to_write(&self, point: &PointId) -> Result<Vec<Segment>, Asking<NoSuchPoint>> {
        self.link.state_to_write(point)
    }

    fn place(&self, on: &PoolName, at: u64) -> Result<Vec<Segment>, String> {
        self.link.place(on, at)
    }

    fn tell(&self, told: Told) {
        let Err(error) = self.keeps(&told, false) else {
            return;
        };
        tracing::error!(?told, %error, "a stale answer stays kept: the worker is told once it is gone");
        let this = self.clone();
        match told {
            // Told by an order of the volume: those behind it wait, else the
            // worker hears of the drop after what came next.
            Told::Dropped(_) | Told::LetGo(_) => this.tells_later(&told),
            _ => {
                std::thread::spawn(move || this.tells_later(&told));
            }
        }
    }
}

#[cfg(test)]
#[path = "keep_tests.rs"]
pub(crate) mod tests;
