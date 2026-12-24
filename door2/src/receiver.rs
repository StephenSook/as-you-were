// SPDX-License-Identifier: Apache-2.0
//! One independent pool. The lock spans the last check and the actual effect.
use crate::{
    card::Lane,
    save::Agreed,
    vote::{Grant, Owner},
    wire::{Error, Operation, Reply},
};
pub use crate::{
    fence::{Door, Host, Receipt},
    image::{End, Frame, Image, Tail},
};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::{DirBuilder, File, OpenOptions},
    io::{Read, Write},
    os::unix::fs::{DirBuilderExt, FileExt},
    path::Path,
    sync::{Mutex, MutexGuard},
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Segment {
    pub machine: u64,
    pub volume: u64,
    pub index: u64,
    pub generation: u64,
}
#[derive(Debug)]
pub struct Row {
    pub segment: Segment,
    pub offset: u64,
    pub bytes: Vec<u8>,
}
/// What makes a frame the same frame, whoever sends it and from whichever save. A machine counts its places from its
/// start on, so one that starts from its disks again needs a new number here.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Name {
    pub machine: u64,
    pub queue: u16,
    pub place: u64,
}
pub type Sink<'a> = dyn FnMut(Name, &[u8]) -> Reply + 'a;

pub struct Pool(Mutex<Inner>);
pub struct Session<'a> {
    pool: &'a Pool,
    owner: Owner,
}
#[derive(Clone, Copy)]
pub(crate) struct Floor {
    pub owner: Owner,
    pub open: Option<u64>,
}
pub(crate) struct Inner {
    pub disk: File,
    log: File,
    healthy: bool,
    size: u64,
    count: u64,
    position: u64,
    pub floors: BTreeMap<u64, Floor>,
    segments: BTreeMap<u64, Segment>,
    // The chain of each machine's disk, one check value for each batch.
    disks: BTreeMap<u64, Vec<[u8; 32]>>,
    seen: BTreeSet<Name>,
    pub(crate) pending: BTreeMap<u64, Agreed>,
    pub(crate) agreed: BTreeMap<u64, Agreed>,
}

// One checksummed record per decision. A missing or torn log refuses open.
// The data file and log are created once, never inferred from a new boot.
const INIT: u64 = 1;
const ASSIGN: u64 = 2;
const FENCE: u64 = 3;
const OPEN: u64 = 4;
const PASS: u64 = 5;
const BATCH: u64 = 8;
pub(crate) type Record = [u64; 9];
const ENTRY: usize = 9 * 8 + 32;

impl Pool {
    pub fn create(dir: &Path, size: u64, count: u64) -> Result<Self, Error> {
        let len = size
            .checked_mul(count)
            .filter(|v| *v != 0)
            .ok_or(Error::Invalid)?;
        DirBuilder::new().mode(0o700).create(dir)?;
        let mut inner = Inner::files(dir, true)?;
        inner.disk.set_len(len)?;
        inner.disk.sync_all()?;
        inner.append([INIT, size, count, 0, 0, 0, 0, 0, 0])?;
        File::open(dir)?.sync_all()?;
        File::open(
            dir.parent()
                .filter(|p| !p.as_os_str().is_empty())
                .unwrap_or(Path::new(".")),
        )?
        .sync_all()?;
        Ok(Self(Mutex::new(inner)))
    }
    pub fn open(dir: &Path) -> Result<Self, Error> {
        let mut inner = Inner::files(dir, false)?;
        let bytes = inner.log.metadata()?.len();
        if bytes == 0 || bytes % ENTRY as u64 != 0 {
            return Err(Error::Storage);
        }
        for _ in 0..bytes / ENTRY as u64 {
            let mut b = [0u8; ENTRY];
            inner.log.read_exact(&mut b)?;
            let row = std::array::from_fn(|n| {
                u64::from_le_bytes(b[n * 8..n * 8 + 8].try_into().unwrap())
            });
            if b != inner.encode(row) {
                return Err(Error::Storage);
            }
            inner.apply(row)?;
        }
        if inner.size.checked_mul(inner.count) != Some(inner.disk.metadata()?.len()) {
            return Err(Error::Storage);
        }
        Ok(Self(Mutex::new(inner)))
    }
    pub(crate) fn lock(&self) -> Result<MutexGuard<'_, Inner>, Error> {
        let inner = self.0.lock().map_err(|_| Error::Storage)?;
        if !inner.healthy {
            return Err(Error::Storage);
        }
        Ok(inner)
    }
    pub fn floor(&self, machine: u64) -> Result<u64, Error> {
        self.lock()?
            .floors
            .get(&machine)
            .map(|f| f.owner.epoch)
            .ok_or(Error::Stale)
    }
    /// Control plane only. Generations belong to physical segments, across machines.
    pub fn assign(&self, s: Segment) -> Reply {
        let mut inner = self.lock()?;
        if s.machine == 0
            || s.volume == 0
            || s.generation == 0
            || s.index >= inner.count
            || inner
                .segments
                .get(&s.index)
                .is_some_and(|old| old.generation >= s.generation)
        {
            return Err(Error::Stale);
        }
        inner.disk.sync_all()?;
        inner.append([
            ASSIGN,
            s.machine,
            s.volume,
            s.index,
            s.generation,
            0,
            0,
            0,
            0,
        ])
    }
    pub fn read(&self, s: Segment, offset: u64, len: usize) -> Result<Vec<u8>, Error> {
        let inner = self.lock()?;
        let at = inner.check(s.machine, s, offset, len as u64)?;
        let mut bytes = vec![0; len];
        inner.disk.read_exact_at(&mut bytes, at)?;
        Ok(bytes)
    }
    /// Bind a trusted grant to the authenticated stream. Wire bytes cannot mint a session.
    pub fn session(&self, g: &Grant) -> Result<Session<'_>, Error> {
        self.lock()?.holds(g)?;
        Ok(Session {
            pool: self,
            owner: g.owner(),
        })
    }
}
impl Drop for Inner {
    fn drop(&mut self) {
        // A concurrent fork can hold the same description until exec.
        // Closing the final descriptor remains the fallback on error.
        if self.log.unlock().is_err() {
            eprintln!("pool lock will remain until the last descriptor closes");
        }
    }
}
impl Inner {
    fn files(dir: &Path, create: bool) -> Result<Self, Error> {
        let open = |name: &str| {
            OpenOptions::new()
                .create_new(create)
                .read(true)
                .write(true)
                .open(dir.join(name))
        };
        let log = open("decisions")?;
        log.try_lock().map_err(|_| Error::Storage)?;
        let disk = open("pool")?;
        Ok(Self {
            disk,
            log,
            healthy: true,
            size: 0,
            count: 0,
            position: 0,
            floors: BTreeMap::new(),
            segments: BTreeMap::new(),
            disks: BTreeMap::new(),
            seen: BTreeSet::new(),
            pending: BTreeMap::new(),
            agreed: BTreeMap::new(),
        })
    }
    fn encode(&self, row: Record) -> [u8; ENTRY] {
        let mut b = [0; ENTRY];
        for (i, v) in row.iter().enumerate() {
            b[i * 8..i * 8 + 8].copy_from_slice(&v.to_le_bytes());
        }
        let hash = Sha256::new()
            .chain_update(self.position.to_le_bytes())
            .chain_update(&b[..ENTRY - 32])
            .finalize();
        b[ENTRY - 32..].copy_from_slice(&hash);
        b
    }
    pub(crate) fn append(&mut self, row: Record) -> Reply {
        self.healthy = false;
        self.log.write_all(&self.encode(row))?;
        self.log.sync_all()?;
        self.apply(row)?;
        self.healthy = true;
        Ok(())
    }
    fn apply(&mut self, row: Record) -> Reply {
        let [kind, a, b, c, d, e, ..] = row;
        if (self.position == 0) != (kind == INIT) {
            return Err(Error::Storage);
        }
        match kind {
            INIT => {
                self.size = a;
                self.count = b;
            }
            ASSIGN => {
                self.segments.insert(
                    c,
                    Segment {
                        machine: a,
                        volume: b,
                        index: c,
                        generation: d,
                    },
                );
            }
            FENCE | OPEN => {
                self.pending.remove(&a);
                let owner = Owner {
                    machine: a,
                    epoch: b,
                    lane: Lane { writer: c, boot: d },
                };
                self.floors.insert(
                    a,
                    Floor {
                        owner,
                        open: (kind == OPEN).then_some(e),
                    },
                );
            }
            PASS => {
                self.seen.insert(Name {
                    machine: a,
                    queue: b.try_into().map_err(|_| Error::Storage)?,
                    place: c,
                });
            }
            BATCH => {
                let there = self.disks.entry(a).or_default();
                if b != there.len() as u64 + 1 {
                    return Err(Error::Storage);
                }
                there.push(from_words([c, d, e, row[6]]));
            }
            _ => self.save_record(row)?,
        }
        self.position += 1;
        Ok(())
    }
    pub(crate) fn record(&mut self, o: Owner, save: Option<u64>) -> Reply {
        self.append([
            if save.is_some() { OPEN } else { FENCE },
            o.machine,
            o.epoch,
            o.lane.writer,
            o.lane.boot,
            save.unwrap_or(0),
            0,
            0,
            0,
        ])
    }
    /// The last batch that the pool has of this machine's disk.
    pub(crate) fn end(&self, machine: u64) -> End {
        let there = self.disks.get(&machine).map_or(&[][..], Vec::as_slice);
        End {
            number: there.len() as u64,
            chain: there.last().copied().unwrap_or_default(),
        }
    }
    /// Adds one batch, on the drive before it counts. A batch that is there already is there once.
    pub(crate) fn add(&mut self, machine: u64, after: End, rows: &[Row]) -> Reply {
        let new = after.then(rows);
        if after != self.end(machine) {
            let there = self.disks.get(&machine).and_then(|d| {
                let place = usize::try_from(after.number).ok()?;
                d.get(place)
            });
            return if there == Some(&new.chain) {
                Ok(())
            } else {
                Err(Error::Invalid)
            };
        }
        self.rows(machine, rows)?;
        self.disk.sync_all()?;
        let [a, b, c, d] = words(new.chain);
        self.append([BATCH, machine, new.number, a, b, c, d, 0, 0])
    }
    /// The machine is open for this very grant, and two servers accepted it.
    pub(crate) fn holds(&self, g: &Grant) -> Reply {
        if g.accepted.count_ones() != 2 {
            return Err(Error::Stale);
        }
        self.active(g.owner()).map(drop)
    }
    fn active(&self, o: Owner) -> Result<u64, Error> {
        self.floors
            .get(&o.machine)
            .filter(|v| v.owner == o)
            .and_then(|v| v.open)
            .ok_or(Error::Stale)
    }
    fn check(&self, machine: u64, s: Segment, offset: u64, len: u64) -> Result<u64, Error> {
        if s.machine != machine || self.segments.get(&s.index) != Some(&s) {
            return Err(Error::Stale);
        }
        if len == 0 || offset.checked_add(len).is_none_or(|end| end > self.size) {
            return Err(Error::Invalid);
        }
        Ok(s.index * self.size + offset)
    }
    pub(crate) fn validate<'a>(
        &self,
        machine: u64,
        rows: impl IntoIterator<Item = &'a Row>,
    ) -> Reply {
        for r in rows {
            self.check(machine, r.segment, r.offset, r.bytes.len() as u64)?;
        }
        Ok(())
    }
    fn rows(&self, machine: u64, rows: &[Row]) -> Reply {
        self.validate(machine, rows)?;
        for r in rows {
            let at = self.check(machine, r.segment, r.offset, r.bytes.len() as u64)?;
            self.disk.write_all_at(&r.bytes, at)?;
        }
        Ok(())
    }
}
pub(crate) fn words(hash: [u8; 32]) -> [u64; 4] {
    std::array::from_fn(|i| u64::from_le_bytes(std::array::from_fn(|n| hash[8 * i + n])))
}
pub(crate) fn from_words(words: [u64; 4]) -> [u8; 32] {
    std::array::from_fn(|i| words[i / 8].to_le_bytes()[i % 8])
}
impl Session<'_> {
    pub fn owner(&self) -> Owner {
        self.owner
    }
    // DiskLand and Release. The same lock excludes Fence, Open and reassignment.
    pub(crate) fn land(&self, op: Operation, sink: &mut Sink<'_>) -> Reply {
        let mut inner = self.pool.lock()?;
        let save = inner.active(self.owner)?;
        let m = self.owner.machine;
        match op {
            Operation::Batch(from, after, rows) => {
                // A batch that no agreed save holds would be more than a rescue finds.
                let agreed = inner.agreed.get(&m).map_or(0, |a| a.end());
                if from != save || after.number >= agreed {
                    return Err(Error::Stale);
                }
                inner.add(m, after, &rows)
            }
            Operation::Frame(from, name, b) => {
                if from != save || inner.pending.contains_key(&m) {
                    return Err(Error::Stale);
                }
                if inner.seen.contains(&name) {
                    return Ok(());
                }
                // Reserve before passing. Death between these lines can lose a packet.
                let queue = u64::from(name.queue);
                inner.append([PASS, m, queue, name.place, 0, 0, 0, 0, 0])?;
                sink(name, &b)
            }
        }
    }
}

#[cfg(test)]
#[test]
fn reopen_while_an_inherited_descriptor_is_still_closing() {
    let dir = std::env::temp_dir().join(format!(
        "door2-lock-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    let pool = Pool::create(&dir, 4096, 1).unwrap();
    let inherited = pool.lock().unwrap().log.try_clone().unwrap();
    assert!(Pool::open(&dir).is_err());
    drop(pool);
    let reopened = Pool::open(&dir).expect("lock survived its receiver");
    drop(inherited);
    assert!(Pool::open(&dir).is_err());
    drop(reopened);
    std::fs::remove_dir_all(dir).unwrap();
}
