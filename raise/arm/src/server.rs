//! What has to be so on this server besides the load itself. The installer sets it, and anybody can change it later.

use std::collections::BTreeMap;
use std::ffi::OsStr;
use std::fs::{self, File, TryLockError};
use std::io;
use std::os::unix::ffi::OsStrExt;
use std::path::Path;
use std::process::{Command, ExitStatus};
use std::thread;
use std::time::Duration;

use raise_first::keeps::Keeps;
use raise_first::spare;
use raise_state::device;
use serde::Serialize;

use crate::gap;
use crate::release::{self, Release};

/// The installer's own checks, where it puts them. Each prints a line per reason and ends with 0 when there is none.
const CHECKS: [&str; 3] = ["/usr/lib/raise/came-up.sh", "/usr/lib/raise/dumps.sh", "/usr/lib/raise/kept.sh"];
const SIZE: &str = "/usr/lib/raise/size.sh";
/// These are about machines: whether their state can be read on this processor, and their interrupts.
const PROCESSOR: &str = "/usr/lib/raise/processor.sh";
const INTERRUPTS: &str = "/usr/lib/raise/apic.sh";
/// Says what this server keeps, or why that cannot be told.
const ROLE: &str = "/usr/lib/raise/role.sh";
/// Keeps the list of this server's network, and says whether it is right.
const NETWORK: &str = "/usr/lib/raise/raise-net";
const KNOWN: &str = "/keep/raise/net.json";
/// Brings back this server's own system in the second Linux, and says whether it can.
const NEXT: &str = "/usr/lib/raise/raise-next";
/// virtax's program that runs one machine, as the kernel names its process, and where it does.
const MONITOR: &str = "virtax-vmm";
const PROCESSES: &str = "/proc";
/// Stands before the number of a process in the place of a machine's name, which never has a space.
pub const PROCESS: &str = "process ";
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
/// The installer's words for the kernel, and the last ones with which a start came up (raise/install/came-up.sh).
const LINE: &str = "/usr/lib/raise/line";
const CAME_UP: &str = "/usr/lib/raise/came-up";
/// Of raise/install/arm.sh.
const LOCK: &str = "/run/raise/arm.lock";
const MAKING: &str = "/run/raise/making";
const EARLY: &str = "/run/raise/early";
/// Loads a second Linux again when there is none.
pub const WATCH: &str = "/run/systemd/generator/raise-watch.timer";
/// When its last look was over, in milliseconds since this Linux started, and how old that may be.
const WATCHED: &str = "/run/raise/watched";
const UNWATCHED: u64 = 10 * 60_000;
/// How long another program may take to say whether its part is right. None of them has much to do.
const PATIENCE: &str = "20";
const WHY: &str = "journalctl -b -u raise-keep.service -u keep.mount";
/// Why raise/install/keep.sh did not mount the kept disk, and what a person can do. Ordinary memory is there then.
const REFUSED: &str = "/run/raise/refused";

/// What of this server has to live on. Nothing is loaded when nobody can tell: the wrong half would be kept.
pub fn keeps() -> Result<Keeps, String> {
    let said = bounded("bash", &[ROLE]).output().map_err(|error| format!("{ROLE}: {error}"))?;
    if said.status.success() {
        return Keeps::read(&String::from_utf8_lossy(&said.stdout));
    }
    match String::from_utf8_lossy(&said.stderr).trim() {
        "" => Err(format!("{ROLE} failed: {}", ended(said.status))),
        why => Err(why.to_owned()),
    }
}

/// Why a crash would write down no processor of a machine, asked of virtax's module itself. A server where `raise-state
/// arm` never ran has nothing else that says so.
pub fn untold() -> Option<String> {
    match File::options().read(true).write(true).open(device::PATH).and_then(|crash| device::ready(&crash)) {
        Ok(true) => None,
        Ok(false) => Some(
            "after a crash no machine could go on: virtax's module was not told where this KVM keeps a machine's state. \
             Say: systemctl restart raise-arm"
                .into(),
        ),
        Err(error) => Some(format!("after a crash no machine could go on: {}: {error}", device::PATH)),
    }
}

/// Why nobody would notice when this server is no longer protected. raise-watch looks each minute, and a look can take
/// some while when it has to make a new image.
pub fn unwatched() -> Option<String> {
    let watched = fs::read_to_string(WATCHED).ok().and_then(|text| text.trim().parse().ok());
    let ago = gap::now().saturating_sub(watched.unwrap_or(0));
    // A server that the installer did not make has no such timer, and whoever loads something there looks after it.
    (Path::new(WATCH).exists() && ago > UNWATCHED && making().is_none()).then(|| {
        let last = watched.map_or("not once since the start".into(), |_| format!("not for {} minutes", ago / 60_000));
        format!("nobody looks any more whether a second Linux waits, {last}: systemctl restart raise-watch.timer")
    })
}

/// Why the network would not come back after a crash: the list of it is what a server without machines has to keep.
fn network() -> Vec<String> {
    run(NETWORK, &["status", KNOWN], "raise-net status")
}

/// Why this server's own system would not come back beside the machines. A server without the program has another one in
/// its image, which nobody can ask here, or none, and then `load` refuses the image.
fn system() -> Vec<String> {
    if !Path::new(NEXT).exists() {
        return Vec::new();
    }
    match bounded(NEXT, &["check"]).output() {
        Err(error) => vec![format!("{NEXT}: {error}")],
        Ok(output) => cannot(output.status.success(), &output.stdout, &ended(output.status)),
    }
}

/// What raise-next says to a question about this server as it runs.
fn ask(what: &str) -> Result<String, String> {
    if !Path::new(NEXT).exists() {
        return Err(format!("{NEXT} is not there"));
    }
    let output = bounded(NEXT, &[what]).output().map_err(|error| format!("{NEXT}: {error}"))?;
    if !output.status.success() {
        let said = String::from_utf8_lossy(&[output.stdout, output.stderr].concat()).trim().to_owned();
        return Err(if said.is_empty() { format!("raise-next: {}", ended(output.status)) } else { said });
    }
    Ok(String::from_utf8_lossy(&output.stdout).into_owned())
}

/// The machines that run here and that a crash would end, each with the reason, though this server itself is protected.
/// One whose monitor cannot be asked goes by the number of its process.
pub fn unprotected() -> Result<BTreeMap<String, String>, String> {
    let told = ask("unprotected")?;
    let mut unheard = unheard(Path::new(PROCESSES))?;
    if !unheard.is_empty() {
        // One that starts or ends has no socket for a moment.
        thread::sleep(Duration::from_secs(1));
        let still = self::unheard(Path::new(PROCESSES))?;
        unheard.retain(|process| still.contains(process));
    }
    let told = told.lines().filter_map(|line| line.split_once('\t')).map(|(name, why)| (name.into(), why.into()));
    let why = "its monitor has no socket any more at which it could be asked whether a crash ends it";
    Ok(told.chain(unheard.iter().map(|process| (format!("{PROCESS}{process}"), why.into()))).collect())
}

/// The processes of monitors that take orders at a socket whose file is gone. raise-next asks those that have one.
fn unheard(processes: &Path) -> Result<Vec<u32>, String> {
    let mut unheard = Vec::new();
    for entry in fs::read_dir(processes).map_err(|error| format!("{}: {error}", processes.display()))? {
        let entry = entry.map_err(|error| format!("{}: {error}", processes.display()))?;
        let Some(process) = entry.file_name().to_str().and_then(|name| name.parse().ok()) else { continue };
        // One that has ended meanwhile does not read.
        let Ok(name) = fs::read_to_string(entry.path().join("comm")) else { continue };
        if name.trim_end() != MONITOR {
            continue;
        }
        let Ok(words) = fs::read(entry.path().join("cmdline")) else { continue };
        let mut words = words.split(|byte| *byte == 0).skip_while(|word| *word != b"--orders").skip(1);
        if words.next().is_some_and(|socket| !Path::new(OsStr::from_bytes(socket)).exists()) {
            unheard.push(process);
        }
    }
    Ok(unheard)
}

/// How many bytes the kept region has left, and how many its machines may still take of it.
pub fn region() -> Result<Region, String> {
    let told = ask("region")?;
    let read = || {
        let (left, may_take) = told.trim().split_once(' ')?;
        Some(Region { left: left.parse().ok()?, may_take: may_take.parse().ok()? })
    };
    read().ok_or_else(|| match told.trim() {
        "" => "virtax's module keeps no region".into(),
        other => format!("raise-next says {other}"),
    })
}

/// In bytes. A machine is made when it is no larger than what is free at that moment, so several together can have been
/// promised more than there is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct Region {
    pub left: u64,
    pub may_take: u64,
}

impl Region {
    /// What it means that they do not fit. It has nothing to do with a crash, so it is no reason against the second Linux.
    pub fn short(&self) -> Option<String> {
        let mib = |bytes: u64| bytes.div_ceil(1 << 20);
        (self.may_take > self.left).then(|| {
            format!(
                "the machines here may still take {} MiB of the kept region, and {} MiB are left. When it is full, a \
                 machine that needs one more page stands still until there is room again, with a crash or without one. \
                 Stop a machine, or give the region more: install.sh --region",
                mib(self.may_take),
                self.left >> 20
            )
        })
    }
}

fn cannot(right: bool, output: &[u8], status: &str) -> Vec<String> {
    match String::from_utf8_lossy(output).trim() {
        _ if right => Vec::new(),
        "" => vec![format!("raise-next: {status}")],
        why => why.lines().map(str::to_owned).collect(),
    }
}

/// `network` says whether the second Linux that is loaded puts back the network of machines, so that its list counts.
pub fn reasons(keeps: Keeps, network_too: bool) -> Vec<String> {
    let mut reasons: Vec<String> = CHECKS.iter().flat_map(|check| script(check)).collect();
    match keeps {
        Keeps::Machines => {
            reasons.extend([PROCESSOR, INTERRUPTS].iter().flat_map(|check| script(check)));
            // Only kvm_amd has it, so a server without the file is fine.
            if fs::read_to_string(ENCRYPTED).is_ok_and(|text| matches!(text.trim(), "Y" | "1")) {
                reasons.push(
                    "KVM can encrypt machines here, and after a crash it could not: load kvm_amd with sev=0".into(),
                );
            }
        }
        Keeps::Connections => {}
    }
    if network_too || keeps == Keeps::Connections {
        reasons.extend(network());
    }
    reasons.extend(system());
    if !is_kept() {
        reasons.push(fs::read_to_string(REFUSED).map_or_else(
            |_| format!("no kept disk is mounted on {KEEP}, why is in {WHY}"),
            |why| why.trim().to_owned(),
        ));
    }
    match fs::read_to_string(LATE) {
        Ok(text) if text.trim() == "N" => {}
        Ok(_) => {
            reasons.push("crash_kexec_post_notifiers is on: after a crash other parts of the kernel run first".into())
        }
        Err(error) => reasons.push(format!("{LATE}: {error}")),
    }
    match (place(), fs::read_to_string(AREAS)) {
        (Ok(place), Ok(areas)) => reasons.extend(too_small(&place, &areas)),
        (Err(error), _) => reasons.push(format!("{PLACE}: {error}")),
        (_, Err(error)) => reasons.push(format!("{AREAS}: {error}")),
    }
    reasons.extend(goes_on(read));
    match Release::open() {
        Ok(release) => {
            reasons.extend(release.iter().flat_map(|release| release.strangers(keeps)));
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
    reasons
}

/// Since when raise/install/arm.sh makes a second Linux ready, and what it is at. It holds the lock as long as it does.
pub fn making() -> Option<String> {
    let held = File::open(LOCK).is_ok_and(|lock| matches!(lock.try_lock_shared(), Err(TryLockError::WouldBlock)));
    let text = fs::read_to_string(MAKING).ok().filter(|_| held)?;
    let (since, what) = text.trim().split_once(' ')?;
    Some(format!("for {} s now: {what}", (gap::now() / 1000).saturating_sub(since.parse().ok()?)))
}

/// Whether what is loaded was made in an earlier start and has not been held against a new one yet.
pub fn is_early() -> bool {
    Path::new(EARLY).exists()
}

/// What a person should know although it is no reason against the server as it runs now.
pub fn notes() -> Vec<String> {
    let mut notes = Vec::new();
    if read("nmi_watchdog").as_deref() != Some("1") {
        notes.push(
            "kernel.nmi_watchdog is off, so a processor that hangs with its interrupts off is not noticed".into(),
        );
    }
    if let Ok(line) = fs::read_to_string(LINE)
        && fs::read_to_string(CAME_UP).ok().as_ref() != Some(&line)
    {
        let has = fs::read_to_string("/proc/cmdline").is_ok_and(|running| running.contains(line.trim()));
        notes.push(if has {
            format!(
                "the start with kept memory is still on trial, and the next one may be without it: journalctl -b -u \
                 raise-came-up. If all is well here, say: {CAME_UP}.sh done"
            )
        } else {
            "this start does not have the words of the last installation. If it is the one after a restart, that one \
             did not come up, and install.sh tries once more"
                .into()
        });
    }
    notes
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

/// Whether the second Linux has the memory for as many machines as there are now. This does not keep `raise arm` from
/// loading it: with too little some of them may still go on, and without it none.
pub fn too_many() -> Vec<String> {
    script(SIZE)
}

/// Whether what is written after a crash has room on the kept disk, which `raise arm` sees to itself. Without that disk
/// there is another reason.
pub fn no_room() -> Vec<String> {
    if is_kept() { spare::lacks(Path::new(spare::FILE)) } else { Vec::new() }
}

/// Whether this start has nothing set aside for a second Linux, which is always one of the reasons too.
pub fn has_no_place() -> bool {
    place().is_ok_and(|place| place.trim() == "0")
}

/// While a second Linux is being loaded the kernel does not say it, and that takes a second or two.
fn place() -> io::Result<String> {
    for _ in 0..100 {
        match fs::read_to_string(PLACE) {
            Err(error) if error.kind() == io::ErrorKind::ResourceBusy => thread::sleep(Duration::from_millis(100)),
            read => return read,
        }
    }
    fs::read_to_string(PLACE)
}

fn too_small(place: &str, areas: &str) -> Option<String> {
    let has = place.trim().parse::<u64>().unwrap_or(0) >> 20;
    let asked = areas.lines().find_map(|line| line.strip_prefix("SECOND_MIB=")?.parse::<u64>().ok());
    match asked {
        Some(asked) if has >= asked => None,
        Some(asked) if has == 0 => Some(format!(
            "this start found no single free piece of {asked} MiB in the memory for the second Linux: restart this server"
        )),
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

/// Whether /keep is the kept disk and not a folder or ordinary memory.
pub fn is_kept() -> bool {
    fs::read_to_string("/proc/self/mounts").is_ok_and(|mounts| kept(&mounts))
}

fn kept(mounts: &str) -> bool {
    mounts.lines().any(|line| {
        let mut words = line.split(' ');
        words.next().is_some_and(|device| device.starts_with("/dev/pmem"))
            && words.next() == Some(KEEP)
            && words.next() == Some("ext4")
    })
}

fn script(check: &str) -> Vec<String> {
    run("bash", &[check, "check"], &format!("{check} check"))
}

fn run(program: &str, words: &[&str], name: &str) -> Vec<String> {
    match bounded(program, words).output() {
        Ok(output) if output.status.success() => Vec::new(),
        Ok(output) => said(name, &output.stdout, &ended(output.status)),
        Err(error) => vec![format!("{name}: {error}")],
    }
}

/// A program that has to answer. One that hangs must not keep everybody waiting who asks about this server.
fn bounded(program: &str, words: &[&str]) -> Command {
    let mut command = Command::new("timeout");
    command.args(["--kill-after=2", PATIENCE, program]).args(words);
    command
}

fn ended(status: ExitStatus) -> String {
    match status.code() {
        // What `timeout` says when it had to end it, with its first signal or with the second one.
        Some(124 | 137) => format!("no answer in {PATIENCE} s"),
        Some(127) => "it is not there".into(),
        _ => status.to_string(),
    }
}

/// A check that fails without a reason is a reason too.
fn said(check: &str, output: &[u8], status: &str) -> Vec<String> {
    let output = String::from_utf8_lossy(output);
    let reasons: Vec<String> =
        output.lines().filter_map(|line| line.strip_prefix("NOT PROTECTED: ")).map(str::to_owned).collect();
    if reasons.is_empty() { vec![format!("{check} failed: {status}")] } else { reasons }
}

#[cfg(test)]
mod tests {
    use std::os::unix::process::ExitStatusExt;

    use super::*;

    #[test]
    fn machines_that_do_not_fit_are_said_with_both_numbers() {
        let short = |left: u64, may_take: u64| Region { left, may_take }.short();
        assert_eq!(short(976 << 20, 976 << 20), None);
        let said = short(976 << 20, (976 << 20) + 4096).expect("one page too many");
        assert!(said.contains("may still take 977 MiB of the kept region, and 976 MiB are left"), "{said}");
    }

    #[test]
    fn a_small_place_is_named_with_both_sizes() {
        assert_eq!(too_small("536870912\n", "KEEP_ID=1\nSECOND_MIB=512\n"), None);
        let reason = too_small("268435456\n", "SECOND_MIB=512\n").expect("too small");
        assert!(reason.contains("256 MiB") && reason.contains("512 MiB"), "{reason}");
        let reason = too_small("0\n", "SECOND_MIB=512\n").expect("no place");
        assert!(reason.contains("no single free piece of 512 MiB"), "{reason}");
        assert!(too_small("536870912\n", "KEEP_ID=1\n").is_some());
        assert!(too_small("", "SECOND_MIB=512\n").is_some());
    }

    #[test]
    fn a_system_that_would_not_come_back_is_named() {
        assert_eq!(cannot(true, b"", "exit status: 0"), [] as [&str; 0]);
        assert_eq!(cannot(false, b"raise-next: md0 is a raid0\n", "exit status: 1"), ["raise-next: md0 is a raid0"]);
        assert_eq!(cannot(false, b"", "exit status: 2"), ["raise-next: exit status: 2"]);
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
    fn a_monitor_without_its_socket_is_found() -> io::Result<()> {
        let folder = std::env::temp_dir().join(format!("raise-unheard-{}", std::process::id()));
        let process = |number: &str, name: &str, socket: &str| {
            let process = folder.join(number);
            fs::create_dir_all(&process)?;
            fs::write(process.join("comm"), format!("{name}\n"))?;
            let socket = folder.join(socket);
            fs::write(process.join("cmdline"), format!("/usr/local/bin/{name}\0--orders\0{}\0", socket.display()))
        };
        process("12", MONITOR, "there.sock")?;
        process("13", MONITOR, "gone.sock")?;
        process("14", "virtax-worker", "gone.sock")?;
        process("self", MONITOR, "gone.sock")?;
        fs::create_dir(folder.join("15"))?;
        fs::write(folder.join("there.sock"), [])?;
        assert_eq!(unheard(&folder), Ok(vec![13]));
        assert!(unheard(&folder.join("16")).is_err());
        fs::remove_dir_all(&folder)
    }

    #[test]
    fn no_failure_without_a_reason() {
        assert_eq!(said("x.sh", b"NOT PROTECTED: a\nmore\nNOT PROTECTED: b\n", "1"), ["a", "b"]);
        assert_eq!(said("x.sh", b"", "exit status: 127"), ["x.sh failed: exit status: 127"]);
        assert_eq!(script("/nowhere/x.sh").len(), 1);
        assert_eq!(run("/nowhere/x", &[], "x"), ["x failed: it is not there"]);
        assert_eq!(ended(ExitStatus::from_raw(124 << 8)), "no answer in 20 s");
    }
}
