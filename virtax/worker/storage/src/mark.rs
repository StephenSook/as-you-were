//! How many batches of a log were written before a machine was told so, kept
//! where a crash of this Linux leaves it as it was: a log that ends sooner
//! has lost what the machine was told is on its disk.

use std::fs::File;
use std::io;
use std::os::fd::AsRawFd as _;
use std::path::Path;
use std::ptr::NonNull;
use std::sync::atomic::{AtomicU64, Ordering};

const BYTES: usize = 4096;
const MAGIC: [u8; 8] = *b"ayw-mark";

pub struct Mark(NonNull<u8>);

// SAFETY: what it points to is mapped until it is dropped, and only its
// atomic is written.
unsafe impl Send for Mark {}
// SAFETY: as above.
unsafe impl Sync for Mark {}

impl Mark {
    /// Puts a mark of `batches` at `path`, in place of any that is there.
    pub fn put(path: &Path, batches: u64) -> io::Result<Self> {
        let mut page = [0; BYTES];
        page[..8].copy_from_slice(&MAGIC);
        page[8..16].copy_from_slice(&batches.to_ne_bytes());
        // Written whole: a page that is there as a hole alone is made at the
        // first store to it, and a crash would lose that.
        crate::keep::write_whole(path, &page)?;
        let file = File::options().read(true).write(true).open(path)?;
        // SAFETY: a new mapping of a whole page of the file.
        let at = unsafe {
            libc::mmap(
                std::ptr::null_mut(),
                BYTES,
                libc::PROT_READ | libc::PROT_WRITE,
                libc::MAP_SHARED,
                file.as_raw_fd(),
                0,
            )
        };
        if at == libc::MAP_FAILED {
            return Err(io::Error::last_os_error());
        }
        NonNull::new(at.cast())
            .map(Self)
            .ok_or_else(|| io::Error::other("a mark is mapped at 0"))
    }

    pub fn reached(&self, batches: u64) {
        // SAFETY: aligned, within the page, and written as an atomic alone.
        let mark = unsafe { AtomicU64::from_ptr(self.0.as_ptr().add(8).cast()) };
        mark.store(batches, Ordering::Release);
    }

    /// The batches the mark at `path` stands at; none when there is no mark.
    pub fn read(path: &Path) -> io::Result<Option<u64>> {
        let page = match std::fs::read(path) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
            read => read?,
        };
        let batches = page
            .strip_prefix(&MAGIC)
            .and_then(|rest| rest.split_first_chunk())
            .filter(|(_, rest)| page.len() == BYTES && rest.iter().all(|byte| *byte == 0))
            .map(|(batches, _)| u64::from_ne_bytes(*batches));
        batches
            .map(Some)
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "it is no mark"))
    }
}

impl Drop for Mark {
    fn drop(&mut self) {
        // SAFETY: mapped by `put` with this size, and used by no one else.
        unsafe { libc::munmap(self.0.as_ptr().cast(), BYTES) };
    }
}
