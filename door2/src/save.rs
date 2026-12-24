// SPDX-License-Identifier: Apache-2.0
//! Two flat slots per memory. Only the checked pair can advance the receiver.
use crate::{
    card::{Card, Gone, Lane, Region, Slot},
    image::Image,
    receiver::{Inner, Pool, Record, from_words, words},
    vote::{Grant, Head, Owner},
    wire::Error,
};
use sha2::{Digest, Sha256};

pub const PAGE: usize = 4096;
const HEADER: usize = 8 * 7;
const CHUNK: usize = 65536;
const STAGE: u64 = 6;
const AGREE: u64 = 7;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Failure {
    Layout,
    Stale,
    Storage,
    Mirror(usize, Gone),
}
impl From<Error> for Failure {
    fn from(_: Error) -> Self {
        Self::Storage
    }
}

/// The region starts on an eight-byte boundary. Each slot begins with
/// the save number, then the exact bytes, identity and page hashes.
pub fn space(len: usize) -> Result<usize, Failure> {
    if len == 0 {
        return Err(Failure::Layout);
    }
    let table = len.div_ceil(PAGE) * 32;
    len.checked_add(8 + HEADER + table)
        .and_then(|n| n.checked_next_multiple_of(8))
        .and_then(|n| n.checked_mul(2))
        .filter(|n| *n <= isize::MAX as usize)
        .ok_or(Failure::Layout)
}

/// The name of a machine's state. The same bytes have the same name in the vote, in both memories and in the pool's
/// record, whoever wrote them and wherever they lie.
pub(crate) fn name(machine: u64, save: u64, sent: u64, bytes: &[u8]) -> [u8; 32] {
    sum(machine, save, sent, bytes.len(), &hashes(bytes))
}
fn sum(machine: u64, save: u64, sent: u64, len: usize, table: &[u8]) -> [u8; 32] {
    let mut hash = Sha256::new();
    hash.update(b"door2/save/2");
    for n in [machine, save, sent, len as u64] {
        hash.update(n.to_le_bytes());
    }
    hash.update(table);
    hash.finalize().into()
}

/// A state and its place in both memories.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Agreed {
    machine: u64,
    pub(crate) head: Head,
    generation: u64,
    len: usize,
    slot: usize,
    end: u64,
}

impl Agreed {
    /// Where a state goes that is not the newest agreed one: beside it, so that both can be read.
    pub(crate) fn beside(
        last: Option<Self>,
        machine: u64,
        head: Head,
        generation: u64,
        image: &Image,
    ) -> Option<Self> {
        let len = image.bytes().len();
        if last.is_some_and(|a| a.generation != generation || a.len != len) || space(len).is_err() {
            return None;
        }
        Some(Self {
            machine,
            head,
            generation,
            len,
            slot: last.map_or(0, |a| 1 - a.slot),
            end: image.end().number,
        })
    }
    /// The two places where the memories can have the state `head`.
    pub(crate) fn places(self, head: Head) -> [Self; 2] {
        [0, 1].map(|slot| Self { head, slot, ..self })
    }
    pub(crate) fn ends(self, image: &Image) -> Self {
        Self {
            end: image.end().number,
            ..self
        }
    }
    pub(crate) fn end(self) -> u64 {
        self.end
    }
    pub(crate) fn pages(self) -> usize {
        self.len.div_ceil(PAGE)
    }
    pub fn number(self) -> u64 {
        self.head.save
    }
    pub fn head(self) -> Head {
        self.head
    }
    pub fn digest(self) -> [u8; 32] {
        self.head.digest
    }
    pub fn offset(self) -> usize {
        self.slot * (space(self.len).expect("checked layout") / 2)
    }
    pub(crate) fn region(self) -> Region {
        Region {
            machine: self.machine,
            generation: self.generation,
            slot: Slot::Saves,
        }
    }
    fn header(self, memory: usize) -> Vec<u8> {
        [
            self.machine,
            self.head.save,
            self.head.sent,
            self.generation,
            self.len as u64,
            self.slot as u64,
            memory as u64,
        ]
        .into_iter()
        .flat_map(u64::to_le_bytes)
        .collect()
    }
    fn hash(self, table: &[u8]) -> [u8; 32] {
        let h = self.head;
        sum(self.machine, h.save, h.sent, self.len, table)
    }
    fn word(self, c: &mut dyn Card, lane: Lane) -> Result<(), Gone> {
        c.check_page(
            self.region(),
            lane,
            self.offset(),
            &self.number().to_le_bytes(),
        )
    }
    pub(crate) fn table(self, c: &mut dyn Card, n: usize, lane: Lane) -> Result<Vec<u8>, Gone> {
        self.word(c, lane)?;
        let at = self.offset() + 8 + self.len;
        c.check_page(self.region(), lane, at, &self.header(n))?;
        let mut table = vec![0; self.pages() * 32];
        for (i, chunk) in table.chunks_mut(CHUNK).enumerate() {
            let off = at + HEADER + i * CHUNK;
            let b = c.read(self.region(), lane, off, chunk.len())?;
            if b.len() != chunk.len() {
                return Err(Gone::Changed);
            }
            c.check_page(self.region(), lane, off, &b)?;
            chunk.copy_from_slice(&b);
        }
        if self.hash(&table) != self.digest() {
            return Err(Gone::Changed);
        }
        self.word(c, lane)?;
        Ok(table)
    }
    pub(crate) fn page(
        self,
        c: &mut dyn Card,
        lane: Lane,
        i: usize,
        hash: &[u8],
    ) -> Result<Vec<u8>, Gone> {
        let off = self.offset() + 8 + i * PAGE;
        let len = (self.len - i * PAGE).min(PAGE);
        let b = c.read(self.region(), lane, off, len)?;
        if b.len() != len || &Sha256::digest(&b)[..] != hash {
            return Err(Gone::Changed);
        }
        c.check_page(self.region(), lane, off, &b)?;
        Ok(b)
    }
    fn verify(self, c: &mut dyn Card, n: usize, lane: Lane) -> Result<(), Gone> {
        let table = self.table(c, n, lane)?;
        for (i, hash) in table.as_chunks::<32>().0.iter().enumerate() {
            self.page(c, lane, i, hash)?;
        }
        self.word(c, lane)
    }
    pub(crate) fn holds(self, bytes: &[u8]) -> bool {
        bytes.len() == self.len && self.hash(&hashes(bytes)) == self.digest()
    }
    pub fn check(self, c: &mut dyn Card, n: usize, lane: Lane, bytes: &[u8]) -> Result<(), Gone> {
        if n >= 2 || !self.holds(bytes) {
            return Err(Gone::Changed);
        }
        self.verify(c, n, lane)
    }

    pub(crate) fn write(
        self,
        c: &mut dyn Card,
        n: usize,
        lane: Lane,
        bytes: &[u8],
        table: &[u8],
        dirty: &[bool],
    ) -> Result<(), Gone> {
        let r = self.region();
        let off = self.offset();
        c.write(r, lane, off, &0u64.to_le_bytes())?;
        for (i, b) in bytes.chunks(PAGE).enumerate() {
            if dirty[i] {
                c.write(r, lane, off + 8 + i * PAGE, b)?;
            }
        }
        let at = off + 8 + self.len;
        for (i, chunk) in table.chunks(CHUNK).enumerate() {
            c.write(r, lane, at + HEADER + i * CHUNK, chunk)?;
        }
        c.write(r, lane, at, &self.header(n))?;
        c.write(r, lane, off, &self.number().to_le_bytes())
    }
}
pub(crate) fn hashes(bytes: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(bytes.len().div_ceil(PAGE) * 32);
    for b in bytes.chunks(PAGE) {
        out.extend_from_slice(&Sha256::digest(b));
    }
    out
}

// STAGE closes output. AGREE is a receipt for two memory votes, never an extra vote. While the machine is open both
// are of a save that its owner made. While it is closed they are of the state from which the next owner starts it.
impl Inner {
    pub(crate) fn save_record(&mut self, row: Record) -> Result<(), Error> {
        let [kind, m, a, b, c, d, e, f, g] = row;
        let floor = self.floors.get_mut(&m).ok_or(Error::Storage)?;
        match kind {
            STAGE => {
                let len = usize::try_from(e).map_err(|_| Error::Storage)?;
                let follows = match floor.open {
                    Some(open) => a == floor.owner.epoch && b > open && c == 0,
                    None => a < floor.owner.epoch,
                };
                if space(len).is_err() || f > 1 || d == 0 || !follows {
                    return Err(Error::Storage);
                }
                let head = Head {
                    owner: a,
                    save: b,
                    sent: c,
                    digest: [0; 32],
                };
                let staged = Agreed {
                    machine: m,
                    head,
                    generation: d,
                    len,
                    slot: f as usize,
                    end: g,
                };
                self.pending.insert(m, staged);
            }
            AGREE => {
                let mut agreed = self.pending.remove(&m).ok_or(Error::Storage)?;
                agreed.head.digest = from_words([a, b, c, d]);
                if floor.open.is_some() {
                    floor.open = Some(agreed.number());
                }
                self.agreed.insert(m, agreed);
            }
            _ => return Err(Error::Storage),
        }
        Ok(())
    }
    fn stage(&mut self, a: Agreed) -> Result<(), Error> {
        let h = a.head;
        self.append([
            STAGE,
            a.machine,
            h.owner,
            h.save,
            h.sent,
            a.generation,
            a.len as u64,
            a.slot as u64,
            a.end,
        ])
    }
    fn agree(&mut self, a: Agreed) -> Result<(), Error> {
        let [w, x, y, z] = words(a.digest());
        self.append([AGREE, a.machine, w, x, y, z, 0, 0, 0])
    }
    /// Opens the machine for `owner` from the state that lies at `from`. That is the newest agreed one from now on, so
    /// the owner's saves go beside it.
    pub(crate) fn open(&mut self, owner: Owner, from: Agreed) -> Result<(), Error> {
        self.stage(from)?;
        self.agree(from)?;
        self.record(owner, Some(from.number()))
    }
}
impl Pool {
    pub fn agreed(&self, machine: u64) -> Result<Option<Agreed>, Failure> {
        Ok(self.lock()?.agreed.get(&machine).copied())
    }
}

pub enum Written<'a> {
    /// Includes a failed or incomplete query of the kernel's marks.
    All,
    Pages(&'a [usize]),
}
pub struct Pending(Agreed);
pub struct Saver {
    owner: Owner,
    last: Agreed,
    dirty: [Vec<bool>; 2],
}
impl Saver {
    /// The start that opened the machine has recorded the state which it began from.
    pub fn new(pool: &Pool, grant: &Grant) -> Result<Self, Failure> {
        let owner = pool.session(grant).map_err(|_| Failure::Stale)?.owner();
        let last = pool.agreed(owner.machine)?.ok_or(Failure::Stale)?;
        Ok(Self {
            owner,
            last,
            dirty: std::array::from_fn(|_| vec![true; last.pages()]),
        })
    }
    fn current(&self, inner: &Inner, number: u64) -> Result<(), Failure> {
        let m = self.owner.machine;
        let active = inner
            .floors
            .get(&m)
            .filter(|f| f.owner == self.owner)
            .and_then(|f| f.open);
        if active.is_none_or(|v| number <= v) || inner.agreed.get(&m) != Some(&self.last) {
            return Err(Failure::Stale);
        }
        Ok(())
    }
    /// An abandoned stage owns no output. Keep its marks until agreement.
    pub fn stage(
        &mut self,
        pool: &Pool,
        mem: [&mut dyn Card; 2],
        number: u64,
        image: &Image,
        written: Written<'_>,
    ) -> Result<Pending, Failure> {
        let bytes = image.bytes();
        let m = self.owner.machine;
        let table = hashes(bytes);
        let head = Head {
            owner: self.owner.epoch,
            save: number,
            sent: 0,
            digest: sum(m, number, 0, bytes.len(), &table),
        };
        let place = Agreed::beside(Some(self.last), m, head, self.last.generation, image);
        let Some(a) = place.filter(
            |_| !matches!(written, Written::Pages(p) if p.iter().any(|&i| i >= self.last.pages())),
        ) else {
            for list in &mut self.dirty {
                list.fill(true)
            }
            return Err(Failure::Layout);
        };
        // Both targets missed these writes. Only agreement clears one list.
        for list in &mut self.dirty {
            match written {
                Written::All => list.fill(true),
                Written::Pages(pages) => {
                    for &i in pages {
                        list[i] = true
                    }
                }
            }
        }
        let mut inner = pool.lock()?;
        self.current(&inner, number)?;
        if inner.pending.get(&m).is_some_and(|p| p.number() >= number) {
            return Err(Failure::Stale);
        }
        inner.stage(a)?;
        for (n, c) in mem.into_iter().enumerate() {
            a.write(c, n, self.owner.lane, bytes, &table, &self.dirty[a.slot])
                .map_err(|e| Failure::Mirror(n, e))?;
        }
        Ok(Pending(a))
    }
    pub fn agree(
        &mut self,
        pool: &Pool,
        mem: [&mut dyn Card; 2],
        Pending(a): Pending,
    ) -> Result<Agreed, Failure> {
        let mut inner = pool.lock()?;
        self.current(&inner, a.number())?;
        // The record of a stage has no digest yet.
        let mut staged = a;
        staged.head.digest = [0; 32];
        if inner.pending.get(&a.machine) != Some(&staged) {
            return Err(Failure::Stale);
        }
        for (n, c) in mem.into_iter().enumerate() {
            if let Err(e) = a.verify(c, n, self.owner.lane) {
                self.dirty[a.slot].fill(true);
                return Err(Failure::Mirror(n, e));
            }
        }
        inner.agree(a)?;
        self.last = a;
        self.dirty[a.slot].fill(false);
        Ok(a)
    }
    pub fn publish(
        &mut self,
        pool: &Pool,
        [one, two]: [&mut dyn Card; 2],
        number: u64,
        image: &Image,
        written: Written<'_>,
    ) -> Result<Agreed, Failure> {
        let offer = self.stage(pool, [one, two], number, image, written)?;
        self.agree(pool, [one, two], offer)
    }
}
