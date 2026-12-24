//! What the second Linux has to do before it loads virtax's module: copy the crash path's room, which the module writes
//! over as it loads.

use raise_state::record::{self, START};
use std::fs::File;
use std::io::{self, Write};
use std::os::fd::AsRawFd;
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;

/// Memory that the Linux that runs now does not use.
fn memory(at: u64, size: usize) -> Result<Vec<u8>, String> {
    let failed = |error: io::Error| format!("memory at {at:#x}: {error}");
    let file = File::open("/dev/mem").map_err(failed)?;
    let offset = libc::off_t::try_from(at).map_err(|error| format!("memory at {at:#x}: {error}"))?;
    // SAFETY: a new mapping, only for reading; the kernel refuses a place that may not be mapped.
    let map =
        unsafe { libc::mmap(std::ptr::null_mut(), size, libc::PROT_READ, libc::MAP_SHARED, file.as_raw_fd(), offset) };
    if map == libc::MAP_FAILED {
        return Err(failed(io::Error::last_os_error()));
    }
    // SAFETY: the mapping has this size. All who could write there have stopped (raise_first::still).
    let copy = unsafe { std::slice::from_raw_parts(map.cast::<u8>(), size) }.to_vec();
    // SAFETY: the mapping made above, of which nothing is used any more.
    unsafe { libc::munmap(map, size) };
    Ok(copy)
}

/// `at` is the start of the room, as the loader gives it to the second Linux.
pub fn copy(at: u64, to: &Path) -> Result<(), String> {
    let size = record::size(&memory(at + START as u64, size_of::<record::Head>())?)?;
    let room = memory(at, START + size)?;
    let failed = |error: io::Error| format!("{}: {error}", to.display());
    std::fs::create_dir_all(to.parent().expect("a file in a folder")).map_err(failed)?;
    let mut file = File::options().write(true).create_new(true).mode(0o600).open(to).map_err(failed)?;
    file.write_all(&room).map_err(failed)
}
