//! What this storage server keeps in a folder whose bytes outlive a crash of
//! the server's Linux: for each disk open here, the worker's last answer
//! about it with every place its layers were granted or gave back since. The
//! Linux started by a crash serves the disk from it before any worker runs.
//! An answer that is missing, damaged or not of this very crash is refused,
//! never guessed.

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fs::{self, File};
use std::io::{self, Write as _};
use std::os::unix::fs::DirBuilderExt as _;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, MutexGuard, OnceLock, PoisonError};
use std::time::Duration;

use prost::Message as _;
use sha2::{Digest, Sha256};
use virtax_host_module::MemoryLayerName;
use virtax_machine::VolumeName;

use crate::engine::{
    AnyLayer, Asking, Chain, Cluster, EngineError, LayerName, LiveLeft, NoSuchDiskLayer,
    NoSuchLayer, NoSuchPoint, NoSuchVolume, NodeName, PointId, PoolFull, PoolName, Segment, Told,
    Use, Volume,
};

/// The boot id of the Linux whose answers the folder holds.
const LIFE: &str = "life";
const ANSWER: &str = "answer";
/// Where what another life of the server left is put aside, until the next is.
const BEFORE: &str = "before";
const MAGIC: [u8; 8] = *b"ayw-ans1";
/// What the folder must have left for a disk it does not hold yet: two
/// copies of a large disk's answer, its request table and its marks.
pub const RESERVE: u64 = 16 << 20;
/// How long until what could not be kept is tried again, and a word the
/// worker could not give yet asked for again.
pub const AGAIN: Duration = Duration::from_secs(1);

/// Why a disk is not served from what was kept of it.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum Refusal {
    #[error("no answer of the worker about it was kept")]
    Missing,
    #[error("the kept answer about it is damaged")]
    Damaged,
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
    #[error("what was kept is of boot {kept}, and boot {crashed} crashed")]
    OtherLife { kept: String, crashed: String },
    #[error("{left} bytes are left for what a crash must not lose, and {needed} are needed")]
    NoRoom { left: u64, needed: u64 },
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

#[derive(Default)]
struct Records {
    /// The last answer about each volume asked for.
    asked: HashMap<VolumeName, Record>,
    /// What the file of each disk open here says.
    open: HashMap<VolumeName, Record>,
    /// What changed since each question under way was asked: its answer can
    /// be older than that.
    asking: BTreeMap<u64, Vec<Change>>,
    questions: u64,
    /// The disks open here that the worker said are not this server's any
    /// more, until they are dropped.
    lost: HashMap<VolumeName, Refusal>,
    /// The disks whose file is older than their record here, and could be
    /// neither written nor removed.
    stale: HashSet<VolumeName>,
}

impl Records {
    fn still_ours(&self, volume: &VolumeName) -> Result<(), EngineError> {
        match self.lost.get(volume) {
            None => Ok(()),
            Some(why) => Err(EngineError::Refused {
                volume: volume.clone(),
                why: why.clone(),
            }),
        }
    }
}

pub struct Keep {
    root: PathBuf,
    node: String,
    store: OnceLock<String>,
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
    /// Whether each disk's vmm may ask for a new request table.
    may_make: Mutex<HashMap<VolumeName, Arc<AtomicBool>>>,
}

fn sync_dir(dir: &Path) -> io::Result<()> {
    File::open(dir)?.sync_all()
}

fn write_whole(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let aside = path.with_extension("next");
    let mut file = File::create(&aside)?;
    file.write_all(bytes)?;
    file.sync_all()?;
    drop(file);
    fs::rename(&aside, path)?;
    path.parent().map_or(Ok(()), sync_dir)
}

fn line(path: &Path) -> io::Result<Option<String>> {
    match fs::read_to_string(path) {
        Ok(text) => Ok(Some(text.trim().to_owned())),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(error) => Err(error),
    }
}

fn free(dir: &Path) -> io::Result<u64> {
    let of = nix::sys::statvfs::statvfs(dir)?;
    Ok(of.blocks_available() * of.fragment_size())
}

/// The id the kernel gave this boot.
pub fn boot_id() -> io::Result<String> {
    line(Path::new("/proc/sys/kernel/random/boot_id"))?.ok_or(io::ErrorKind::NotFound.into())
}

impl Keep {
    /// Opens the folder `root` in the Linux of boot `now`. What a Linux that
    /// did not crash into this one left is put aside, not used.
    pub fn open(root: &Path, permission: &Path, node: &str, now: &str) -> io::Result<Self> {
        if !root.is_dir() {
            return Err(io::Error::new(
                io::ErrorKind::NotFound,
                format!(
                    "{} is not there: it is where this server keeps what a crash of its Linux must not lose; mount it and make the directory, or run without VIRTAX_KEEP_STORAGE",
                    root.display()
                ),
            ));
        }
        let kept = line(&root.join(LIFE))?;
        let word = std::env::var_os("VIRTAX_RAISED").is_some();
        let crashed = crashed(line(permission)?, word, kept.as_deref());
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
            may_make: Mutex::default(),
        })
    }

    /// Takes the local store's id: an answer is used with that store alone.
    pub fn with_store(&self, id: String) {
        let _ = self.store.set(id);
    }

    fn store(&self) -> &str {
        self.store.get().map_or("", String::as_str)
    }

    fn records(&self) -> MutexGuard<'_, Records> {
        self.records.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// Whether disks are served from what was kept.
    pub fn raised(&self) -> bool {
        self.raised.load(Ordering::Acquire)
    }

    /// The folder of `volume`.
    pub fn disk(&self, volume: &VolumeName) -> PathBuf {
        crate::kept_disk(&self.root, volume.as_str())
    }

    /// Where the open requests of `volume` are kept.
    pub fn table(&self, volume: &VolumeName) -> crate::vhost::Table {
        let dir = self.disk(volume);
        let may_make = self
            .may_make
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .entry(volume.clone())
            .or_insert_with(|| {
                Arc::new(AtomicBool::new(
                    !(self.adopted && dir.join("inflight").exists()),
                ))
            })
            .clone();
        crate::vhost::Table { dir, may_make }
    }

    /// What the disk was open with when the Linux before this one crashed; none
    /// where the worker is there to be asked.
    pub fn saved(
        &self,
        volume: &VolumeName,
    ) -> Option<Result<(Volume, Vec<Segment>), EngineError>> {
        let mut records = self.records();
        self.raised().then(|| {
            if !records.open.contains_key(volume) {
                let record = self.read(volume)?;
                self.unagreed().extend(record.layers().cloned());
                records.open.insert(volume.clone(), record);
            }
            let record = &records.open[volume];
            Ok((record.volume.clone(), record.segments()))
        })
    }

    fn read(&self, volume: &VolumeName) -> Result<Record, EngineError> {
        let refused = |why| EngineError::Refused {
            volume: volume.clone(),
            why,
        };
        if let Some(why) = &self.other_life {
            return Err(refused(why.clone()));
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

    /// The live layer of a disk opened from what was kept, when its freeze is
    /// one the cluster may not have heard of.
    pub fn unheard_freeze(&self, volume: &VolumeName) -> Option<LayerName> {
        let records = self.records();
        let record = records.open.get(volume).filter(|record| record.froze)?;
        record.volume.chain.live.clone().filter(|_| self.raised())
    }

    fn write(&self, volume: &VolumeName, record: &Record) -> io::Result<()> {
        let dir = self.disk(volume);
        if !dir.exists() {
            fs::DirBuilder::new().mode(0o700).create(&dir)?;
            sync_dir(&self.root)?;
        }
        write_whole(&dir.join(ANSWER), &record.encode(&self.node, self.store()))
    }

    fn cannot_keep(volume: &VolumeName, source: io::Error) -> EngineError {
        EngineError::Io {
            what: format!("keeping the worker's answer about volume {volume}"),
            source,
        }
    }

    /// The disk is about to be served as `chain` and `size` say, `moving`
    /// while it is taken over and not resumed: kept before the first request.
    pub fn opened(
        &self,
        volume: &VolumeName,
        chain: &Chain,
        size: u64,
        moving: bool,
    ) -> Result<(), EngineError> {
        let mut records = self.records();
        if let Err(lost) = records.still_ours(volume) {
            // The word came while it was being opened, so it is not open now.
            records.lost.remove(volume);
            records.open.remove(volume);
            return Err(lost);
        }
        let (asked, open) = (records.asked.get(volume), records.open.get(volume));
        let answer = match self.raised() {
            true => open.or(asked),
            false => asked.or(open),
        };
        let mut record = answer.cloned().ok_or_else(|| EngineError::Refused {
            volume: volume.clone(),
            why: Refusal::Missing,
        })?;
        if !self.raised() && !self.disk(volume).exists() {
            let left = free(&self.root).map_err(|error| Self::cannot_keep(volume, error))?;
            if left < self.reserve {
                return Err(EngineError::Refused {
                    volume: volume.clone(),
                    why: Refusal::NoRoom {
                        left,
                        needed: self.reserve,
                    },
                });
            }
        }
        record.froze |= record.volume.chain != *chain;
        record.volume.chain = chain.clone();
        record.volume.size = size;
        record.moving = moving;
        if !moving {
            record.goes_on_at(&self.node);
        }
        self.write(volume, &record)
            .map_err(|error| Self::cannot_keep(volume, error))?;
        records.open.insert(volume.clone(), record);
        Ok(())
    }

    /// Changes what is kept of an open disk and writes it before answering;
    /// nothing is changed when it cannot be written.
    fn change(
        &self,
        volume: &VolumeName,
        change: impl FnOnce(&mut Record),
    ) -> Result<(), EngineError> {
        let mut records = self.records();
        let Some(record) = records.open.get(volume) else {
            return Ok(());
        };
        let mut next = record.clone();
        change(&mut next);
        self.write(volume, &next)
            .map_err(|error| Self::cannot_keep(volume, error))?;
        records.open.insert(volume.clone(), next);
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

    /// The disk goes on here.
    pub fn resumed(&self, volume: &VolumeName) -> Result<(), EngineError> {
        self.change(volume, |record| {
            record.moving = false;
            record.goes_on_at(&self.node);
        })
    }

    /// Nothing of the disk is kept any more.
    fn dropped(&self, volume: &VolumeName) -> io::Result<()> {
        let mut records = self.records();
        records.asked.remove(volume);
        records.lost.remove(volume);
        records.stale.remove(volume);
        if let Some(record) = records.open.remove(volume) {
            self.no_longer_wait(record.layers());
        }
        self.may_make
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .remove(volume);
        // First: a crash in between must not find it without the rest.
        self.forget(volume)?;
        match fs::remove_dir_all(self.disk(volume)) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
            Err(error) => Err(error),
            Ok(()) => sync_dir(&self.root),
        }
    }

    /// No answer about `volume` is there for a crash to find.
    fn forget(&self, volume: &VolumeName) -> io::Result<()> {
        let dir = self.disk(volume);
        match fs::remove_file(dir.join(ANSWER)) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
            Err(error) => Err(error),
            Ok(()) => sync_dir(&dir),
        }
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

    /// Keeps `change` for each open disk it is of.
    fn note(&self, change: &Change) -> io::Result<()> {
        if !matches!(change.layer(), AnyLayer::Disk(_)) {
            return Ok(());
        }
        let mut records = self.records();
        let records = &mut *records;
        for since in records.asking.values_mut() {
            since.push(change.clone());
        }
        for record in records.asked.values_mut() {
            record.apply(change);
        }
        for (volume, record) in &mut records.open {
            if record.apply(change) || records.stale.contains(volume) {
                records.stale.insert(volume.clone());
                self.write_or_forget(volume, record)?;
                records.stale.remove(volume);
            }
        }
        Ok(())
    }

    /// The worker's word on whose `volume` is, or that there is `None`. One
    /// that is not this server's any more is kept as that before anything
    /// else is done about it: else the next crash has it served here beside
    /// its new owner.
    fn word(&self, volume: &VolumeName, answer: Option<&Volume>) -> io::Result<()> {
        let mut records = self.records();
        let here = records.open.contains_key(volume);
        let on = answer.and_then(|answer| answer.open.as_ref());
        match (answer, on) {
            (Some(answer), Some(on)) if on.as_str() == self.node => {
                if records.lost.contains_key(volume) {
                    return Ok(());
                }
                if let Some(record) = records.open.get(volume) {
                    self.no_longer_wait(record.layers());
                }
                self.no_longer_wait(answer.chain.frozen.iter().chain(&answer.chain.live));
                return Ok(());
            }
            // Its machine can have started here a moment before the crash,
            // and the cluster not heard of it yet.
            (Some(_), None) if here => return Ok(()),
            _ => {}
        }
        let mut record = match records.open.get(volume) {
            Some(record) => record.clone(),
            None => match self.read(volume) {
                Ok(record) => record,
                Err(EngineError::Io { source, .. }) => return Err(source),
                // Refused already, whatever for.
                Err(_) => return Ok(()),
            },
        };
        // A move keeps by its own steps whose it is.
        if record.moving {
            return Ok(());
        }
        record.volume.open = on.cloned();
        if here {
            let why = on.map_or(Refusal::Gone, |on| {
                Refusal::Elsewhere(on.as_str().to_owned())
            });
            records.lost.insert(volume.clone(), why);
            records.open.insert(volume.clone(), record.clone());
        }
        match on {
            Some(_) => self.write_or_forget(volume, &record),
            None => self.forget(volume),
        }
    }

    /// An error once the worker said that `volume`, open here, is not this
    /// server's any more.
    pub fn still_ours(&self, volume: &VolumeName) -> Result<(), EngineError> {
        self.records().still_ours(volume)
    }

    /// A worker opened the link: the disks opened next are asked of it.
    /// Answers each disk of which an answer is kept, open here or not, for
    /// the worker to be asked whose it is by now; none when a worker had
    /// opened the link before.
    pub fn worker_is_back(&self) -> Vec<VolumeName> {
        // With the records held, so that a disk is opened wholly before or after.
        let records = self.records();
        if !self.raised.swap(false, Ordering::AcqRel) {
            return Vec::new();
        }
        if let Err(error) = fs::remove_file(&self.permission) {
            tracing::error!(path = %self.permission.display(), %error, "what allows the kept answers cannot be removed");
        }
        let mut volumes: BTreeSet<VolumeName> = records.open.keys().cloned().collect();
        match self.kept() {
            Ok(kept) => volumes.extend(kept),
            Err(error) => {
                tracing::error!(%error, "the folder of the kept answers cannot be read: the worker is asked about the disks open here alone")
            }
        }
        volumes.into_iter().collect()
    }

    /// Each disk of which an answer is in the folder.
    fn kept(&self) -> io::Result<Vec<VolumeName>> {
        let mut volumes = Vec::new();
        for entry in fs::read_dir(&self.root)? {
            match fs::read(entry?.path().join(ANSWER)) {
                // A damaged one is refused as it is.
                Ok(bytes) => volumes.extend(
                    Saved::checked(&bytes)
                        .ok()
                        .map(|saved| VolumeName::from(saved.volume.as_str())),
                ),
                Err(error)
                    if matches!(
                        error.kind(),
                        io::ErrorKind::NotFound | io::ErrorKind::NotADirectory
                    ) => {}
                Err(error) => return Err(error),
            }
        }
        Ok(volumes)
    }

    fn no_longer_wait<'a>(&self, layers: impl Iterator<Item = &'a LayerName>) {
        let mut unagreed = self.unagreed();
        for layer in layers {
            unagreed.remove(layer);
        }
    }
}

/// The boot that crashed, by the `named` one or, where the environment has
/// the older `word` that names none, as the one whose things were `kept`.
fn crashed(named: Option<String>, word: bool, kept: Option<&str>) -> Option<String> {
    named.or_else(|| word.then(|| kept.unwrap_or("unknown").to_owned()))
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
    /// Keeps what the worker is about to be told.
    fn keeps(&self, told: &Told) -> io::Result<()> {
        match told {
            Told::GivenBack { layer, segments } => self
                .keep
                .note(&Change::GivenBack(layer.clone(), segments.clone())),
            Told::Whole {
                layer,
                of: Some(of),
            } => self.keep.note(&Change::Whole(layer.clone(), of.clone())),
            Told::Dropped(volume) | Told::LetGo(volume) => self.keep.dropped(volume),
            _ => Ok(()),
        }
    }

    fn granted(&self, layer: &AnyLayer, segments: &[Segment]) -> bool {
        match self
            .keep
            .note(&Change::Granted(layer.clone(), segments.to_vec()))
        {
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
        let question = {
            let mut records = self.keep.records();
            records.questions += 1;
            let question = records.questions;
            records.asking.insert(question, Vec::new());
            question
        };
        let answer = self.link.volume(volume);
        let kept = match &answer {
            Ok((record, _)) => self.keep.word(volume, Some(record)),
            Err(Asking::No(_)) => self.keep.word(volume, None),
            Err(Asking::Unanswered(_)) => Ok(()),
        };
        let mut records = self.keep.records();
        let since = records.asking.remove(&question).unwrap_or_default();
        if let Err(error) = kept {
            return Err(Asking::Unanswered(format!(
                "what it says cannot be kept: {error}"
            )));
        }
        if let Ok((record, segments)) = &answer {
            let mut record = Record::of(record.clone(), segments.clone());
            for change in &since {
                record.apply(change);
            }
            records.asked.insert(volume.clone(), record);
        }
        answer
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
        let Err(error) = self.keeps(&told) else {
            return self.link.tell(told);
        };
        tracing::error!(?told, %error, "a stale answer stays kept: the worker is told once it is gone");
        let this = self.clone();
        std::thread::spawn(move || {
            loop {
                std::thread::sleep(AGAIN);
                // Opened again since: it is not dropped any more.
                if let Told::Dropped(volume) | Told::LetGo(volume) = &told
                    && this.keep.records().open.contains_key(volume)
                {
                    return;
                }
                if this.keeps(&told).is_ok() {
                    return this.link.tell(told);
                }
            }
        });
    }
}

#[cfg(test)]
#[path = "keep_tests.rs"]
mod tests;
