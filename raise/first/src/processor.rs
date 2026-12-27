//! What this server's processor and KVM offer to machines. A machine that was started with one set of abilities cannot
//! go on with another one, so the second Linux has to offer exactly what the first one did. The loader writes the list
//! down; the first program loads KVM with the same settings, makes the list again and compares.

use std::arch::x86_64::{__cpuid, CpuidResult};
use std::collections::BTreeSet;
use std::fs::{self, File};
use std::io;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::path::Path;

pub const MODULES: &str = "/sys/module";
const KVM: [&str; 3] = ["kvm", "kvm_amd", "kvm_intel"];

/// Requests of linux/kvm.h to /dev/kvm.
const GET_MSR_INDEX_LIST: libc::Ioctl = 0xc004_ae02_u32 as libc::Ioctl;
const GET_SUPPORTED_CPUID: libc::Ioctl = 0xc008_ae05_u32 as libc::Ioctl;
const GET_MSR_FEATURE_INDEX_LIST: libc::Ioctl = 0xc004_ae0a_u32 as libc::Ioctl;
const GET_MSRS: libc::Ioctl = 0xc008_ae88_u32 as libc::Ioctl;
const CREATE_VM: libc::Ioctl = 0xae01;
const GET_TSC_KHZ: libc::Ioctl = 0xaea3;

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
    let mut all = offered(&cpuid(&kvm).map_err(failed)?);
    for index in registers(&kvm, GET_MSR_INDEX_LIST).map_err(failed)? {
        all.push(format!("register {index:08x}"));
    }
    for index in registers(&kvm, GET_MSR_FEATURE_INDEX_LIST).map_err(failed)? {
        let value = register(&kvm, index).map_err(failed)?;
        all.push(format!("ability {index:08x} {}", value.map_or("unreadable".into(), |value| format!("{value:016x}"))));
    }
    Ok(all)
}

/// The CPUID entries of KVM as lines, ten words for each. What names the processor that was asked is left out, because any
/// of them may be the one that wakes up. So are its caches: the two halves of one processor can have unlike ones, and they
/// are nothing that a machine needs from KVM. It gets its own list back, with the caches that it was told of at its start.
fn offered(entries: &[u32]) -> Vec<String> {
    let mut all = Vec::new();
    for entry in entries.as_chunks::<10>().0 {
        let [leaf, part, flags, mut eax, mut ebx, mut ecx, mut edx, ..] = *entry;
        match leaf {
            1 => ebx &= 0x00ff_ffff,
            0xb | 0x1f => edx = 0,
            0x8000_001e | 0x8000_0026 => (eax, ebx, ecx, edx) = (0, 0, 0, 0),
            // Leaves that do nothing but describe caches and what is remembered of addresses.
            2 | 4 | 0x8000_0005 | 0x8000_0006 | 0x8000_001d => continue,
            _ => {}
        }
        all.push(format!("cpuid {leaf:08x} {part:x} {flags:x} {eax:08x} {ebx:08x} {ecx:08x} {edx:08x}"));
    }
    all
}

/// How fast the time counter runs, in kHz, as KVM reckons with it for the clocks of machines: what this Linux has
/// measured or was given. A number that the processor itself does not confirm is refused, where it says one.
pub fn rate() -> Result<u32, String> {
    let counted = counted().map_err(|error| format!("/dev/kvm: {error}"))?;
    let highest = |first| __cpuid(first).eax;
    // The leaves of a computer below are there only when the processor says that there is one.
    let below = __cpuid(1).ecx >> 31 == 1;
    near(counted, |leaf| (leaf <= highest(leaf & 0xf000_0000) && (leaf < 0x4000_0000 || below)).then(|| __cpuid(leaf)))
}

fn counted() -> io::Result<u32> {
    let kvm = File::options().read(true).write(true).open("/dev/kvm")?;
    // SAFETY: neither request has a pointer. The first one gives a new file, which nobody else has.
    let machine = unsafe {
        match libc::ioctl(kvm.as_raw_fd(), CREATE_VM, 0) {
            -1 => return Err(io::Error::last_os_error()),
            new => OwnedFd::from_raw_fd(new),
        }
    };
    // SAFETY: as above.
    match unsafe { libc::ioctl(machine.as_raw_fd(), GET_TSC_KHZ, 0) } {
        rate @ 1.. => Ok(rate.cast_unsigned()),
        0 => Err(io::Error::other("it knows no rate of the time counter")),
        _ => Err(io::Error::last_os_error()),
    }
}

/// Three leaves can name the rate: as a part of a crystal's, as the usual one of the processor in MHz, and as the
/// computer below a virtual one says it. AMD's processors have none of them.
fn near(counted: u32, cpuid: impl Fn(u32) -> Option<CpuidResult>) -> Result<u32, String> {
    let crystal = cpuid(0x15).filter(|leaf| leaf.eax != 0 && leaf.ebx != 0 && leaf.ecx != 0);
    let named = crystal
        .map(|leaf| u64::from(leaf.ecx) * u64::from(leaf.ebx) / u64::from(leaf.eax) / 1000)
        .or_else(|| Some(u64::from(cpuid(0x16)?.eax & 0xffff) * 1000).filter(|&usual| usual != 0))
        .or_else(|| Some(u64::from(cpuid(0x4000_0010)?.eax)).filter(|&told| told != 0));
    match named {
        Some(named) if named.abs_diff(counted.into()) > named / 100 => {
            Err(format!("KVM reckons with a time counter of {counted} kHz, and the processor names {named} kHz"))
        }
        _ => Ok(counted),
    }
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
    fn a_rate_that_the_processor_does_not_confirm_is_refused() {
        let says = |leaf, [eax, ebx, ecx]: [u32; 3]| {
            move |asked| (asked == leaf).then_some(CpuidResult { eax, ebx, ecx, edx: 0 })
        };
        // A crystal of 24 MHz, 250 for each 2.
        let crystal = says(0x15, [2, 250, 24_000_000]);
        assert_eq!(near(2_999_997, crystal), Ok(2_999_997));
        assert!(near(2_900_000, crystal).expect_err("far off").contains("names 3000000 kHz"));
        assert!(near(1_000, says(0x16, [3000, 0, 0])).is_err());
        assert_eq!(near(2_994_374, says(0x16, [3000, 0, 0])), Ok(2_994_374));
        assert!(near(3_792_854, says(0x4000_0010, [2_000_000, 0, 0])).is_err());
        // Leaves without a number say nothing, and AMD's processors have none.
        assert_eq!(near(5, says(0x15, [2, 250, 0])), Ok(5));
        assert_eq!(near(5, |_| None), Ok(5));
    }

    /// Some of what a processor of one half of a Ryzen 9 9950X3D says of itself. One half has 96 MiB of the third cache, the
    /// other one 32: the last word of 80000006 and the third one of 8000001d.3 are all that KVM hands on and that differs.
    fn half(third: u32, sets: u32) -> Vec<u32> {
        [
            [1, 0, 0, 0x00b4_0f40, 0x0020_0800, 0x7ed8_320b, 0x178b_fbff],
            [7, 0, 1, 1, 0xf1bf_97ab, 0x1940_5fce, 0x1000_0110],
            [0x8000_0006, 0, 0, 0x4080_2040, 0x6080_4040, 0x0400_8140, third],
            [0x8000_001d, 2, 1, 0x4143, 0x03c0_003f, 0x3ff, 2],
            [0x8000_001d, 3, 1, 0x0003_c163, 0x03c0_003f, sets, 1],
        ]
        .iter()
        .flat_map(|words| words.iter().copied().chain([0; 3]))
        .collect()
    }

    #[test]
    fn halves_of_a_processor_with_unlike_caches_offer_the_same() {
        let (large, small) = (offered(&half(0x0600_9140, 0x0001_7fff)), offered(&half(0x0200_9140, 0x7fff)));
        assert_eq!(large, small);
        // What is no cache is still in the list.
        assert!(
            matches!(&large[..], [one, seven] if one.contains("7ed8320b") && seven.contains("f1bf97ab")),
            "{large:?}"
        );
    }

    #[test]
    fn a_lost_ability_is_a_difference() {
        let all = half(0x0600_9140, 0x0001_7fff);
        let said = |now: &[u32]| differences(&offered(&all).join("\n"), &offered(now).join("\n"));
        assert_eq!(said(&all), [""; 0]);
        // AVX2 is one bit of this word.
        let mut without = all.clone();
        without[14] &= !(1 << 5);
        let one = said(&without);
        assert!(matches!(&one[..], [then, now] if then.contains("f1bf97ab") && now.contains("f1bf978b")), "{one:?}");
        // A whole leaf is gone.
        let one = said(&[&all[..10], &all[20..]].concat());
        assert!(matches!(&one[..], [then] if then.starts_with("only before the crash: cpuid 00000007")), "{one:?}");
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
