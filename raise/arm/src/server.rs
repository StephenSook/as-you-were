//! What has to be so on this server besides the load itself. The installer sets it, and anybody can change it later.

use std::fs;
use std::io;
use std::process::Command;

use crate::release::{self, Release};

/// The installer's own checks, where it puts them. Each prints a line per reason and ends with 0 when there is none.
const CHECKS: [&str; 4] =
    ["/usr/lib/raise/apic.sh", "/usr/lib/raise/came-up.sh", "/usr/lib/raise/dumps.sh", "/usr/lib/raise/kept.sh"];
/// Whether the kernel runs other parts' work after a crash before it starts the second Linux.
const LATE: &str = "/sys/module/kernel/parameters/crash_kexec_post_notifiers";
/// Whether KVM can encrypt machines, which needs a processor beside the main one that the second Linux does not start.
const ENCRYPTED: &str = "/sys/module/kvm_amd/parameters/sev";
/// The channels of old-style DMA that somebody uses, a line each. The kernel itself has the one that joins the two chips.
const CHANNELS: &str = "/proc/dma";
const JOINS: &str = "4: cascade";

/// How many bytes the kernel has set aside for the second Linux, and how many MiB the installer asked for.
const PLACE: &str = "/sys/kernel/kexec_crash_size";
const AREAS: &str = "/var/lib/raise/areas";
/// The kernel's switches for its own errors, set by the installer in /etc/sysctl.d/90-raise.conf.
const SWITCHES: &str = "/proc/sys/kernel";

/// Where the second Linux finds what was written down for it, and writes down what it did.
const KEEP: &str = "/keep";

pub fn reasons() -> Vec<String> {
    let mut reasons: Vec<String> = CHECKS.iter().flat_map(|check| run(check)).collect();
    if !fs::read_to_string("/proc/self/mounts").is_ok_and(|mounts| kept(&mounts)) {
        reasons.push(format!("no kept disk is mounted on {KEEP}: journalctl -u raise-keep.service"));
    }
    match fs::read_to_string(LATE) {
        Ok(text) if text.trim() == "N" => {}
        Ok(_) => {
            reasons.push("crash_kexec_post_notifiers is on: after a crash other parts of the kernel run first".into())
        }
        Err(error) => reasons.push(format!("{LATE}: {error}")),
    }
    match (fs::read_to_string(PLACE), fs::read_to_string(AREAS)) {
        (Ok(place), Ok(areas)) => reasons.extend(too_small(&place, &areas)),
        (Err(error), _) => reasons.push(format!("{PLACE}: {error}")),
        (_, Err(error)) => reasons.push(format!("{AREAS}: {error}")),
    }
    reasons.extend(goes_on(read));
    match Release::open() {
        Ok(release) => {
            reasons.extend(release.iter().flat_map(Release::strangers));
            reasons.extend(release::running(release.as_ref()));
        }
        Err(error) => reasons.push(error),
    }
    match fs::read_to_string(CHANNELS) {
        Ok(channels) => reasons.extend(old_style(&channels)),
        // This kernel has no such DMA.
        Err(error) if error.kind() == io::ErrorKind::NotFound => {}
        Err(error) => reasons.push(format!("{CHANNELS}: {error}")),
    }
    // Only kvm_amd has it, so a server without the file is fine.
    if fs::read_to_string(ENCRYPTED).is_ok_and(|text| matches!(text.trim(), "Y" | "1")) {
        reasons.push("KVM can encrypt machines here, and after a crash it could not: load kvm_amd with sev=0".into());
    }
    reasons
}

/// What a person should know although it is no reason against the server: nothing here can switch it on.
pub fn notes() -> Vec<String> {
    match read("nmi_watchdog").as_deref() {
        Some("1") => Vec::new(),
        _ => {
            vec!["kernel.nmi_watchdog is off, so a processor that hangs with its interrupts off is not noticed".into()]
        }
    }
}

fn read(name: &str) -> Option<String> {
    Some(fs::read_to_string(format!("{SWITCHES}/{name}")).ok()?.trim().to_owned())
}

/// Errors after which this Linux would go on by itself, broken, and the second one would never start.
fn goes_on(read: impl Fn(&str) -> Option<String>) -> Vec<String> {
    let off = |name| read(name).is_none_or(|value| value == "0");
    let mut reasons = Vec::new();
    if off("panic_on_oops") {
        reasons.push(
            "kernel.panic_on_oops is off: after an error in the kernel only one program ends, and this Linux runs on"
                .into(),
        );
    }
    // Without the watchdog nothing sees that a processor hangs, and `notes` says so.
    if !off("nmi_watchdog") && off("hardlockup_panic") {
        reasons
            .push("kernel.hardlockup_panic is off: a processor that hangs would only be written into the log".into());
    }
    reasons
}

fn too_small(place: &str, areas: &str) -> Option<String> {
    let has = place.trim().parse::<u64>().unwrap_or(0) >> 20;
    let asked = areas.lines().find_map(|line| line.strip_prefix("SECOND_MIB=")?.parse::<u64>().ok());
    match asked {
        Some(asked) if has >= asked => None,
        Some(asked) => Some(format!("the second Linux has a place of {has} MiB, and {asked} MiB were asked for")),
        None => Some(format!("{AREAS} does not say how large the place of the second Linux has to be")),
    }
}

/// Such a card is behind a bridge that stays on, and writes without having the bus itself.
fn old_style(channels: &str) -> Vec<String> {
    let used = channels.lines().map(str::trim).filter(|line| *line != JOINS);
    used.map(|line| format!("old-style DMA is in use (channel {line}), and after a crash nobody could stop it"))
        .collect()
}

fn kept(mounts: &str) -> bool {
    mounts.lines().any(|line| {
        let mut words = line.split(' ');
        words.next().is_some_and(|device| device.starts_with("/dev/pmem"))
            && words.next() == Some(KEEP)
            && words.next() == Some("ext4")
    })
}

fn run(check: &str) -> Vec<String> {
    match Command::new("bash").args([check, "check"]).output() {
        Ok(output) if output.status.success() => Vec::new(),
        Ok(output) => said(check, &output.stdout, &output.status.to_string()),
        Err(error) => vec![format!("{check}: {error}")],
    }
}

/// A check that fails without a reason is a reason too.
fn said(check: &str, output: &[u8], status: &str) -> Vec<String> {
    let output = String::from_utf8_lossy(output);
    let reasons: Vec<String> =
        output.lines().filter_map(|line| line.strip_prefix("NOT PROTECTED: ")).map(str::to_owned).collect();
    if reasons.is_empty() { vec![format!("{check} check failed: {status}")] } else { reasons }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_small_place_is_named_with_both_sizes() {
        assert_eq!(too_small("536870912\n", "KEEP_ID=1\nSECOND_MIB=512\n"), None);
        let reason = too_small("268435456\n", "SECOND_MIB=512\n").expect("too small");
        assert!(reason.contains("256 MiB") && reason.contains("512 MiB"), "{reason}");
        assert!(too_small("536870912\n", "KEEP_ID=1\n").is_some());
        assert!(too_small("", "SECOND_MIB=512\n").is_some());
    }

    #[test]
    fn an_error_that_this_linux_would_survive_is_named() {
        let with = |oops: &str, watched: &str, hangs: &str| {
            let all = [("panic_on_oops", oops), ("nmi_watchdog", watched), ("hardlockup_panic", hangs)];
            goes_on(|name| all.iter().find(|one| one.0 == name && !one.1.is_empty()).map(|one| one.1.into()))
        };
        assert_eq!(with("1", "1", "1"), [""; 0]);
        assert_eq!(with("1", "0", "0"), [""; 0]);
        assert_eq!(with("1", "", ""), [""; 0]);
        assert!(with("0", "1", "1")[0].contains("panic_on_oops"));
        assert!(with("", "1", "1")[0].contains("panic_on_oops"));
        assert!(with("1", "1", "0")[0].contains("hardlockup_panic"));
        assert_eq!(with("0", "1", "0").len(), 2);
    }

    #[test]
    fn a_channel_of_old_style_dma_is_a_reason() {
        assert_eq!(old_style(" 4: cascade\n"), [""; 0]);
        assert_eq!(
            old_style(" 1: planted\n 4: cascade\n"),
            ["old-style DMA is in use (channel 1: planted), and after a crash nobody could stop it"]
        );
        assert_eq!(old_style(" 4: floppy\n").len(), 1);
    }

    #[test]
    fn only_a_kept_disk_counts() {
        assert!(kept("/dev/vda1 / ext4 rw 0 0\n/dev/pmem0 /keep ext4 rw,sync,dax=always 0 0\n"));
        assert!(!kept("/dev/vda1 / ext4 rw 0 0\n/dev/pmem0 /keep2 ext4 rw 0 0\n/dev/vda2 /keep ext4 rw 0 0\n"));
        assert!(!kept(""));
    }

    #[test]
    fn no_failure_without_a_reason() {
        assert_eq!(said("x.sh", b"NOT PROTECTED: a\nmore\nNOT PROTECTED: b\n", "1"), ["a", "b"]);
        assert_eq!(said("x.sh", b"", "exit status: 127"), ["x.sh check failed: exit status: 127"]);
        assert_eq!(run("/nowhere/x.sh").len(), 1);
    }
}
