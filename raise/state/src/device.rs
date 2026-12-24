//! The module's device for the crash path (virtax/worker/kernel/c/crash.h), and what KVM says of itself.

use crate::btf::Btf;
use crate::names::{Build, Maker, Places, build_id};
use crate::{kernels, msrs};
use std::fs::{self, File};
use std::io;
use std::os::fd::AsRawFd;
use std::path::Path;

pub const PATH: &str = "/dev/virtax-crash";

/// _IOWR(kind, number, size).
const fn both_ways(kind: u8, number: u8, size: usize) -> u32 {
    3 << 30 | (size as u32) << 16 | (kind as u32) << 8 | number as u32
}

#[repr(C)]
struct Arm {
    text: u64,
    size: u64,
    refused: [u8; 128],
}

#[repr(C)]
struct Keep {
    machine: u64,
    processor: i32,
    why: u32,
}

#[repr(C)]
struct Look {
    to: u64,
    size: u64,
}

const ARM: u32 = both_ways(b'x', 64, size_of::<Arm>());
const KEEP: u32 = both_ways(b'x', 65, size_of::<Keep>());
const LOOK: u32 = both_ways(b'x', 66, size_of::<Look>());
/// KVM_GET_MSR_INDEX_LIST. Its size is that of the count alone.
const MSRS: u32 = both_ways(0xae, 0x02, 4);

fn call<T>(file: &File, request: u32, value: &mut T) -> io::Result<()> {
    // SAFETY: each caller hands the struct that its request reads and writes, and what that points to outlives the call.
    let result = unsafe { libc::ioctl(file.as_raw_fd(), request as _, std::ptr::from_mut(value)) };
    if result < 0 { Err(io::Error::last_os_error()) } else { Ok(()) }
}

const NOT_READY: &str = "the crash path is not ready";
/// Why the module does not keep a processor: enum virtax_crash_why.
const WHY: [&str; 15] = [
    "",
    NOT_READY,
    "the crash path has no room for another one",
    "it is no processor of a machine",
    "its processor is of another maker than the crash path is ready for",
    "KVM is not the build that the crash path is ready for",
    "it is of another machine",
    "its state is encrypted",
    "KVM does not hold all of its interrupt controllers",
    "the server's processors deliver interrupts themselves (AVIC, APICv)",
    "it has more registers than there is room for",
    "it is shown more features than there is room for",
    "it is kept already",
    "KVM cannot be watched on this kernel",
    "it is running",
];

/// Tells the module where everything is in this kernel. The error says why no machine can be kept here.
pub fn arm(device: &File, places: &Places) -> Result<(), String> {
    let text = places.text();
    let mut arm = Arm { text: text.as_ptr() as u64, size: text.len() as u64, refused: [0; 128] };
    call(device, ARM, &mut arm).map_err(|error| format!("the crash path cannot be made ready: {error}"))?;
    let refused: Vec<u8> = arm.refused.iter().copied().take_while(|byte| *byte != 0).collect();
    if refused.is_empty() { Ok(()) } else { Err(String::from_utf8_lossy(&refused).into_owned()) }
}

/// Keeps a machine's processor for as long as `device` is open. `processor` is the file KVM gave for it.
pub fn keep(device: &File, machine: u64, processor: &impl AsRawFd) -> Result<(), String> {
    let mut keep = Keep { machine, processor: processor.as_raw_fd(), why: 0 };
    call(device, KEEP, &mut keep).map_err(|error| error.to_string())?;
    match WHY.get(keep.why as usize) {
        Some(&"") => Ok(()),
        Some(why) => Err((*why).into()),
        None => Err(format!("the module gives a reason {} that is not known here", keep.why)),
    }
}

/// Whether the module knows where everything is in this kernel. It forgets that without a word when KVM is loaded anew, so
/// it is asked: with a file that is no processor of a machine, which it looks at only when it knows.
pub fn ready(device: &File) -> io::Result<bool> {
    let mut keep = Keep { machine: 0, processor: device.as_raw_fd(), why: 0 };
    call(device, KEEP, &mut keep)?;
    Ok(WHY.get(keep.why as usize) != Some(&NOT_READY))
}

/// The record that a crash would leave now of the machine this file keeps. Its processors must not be running.
pub fn look(device: &File) -> io::Result<Vec<u8>> {
    let mut look = Look { to: 0, size: 0 };
    match call(device, LOOK, &mut look) {
        Err(error) if error.raw_os_error() == Some(libc::ENOSPC) => {}
        Err(error) => return Err(error),
        Ok(()) => return Err(io::Error::other("a record of nothing")),
    }
    let mut record = vec![0; look.size as usize];
    look.to = record.as_mut_ptr() as u64;
    call(device, LOOK, &mut look)?;
    record.truncate(look.size as usize);
    Ok(record)
}

/// The registers that KVM lists as part of a machine's state.
pub fn msrs(kvm: &File) -> io::Result<Vec<u32>> {
    let mut list = vec![0u32; 1];
    for _ in 0..4 {
        // SAFETY: the list has room for as many registers as its first word says, and KVM writes no more than those.
        let result = unsafe { libc::ioctl(kvm.as_raw_fd(), MSRS as _, list.as_mut_ptr()) };
        if result == 0 {
            list.truncate(1 + list[0] as usize);
            list.remove(0);
            return Ok(list);
        }
        let error = io::Error::last_os_error();
        if error.raw_os_error() != Some(libc::E2BIG) {
            return Err(error);
        }
        let count = list[0];
        list = vec![0; 1 + count as usize];
        list[0] = count;
    }
    Err(io::Error::other("KVM's list of registers grows as it is read"))
}

fn text(path: &Path) -> Result<String, String> {
    let text = fs::read_to_string(path).map_err(|error| format!("{}: {error}", path.display()))?;
    Ok(text.trim().to_owned())
}

fn file(path: &Path) -> Result<Vec<u8>, String> {
    fs::read(path).map_err(|error| format!("{}: {error}", path.display()))
}

/// The kernel that runs, as it describes itself.
pub fn build(maker: Maker) -> Result<Build, String> {
    let own = Path::new("/sys/module").join(maker.module());
    let id = |path: &Path| {
        let notes = file(path)?;
        build_id(&notes).ok_or_else(|| format!("{} does not say which build this is", path.display()))
    };
    Ok(Build {
        release: text(Path::new("/proc/sys/kernel/osrelease"))?,
        maker,
        vmlinux: id(Path::new("/sys/kernel/notes"))?,
        kvm: id(Path::new("/sys/module/kvm/notes/.note.gnu.build-id"))?,
        makers: id(&own.join("notes/.note.gnu.build-id"))?,
        kvm_source: text(Path::new("/sys/module/kvm/srcversion"))?,
        makers_source: text(&own.join("srcversion"))?,
    })
}

/// KVM's switches that change where it keeps a processor's state, with what they have to be. Whether the processors
/// deliver interrupts themselves is not among them: the module looks at that with each machine.
fn switches(maker: Maker) -> &'static [(&'static str, &'static str)] {
    match maker {
        Maker::Amd => &[("npt", "Y"), ("enable_mediated_pmu", "N")],
        // The last one: under a hypervisor of its maker KVM may use a page of memory in place of what a processor keeps.
        Maker::Intel => &[
            ("ept", "Y"),
            ("unrestricted_guest", "Y"),
            ("vnmi", "Y"),
            ("enable_mediated_pmu", "N"),
            ("enlightened_vmcs", "N"),
        ],
    }
}

/// Whose processors KVM runs machines on here.
pub(crate) fn maker() -> Option<Maker> {
    [Maker::Amd, Maker::Intel].into_iter().find(|maker| Path::new("/sys/module").join(maker.module()).exists())
}

/// Where everything is in the kernel that runs, or why no machine can be kept on it.
pub fn places() -> Result<Places, String> {
    let maker = maker().ok_or("neither kvm_amd nor kvm_intel is loaded")?;
    let build = build(maker)?;
    kernels::check(&build)?;
    let own = maker.module();
    for (switch, right) in switches(maker) {
        let is = text(&Path::new("/sys/module").join(own).join("parameters").join(switch))?;
        if is != *right {
            return Err(format!("{own} runs with {switch}={is}, and only {switch}={right} was tried"));
        }
    }
    let kvm = File::open("/dev/kvm").map_err(|error| format!("/dev/kvm: {error}"))?;
    let list = msrs(&kvm).map_err(|error| format!("KVM does not list its registers: {error}"))?;
    msrs::check(maker, &list)?;
    let folder = Path::new("/sys/kernel/btf");
    let vmlinux = Btf::read(file(&folder.join("vmlinux"))?, None)?;
    let of_kvm = Btf::read(file(&folder.join("kvm"))?, Some(&vmlinux))?;
    let of_maker = Btf::read(file(&folder.join(own))?, Some(&vmlinux))?;
    Places::find(build, list, [&vmlinux, &of_kvm, &of_maker])
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_calls_are_the_modules() {
        let header = include_str!("../../../virtax/worker/kernel/c/crash.h");
        for line in [
            "#define VIRTAX_CRASH_ARM _IOWR('x', 64, struct virtax_crash_arm)",
            "#define VIRTAX_CRASH_KEEP _IOWR('x', 65, struct virtax_crash_keep)",
            "#define VIRTAX_CRASH_LOOK_AT _IOWR('x', 66, struct virtax_crash_look)",
            "\tu64 text;\n\tu64 size;\n",
            "\tchar refused[128];\n",
        ] {
            assert!(header.contains(line), "{line}");
        }
        assert_eq!((ARM, KEEP, LOOK, MSRS), (0xc090_7840, 0xc010_7841, 0xc010_7842, 0xc004_ae02));
        let why = header.split("enum virtax_crash_why {").nth(1).expect("the reasons");
        assert_eq!(why.split('}').next().expect("their end").matches("VIRTAX_CRASH_").count(), WHY.len());
    }
}
