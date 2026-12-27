//! The few calls to the kernel that the standard library does not have.

use std::ffi::CString;
use std::fs::File;
use std::io;
use std::os::fd::AsRawFd;
use std::os::unix::fs::{FileExt, MetadataExt};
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

const ROOT_ALONE: libc::mode_t = 0o077;

/// What this program makes from now on is for root alone: it names addresses in memory, and it is kept.
pub fn close() {
    // SAFETY: no pointer, and it cannot fail.
    unsafe { libc::umask(ROOT_ALONE) };
}

/// For what others use as well: folders that virtax's services share, and every program that is started.
pub fn usual<T>(work: impl FnOnce() -> T) -> T {
    // SAFETY: as above.
    unsafe { libc::umask(0o022) };
    let done = work();
    close();
    done
}

/// Puts the image's files, as a mount of their own, over the root that the kernel gave this program. That first root
/// can never be exchanged, and `switch` has to do so under the feet of programs that run.
pub fn own_root() -> Result<(), String> {
    const ASIDE: &str = "/image";
    std::fs::create_dir_all(ASIDE).map_err(|error| format!("{ASIDE}: {error}"))?;
    mount("/", ASIDE, "", libc::MS_BIND, "")?;
    std::env::set_current_dir(ASIDE).map_err(|error| format!("{ASIDE}: {error}"))?;
    mount(".", "/", "", libc::MS_MOVE, "")?;
    std::os::unix::fs::chroot(".").map_err(|error| format!("{ASIDE} cannot be the root: {error}"))?;
    std::env::set_current_dir("/").map_err(|error| format!("/: {error}"))
}

/// Whether the same is mounted at both places.
fn same(one: &str, other: &str) -> bool {
    let at = |path| std::fs::metadata(path).map(|found| (found.dev(), found.ino()));
    matches!((at(one), at(other)), (Ok(one), Ok(other)) if one == other)
}

/// Goes over into the system that is mounted at `root` and takes the mounts at `along` with it, those too that a
/// program has put there already. Every program that runs goes over as well, so a monitor finds its files by the same
/// names before and after. This program becomes that system's first one, so it only comes back from here with an error.
pub fn switch(root: &str, along: &[&str], first: &str) -> String {
    /// Set only in a control of tests/rounds/still.sh.
    const ALONE: bool = cfg!(feature = "control-move-root");
    let go = || {
        for from in along.iter().filter(|from| ALONE || !same(from, &format!("{root}{from}"))) {
            // Both roots have them until the old one is gone, so there is no moment without.
            let how = if ALONE { libc::MS_MOVE } else { libc::MS_BIND | libc::MS_REC };
            mount(from, &format!("{root}{from}"), "", how, "")?;
        }
        std::env::set_current_dir(root).map_err(|error| format!("{root}: {error}"))?;
        if ALONE {
            println!("raise-first: CONTROL BUILD: the programs that run stay behind in the image");
            mount(".", "/", "", libc::MS_MOVE, "")?;
            return std::os::unix::fs::chroot(".").map_err(|error| format!("{root} cannot be the root: {error}"));
        }
        // The old root lands on top of the new one, in the same place, and is taken off there.
        // SAFETY: two strings that end with a zero.
        if unsafe { libc::syscall(libc::SYS_pivot_root, c".".as_ptr(), c".".as_ptr()) } != 0 {
            return Err(format!("{root} cannot be the root: {}", io::Error::last_os_error()));
        }
        // What two places share is taken off at both, and with the last mount of a network's namespace that is gone.
        mount("none", ".", "", libc::MS_PRIVATE | libc::MS_REC, "")?;
        // SAFETY: a string that ends with a zero.
        if unsafe { libc::umount2(c".".as_ptr(), libc::MNT_DETACH) } != 0 {
            return Err(format!("the image's root does not go away: {}", io::Error::last_os_error()));
        }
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

/// The kernel's log so far.
pub fn log() -> Result<String, String> {
    const READ_ALL: libc::c_int = 3;
    const SIZE_BUFFER: libc::c_int = 10;
    let failed = || format!("the kernel's log: {}", io::Error::last_os_error());
    // SAFETY: this request takes no buffer.
    let size = unsafe { libc::klogctl(SIZE_BUFFER, std::ptr::null_mut(), 0) };
    let mut bytes = vec![0u8; usize::try_from(size).map_err(|_| failed())?];
    // SAFETY: the buffer has the length that the kernel is told.
    let read = unsafe { libc::klogctl(READ_ALL, bytes.as_mut_ptr().cast(), size) };
    bytes.truncate(usize::try_from(read).map_err(|_| failed())?);
    Ok(String::from_utf8_lossy(&bytes).into_owned())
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

/// Writes to the drives what is still in memory for them, however long they need.
pub fn sync() {
    // SAFETY: no pointer, and it cannot fail.
    unsafe { libc::sync() };
}

/// Starts the whole server again without taking the power away: /keep stays, if the firmware leaves memory alone.
pub fn restart() -> ! {
    // SAFETY: no memory is involved. If it fails, the end of this first program ends this Linux too, which then
    // starts the server again (panic=-1 on its command line).
    unsafe {
        libc::reboot(libc::RB_AUTOBOOT);
    }
    std::process::exit(1)
}
