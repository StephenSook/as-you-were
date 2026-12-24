// SPDX-License-Identifier: Apache-2.0
//! Two flat slots per memory. Only the checked pair can advance the receiver.
use crate::{
    card::{Card, Gone, Lane, Region, Slot},
    receiver::{Inner, Pool},
    vote::{Grant, Owner},
    wire::Error,
};
use sha2::{Digest, Sha256};

pub const PAGE: usize = 4096;
const HEADER: usize = 8 * 9;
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

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Agreed {
    pub(crate) owner: Owner,
    pub(crate) number: u64,
    pub(crate) generation: u64,
    pub(crate) len: usize,
    slot: usize,
    pub(crate) digest: [u8; 32],
}

impl Agreed {
    pub fn number(self) -> u64 {
        self.number
    }
    pub fn owner(self) -> Owner {
        self.owner
    }
    pub fn digest(self) -> [u8; 32] {
        self.digest
    }
    pub fn offset(self) -> usize {
        self.slot * (space(self.len).expect("checked layout") / 2)
    }
    pub(crate) fn region(self) -> Region {
        Region {
            machine: self.owner.machine,
            generation: self.generation,
            slot: Slot::Saves,
        }
    }
    fn header(self, memory: usize) -> Vec<u8> {
        let o = self.owner;
        [
            o.machine,
            o.epoch,
            o.lane.writer,
            o.lane.boot,
            self.number,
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
        // The last word labels the physical copy. Both voters bind the same image.
        Sha256::new()
            .chain_update(b"door2/save/1")
            .chain_update(&self.header(0)[..HEADER - 8])
            .chain_update(table)
            .finalize()
            .into()
    }
    fn word(self, c: &mut dyn Card, lane: Lane) -> Result<(), Gone> {
        c.check_page(
            self.region(),
            lane,
            self.offset(),
            &self.number.to_le_bytes(),
        )
    }
    pub(crate) fn table(self, c: &mut dyn Card, n: usize, lane: Lane) -> Result<Vec<u8>, Gone> {
        self.word(c, lane)?;
        let at = self.offset() + 8 + self.len;
        c.check_page(self.region(), lane, at, &self.header(n))?;
        let mut table = vec![0; self.len.div_ceil(PAGE) * 32];
        for (i, chunk) in table.chunks_mut(CHUNK).enumerate() {
            let off = at + HEADER + i * CHUNK;
            let b = c.read(self.region(), lane, off, chunk.len())?;
            if b.len() != chunk.len() {
                return Err(Gone::Changed);
            }
            c.check_page(self.region(), lane, off, &b)?;
            chunk.copy_from_slice(&b);
        }
        if self.hash(&table) != self.digest {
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
        bytes.len() == self.len && self.hash(&hashes(bytes)) == self.digest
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
        c.write(r, lane, off, &self.number.to_le_bytes())
    }
}
fn hashes(bytes: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(bytes.len().div_ceil(PAGE) * 32);
    for b in bytes.chunks(PAGE) {
        out.extend_from_slice(&Sha256::digest(b));
    }
    out
}

// STAGE closes output. AGREE is a receipt for two memory votes, never
// an extra vote. Both records replay under the same persisted open owner.
impl Inner {
    pub(crate) fn save_record(&mut self, [kind, m, b, c, d, e]: [u64; 6]) -> Result<(), Error> {
        let floor = self.floors.get_mut(&m).ok_or(Error::Storage)?;
        let open = floor.open.ok_or(Error::Storage)?;
        match kind {
            STAGE => {
                let len = usize::try_from(d).map_err(|_| Error::Storage)?;
                if space(len).is_err() || e > 1 || c == 0 || b <= open {
                    return Err(Error::Storage);
                }
                self.pending.insert(
                    m,
                    Agreed {
                        owner: floor.owner,
                        number: b,
                        generation: c,
                        len,
                        slot: e as usize,
                        digest: [0; 32],
                    },
                );
            }
            AGREE => {
                let mut a = self.pending.remove(&m).ok_or(Error::Storage)?;
                if a.owner != floor.owner {
                    return Err(Error::Storage);
                }
                for (chunk, v) in a.digest.as_chunks_mut::<8>().0.iter_mut().zip([b, c, d, e]) {
                    chunk.copy_from_slice(&v.to_le_bytes());
                }
                floor.open = Some(a.number);
                self.agreed.insert(m, a);
            }
            _ => return Err(Error::Storage),
        }
        Ok(())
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
    generation: u64,
    len: usize,
    last: Option<Agreed>,
    dirty: [Vec<bool>; 2],
}
impl Saver {
    pub fn new(pool: &Pool, grant: &Grant, generation: u64, len: usize) -> Result<Self, Failure> {
        space(len)?;
        let owner = pool.session(grant).map_err(|_| Failure::Stale)?.owner();
        let last = pool.agreed(owner.machine)?;
        if generation == 0 || last.is_some_and(|a| a.generation != generation || a.len != len) {
            return Err(Failure::Layout);
        }
        Ok(Self {
            owner,
            generation,
            len,
            last,
            dirty: std::array::from_fn(|_| vec![true; len.div_ceil(PAGE)]),
        })
    }
    fn current(&self, inner: &Inner, number: u64) -> Result<(), Failure> {
        let m = self.owner.machine;
        let active = inner
            .floors
            .get(&m)
            .filter(|f| f.owner == self.owner)
            .and_then(|f| f.open);
        if active.is_none_or(|v| number <= v) || inner.agreed.get(&m).copied() != self.last {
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
        bytes: &[u8],
        written: Written<'_>,
    ) -> Result<Pending, Failure> {
        let slot = self.last.map_or(0, |a| 1 - a.slot);
        if bytes.len() != self.len
            || matches!(written,Written::Pages(p) if p.iter().any(|&i|i>=self.dirty[0].len()))
        {
            for list in &mut self.dirty {
                list.fill(true)
            }
            return Err(Failure::Layout);
        }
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
        let table = hashes(bytes);
        let mut a = Agreed {
            owner: self.owner,
            generation: self.generation,
            number,
            len: self.len,
            slot,
            digest: [0; 32],
        };
        a.digest = a.hash(&table);
        let mut inner = pool.lock()?;
        self.current(&inner, number)?;
        let m = self.owner.machine;
        if inner.pending.get(&m).is_some_and(|p| p.number >= number) {
            return Err(Failure::Stale);
        }
        inner.append([
            STAGE,
            m,
            number,
            self.generation,
            self.len as u64,
            slot as u64,
        ])?;
        for (n, c) in mem.into_iter().enumerate() {
            a.write(c, n, self.owner.lane, bytes, &table, &self.dirty[slot])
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
        self.current(&inner, a.number)?;
        let m = self.owner.machine;
        if inner.pending.get(&m)
            != Some(&Agreed {
                digest: [0; 32],
                ..a
            })
        {
            return Err(Failure::Stale);
        }
        for (n, c) in mem.into_iter().enumerate() {
            if let Err(e) = a.verify(c, n, self.owner.lane) {
                self.dirty[a.slot].fill(true);
                return Err(Failure::Mirror(n, e));
            }
        }
        let words: &[[u8; 8]; 4] = a.digest.as_chunks::<8>().0.try_into().unwrap();
        let [b, c, d, e] = words.map(u64::from_le_bytes);
        inner.append([AGREE, m, b, c, d, e])?;
        self.last = Some(a);
        self.dirty[a.slot].fill(false);
        Ok(a)
    }
    pub fn publish(
        &mut self,
        pool: &Pool,
        [one, two]: [&mut dyn Card; 2],
        number: u64,
        bytes: &[u8],
        written: Written<'_>,
    ) -> Result<Agreed, Failure> {
        let offer = self.stage(pool, [one, two], number, bytes, written)?;
        self.agree(pool, [one, two], offer)
    }
}
