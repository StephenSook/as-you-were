//! The few calls to the kernel that the standard library does not have.

use std::ffi::CString;
use std::fs::File;
use std::io;
use std::os::fd::AsRawFd;
use std::os::unix::fs::FileExt;
use std::os::unix::process::CommandExt;
use std::process::Command;

fn text(value: &str) -> Result<CString, String> {
    CString::new(value).map_err(|error| format!("{value:?}: {error}"))
}

pub fn mount(from: &str, to: &str, kind: &str, flags: libc::c_ulong, options: &str) -> Result<(), String> {
    let [from_c, to_c, kind_c, options_c] = [text(from)?, text(to)?, text(kind)?, text(options)?];
    // SAFETY: four strings that end with a zero and live until the call is over.
    let failed =
        unsafe { libc::mount(from_c.as_ptr(), to_c.as_ptr(), kind_c.as_ptr(), flags, options_c.as_ptr().cast()) } != 0;
    if failed { Err(format!("{from} cannot be mounted on {to}: {}", io::Error::last_os_error())) } else { Ok(()) }
}

/// Goes over into the system that is mounted at `root` and takes the mounts at `along` with it. This program becomes
/// that system's first one, so it only comes back from here with an error.
pub fn switch(root: &str, along: &[&str], first: &str) -> String {
    let go = || {
        for from in along {
            mount(from, &format!("{root}{from}"), "", libc::MS_MOVE, "")?;
        }
        std::env::set_current_dir(root).map_err(|error| format!("{root}: {error}"))?;
        mount(".", "/", "", libc::MS_MOVE, "")?;
        std::os::unix::fs::chroot(".").map_err(|error| format!("{root} cannot be the root: {error}"))?;
        std::env::set_current_dir("/").map_err(|error| format!("/: {error}"))
    };
    match go() {
        Ok(()) => format!("{first}: {}", Command::new(first).exec()),
        Err(reason) => reason,
    }
}

/// Loads a kernel module with its settings; one that is there already is fine.
pub fn load(path: &str, settings: &str) -> Result<(), String> {
    let settings = text(settings)?;
    let file = File::open(path).map_err(|error| format!("{path}: {error}"))?;
    // SAFETY: an open file and a string that ends with a zero.
    if unsafe { libc::syscall(libc::SYS_finit_module, file.as_raw_fd(), settings.as_ptr(), 0) } != 0 {
        let error = io::Error::last_os_error();
        if error.raw_os_error() != Some(libc::EEXIST) {
            return Err(format!("{path}: {error}"));
        }
    }
    Ok(())
}

/// A copy of physical memory that is not this Linux' own.
pub fn memory(at: u64, size: usize) -> Result<Vec<u8>, String> {
    let failed = |error: io::Error| format!("memory at {at:#x}: {error}");
    let file = File::open("/dev/mem").map_err(failed)?;
    let offset = libc::off_t::try_from(at).map_err(|error| format!("memory at {at:#x}: {error}"))?;
    // SAFETY: a new mapping, only for reading; the kernel refuses a place that may not be mapped.
    let map =
        unsafe { libc::mmap(std::ptr::null_mut(), size, libc::PROT_READ, libc::MAP_SHARED, file.as_raw_fd(), offset) };
    if map == libc::MAP_FAILED {
        return Err(failed(io::Error::last_os_error()));
    }
    let bytes = map.cast::<u8>();
    // A processor that did not stop may write here at the same time, so each byte is read as it is right now.
    // SAFETY: the mapping has `size` bytes and nothing takes it away before the last one is read.
    let copy = (0..size).map(|at| unsafe { bytes.add(at).read_volatile() }).collect();
    // SAFETY: the mapping made above, of which nothing is used any more.
    unsafe { libc::munmap(map, size) };
    Ok(copy)
}

/// The processor's time counter, which runs on from one Linux into the next.
pub fn time_counter() -> u64 {
    // SAFETY: every x86-64 processor has it, and no Linux that starts this program forbids it.
    unsafe { core::arch::x86_64::_rdtsc() }
}

/// The id of the ext4 file system on a device, as blkid prints it.
pub fn ext4_id(device: &str) -> Result<String, String> {
    let mut head = [0; 0x78];
    File::open(device)
        .and_then(|file| file.read_exact_at(&mut head, 1024))
        .map_err(|error| format!("{device}: {error}"))?;
    if head[0x38..0x3a] != [0x53, 0xef] {
        return Err(format!("{device} has no ext4 file system"));
    }
    let mut id = String::new();
    for (at, byte) in head[0x68..0x78].iter().enumerate() {
        if matches!(at, 4 | 6 | 8 | 10) {
            id.push('-');
        }
        id.push_str(&format!("{byte:02x}"));
    }
    Ok(id)
}

/// Starts the whole server again without taking the power away: /keep stays, if the firmware leaves memory alone.
pub fn restart() -> ! {
    // SAFETY: no memory is involved. If it fails, the end of this first program ends this Linux too, which then
    // starts the server again (panic=-1 on its command line).
    unsafe {
        libc::sync();
        libc::reboot(libc::RB_AUTOBOOT);
    }
    std::process::exit(1)
}
