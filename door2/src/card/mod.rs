// SPDX-License-Identifier: Apache-2.0
//! A lane belongs to one writer boot. Unknown completions must be resolved by reading.
mod local;
mod played;
#[cfg(feature = "verbs")]
pub(crate) mod real;
pub use local::Local;
pub use played::{Fault, Played};
#[cfg(feature = "verbs")]
pub use real::Real;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
#[repr(u8)]
pub enum Slot {
    Memory,
    Disk,
    Votes,
    Log,
    Saves,
}
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Region {
    pub machine: u64,
    pub generation: u64,
    pub slot: Slot,
}
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
#[cfg_attr(feature = "verbs", derive(serde::Deserialize))]
pub struct Lane {
    pub writer: u64,
    pub boot: u64,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Gone {
    Stale,
    Changed,
    Closed,
    Range,
    ReadOnly,
    Uncertain,
    Reset,
    Refused,
    Configuration,
    Registration(Slot, i32),
    Transport(i32),
    Storage,
}

pub trait Card {
    /// Look again at the same bytes. Return an error if either read is unreliable.
    fn check_page(
        &mut self,
        region: Region,
        lane: Lane,
        offset: usize,
        expected: &[u8],
    ) -> Result<(), Gone> {
        for _ in 0..2 {
            if self.read(region, lane, offset, expected.len())? != expected {
                return Err(Gone::Changed);
            }
        }
        Ok(())
    }
    fn read(
        &mut self,
        region: Region,
        lane: Lane,
        offset: usize,
        len: usize,
    ) -> Result<Vec<u8>, Gone>;
    fn write(
        &mut self,
        region: Region,
        lane: Lane,
        offset: usize,
        bytes: &[u8],
    ) -> Result<(), Gone>;
    fn close(&mut self, writer: u64, boot: u64) -> Result<(), Gone>;
}

#[derive(Clone, Copy)]
pub(crate) struct Layout {
    pub machine: u64,
    pub generation: u64,
    pub lengths: [usize; 5],
}
impl Layout {
    fn range(
        &self,
        r: Region,
        off: usize,
        n: usize,
        write: bool,
    ) -> Result<std::ops::Range<usize>, Gone> {
        if r.machine != self.machine || r.generation != self.generation {
            return Err(Gone::Stale);
        }
        if write && matches!(r.slot, Slot::Memory | Slot::Disk) {
            return Err(Gone::ReadOnly);
        }
        let end = off.checked_add(n).ok_or(Gone::Range)?;
        if n == 0 || n > 65536 || end > self.lengths[r.slot as usize] {
            return Err(Gone::Range);
        }
        Ok(off..end)
    }
}
