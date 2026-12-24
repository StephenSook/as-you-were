//! How far each transmit queue of a machine's nets has taken frames, for a
//! net whose frames this vmm sends itself: how many, and where the ring stood
//! after the last one. It is written before a frame is marked used, so a vmm
//! that comes after this one goes on counting where this one stood. Which
//! frames that vmm takes, the ring says: a frame leaves only after it is
//! marked used there, and one that is marked used is taken by no later vmm.
//!
//! The file `sent`, little-endian: a page of 4096 bytes (`virtax-s`, u32
//! version, 2; at 64 for each of 8 nets the first 8 bytes of its name's SHA-256,
//! 0 for none), then for each of these nets 64 words of 8 bytes, one for each
//! queue. A word: the frames taken so far in the upper 48 bits, the ring's
//! used index after the last of them in the lower 16; 0 before the first.
//!
//! x86 makes a processor's stores visible in their order: who sees a frame
//! marked used in the ring sees the word written before it.

use std::path::Path;
use std::sync::Arc;
use std::sync::atomic::Ordering;

use sha2::{Digest, Sha256};

use super::record::{Mapped, PAGE, Unreadable};

pub const NETS: usize = 8;
pub const QUEUES: u16 = 64;
/// More frames than a queue sends.
pub const PLACES: u64 = 1 << 48;

const MAGIC: u64 = u64::from_le_bytes(*b"virtax-s");
/// 2 since a frame is marked used before it leaves. The words of version 1
/// were written by a vmm that sent a frame first and marked it used after:
/// taken up by this vmm, the frame that had left and was not yet marked
/// would be taken from the ring and sent again. No vmm of that form is in
/// use, so its words are refused and not converted.
const VERSION: u32 = 2;
const SENT_BEFORE_USED: u32 = 1;
const NAMES: usize = 64;
const EACH: usize = QUEUES as usize * 8;

/// Why what a net has sent cannot be kept.
#[derive(Debug, thiserror::Error)]
pub enum NoRoom {
    #[error("the net {0} has {1} transmit queues, and {QUEUES} are kept")]
    Queues(String, u16),
    #[error("it has more than {NETS} nets")]
    Nets,
}

/// Where a queue stood when its last frame was taken.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Stood {
    /// The place of the next frame.
    pub place: u64,
    /// The ring's used index once the last frame was marked used.
    pub used: u16,
}

fn key(net: &str) -> u64 {
    let name = Sha256::digest(net.as_bytes());
    let mut first = [0; 8];
    first.copy_from_slice(&name[..8]);
    u64::from_le_bytes(first).max(1)
}

/// The file, for all nets of a machine.
pub struct All {
    map: Arc<Mapped>,
    /// The nets whose words are still those of the vmm before.
    old: Vec<u64>,
}

impl All {
    pub fn create(path: &Path) -> std::io::Result<Self> {
        let map = Mapped::create(path, PAGE + NETS * EACH)?;
        map.word(8).store(VERSION, Ordering::Relaxed);
        map.long(0).store(MAGIC, Ordering::Release);
        Ok(Self {
            map: Arc::new(map),
            old: Vec::new(),
        })
    }

    /// Takes up what the vmm before wrote.
    pub fn open(path: &Path) -> Result<Self, Unreadable> {
        let map = Mapped::open(path)?;
        if map.length() != PAGE + NETS * EACH || map.long(0).load(Ordering::Acquire) != MAGIC {
            return Err(Unreadable::Foreign);
        }
        match map.word(8).load(Ordering::Relaxed) {
            VERSION => {}
            SENT_BEFORE_USED => return Err(Unreadable::WordsBeforeUsed(SENT_BEFORE_USED)),
            other => return Err(Unreadable::Version(other)),
        }
        let names = (0..NETS).map(|net| map.long(NAMES + net * 8).load(Ordering::Acquire));
        let old = names.filter(|name| *name != 0).collect();
        Ok(Self {
            map: Arc::new(map),
            old,
        })
    }

    /// Whether the file held words of `net` when it was opened: what a vmm
    /// before this one wrote of that net.
    pub fn had(&self, net: &str) -> bool {
        self.old.contains(&key(net))
    }

    /// The words of `net`, which has `queues` transmit queues. The machine
    /// has the nets `has`: the words of another one can be taken.
    pub fn of<'a>(
        &mut self,
        net: &str,
        queues: u16,
        has: impl Iterator<Item = &'a str>,
    ) -> Result<Sent, NoRoom> {
        if queues > QUEUES {
            return Err(NoRoom::Queues(net.to_owned(), queues));
        }
        let (wanted, has) = (key(net), has.map(key).collect::<Vec<_>>());
        let name = |at: usize| self.map.long(NAMES + at * 8);
        let known = |at: &usize| name(*at).load(Ordering::Relaxed) == wanted;
        let free = |at: &usize| !has.contains(&name(*at).load(Ordering::Relaxed));
        let at = (0..NETS).find(known).or_else(|| (0..NETS).find(free));
        let at = at.ok_or(NoRoom::Nets)?;
        let sent = Sent {
            map: self.map.clone(),
            first: PAGE + at * EACH,
            queues,
        };
        let was = name(at).load(Ordering::Relaxed);
        let old = self.old.iter().position(|old| *old == was);
        // Once: a net of this name that is made later is another one.
        old.map(|old| self.old.swap_remove(old));
        if old.is_none() || was != wanted {
            name(at).store(0, Ordering::Release);
            for queue in 0..QUEUES {
                sent.word(queue).store(0, Ordering::Release);
            }
            name(at).store(wanted, Ordering::Release);
        }
        Ok(sent)
    }
}

/// The words of one net.
#[derive(Clone)]
pub struct Sent {
    map: Arc<Mapped>,
    first: usize,
    queues: u16,
}

impl Sent {
    fn word(&self, queue: u16) -> &std::sync::atomic::AtomicU64 {
        self.map.long(self.first + usize::from(queue) * 8)
    }

    /// To be called before a frame of `queue` leaves, or is dropped: `place`
    /// is that of the next one, `used` the ring's used index once this one is
    /// marked used. And as the queue starts, before its first frame, with
    /// where it stands.
    pub fn set(&self, queue: u16, place: u64, used: u16) {
        assert!(queue < self.queues && place < PLACES);
        self.word(queue)
            .store(place << 16 | u64::from(used), Ordering::Release);
    }

    /// What was set last, also by the vmm before.
    pub fn stood(&self, queue: u16) -> Option<Stood> {
        assert!(queue < self.queues);
        match self.word(queue).load(Ordering::Acquire) {
            0 => None,
            word => Some(Stood {
                place: word >> 16,
                used: word as u16,
            }),
        }
    }
}

#[cfg(test)]
#[path = "sent_tests.rs"]
mod tests;
