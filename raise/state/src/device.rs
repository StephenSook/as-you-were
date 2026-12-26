//! The module's device for the crash path (virtax/worker/kernel/c/crash.h), and what KVM says of itself.

use crate::btf::Btf;
use crate::names::{Build, Places, build_id};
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
    "only machines on AMD processors are kept",
    "KVM is not the build that the crash path is ready for",
    "it is of another machine",
    "its state is encrypted",
    "KVM does not hold all of its interrupt controllers",
    "the server's processors deliver interrupts themselves (AVIC)",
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

const RELEASE: &str = "proc/sys/kernel/osrelease";
/// Where the kernel, kvm and kvm_amd say which build each of them is.
pub const NOTES: [&str; 3] =
    ["sys/kernel/notes", "sys/module/kvm/notes/.note.gnu.build-id", "sys/module/kvm_amd/notes/.note.gnu.build-id"];

fn id(path: &Path) -> Result<String, String> {
    build_id(&file(path)?).ok_or_else(|| format!("{} does not say which build this is", path.display()))
}

/// Whether machines can be kept on the kernel that runs, before anything is installed. `root` is /, but in a test.
pub fn kernel(root: &Path) -> Result<String, String> {
    let release = text(&root.join(RELEASE))?;
    let mut ids = [const { None }; 3];
    let mut silent = Vec::new();
    for (at, note) in NOTES.iter().enumerate() {
        // Whichever is not loaded has no such file. The kernel has one always.
        if at == 0 || root.join(note).exists() {
            ids[at] = Some(id(&root.join(note))?);
        } else {
            silent.push(format!(". {} is not loaded, so its build was not compared", kernels::PARTS[at]));
        }
    }
    let tried = kernels::tried();
    kernels::compare(&release, ids.each_ref().map(Option::as_deref))
        .map_err(|why| format!("{why} (machines are kept on: {tried})"))?;
    Ok(format!("{release} (machines are kept on: {tried}){}", silent.concat()))
}

/// The kernel that runs, as it describes itself.
pub fn build() -> Result<Build, String> {
    let root = Path::new("/");
    let [vmlinux, kvm, kvm_amd] = NOTES.map(|note| id(&root.join(note)));
    Ok(Build {
        release: text(&root.join(RELEASE))?,
        vmlinux: vmlinux?,
        kvm: kvm?,
        kvm_amd: kvm_amd?,
        kvm_source: text(Path::new("/sys/module/kvm/srcversion"))?,
        kvm_amd_source: text(Path::new("/sys/module/kvm_amd/srcversion"))?,
    })
}

/// KVM's switches that change where it keeps a processor's state, with what they have to be.
const SWITCHES: [(&str, &str); 2] = [("npt", "Y"), ("enable_mediated_pmu", "N")];

/// Where everything is in the kernel that runs, or why no machine can be kept on it.
pub fn places() -> Result<Places, String> {
    if !Path::new("/sys/module/kvm_amd").exists() {
        return Err("only machines on AMD processors are kept, and kvm_amd is not loaded".into());
    }
    let build = build()?;
    kernels::check(&build)?;
    for (switch, right) in SWITCHES {
        let is = text(&Path::new("/sys/module/kvm_amd/parameters").join(switch))?;
        if is != right {
            return Err(format!("kvm_amd runs with {switch}={is}, and only {switch}={right} was tried"));
        }
    }
    let kvm = File::open("/dev/kvm").map_err(|error| format!("/dev/kvm: {error}"))?;
    let list = msrs(&kvm).map_err(|error| format!("KVM does not list its registers: {error}"))?;
    msrs::check(&list)?;
    let folder = Path::new("/sys/kernel/btf");
    let vmlinux = Btf::read(file(&folder.join("vmlinux"))?, None)?;
    let of_kvm = Btf::read(file(&folder.join("kvm"))?, Some(&vmlinux))?;
    let of_kvm_amd = Btf::read(file(&folder.join("kvm_amd"))?, Some(&vmlinux))?;
    Places::find(build, list, [&vmlinux, &of_kvm, &of_kvm_amd])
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
