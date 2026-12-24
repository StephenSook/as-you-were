// SPDX-License-Identifier: Apache-2.0
//! A stopped machine as one run of bytes: its memory and processors, the batches of its disk that the pool may lack,
//! and the answers that wait. These bytes lie in two memories, and the vote names them.
use crate::{
    receiver::Row,
    save::{Agreed, name},
    vote::{Head, Held, Won},
    wire::{Client, Error, Input, Reply, SendFrame, put, put_rows},
};
use Error::Invalid;
use sha2::{Digest, Sha256};

/// The log of a machine's disk up to one batch: its number, and a check value over it and all batches before it.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct End {
    pub number: u64,
    pub chain: [u8; 32],
}
impl End {
    pub fn then(self, rows: &[Row]) -> Self {
        let mut b = self.chain.to_vec();
        put(&mut b, &[self.number]);
        put_rows(&mut b, rows);
        Self {
            number: self.number + 1,
            chain: Sha256::digest(&b).into(),
        }
    }
}

/// The batches that a machine wrote to its disk after `after`, in their order.
#[derive(Debug, Default)]
pub struct Tail {
    pub after: End,
    pub batches: Vec<Vec<Row>>,
}

pub struct Frame {
    pub held: Held,
    pub queue: u16,
    pub place: u64,
    pub bytes: Vec<u8>,
}

/// Nothing in it changes any more, so what was checked stays what it was.
pub struct Image {
    bytes: Vec<u8>,
    state: usize,
    batches: Vec<Vec<Row>>,
    ends: Vec<End>,
    held: Vec<Frame>,
}
impl Image {
    /// All images of a machine have the length `len`. The state comes first, so its pages keep their places.
    pub fn new(state: Vec<u8>, disk: &Tail, held: &[Frame], len: usize) -> Result<Self, Error> {
        let mut rest = Vec::new();
        put(&mut rest, &[disk.after.number]);
        rest.extend(disk.after.chain);
        put(&mut rest, &[disk.batches.len() as u64]);
        for rows in &disk.batches {
            put_rows(&mut rest, rows);
        }
        put(&mut rest, &[held.len() as u64]);
        for f in held {
            let known = u64::from(f.held.identifiable);
            let size = f.bytes.len() as u64;
            put(
                &mut rest,
                &[f.held.made, known, f.queue.into(), f.place, size],
            );
            rest.extend(&f.bytes);
        }
        let lengths = [state.len() as u64, rest.len() as u64];
        let mut bytes = state;
        bytes.extend(rest);
        let room = len.checked_sub(16).filter(|n| *n >= bytes.len());
        bytes.resize(room.ok_or(Invalid)?, 0);
        put(&mut bytes, &lengths);
        Self::from_bytes(bytes)
    }
    pub fn from_bytes(bytes: Vec<u8>) -> Result<Self, Error> {
        let (body, lengths) = bytes.split_last_chunk::<16>().ok_or(Invalid)?;
        let mut lengths = Input(lengths);
        let mut length = || usize::try_from(lengths.number()?).map_err(|_| Invalid);
        let (state, rest) = (length()?, length()?);
        let rest = body.get(state..).and_then(|b| b.get(..rest));
        let mut input = Input(rest.filter(|_| state != 0).ok_or(Invalid)?);
        let after = End {
            number: input.number()?,
            chain: input.chain()?,
        };
        let mut ends = vec![after];
        let mut batches = Vec::new();
        for _ in 0..input.number()? {
            let rows = input.rows()?;
            ends.push(ends[batches.len()].then(&rows));
            batches.push(rows);
        }
        let mut held = Vec::new();
        for _ in 0..input.number()? {
            held.push(Frame {
                held: Held {
                    made: input.number()?,
                    identifiable: input.number()? != 0,
                },
                queue: input.number()?.try_into().map_err(|_| Invalid)?,
                place: input.number()?,
                bytes: input.bytes()?,
            });
        }
        if !input.0.is_empty() || held.iter().any(|f| f.held.made == 0) {
            return Err(Invalid);
        }
        Ok(Self {
            bytes,
            state,
            batches,
            ends,
            held,
        })
    }
    pub fn bytes(&self) -> &[u8] {
        &self.bytes
    }
    pub fn into_bytes(self) -> Vec<u8> {
        self.bytes
    }
    pub fn state(&self) -> &[u8] {
        &self.bytes[..self.state]
    }
    /// The last batch that the machine wrote before it was stopped.
    pub fn end(&self) -> End {
        self.ends[self.batches.len()]
    }
    pub(crate) fn rows(&self) -> impl Iterator<Item = &Row> {
        self.batches.iter().flatten()
    }
    /// What a disk that ends at `end` lacks. None if that is no beginning of this image's disk.
    pub(crate) fn lacks(&self, end: End) -> Option<&[Vec<Row>]> {
        let there = self.ends.iter().position(|e| *e == end)?;
        Some(&self.batches[there..])
    }
    pub(crate) fn held(&self) -> &[Frame] {
        &self.held
    }
    // The same bytes can be carried under a newer owner number.
    pub fn head(&self, machine: u64, owner: u64, save: u64, sent: u64) -> Head {
        Head {
            owner,
            save,
            sent,
            digest: name(machine, save, sent, &self.bytes),
        }
    }
    /// Hands the pool the batches of this image. That is allowed once the save that holds them is agreed, so the pool
    /// never has what a rescue would not find.
    pub fn push<F: FnMut(&[u8]) -> Reply>(&self, saved: Agreed, pool: &mut Client<F>) -> Reply {
        if pool.save != saved.number() || !saved.holds(&self.bytes) {
            return Err(Invalid);
        }
        for (after, rows) in self.ends.iter().zip(&self.batches) {
            pool.batch(*after, rows)?;
        }
        Ok(())
    }
    // Release. Only answers in this exact agreed copy may leave.
    pub fn release(&self, won: Won, sender: &mut impl SendFrame) -> Result<usize, Error> {
        let o = won.grant.owner();
        let h = won.from;
        if self.head(o.machine, h.owner, h.save, h.sent) != h {
            return Err(Invalid);
        }
        let mut offered = 0;
        for f in &self.held {
            if f.held.may_release(o.epoch, h.owner) {
                sender.send(o.epoch, f.queue, f.place, &f.bytes)?;
                offered += 1;
            }
        }
        Ok(offered)
    }
}
