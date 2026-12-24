//! A record in a file that outlives this vmm: two slots, of which the newer
//! whole one counts, so that an end in the middle of a write leaves the
//! record before it.
//!
//! The file, little-endian: a page of 4096 bytes (`virtax-k`, u32 version,
//! u32 bytes of a slot; at 64 the counts: u64 writes, u64 nanoseconds they
//! took, u64 the longest took; at 88 u64 the bytes of a record that did not
//! fit, 0 when the last one did; at 96 u64 since when it does again, in
//! milliseconds since 1970), then the two slots. A slot: u64 number (0
//! while it is written), u64 length of the body, SHA-256 over number, length
//! and body, then at 64 the body.

use std::fs::{File, OpenOptions};
use std::io::{ErrorKind, Write};
use std::os::fd::AsRawFd;
use std::path::Path;
use std::sync::atomic::{AtomicU32, AtomicU64, Ordering, fence};
use std::time::Instant;

use sha2::{Digest, Sha256};

pub const PAGE: usize = 4096;
const MAGIC: [u8; 8] = *b"virtax-k";
const VERSION: u32 = 1;
const COUNTS: usize = 64;
const TOO_LARGE: usize = 88;
const FITS_SINCE: usize = 96;
const BODY: usize = 64;

/// A file mapped to be written through, for as long as this lives.
pub struct Mapped {
    base: *mut u8,
    length: usize,
    survives: bool,
}

// SAFETY: the mapping is this value's own until it is dropped; what is shared of it is reached through atomics.
unsafe impl Send for Mapped {}
// SAFETY: as above; a plain write to it needs &mut self.
unsafe impl Sync for Mapped {}

impl Mapped {
    /// Makes `path` new, `length` bytes of zeroes, and maps it. The zeroes are
    /// written and not left out: on a file system of kept memory a page that
    /// first gets its place through a mapping is lost with the kernel.
    pub fn create(path: &Path, length: usize) -> std::io::Result<Self> {
        zeroes(path, length as u64)?;
        Self::open(path)
    }

    pub fn open(path: &Path) -> std::io::Result<Self> {
        let file = OpenOptions::new().read(true).write(true).open(path)?;
        let length = usize::try_from(file.metadata()?.len())
            .map_err(|_| std::io::Error::from(ErrorKind::FileTooLarge))?;
        let map = |flags| {
            // SAFETY: a new shared mapping of the whole of an open file, unmapped at drop.
            unsafe {
                libc::mmap(
                    std::ptr::null_mut(),
                    length,
                    libc::PROT_READ | libc::PROT_WRITE,
                    flags,
                    file.as_raw_fd(),
                    0,
                )
            }
        };
        let mut base = map(libc::MAP_SHARED_VALIDATE | libc::MAP_SYNC);
        let survives = base != libc::MAP_FAILED;
        if !survives {
            base = map(libc::MAP_SHARED);
        }
        if base == libc::MAP_FAILED {
            return Err(std::io::Error::last_os_error());
        }
        Ok(Self {
            base: base.cast(),
            length,
            survives,
        })
    }

    /// Whether what is written is in the file's own memory at once, so that a
    /// panic of the kernel does not take it: only on a file system that maps
    /// its memory itself (DAX).
    pub fn survives(&self) -> bool {
        self.survives
    }

    pub fn length(&self) -> usize {
        self.length
    }

    /// The word of 8 bytes at `at`.
    pub fn long(&self, at: usize) -> &AtomicU64 {
        assert!(at.is_multiple_of(8) && at + 8 <= self.length);
        // SAFETY: inside the mapping and aligned, checked above; it is only ever reached as an atomic.
        unsafe { &*self.base.add(at).cast::<AtomicU64>() }
    }

    /// The word of 4 bytes at `at`.
    pub fn word(&self, at: usize) -> &AtomicU32 {
        assert!(at.is_multiple_of(4) && at + 4 <= self.length);
        // SAFETY: inside the mapping and aligned, checked above; it is only ever reached as an atomic.
        unsafe { &*self.base.add(at).cast::<AtomicU32>() }
    }

    fn copy(&mut self, at: usize, bytes: &[u8]) {
        assert!(at + bytes.len() <= self.length);
        // SAFETY: inside the mapping, checked above, and `bytes` is not of it: nothing gives a slice of it out.
        unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), self.base.add(at), bytes.len()) };
    }
}

impl Drop for Mapped {
    fn drop(&mut self) {
        // SAFETY: base is what mmap gave for length bytes, and no reference into it outlives self.
        unsafe { libc::munmap(self.base.cast(), self.length) };
    }
}

/// Makes `path` a file of `length` zeroes that are written, in the place of
/// what was there, and has it on its file system before it returns.
pub fn zeroes(path: &Path, length: u64) -> std::io::Result<File> {
    let mut file = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(path)?;
    if file.metadata()?.len() != length {
        file.set_len(length)?;
    }
    let chunk = vec![0; 1 << 20];
    let mut left = length;
    while left > 0 {
        let now = usize::try_from(left.min(chunk.len() as u64)).unwrap_or(chunk.len());
        file.write_all(&chunk[..now])?;
        left -= now as u64;
    }
    file.sync_all()?;
    Ok(file)
}

fn sum(number: u64, body: &[u8]) -> [u8; 32] {
    let mut sum = Sha256::new();
    sum.update(number.to_le_bytes());
    sum.update((body.len() as u64).to_le_bytes());
    sum.update(body);
    sum.finalize().into()
}

#[derive(Debug, thiserror::Error)]
pub enum Unreadable {
    #[error("it is not a record of this vmm's")]
    Foreign,
    #[error("it is written in version {0}, and this vmm reads only version {VERSION}")]
    Version(u32),
    #[error(
        "its words are of the form {0}, in which a vmm sent a frame before it marked the frame used: which frame of it had left cannot be told from them, and they are not taken up"
    )]
    WordsBeforeUsed(u32),
    #[error("what is to be written there has {0} bytes and does not fit")]
    TooLarge(u64),
    #[error(transparent)]
    Io(#[from] std::io::Error),
}

pub struct Record {
    map: Mapped,
    slot: usize,
    number: u64,
}

impl Record {
    /// Makes the record's file new, for bodies of up to about `slot` bytes.
    pub fn create(path: &Path, slot: usize) -> std::io::Result<Self> {
        let slot = slot.next_multiple_of(PAGE);
        let mut map = Mapped::create(path, PAGE + 2 * slot)?;
        map.copy(8, &VERSION.to_le_bytes());
        map.copy(12, &u32::try_from(slot).unwrap_or(u32::MAX).to_le_bytes());
        map.copy(0, &MAGIC);
        Ok(Self {
            map,
            slot,
            number: 0,
        })
    }

    /// Takes a record's file up where the vmm before left it.
    pub fn open(path: &Path) -> Result<(Self, Option<Vec<u8>>), Unreadable> {
        let newest = newest(path)?;
        let map = Mapped::open(path)?;
        let slot = (map.length() - PAGE) / 2;
        let (number, body) = match newest {
            Some((number, body)) => (number, Some(body)),
            None => (0, None),
        };
        Ok((Self { map, slot, number }, body))
    }

    pub fn survives(&self) -> bool {
        self.map.survives()
    }

    /// Writes `body` into the slot that does not hold the newest record. One
    /// that does not fit leaves no record at all until one does: the one
    /// before is not what the machine is any more. Whether it was written.
    pub fn put(&mut self, body: &[u8]) -> bool {
        let started = Instant::now();
        if body.len() + BODY > self.slot {
            // This one store takes both slots back.
            let bytes = body.len() as u64;
            if self.map.long(TOO_LARGE).swap(bytes, Ordering::SeqCst) == 0 {
                let slot = self.slot;
                tracing::error!(
                    bytes,
                    slot,
                    "a record does not fit its place: the machine is not protected"
                );
            }
            for slot in 0..2 {
                self.map
                    .long(PAGE + slot * self.slot)
                    .store(0, Ordering::SeqCst);
            }
            return false;
        }
        let number = self.number + 1;
        let at = PAGE + usize::from(number % 2 == 1) * self.slot;
        self.map.long(at).store(0, Ordering::Release);
        fence(Ordering::SeqCst);
        self.map.copy(at + 8, &(body.len() as u64).to_le_bytes());
        self.map.copy(at + 16, &sum(number, body));
        self.map.copy(at + BODY, body);
        fence(Ordering::SeqCst);
        self.map.long(at).store(number, Ordering::Release);
        self.number = number;
        if self.map.long(TOO_LARGE).load(Ordering::Relaxed) != 0 {
            let mut now = 0;
            super::since(true, &mut now);
            self.map.long(FITS_SINCE).store(now, Ordering::Relaxed);
            self.map.long(TOO_LARGE).store(0, Ordering::Release);
        }
        let took = u64::try_from(started.elapsed().as_nanos()).unwrap_or(u64::MAX);
        self.map.long(COUNTS).fetch_add(1, Ordering::Relaxed);
        self.map.long(COUNTS + 8).fetch_add(took, Ordering::Relaxed);
        self.map
            .long(COUNTS + 16)
            .fetch_max(took, Ordering::Relaxed);
        true
    }
}

/// Whether the file `path` was made whole: its first bytes are written last.
pub fn begun(path: &Path) -> std::io::Result<bool> {
    let bytes = std::fs::read(path)?;
    Ok(bytes.iter().take(MAGIC.len()).any(|byte| *byte != 0))
}

/// The newest whole record of `path` and its number, if there is one. A vmm
/// that lives can write to both slots while they are read here: they are read
/// again then.
pub fn newest(path: &Path) -> Result<Option<(u64, Vec<u8>)>, Unreadable> {
    let mut bytes = std::fs::read(path)?;
    loop {
        if let Some(newest) = newest_in(&bytes)? {
            return Ok(Some(newest));
        }
        let again = std::fs::read(path)?;
        if again == bytes {
            return Ok(None);
        }
        bytes = again;
    }
}

fn newest_in(bytes: &[u8]) -> Result<Option<(u64, Vec<u8>)>, Unreadable> {
    let number = |at: usize| -> Option<u64> {
        Some(u64::from_le_bytes(*bytes.get(at..)?.first_chunk::<8>()?))
    };
    let half = |at: usize| -> Option<u32> {
        Some(u32::from_le_bytes(*bytes.get(at..)?.first_chunk::<4>()?))
    };
    if !bytes.starts_with(&MAGIC) {
        return Err(Unreadable::Foreign);
    }
    match half(8) {
        Some(VERSION) => {}
        other => return Err(Unreadable::Version(other.unwrap_or(0))),
    }
    match number(TOO_LARGE) {
        Some(0) | None => {}
        Some(bytes) => return Err(Unreadable::TooLarge(bytes)),
    }
    let slot = usize::try_from(half(12).unwrap_or(0)).unwrap_or(0);
    if slot < PAGE || bytes.len() != PAGE + 2 * slot {
        return Err(Unreadable::Foreign);
    }
    let whole = |at: usize| -> Option<(u64, Vec<u8>)> {
        let (counted, length) = (number(at)?, usize::try_from(number(at + 8)?).ok()?);
        let body = bytes[at..at + slot].get(BODY..BODY.checked_add(length)?)?;
        (counted != 0 && bytes[at + 16..at + 48] == sum(counted, body))
            .then(|| (counted, body.to_vec()))
    };
    Ok([PAGE, PAGE + slot]
        .into_iter()
        .filter_map(whole)
        .max_by_key(|(counted, _)| *counted))
}

/// Since when what is written to `path` fits again, in milliseconds since
/// 1970; 0 when it always did.
pub fn fits_since(path: &Path) -> std::io::Result<u64> {
    let map = Mapped::open(path)?;
    Ok(map.long(FITS_SINCE).load(Ordering::Relaxed))
}

/// How often the record of `path` was written, the nanoseconds that took
/// together, and the longest.
pub fn counts(path: &Path) -> std::io::Result<[u64; 3]> {
    let map = Mapped::open(path)?;
    Ok([0, 8, 16].map(|at| map.long(COUNTS + at).load(Ordering::Relaxed)))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn place() -> (tempfile::TempDir, std::path::PathBuf) {
        let directory = tempfile::tempdir().expect("a directory");
        let path = directory.path().join("record");
        (directory, path)
    }

    #[test]
    fn the_newest_record_is_read_back_and_gone_on_from() {
        let (_directory, path) = place();
        let mut record = Record::create(&path, 100).expect("made");
        assert!(newest(&path).expect("read").is_none());
        for turn in 1..=5u8 {
            assert!(record.put(&vec![turn; usize::from(turn) * 7]));
            assert_eq!(
                newest(&path).expect("read"),
                Some((u64::from(turn), vec![turn; usize::from(turn) * 7]))
            );
        }
        drop(record);
        let (mut record, last) = Record::open(&path).expect("taken up");
        assert_eq!(last, Some(vec![5; 35]));
        assert!(record.put(b"after"));
        assert_eq!(newest(&path).expect("read"), Some((6, b"after".to_vec())));
        assert_eq!(counts(&path).expect("counted")[0], 6);
    }

    /// An end at each byte of a write, in the order the write makes them:
    /// what is read is the record before until the number, written last, is
    /// there.
    #[test]
    fn a_write_cut_off_anywhere_leaves_the_record_before() {
        let (_directory, path) = place();
        let mut record = Record::create(&path, 200).expect("made");
        record.put(&[1; 150]);
        record.put(&[2; 150]);
        let before = std::fs::read(&path).expect("read");
        record.put(&[3; 150]);
        let after = std::fs::read(&path).expect("read");
        let at = PAGE + record.slot;
        let written: Vec<usize> = (at + 8..at + BODY + 150).collect();
        let mut torn = before.clone();
        torn[at..at + 8].fill(0);
        for index in &written {
            std::fs::write(&path, &torn).expect("written");
            assert_eq!(newest(&path).expect("read"), Some((2, vec![2; 150])));
            torn[*index] = after[*index];
        }
        std::fs::write(&path, &torn).expect("written");
        assert_eq!(newest(&path).expect("read"), Some((2, vec![2; 150])));
        torn[at..at + 8].copy_from_slice(&after[at..at + 8]);
        std::fs::write(&path, &torn).expect("written");
        assert_eq!(newest(&path).expect("read"), Some((3, vec![3; 150])));
    }

    /// The vmm that writes it lives, and is not asked to wait.
    #[test]
    fn a_record_is_read_while_the_next_ones_are_written() {
        let (_directory, path) = place();
        let long = 60_000;
        let mut record = Record::create(&path, long + BODY).expect("made");
        assert!(record.put(&vec![0; long]));
        let ends = std::sync::atomic::AtomicBool::new(false);
        let read: Vec<_> = std::thread::scope(|scope| {
            scope.spawn(|| {
                let mut turn = 0u8;
                while !ends.load(Ordering::Relaxed) {
                    turn = turn.wrapping_add(1);
                    record.put(&vec![turn; long]);
                }
            });
            let read = (0..2000).map(|_| newest(&path).is_ok_and(|it| it.is_some()));
            let read = read.collect();
            ends.store(true, Ordering::Relaxed);
            read
        });
        let not = read.iter().filter(|it| !**it).count();
        assert_eq!(not, 0, "of {}", read.len());
    }

    /// A number that is there before its body is not enough.
    #[test]
    fn a_record_whose_body_is_not_the_one_summed_does_not_count() {
        let (_directory, path) = place();
        let mut record = Record::create(&path, 200).expect("made");
        record.put(&[1; 150]);
        record.put(&[2; 150]);
        let mut bytes = std::fs::read(&path).expect("read");
        bytes[PAGE + BODY + 149] ^= 1;
        std::fs::write(&path, &bytes).expect("written");
        assert_eq!(newest(&path).expect("read"), Some((1, vec![1; 150])));
    }

    /// The record before one that does not fit is not taken for it, also
    /// when the vmm ends before that one is wiped.
    #[test]
    fn a_body_that_does_not_fit_leaves_nothing_to_come_back_from() {
        let (_directory, path) = place();
        let mut record = Record::create(&path, 200).expect("made");
        record.put(&[1; 150]);
        record.put(&[2; 150]);
        let mut cut = std::fs::read(&path).expect("read");
        assert!(!record.put(&vec![2; PAGE]));
        let large = |path: &Path| match newest(path) {
            Err(Unreadable::TooLarge(bytes)) => bytes,
            other => panic!("{other:?}"),
        };
        assert_eq!(large(&path), PAGE as u64);
        assert_eq!(fits_since(&path).expect("read"), 0);
        let whole = std::fs::read(&path).expect("read");
        cut[TOO_LARGE..TOO_LARGE + 8].copy_from_slice(&whole[TOO_LARGE..TOO_LARGE + 8]);
        let other = path.with_extension("cut");
        std::fs::write(&other, cut).expect("written");
        assert_eq!(large(&other), PAGE as u64);
        assert!(Record::open(&path).is_err());

        assert!(record.put(&[3; 150]));
        let (_, body) = newest(&path).expect("read").expect("a record");
        assert_eq!(body, [3; 150]);
        assert!(fits_since(&path).expect("read") > 0);
    }

    #[test]
    fn a_file_that_is_no_record_is_refused() {
        let (_directory, path) = place();
        std::fs::write(&path, vec![7; 3 * PAGE]).expect("written");
        assert!(matches!(newest(&path), Err(Unreadable::Foreign)));
        drop(Record::create(&path, 100).expect("made over it"));
        let mut bytes = std::fs::read(&path).expect("read");
        bytes[8] = 9;
        std::fs::write(&path, &bytes).expect("written");
        assert!(matches!(newest(&path), Err(Unreadable::Version(9))));
    }
}
