//! The dead Linux' processors, and what they may still do with its memory. Every other user of that memory is a device
//! ([`crate::devices`], [`crate::iommu`]).

use std::fs;
use std::io;
use std::path::Path;

/// Processors by a word that /proc/cpuinfo has of them, and why nothing is given away on a server with one. The kernel
/// says of the first that some do not forget the place (drivers/thermal/intel/intel_hfi.c). For the other two it hands
/// memory to the firmware (`sev_es_tmr` in drivers/crypto/ccp/sev-dev.c, arch/x86/virt/vmx/tdx), and which memory is in
/// structs that are not read here. The words are there only when the server's setup has the ability switched on.
const HOLD: [(&str, &str); 3] = [
    ("hfi", "this processor goes on writing its table of how fast each core is (HFI)"),
    ("sev", "the firmware may hold a piece of it for encrypted machines (SEV)"),
    ("tdx_host_platform", "the firmware may hold pieces of it for encrypted machines (TDX)"),
];

/// Every reason why memory of the dead Linux may still belong to a processor or to its firmware.
pub fn hold(cpuinfo: &str) -> Result<Vec<String>, String> {
    let abilities = cpuinfo.lines().find_map(|line| line.strip_prefix("flags")?.trim_start().strip_prefix(':'));
    let abilities: Vec<&str> = abilities.ok_or("nothing says what the processors can do")?.split_whitespace().collect();
    let held = HOLD.iter().filter(|(word, _)| abilities.contains(word));
    Ok(held.map(|(_, why)| (*why).into()).collect())
}

/// Every processor that this Linux never woke, although the dead one had it: it still runs that one's code, which lies
/// in the memory that is to be given away. `wake` is asked once more for each one that does not run.
pub fn asleep(folder: &Path, wake: impl Fn(&Path) -> io::Result<()>) -> Result<Vec<String>, String> {
    let failed = |path: &Path, error: io::Error| format!("{}: {error}", path.display());
    let mut stuck = Vec::new();
    for entry in fs::read_dir(folder).map_err(|error| failed(folder, error))? {
        let path = entry.map_err(|error| failed(folder, error))?.path();
        let name = path.file_name().and_then(|name| name.to_str());
        let Some(number) = name.and_then(|name| name.strip_prefix("cpu")?.parse::<u32>().ok()) else { continue };
        let switch = path.join("online");
        // The one that this Linux started with has no switch.
        if !switch.exists() || fs::read_to_string(&switch).map_err(|error| failed(&switch, error))?.trim() == "1" {
            continue;
        }
        match wake(&switch) {
            Ok(()) => {}
            // It has to stay off, and the kernel says so only of one that was awake in it once (cpu_bootable in
            // kernel/cpu.c). Since then it sleeps in this Linux.
            Err(error) if matches!(error.raw_os_error(), Some(libc::EPERM | libc::ECANCELED)) => {}
            Err(error) => stuck.push((number, format!("processor {number} does not wake: {error}"))),
        }
    }
    stuck.sort();
    Ok(stuck.into_iter().map(|(_, why)| why).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_processor_that_holds_memory_is_named() {
        let flags = |words: &str| format!("processor\t: 0\nflags\t\t: fpu {words} svm\nbugs\t\t: sev_bug\n");
        assert_eq!(hold(&flags("hfi_not sev_es")), Ok(Vec::new()));
        for (word, why) in HOLD {
            assert_eq!(hold(&flags(word)), Ok(vec![why.to_owned()]), "{word}");
        }
        // No list of abilities is no answer.
        assert!(hold("processor\t: 0\n").is_err());
        assert!(hold("").is_err());
    }

    #[test]
    fn a_processor_that_never_woke_is_named() {
        let folder = std::env::temp_dir().join(format!("raise-asleep-{}", std::process::id()));
        // The one that a server starts with has no switch.
        for (name, now) in [("cpu0", ""), ("cpu1", "1"), ("cpu2", "0"), ("cpu3", "0"), ("cpu10", "0"), ("cpuidle", "")]
        {
            fs::create_dir_all(folder.join(name)).expect("a folder");
            if !now.is_empty() {
                fs::write(folder.join(name).join("online"), format!("{now}\n")).expect("a file");
            }
        }
        let wakes = |_: &Path| Ok(());
        assert_eq!(asleep(&folder, wakes), Ok(Vec::new()));
        // Half of a core that has to stay off was awake once, and sleeps in this Linux since then.
        for once in [libc::EPERM, libc::ECANCELED] {
            assert_eq!(asleep(&folder, |_| Err(io::Error::from_raw_os_error(once))), Ok(Vec::new()));
        }
        let stuck = |switch: &Path| {
            if switch.ends_with("cpu3/online") { Err(io::Error::from_raw_os_error(libc::EIO)) } else { Ok(()) }
        };
        let all = asleep(&folder, stuck).expect("a list");
        assert_eq!(all.len(), 1);
        assert!(all[0].starts_with("processor 3 does not wake"), "{}", all[0]);
        fs::remove_dir_all(&folder).expect("removed");
        assert!(asleep(&folder, wakes).is_err());
    }
}
