//! What has to be so on this server besides the load itself. The installer sets it, and anybody can change it later.

use std::fs;
use std::process::Command;

/// The installer's own checks, where it puts them. Each prints a line per reason and ends with 0 when there is none.
const CHECKS: [&str; 2] = ["/usr/lib/raise/apic.sh", "/usr/lib/raise/dumps.sh"];
/// Whether the kernel runs other parts' work after a crash before it starts the second Linux.
const LATE: &str = "/sys/module/kernel/parameters/crash_kexec_post_notifiers";
/// Whether KVM can encrypt machines, which needs a processor beside the main one that the second Linux does not start.
const ENCRYPTED: &str = "/sys/module/kvm_amd/parameters/sev";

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
    // Only kvm_amd has it, so a server without the file is fine.
    if fs::read_to_string(ENCRYPTED).is_ok_and(|text| matches!(text.trim(), "Y" | "1")) {
        reasons.push("KVM can encrypt machines here, and after a crash it could not: load kvm_amd with sev=0".into());
    }
    reasons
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
