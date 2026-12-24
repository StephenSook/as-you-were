// SPDX-License-Identifier: Apache-2.0
//! One checked exception to taking every function off the bus.
use sha2::{Digest, Sha256};
use std::{
    sync::mpsc::Receiver,
    time::{Duration, Instant},
};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Note {
    boot: String,
    run: u64,
    generation: u64,
    at: String,
    id: String,
    lanes: u64,
}

fn fits(s: &str, mask: &[u8]) -> bool {
    s.len() == mask.len()
        && s.bytes().zip(mask).all(|(b, &m)| match m {
            b'x' => b.is_ascii_hexdigit() && !b.is_ascii_uppercase(),
            _ => b == m,
        })
}

impl Note {
    pub const SIZE: usize = 128;
    pub fn new(boot: &str, run: u64, generation: u64, at: &str, id: &str) -> Option<Self> {
        if run == 0
            || generation == 0
            || !fits(boot, b"xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx")
            || !fits(at, b"xxxx:xx:xx.x")
            || at.as_bytes()[8] > b'1'
            || at.as_bytes()[11] > b'7'
            || !fits(id, b"xxxx:xxxx")
        {
            return None;
        }
        Some(Self {
            boot: boot.into(),
            run,
            generation,
            at: at.into(),
            id: id.into(),
            lanes: 1,
        })
    }

    pub fn write(&self, bytes: &mut [u8; Self::SIZE]) {
        bytes.fill(0);
        bytes[..8].copy_from_slice(b"AYWCARD1");
        bytes[8..44].copy_from_slice(self.boot.as_bytes());
        bytes[44..56].copy_from_slice(self.at.as_bytes());
        bytes[56..65].copy_from_slice(self.id.as_bytes());
        bytes[72..80].copy_from_slice(&self.run.to_le_bytes());
        bytes[80..88].copy_from_slice(&self.generation.to_le_bytes());
        bytes[88..96].copy_from_slice(&self.lanes.to_le_bytes());
        let sum = Sha256::digest(&bytes[..96]);
        bytes[96..].copy_from_slice(&sum);
    }

    /// Pass the dead kernel's identity and keeper generation from outside the note.
    pub fn read(bytes: &[u8], boot: &str, run: u64, generation: u64) -> Option<Self> {
        let b: &[u8; Self::SIZE] = bytes.try_into().ok()?;
        let mut n = Self::new(
            boot,
            run,
            generation,
            std::str::from_utf8(&b[44..56]).ok()?,
            std::str::from_utf8(&b[56..65]).ok()?,
        )?;
        n.lanes = u64::from_le_bytes(b[88..96].try_into().ok()?);
        let mut expected = [0; Self::SIZE];
        n.write(&mut expected);
        (n.lanes != 0 && expected == *b).then_some(n)
    }

    pub fn spare(&self, at: &str, id: &str, before_vote: impl FnOnce(&str) -> bool) -> bool {
        self.at == at && self.id == id && before_vote(at)
    }
}

pub const LIMIT: Duration = Duration::from_secs(5);
#[derive(Debug, Copy, Clone, PartialEq, Eq)]
pub enum Door {
    Here,
    Away,
}
#[derive(Debug, Copy, Clone, PartialEq, Eq)]
pub enum Stop {
    NoVote,
    Record,
    Bus,
}

#[must_use]
pub struct Wait(Instant);
impl Wait {
    pub fn begin() -> Self {
        Self(Instant::now())
    }

    /// Send once after the durable vote. Run this beside the keep path.
    /// Both callbacks must have their own bounds. Never skip the bus write
    /// on a disconnected channel or a failed record.
    pub fn finish(
        self,
        vote: Receiver<Door>,
        record: impl FnOnce(Option<Door>) -> bool,
        close_and_read: impl FnOnce() -> bool,
    ) -> Result<Door, Stop> {
        let choice = vote
            .recv_timeout(LIMIT.saturating_sub(self.0.elapsed()))
            .ok()
            .filter(|_| self.0.elapsed() < LIMIT);
        let recorded = record(choice);
        if !close_and_read() {
            return Err(Stop::Bus);
        }
        if !recorded {
            return Err(Stop::Record);
        }
        choice.ok_or(Stop::NoVote)
    }
}

#[cfg(feature = "verbs")]
impl Note {
    /// The caller opens the same dedicated, private extent for each change.
    /// Closing that handle releases its lock. Refuse a stale or torn record.
    pub(crate) fn change(&self, file: std::fs::File, add: bool) -> Result<(), crate::card::Gone> {
        use crate::card::Gone;
        use std::os::unix::fs::FileExt;
        file.try_lock().map_err(|_| Gone::Storage)?;
        let mut raw = [0; Self::SIZE];
        file.read_exact_at(&mut raw, 0).map_err(|_| Gone::Storage)?;
        let mut next = self.clone();
        if raw != [0; Self::SIZE] {
            let old = Self::read(&raw, &self.boot, self.run, self.generation).ok_or(Gone::Stale)?;
            if old.at != self.at || old.id != self.id {
                return Err(Gone::Stale);
            }
            next.lanes = if add {
                old.lanes.checked_add(1).ok_or(Gone::Range)?
            } else {
                old.lanes - 1
            };
        } else if !add {
            return Err(Gone::Stale);
        }
        let mut wanted = [0; Self::SIZE];
        if next.lanes != 0 {
            next.write(&mut wanted);
        }
        // An uncertain update cannot be retried as another increment or decrement.
        file.write_all_at(&wanted, 0)
            .and_then(|_| file.sync_all())
            .and_then(|_| file.read_exact_at(&mut raw, 0))
            .map_err(|_| Gone::Uncertain)?;
        if raw != wanted {
            return Err(Gone::Uncertain);
        }
        Ok(())
    }
}
