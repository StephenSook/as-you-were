//! What a vmm cannot write down of its machine: the processors, interrupt
//! controllers and clock are KVM's. The host module writes them down as the
//! host's kernel ends (worker/kernel/c/crash.h), for each processor it was
//! told of.

use std::fs::File;
use std::io;
use std::os::fd::RawFd;
use std::path::Path;

use vmm_sys_util::ioctl::ioctl_with_mut_ref;

/// The host module's device for it.
pub const CRASH: &str = "/dev/virtax-crash";

/// As struct virtax_crash_keep.
#[repr(C)]
#[derive(Debug)]
struct One {
    machine: u64,
    processor: i32,
    why: u32,
}

vmm_sys_util::ioctl_iowr_nr!(VIRTAX_CRASH_KEEP, 0x78, 65, One);

/// As enum virtax_crash_why, from its second value on.
const WHY: [&str; 13] = [
    "the host module is not ready for it",
    "it has no room for another one",
    "it is no processor of a machine",
    "the host module is not ready for this kind of processor",
    "KVM is not the build the host module is ready for",
    "it is another machine's",
    "its state is encrypted",
    "KVM does not hold all of its interrupt controllers",
    "the host's processors deliver interrupts themselves (AVIC or APICv)",
    "it has more registers than there is room for",
    "it is shown more features than there is room for",
    "it is written down already",
    "KVM cannot be watched on this kernel",
];

/// Why the host module does not write a processor down.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum Not {
    /// Its thread has to leave KVM first.
    #[error("it is in the machine")]
    Runs,
    #[error("{0}")]
    Why(String),
}

/// The value of `WHY` for a processor that is in the machine.
const RUNS: u32 = 14;

pub fn open(at: &Path) -> Result<File, String> {
    let device = File::options().read(true).write(true).open(at);
    device.map_err(|error| match error.kind() {
        io::ErrorKind::NotFound => String::from("the host module has no device for it"),
        _ => format!("{} cannot be opened: {error}", at.display()),
    })
}

/// Has the host module write `processor` down in a crash, as one of
/// `machine`'s, for as long as `device` is open.
pub fn keep(device: &File, machine: u64, processor: RawFd) -> Result<(), Not> {
    let mut one = One {
        machine,
        processor,
        why: 0,
    };
    // SAFETY: the module reads and writes `one` and nothing else.
    let done = unsafe { ioctl_with_mut_ref(device, VIRTAX_CRASH_KEEP(), &mut one) };
    match (done, one.why) {
        (0, 0) => Ok(()),
        (0, RUNS) => Err(Not::Runs),
        (0, why) => Err(Not::Why(
            usize::try_from(why - 1)
                .ok()
                .and_then(|why| WHY.get(why))
                .map_or_else(|| format!("reason {why}"), |why| String::from(*why)),
        )),
        _ => Err(Not::Why(io::Error::last_os_error().to_string())),
    }
}
