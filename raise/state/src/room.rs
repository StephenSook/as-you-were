//! The record of a crash where it lies: in memory that the Linux that runs now does not use.

use crate::record::{self, Head, START};
use std::fs::File;
use std::io;
use std::ops::Deref;
use std::os::fd::AsRawFd;

struct Map {
    at: *mut libc::c_void,
    size: usize,
}

impl Map {
    fn new(at: u64, size: usize) -> Result<Self, String> {
        let failed = |error: io::Error| format!("memory at {at:#x}: {error}");
        let file = File::open("/dev/mem").map_err(failed)?;
        let offset = libc::off_t::try_from(at).map_err(|error| format!("memory at {at:#x}: {error}"))?;
        // SAFETY: a new mapping, only for reading; the kernel refuses a place that may not be mapped.
        let map = unsafe {
            libc::mmap(std::ptr::null_mut(), size, libc::PROT_READ, libc::MAP_SHARED, file.as_raw_fd(), offset)
        };
        if map == libc::MAP_FAILED { Err(failed(io::Error::last_os_error())) } else { Ok(Self { at: map, size }) }
    }

    fn bytes(&self) -> &[u8] {
        // SAFETY: the mapping has this size and lives as long as `self`. All who could write there have stopped, which
        // is for the caller to know before a machine goes on (raise_first::still::judge).
        unsafe { std::slice::from_raw_parts(self.at.cast(), self.size) }
    }
}

impl Drop for Map {
    fn drop(&mut self) {
        // SAFETY: the mapping made above, of which nothing is used any more.
        unsafe { libc::munmap(self.at, self.size) };
    }
}

/// What the crash path wrote. Every processor of the Linux that crashed must have stopped.
pub struct Room(Map);

impl Room {
    /// `at` is the start of the crash path's room, as the loader gives it to the second Linux (raise_first::order).
    pub fn open(at: u64) -> Result<Self, String> {
        let at = at + START as u64;
        let head = Map::new(at, size_of::<Head>())?;
        let size = record::size(head.bytes())?;
        Map::new(at, size).map(Self)
    }
}

impl Deref for Room {
    type Target = [u8];

    fn deref(&self) -> &[u8] {
        self.0.bytes()
    }
}
