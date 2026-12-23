//! What this server's processor and KVM offer to machines. A machine that was started with one set of abilities cannot
//! go on with another one, so the second Linux has to offer exactly what the first one did. The loader writes the list
//! down; the first program loads KVM with the same settings, makes the list again and compares.

use std::collections::BTreeSet;
use std::fs::{self, File};
use std::io;
use std::os::fd::AsRawFd;
use std::path::Path;

pub const MODULES: &str = "/sys/module";
const KVM: [&str; 3] = ["kvm", "kvm_amd", "kvm_intel"];

/// Requests of linux/kvm.h to /dev/kvm.
const GET_MSR_INDEX_LIST: libc::Ioctl = 0xc004_ae02_u32 as libc::Ioctl;
const GET_SUPPORTED_CPUID: libc::Ioctl = 0xc008_ae05_u32 as libc::Ioctl;
const GET_MSR_FEATURE_INDEX_LIST: libc::Ioctl = 0xc004_ae0a_u32 as libc::Ioctl;
const GET_MSRS: libc::Ioctl = 0xc008_ae88_u32 as libc::Ioctl;

/// Every setting that the modules of KVM have now, as `kvm_amd.avic=N`. Left out is what cannot be given to a module
/// when it loads: "not required" is an answer, and no setting has a space.
pub fn settings(modules: &Path) -> Result<Vec<String>, String> {
    let mut all = Vec::new();
    for module in KVM {
        let folder = modules.join(module).join("parameters");
        if !folder.exists() {
            continue;
        }
        let failed = |error: io::Error| format!("{}: {error}", folder.display());
        for entry in fs::read_dir(&folder).map_err(failed)? {
            let path = entry.map_err(failed)?.path();
            let value = fs::read_to_string(&path).map_err(|error| format!("{}: {error}", path.display()))?;
            let value = value.trim();
            if !value.is_empty() && !value.contains([' ', '(']) {
                all.push(format!("{module}.{}={value}", path.file_name().unwrap_or_default().to_string_lossy()));
            }
        }
    }
    if !all.iter().any(|setting| setting.starts_with("kvm_")) {
        return Err("KVM is not loaded, so what it offers to machines is not known".into());
    }
    all.sort();
    Ok(all)
}

/// The words with which one module of this list loads: `avic=N nested=1`.
pub fn options(list: &str, module: &str) -> String {
    let mine = list.lines().filter_map(|line| line.strip_prefix(module)?.strip_prefix('.'));
    mine.collect::<Vec<_>>().join(" ")
}

/// Which of the two modules for one maker's processors this list is about.
pub fn maker(list: &str) -> Option<&'static str> {
    KVM[1..].iter().copied().find(|module| list.lines().any(|line| line.starts_with(&format!("{module}."))))
}

/// What KVM offers: its CPUID entries, the registers that it saves, and the ones that say what the processor can do,
/// with their values. The microcode's number is one of these.
pub fn abilities() -> Result<Vec<String>, String> {
    let failed = |error: io::Error| format!("/dev/kvm: {error}");
    let kvm = File::options().read(true).write(true).open("/dev/kvm").map_err(failed)?;
    let mut all = Vec::new();
    for entry in cpuid(&kvm).map_err(failed)?.as_chunks::<10>().0 {
        let [leaf, part, flags, mut eax, mut ebx, mut ecx, mut edx, ..] = *entry;
        // These name the processor that was asked, and any of them may be the one that wakes up.
        match leaf {
            1 => ebx &= 0x00ff_ffff,
            0xb | 0x1f => edx = 0,
            0x8000_001e | 0x8000_0026 => (eax, ebx, ecx, edx) = (0, 0, 0, 0),
            _ => {}
        }
        all.push(format!("cpuid {leaf:08x} {part:x} {flags:x} {eax:08x} {ebx:08x} {ecx:08x} {edx:08x}"));
    }
    for index in registers(&kvm, GET_MSR_INDEX_LIST).map_err(failed)? {
        all.push(format!("register {index:08x}"));
    }
    for index in registers(&kvm, GET_MSR_FEATURE_INDEX_LIST).map_err(failed)? {
        let value = register(&kvm, index).map_err(failed)?;
        all.push(format!("ability {index:08x} {}", value.map_or("unreadable".into(), |value| format!("{value:016x}"))));
    }
    Ok(all)
}

/// What is in only one of the two lists, each line with the side that has it.
pub fn differences(there: &str, here: &str) -> Vec<String> {
    let [there, here] = [there, here].map(|list| list.lines().collect::<BTreeSet<_>>());
    let only = |side: &str, one: &BTreeSet<&str>, other: &BTreeSet<&str>| {
        one.difference(other).map(|line| format!("only {side}: {line}")).collect::<Vec<_>>()
    };
    let mut all = only("before the crash", &there, &here);
    all.extend(only("now", &here, &there));
    all
}

/// Asks for a list whose first word is the number of entries that fit, and then the number of those that there are.
/// The answer has `words` words in front of the entries and `each` per entry.
fn ask(kvm: &File, request: libc::Ioctl, words: usize, each: usize) -> io::Result<Vec<u32>> {
    let mut room = 256;
    loop {
        let mut list = vec![0_u32; words + room * each];
        list[0] = u32::try_from(room).map_err(io::Error::other)?;
        // SAFETY: the list has room for as many entries as its first word says, and the kernel writes no more.
        if unsafe { libc::ioctl(kvm.as_raw_fd(), request, list.as_mut_ptr()) } == 0 {
            let count = list[0] as usize;
            list.truncate(words + count * each);
            list.drain(..words);
            return Ok(list);
        }
        let error = io::Error::last_os_error();
        if error.raw_os_error() != Some(libc::E2BIG) || room > 1 << 16 {
            return Err(error);
        }
        room *= 2;
    }
}

fn cpuid(kvm: &File) -> io::Result<Vec<u32>> {
    ask(kvm, GET_SUPPORTED_CPUID, 2, 10)
}

fn registers(kvm: &File, request: libc::Ioctl) -> io::Result<Vec<u32>> {
    let mut all = ask(kvm, request, 1, 1)?;
    all.sort_unstable();
    Ok(all)
}

/// None when KVM names the register but does not give its value here.
fn register(kvm: &File, index: u32) -> io::Result<Option<u64>> {
    // One entry: how many, nothing, the register, nothing, the two halves of its value.
    let mut one = [1_u32, 0, index, 0, 0, 0];
    // SAFETY: the kernel reads and writes the one entry that the first word names.
    match unsafe { libc::ioctl(kvm.as_raw_fd(), GET_MSRS, one.as_mut_ptr()) } {
        1 => Ok(Some(u64::from(one[4]) | u64::from(one[5]) << 32)),
        0 => Ok(None),
        _ => Err(io::Error::last_os_error()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const LIST: &str = "kvm.ignore_msrs=N\nkvm.tdp_mmu=Y\nkvm_amd.avic=N\nkvm_amd.nested=1\ncpuid 1\n";

    #[test]
    fn each_module_gets_its_own_settings() {
        assert_eq!(options(LIST, "kvm"), "ignore_msrs=N tdp_mmu=Y");
        assert_eq!(options(LIST, "kvm_amd"), "avic=N nested=1");
        assert_eq!(options(LIST, "kvm_intel"), "");
        assert_eq!(maker(LIST), Some("kvm_amd"));
        assert_eq!(maker("kvm.x=1\n"), None);
    }

    #[test]
    fn both_sides_of_a_difference_are_named() {
        assert_eq!(differences(LIST, LIST), [""; 0]);
        assert_eq!(differences("a\nb\n", "b\nc"), ["only before the crash: a", "only now: c"]);
    }

    #[test]
    fn settings_that_cannot_be_given_are_left_out() {
        let folder = std::env::temp_dir().join(format!("raise-kvm-{}", std::process::id()));
        let write = |module: &str, name: &str, value: &str| {
            let to = folder.join(module).join("parameters");
            fs::create_dir_all(&to).expect("a folder");
            fs::write(to.join(name), value).expect("written");
        };
        write("kvm", "tdp_mmu", "Y\n");
        assert!(settings(&folder).expect_err("only half of KVM").contains("not loaded"));
        write("kvm_intel", "vmentry_l1d_flush", "not required\n");
        write("kvm_intel", "nested", "Y\n");
        write("kvm_intel", "empty", "(null)\n");
        let found = settings(&folder);
        fs::remove_dir_all(&folder).expect("removed");
        assert_eq!(found.as_deref(), Ok(&["kvm.tdp_mmu=Y".to_owned(), "kvm_intel.nested=Y".to_owned()][..]));
    }
}
