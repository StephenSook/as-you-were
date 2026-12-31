//! What has to be so on this server besides the load itself. The installer sets it, and anybody can change it later.

use std::collections::BTreeMap;
use std::fs::{self, File, TryLockError};
use std::io::{self, Write};
use std::path::Path;
use std::process::{Command, ExitStatus, Output};
use std::thread;
use std::time::Duration;

use serde::Deserialize;

use raise_first::keeps::{self, Keeps};
use raise_first::spare;
use raise_state::device;
use serde::Serialize;

use crate::release::{self, Release};
use crate::{gap, pace};

/// The installer's own checks, where it puts them. Each prints a line per reason and ends with 0 when there is none.
/// All but the first ask systemd.
/// Then their last line is the word that LOOKED names for them: a script that is empty or cut off ends with 0 too.
const LOOKED: &str = "RAISE_LOOKED";
const WORD: &str = "looked at all of it";
const START: &str = "/usr/lib/raise/came-up.sh";
const DUMPS: &str = "/usr/lib/raise/dumps.sh";
const KEPT: &str = "/usr/lib/raise/kept.sh";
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
/// Stands there before the number of a process, in the place of a machine's name, which never has a space.
const MONITOR: &str = "monitor ";
/// Whether the kernel runs other parts' work after a crash before it starts the second Linux.
const LATE: &str = "/sys/module/kernel/parameters/crash_kexec_post_notifiers";
/// Whether KVM can encrypt machines, which needs a processor beside the main one that the second Linux does not start.
const ENCRYPTED: &str = "/sys/module/kvm_amd/parameters/sev";
/// The clocks that Linux would go by.
const CLOCKS: &str = "/sys/devices/system/clocksource/clocksource0/available_clocksource";
/// The channels of old-style DMA that somebody uses, a line each. The kernel itself has the one that joins the two chips.
const CHANNELS: &str = "/proc/dma";
const JOINS: &str = "4: cascade";

/// Makes a watchdog's driver ready for a restart that hangs, in a Linux that woke after a crash.
const WATCHDOG: &str = "/usr/lib/raise/watchdog.sh";
/// The machines whose processors a crash would write down, a line each.
const WRITTEN: &str = "/sys/module/virtax_host/parameters/crash_kept";
/// All that are kept, a folder with an order for each, and the files of those that stay down after a crash with the reason.
const MACHINES: &str = "/keep/machines";
const ORDER: &str = "order";
const DOWN: &str = "/keep/worker";

/// How many bytes the kernel has set aside for the second Linux, and how many MiB the installer asked for.
const PLACE: &str = "/sys/kernel/kexec_crash_size";
const AREAS: &str = "/var/lib/raise/areas";
/// The kernel's switches for its own errors, set by the installer in /etc/sysctl.d/90-raise.conf.
const SWITCHES: &str = "/proc/sys/kernel";

/// Where the second Linux finds what was written down for it, and writes down what it did.
const KEEP: &str = "/keep";
/// What ext4 says of each file system, a folder with the name of its drive.
const EXT4: &str = "/sys/fs/ext4";
/// The installer's words for the kernel, and the last ones with which a start came up (raise/install/came-up.sh).
const LINE: &str = "/usr/lib/raise/line";
const CAME_UP: &str = "/usr/lib/raise/came-up";
/// Of raise/install/arm.sh.
pub const LOCK: &str = "/run/raise/arm.lock";
const MAKING: &str = "/run/raise/making";
const EARLY: &str = "/run/raise/early";
/// Loads a second Linux again when there is none.
pub const WATCH: &str = "/run/systemd/generator/raise-watch.timer";
/// Where the installer puts that unit, from where raise/install/generator.sh hangs it in.
const TIMER: &str = "/usr/lib/raise/units/raise-watch.timer";
/// Hangs all our units in at each start, and at each `systemctl daemon-reload`. kept.sh says so when it is gone.
const GENERATOR: &str = "/usr/lib/systemd/system-generators/raise";
/// When its last look began or was over, in milliseconds since this Linux started, and how old that may be.
const WATCHED: &str = "/run/raise/watched";
const UNWATCHED: u64 = 10 * 60_000;
/// When the first look began since the last one that came to its end. It is there only as long as none has.
const LOOKING: &str = "/run/raise/looking";
/// Set for what a look starts itself: it is one of those that come to their end, or nobody hears what it says.
pub const IN_A_LOOK: &str = "RAISE_IN_A_LOOK";
/// How many seconds another program may take to say whether its part is right. None of them has much to do. One that runs
/// behind everything else on this server gets more.
const PATIENCE: u32 = 20;
const SLOW_PATIENCE: u32 = 60;
const WHY: &str = "journalctl -b -u raise-keep.service -u keep.mount";
/// Why raise/install/keep.sh did not mount the kept disk, and what a person can do. Ordinary memory is there then.
const REFUSED: &str = "/run/raise/refused";

/// Whether the server's own system runs. Before it does, in a Linux that woke after a crash, nobody can ask systemd.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum System {
    Runs,
    Comes,
}

/// What of this server has to live on. Nothing is loaded when nobody can tell: the wrong half would be kept.
pub fn keeps(system: System) -> Result<Keeps, String> {
    if system == System::Comes {
        // The first program goes by what the dead Linux was protected for.
        return Keeps::read(&std::env::var(keeps::VARIABLE).map_err(|error| format!("{}: {error}", keeps::VARIABLE))?);
    }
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
    last_look(Path::new("/"), gap::now()).filter(|_| making().is_none())
}

fn last_look(root: &Path, now: u64) -> Option<String> {
    let at = |file: &str| root.join(file.trim_start_matches('/'));
    let watched = fs::read_to_string(at(WATCHED)).ok().and_then(|text| text.trim().parse().ok());
    let ago = now.saturating_sub(watched.unwrap_or(0));
    // A server that the installer did not make has no such timer, and whoever loads something there looks after it. One
    // that it made has lost the timer when systemd does not have it, but only once something is set aside: the first
    // start after the installation brings both.
    let lost = || at(TIMER).exists() && !fs::read_to_string(at(PLACE)).is_ok_and(|place| place.trim() == "0");
    (ago > UNWATCHED && (at(WATCH).exists() || lost())).then(|| {
        let last = watched.map_or("not once since the start".into(), |_| format!("not for {} minutes", ago / 60_000));
        let way_out = if at(GENERATOR).exists() {
            "systemctl daemon-reload && systemctl restart raise-watch.timer"
        } else {
            "call install.sh once more"
        };
        format!("nobody looks any more whether a second Linux waits, {last}: {way_out}")
    })
}

/// A look of raise-watch begins: somebody looks again, and what comes later can take minutes.
pub fn look_begins() {
    begins(Path::new("/"), gap::now()).unwrap_or_else(|error| println!("{WATCHED} or {LOOKING}: {error}"));
}

/// This look has come to its end.
pub fn look_ends() {
    ends(Path::new("/"), gap::now()).unwrap_or_else(|error| println!("{WATCHED} or {LOOKING}: {error}"));
}

/// Why nobody would notice although a look begins each minute: every one is cut off before it can say anything. systemd
/// ends a look after ten minutes at the latest (raise/install/raise-watch.service), so one that hangs is no other case.
pub fn never_ends() -> Option<String> {
    std::env::var_os(IN_A_LOOK).map_or_else(|| none_ends(Path::new("/"), gap::now()), |_| None)
}

fn begins(root: &Path, now: u64) -> io::Result<()> {
    let at = |file: &str| root.join(file.trim_start_matches('/'));
    let text = format!("{now}\n");
    fs::write(at(WATCHED), &text)?;
    match File::options().write(true).create_new(true).open(at(LOOKING)) {
        // One before this did not come to its end.
        Err(error) if error.kind() == io::ErrorKind::AlreadyExists => Ok(()),
        file => file?.write_all(text.as_bytes()),
    }
}

fn ends(root: &Path, now: u64) -> io::Result<()> {
    let at = |file: &str| root.join(file.trim_start_matches('/'));
    fs::write(at(WATCHED), format!("{now}\n"))?;
    match fs::remove_file(at(LOOKING)) {
        Err(error) if error.kind() != io::ErrorKind::NotFound => Err(error),
        _ => Ok(()),
    }
}

fn none_ends(root: &Path, now: u64) -> Option<String> {
    let since = match fs::read_to_string(root.join(LOOKING.trim_start_matches('/'))) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return None,
        // Since the start, for all that is known.
        since => since.ok().and_then(|text| text.trim().parse().ok()).unwrap_or(0),
    };
    let ago = now.saturating_sub(since);
    (ago > UNWATCHED).then(|| {
        format!(
            "no look of raise-watch has come to its end for {} minutes, so what the last one found may not be true any \
             more: systemctl status raise-watch",
            ago / 60_000
        )
    })
}

/// Why the network would not come back after a crash: the list of it is what a server without machines has to keep.
pub fn network() -> Vec<String> {
    run(NETWORK, &["status", KNOWN], "raise-net status")
}

/// What of the network comes back later than the rest after a crash. When raise-net does not answer here, it does not in
/// `network` either, and that is a reason.
fn later() -> Vec<String> {
    let output = pace::piece(|| bounded(NETWORK, &["notes", KNOWN]).output());
    output.ok().filter(|output| output.status.success()).map_or_else(Vec::new, |output| noted(&output.stdout))
}

fn noted(output: &[u8]) -> Vec<String> {
    String::from_utf8_lossy(output).lines().filter_map(|line| line.strip_prefix("NOTE: ")).map(str::to_owned).collect()
}

/// Why this server's own system would not come back beside the machines.
fn system() -> Vec<String> {
    drives().err().unwrap_or_default()
}

/// What the second Linux has to know of the drives of this server's own system, as raise-next would write it into a new
/// image, or why it could not bring them back. A server without the program has another one in its image, which nobody can
/// ask here, or none, and then `load` refuses the image.
pub fn drives() -> Result<String, Vec<String>> {
    if !Path::new(NEXT).exists() {
        return Ok(String::new());
    }
    let output =
        pace::piece(|| bounded(NEXT, &["check"]).output()).map_err(|error| vec![format!("{NEXT}: {error}")])?;
    match cannot(output.status.success(), &output.stdout, &ended(output.status)) {
        reasons if reasons.is_empty() => Ok(String::from_utf8_lossy(&output.stdout).into_owned()),
        reasons => Err(reasons),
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

/// The machines that run here and that a crash would end though this server itself is protected, and why.
pub type Without = BTreeMap<String, String>;
/// The monitors that do not say which machine they have, by their processes, and why. Some of them have none.
pub type Silent = BTreeMap<u32, String>;

pub fn unprotected() -> Result<(Without, Silent), String> {
    told(&ask("unprotected")?)
}

fn told(said: &str) -> Result<(Without, Silent), String> {
    let (mut without, mut silent) = (Without::new(), Silent::new());
    for line in said.lines() {
        let (who, why) = line.split_once('\t').ok_or_else(|| format!("raise-next says {line}"))?;
        match who.strip_prefix(MONITOR) {
            None => drop(without.insert(who.into(), why.into())),
            Some(process) => {
                let process = process.parse().map_err(|_| format!("raise-next says {line}"))?;
                silent.insert(process, why.into());
            }
        }
    }
    Ok((without, silent))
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

/// `network_too` says whether the second Linux that is loaded puts back the network of machines, so that its list
/// counts.
pub fn reasons(keeps: Keeps, network_too: bool, when: System) -> Vec<String> {
    let mut reasons: Vec<String> = checks(keeps, network_too, when).into_iter().flat_map(|check| check()).collect();
    reasons.extend(at_once(keeps));
    reasons.extend(made_together(keeps));
    reasons
}

/// What other programs find, each by itself. What systemd or one of its services has to answer is left out before they
/// run: `raise loaded` asks for it as soon as they do.
pub fn checks(keeps: Keeps, network_too: bool, when: System) -> Vec<fn() -> Vec<String>> {
    let mut all: Vec<fn() -> Vec<String>> = vec![|| script(START)];
    if when == System::Runs {
        all.extend([(|| script(DUMPS)) as fn() -> Vec<String>, || script(KEPT)]);
    }
    if keeps == Keeps::Machines {
        all.extend([(|| script(PROCESSOR)) as fn() -> Vec<String>, || script(INTERRUPTS)]);
    }
    if when == System::Runs && (network_too || keeps == Keeps::Connections) {
        all.push(network);
    }
    all.push(system);
    all
}

/// Those that the hashes of all programs tell.
pub fn made_together(keeps: Keeps) -> Vec<String> {
    let release = match Release::open() {
        Ok(release) => release,
        Err(error) => return vec![error],
    };
    let mut reasons: Vec<String> = release.iter().flat_map(|release| release.strangers(keeps)).collect();
    reasons.extend(release::running(Path::new("/proc"), release.as_ref()));
    reasons
}

/// Those of the reasons that take no other program and no hash to find.
pub fn at_once(keeps: Keeps) -> Vec<String> {
    let mut reasons: Vec<String> =
        if keeps == Keeps::Machines { encrypts(Path::new(ENCRYPTED)) } else { None }.into_iter().collect();
    reasons.extend(set());
    reasons.extend(channels());
    if keeps == Keeps::Machines {
        reasons.extend(counts(Path::new(CLOCKS)));
    }
    reasons
}

/// Linux holds the time counters of the processors against another clock while it runs, and takes them off this list when
/// they do not agree. How long a machine stood goes by them, and whether a processor stopped too late. In the first second
/// of a start the counter has another name (arch/x86/kernel/tsc.c).
fn counts(clocks: &Path) -> Option<String> {
    match fs::read_to_string(clocks) {
        Ok(list) if list.split_whitespace().any(|clock| matches!(clock, "tsc" | "tsc-early")) => None,
        Ok(_) => Some(
            "Linux does not trust the time counters of the processors here, and machines go on by them after a crash: \
             journalctl -k -g tsc says why"
                .into(),
        ),
        Err(error) => Some(format!("{}: {error}", clocks.display())),
    }
}

fn encrypts(file: &Path) -> Option<String> {
    match fs::read_to_string(file) {
        Ok(text) if matches!(text.trim(), "N" | "0") => None,
        Ok(_) => Some("KVM can encrypt machines here, and after a crash it could not: load kvm_amd with sev=0".into()),
        // Only kvm_amd has it, so a server without the file is fine.
        Err(error) if error.kind() == io::ErrorKind::NotFound => None,
        Err(error) => Some(format!("whether KVM can encrypt machines here is not known: {}: {error}", file.display())),
    }
}

/// Whether the kept disk is there, the place for the second Linux too, and the kernel's switches are right.
fn set() -> Vec<String> {
    let mut reasons = Vec::new();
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
    reasons
}

fn channels() -> Vec<String> {
    match fs::read_to_string(CHANNELS) {
        Ok(channels) => old_style(&channels),
        // This kernel has no such DMA.
        Err(error) if error.kind() == io::ErrorKind::NotFound => Vec::new(),
        Err(error) => vec![format!("{CHANNELS}: {error}")],
    }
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
    notes.extend(later());
    notes
}

/// How many machines are kept here and how many of them a crash would write down. A monitor asks for that again and again
/// while its machine runs, so just after a start it can be missing for a moment.
pub fn written_down() -> Result<(usize, usize), String> {
    let written = fs::read_to_string(WRITTEN).map_err(|error| format!("{WRITTEN}: {error}"))?;
    let kept = up(Path::new(MACHINES), Path::new(DOWN)).map_err(|error| format!("{MACHINES}: {error}"))?;
    Ok((kept, written.lines().count()))
}

/// Why a crash would write down none of the machines that are kept here. The whole look and the quiet one of raise-watch both
/// ask this: what only one of them knows, the other calls right for up to a day.
pub fn unwritten() -> Option<String> {
    none_of(written_down())
}

fn none_of(kept_and_written: Result<(usize, usize), String>) -> Option<String> {
    match kept_and_written {
        Ok((kept, 0)) if kept > 0 => {
            Some(format!("{kept} machines run, and nothing would write their processors down in a crash"))
        }
        Ok(_) => None,
        Err(reason) => Some(reason),
    }
}

fn up(machines: &Path, down: &Path) -> io::Result<usize> {
    #[derive(Deserialize)]
    struct Down {
        why: Option<String>,
    }
    let folders = match fs::read_dir(machines) {
        // The first machine makes it.
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(0),
        folders => folders?,
    };
    let is_down = |name: &str| {
        let file = fs::read(down.join(format!("{name}.json"))).ok();
        file.and_then(|file| serde_json::from_slice::<Down>(&file).ok()).is_some_and(|down| down.why.is_some())
    };
    let mut count = 0;
    for folder in folders {
        let folder = folder?;
        let (name, at) = (folder.file_name(), folder.path());
        let name = name.to_string_lossy();
        // One that begins with a dot is no machine (docs/KEPT.md).
        let is_machine = !name.starts_with('.') && at.is_dir() && at.join(ORDER).try_exists()?;
        count += usize::from(is_machine && !is_down(&name));
    }
    Ok(count)
}

/// Before the server's own system starts nobody has set these yet. It sets them again, from the installer's file.
pub fn switch_on() -> Vec<String> {
    // One that came only after the next second Linux is loaded would be unknown to that.
    // ignored: a server without a watchdog says so later.
    let _ = Command::new("bash").arg(WATCHDOG).output();
    let set = |name: &&str| {
        let path = format!("{SWITCHES}/{name}");
        match fs::write(&path, "1") {
            // A server without the counter that sees a processor hang has no such switch.
            Err(error) if error.kind() != io::ErrorKind::NotFound => Some(format!("{path}: {error}")),
            _ => None,
        }
    };
    ["panic_on_oops", "hardlockup_panic"].iter().filter_map(set).collect()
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
    fs::read_to_string("/proc/self/mounts").is_ok_and(|mounts| kept(&mounts).is_some())
}

/// The name of the kept disk, and the words that it is mounted with.
fn kept(mounts: &str) -> Option<(&str, &str)> {
    mounts.lines().find_map(|line| {
        let mut words = line.split(' ');
        let device = words.next()?.strip_prefix("/dev/").filter(|device| device.starts_with("pmem"))?;
        (words.next() == Some(KEEP) && words.next() == Some("ext4")).then_some((device, words.next()?))
    })
}

/// Whether the kept disk still takes what is written, and whether its file system found an error in itself. Neither keeps
/// `raise arm` from loading a second Linux: some machines may still go on, and without it none. Without that disk there is
/// another reason.
pub fn worn() -> Vec<String> {
    let Ok(mounts) = fs::read_to_string("/proc/self/mounts") else { return Vec::new() };
    kept(&mounts).map_or_else(Vec::new, |(device, words)| wrong(Path::new(EXT4), device, words))
}

fn wrong(ext4: &Path, device: &str, words: &str) -> Vec<String> {
    let again = "restart this server, which looks at all of it";
    let mut reasons = Vec::new();
    // ext4 closes itself after some errors, and only these words say so (fs/ext4/super.c, _ext4_show_options).
    if let Some(word) = words.split(',').find(|word| matches!(*word, "ro" | "emergency_ro" | "shutdown")) {
        reasons.push(format!(
            "{KEEP} takes nothing new any more ({word}), so a crash would find old things there: {again}"
        ));
    }
    let file = ext4.join(device).join("errors_count");
    match fs::read_to_string(&file) {
        Ok(count) if count.trim() == "0" => {}
        Ok(count) => reasons.push(format!("ext4 has found {} errors in {KEEP}: {again}", count.trim())),
        Err(error) => {
            reasons.push(format!("whether {KEEP} is in order is not known: {}: {error}", file.display()));
        }
    }
    reasons
}

fn script(check: &str) -> Vec<String> {
    let name = format!("{check} check");
    match pace::piece(|| bounded("bash", &[check, "check"]).env(LOOKED, WORD).output()) {
        Ok(output) if output.status.success() && !to_its_end(&output.stdout) => {
            vec![format!("{name} did not come to its end, so the file is not whole: call install.sh once more")]
        }
        done => judged(&name, done),
    }
}

fn to_its_end(output: &[u8]) -> bool {
    String::from_utf8_lossy(output).lines().last() == Some(WORD)
}

fn run(program: &str, words: &[&str], name: &str) -> Vec<String> {
    judged(name, pace::piece(|| bounded(program, words).output()))
}

fn judged(name: &str, done: io::Result<Output>) -> Vec<String> {
    match done {
        Ok(output) if output.status.success() => Vec::new(),
        Ok(output) => said(name, &output.stdout, &ended(output.status)),
        Err(error) => vec![format!("{name}: {error}")],
    }
}

/// A program that has to answer. One that hangs must not keep everybody waiting who asks about this server.
fn bounded(program: &str, words: &[&str]) -> Command {
    let mut command = Command::new("timeout");
    command.args(["--kill-after=2", &patience().to_string(), program]).args(words);
    command
}

fn patience() -> u32 {
    if pace::is_slow() { SLOW_PATIENCE } else { PATIENCE }
}

fn ended(status: ExitStatus) -> String {
    match status.code() {
        // What `timeout` says when it had to end it, with its first signal or with the second one.
        Some(124 | 137) => format!("no answer in {} s", patience()),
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
    fn only_a_note_of_the_network_is_a_note() {
        let output = b"NOTE: 192.0.2.7 waits\nLEFT OUT: tap7\nNOT PROTECTED: a reason\n";
        assert_eq!(noted(output), ["192.0.2.7 waits"]);
        // And it is no reason, whatever else fails.
        assert_eq!(said("raise-net status", output, "exit status: 1"), ["a reason"]);
    }

    #[test]
    fn machines_that_do_not_fit_are_said_with_both_numbers() {
        let short = |left: u64, may_take: u64| Region { left, may_take }.short();
        assert_eq!(short(976 << 20, 976 << 20), None);
        let said = short(976 << 20, (976 << 20) + 4096).expect("one page too many");
        assert!(said.contains("may still take 977 MiB of the kept region, and 976 MiB are left"), "{said}");
    }

    #[test]
    fn a_machine_that_ended_or_stays_down_is_none_that_a_crash_has_to_write_down() {
        let folder = std::env::temp_dir().join(format!("raise-up-{}", std::process::id()));
        let (machines, down) = (folder.join("machines"), folder.join("worker"));
        assert_eq!(up(&machines, &down).ok(), Some(0));
        fs::create_dir_all(&down).expect("a folder");
        for name in ["runs", "came-back", "stays-down", "ended", ".gone"] {
            fs::create_dir_all(machines.join(name)).expect("a folder");
            if name != "ended" {
                fs::write(machines.join(name).join(ORDER), "").expect("a file");
            }
        }
        fs::write(down.join("came-back.json"), "{\"machine\":\"came-back\",\"why\":null}").expect("a file");
        fs::write(down.join("stays-down.json"), "{\"machine\":\"stays-down\",\"why\":\"so\"}").expect("a file");
        fs::write(machines.join("note"), "").expect("a file");
        assert_eq!(up(&machines, &down).ok(), Some(2));
        // Nobody can look whether this one has an order: a link that leads to itself.
        fs::create_dir(machines.join("unread")).expect("a folder");
        std::os::unix::fs::symlink(ORDER, machines.join("unread").join(ORDER)).expect("a link");
        assert!(up(&machines, &down).is_err());
        fs::remove_dir_all(folder).expect("removed");
    }

    #[test]
    fn only_a_crash_that_writes_down_no_machine_at_all_is_a_reason() {
        // One that has just begun can be missing for a moment, so some of them are no reason.
        for fine in [(0, 0), (1, 1), (3, 2), (0, 1)] {
            assert_eq!(none_of(Ok(fine)), None, "{fine:?}");
        }
        assert!(none_of(Ok((2, 0))).is_some_and(|why| why.starts_with("2 machines run, and nothing would write")));
        assert_eq!(none_of(Err("no list".into())).as_deref(), Some("no list"));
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
    fn looks_that_never_come_to_their_end_are_missed_too() {
        let root = std::env::temp_dir().join(format!("raise-looking-{}", std::process::id()));
        fs::create_dir_all(root.join("run/raise")).expect("a folder");
        let missed = |now| none_ends(&root, now);
        assert_eq!(missed(9 * UNWATCHED), None, "none has begun");
        // systemd ends each of these, and the next one begins.
        for at in [1000, 1000 + UNWATCHED / 2, 1000 + UNWATCHED] {
            begins(&root, at).expect("written");
            assert_eq!(missed(at), None, "{at}");
        }
        let why = missed(1001 + UNWATCHED).expect("none came to its end");
        assert!(why.contains("no look of raise-watch has come to its end for 10 minutes"), "{why}");
        // One that does takes that back. After it a pause of the timer is no look that was cut off.
        ends(&root, 2 * UNWATCHED).expect("written");
        assert_eq!(missed(9 * UNWATCHED), None);
        assert_eq!(last_look(&root, 3 * UNWATCHED), None);
        begins(&root, 9 * UNWATCHED).expect("written");
        assert_eq!(missed(9 * UNWATCHED + 1), None);
        // Nobody knows since when.
        fs::write(root.join("run/raise/looking"), "").expect("written");
        assert!(missed(9 * UNWATCHED + 1).is_some());
        fs::remove_dir_all(&root).expect("removed");
    }

    #[test]
    fn a_timer_that_systemd_has_lost_is_missed() {
        let root = std::env::temp_dir().join(format!("raise-unwatched-{}", std::process::id()));
        let put = |file: &str, text: &str| {
            let file = root.join(file.trim_start_matches('/'));
            fs::create_dir_all(file.parent().expect("a folder")).expect("a folder");
            fs::write(file, text).expect("a file");
        };
        let now = 2 * UNWATCHED;
        let last = |now| last_look(&root, now);
        // Nothing here is the installer's.
        put(PLACE, "1073741824\n");
        assert_eq!(last(now), None);
        // Its unit is there, and systemd does not have it: what hangs it in is gone.
        put(TIMER, "[Timer]\n");
        assert!(last(now).expect("nobody looks").ends_with("not once since the start: call install.sh once more"));
        put(GENERATOR, "#!/bin/sh\n");
        assert!(last(now).expect("nobody looks").contains("not once since the start: systemctl daemon-reload"));
        put(WATCHED, &format!("{UNWATCHED}\n"));
        assert_eq!(last(now), None);
        assert!(last(now + 1).expect("nobody looks").contains("not for 10 minutes"));
        // Before the restart that the installer asks for there is no such timer yet, and nothing is set aside.
        put(PLACE, "0\n");
        assert_eq!(last(now + 1), None);
        // One that systemd has counts as before.
        put(WATCH, "[Timer]\n");
        assert!(last(now + 1).is_some());
        fs::remove_dir_all(&root).expect("removed");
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
    fn a_switch_of_kvm_that_does_not_read_is_not_taken_for_off() {
        let file = std::env::temp_dir().join(format!("raise-arm-sev-{}", std::process::id()));
        assert_eq!(encrypts(&file), None, "only kvm_amd has it");
        for (says, fine) in [("N\n", true), ("0\n", true), ("Y\n", false), ("1\n", false), ("", false)] {
            fs::write(&file, says).expect("written");
            assert_eq!(encrypts(&file).is_none(), fine, "{says:?}");
        }
        fs::remove_file(&file).expect("removed");
        fs::create_dir(&file).expect("a folder");
        let unread = encrypts(&file);
        fs::remove_dir(&file).expect("removed");
        assert!(unread.as_ref().is_some_and(|why| why.contains("is not known")), "{unread:?}");
    }

    #[test]
    fn time_counters_that_linux_gave_up_are_a_reason() {
        let file = std::env::temp_dir().join(format!("raise-arm-clocks-{}", std::process::id()));
        assert!(counts(&file).is_some(), "a list that is not there");
        for (list, fine) in [
            ("tsc hpet acpi_pm \n", true),
            ("kvm-clock tsc acpi_pm \n", true),
            ("hpet tsc-early acpi_pm \n", true),
            ("hpet acpi_pm \n", false),
            ("hyperv_clocksource_tsc_page acpi_pm \n", false),
            ("\n", false),
        ] {
            fs::write(&file, list).expect("written");
            assert_eq!(counts(&file).is_none(), fine, "{list:?}");
        }
        fs::remove_file(&file).expect("removed");
    }

    #[test]
    fn only_a_kept_disk_counts() {
        let words = "rw,sync,dax=always";
        let mounts = format!("/dev/vda1 / ext4 rw 0 0\n/dev/pmem0 /keep ext4 {words} 0 0\n");
        assert_eq!(kept(&mounts), Some(("pmem0", words)));
        let others = "/dev/vda1 / ext4 rw 0 0\n/dev/pmem0 /keep2 ext4 rw 0 0\n/dev/vda2 /keep ext4 rw 0 0\n";
        assert_eq!(kept(others), None);
        assert_eq!(kept(""), None);
    }

    #[test]
    fn a_kept_disk_that_is_not_in_order_is_a_reason() {
        let ext4 = std::env::temp_dir().join(format!("raise-arm-ext4-{}", std::process::id()));
        fs::create_dir_all(ext4.join("pmem0")).expect("a folder");
        let count = |count: &str| fs::write(ext4.join("pmem0/errors_count"), count).expect("written");
        count("0\n");
        let well = wrong(&ext4, "pmem0", "rw,nosuid,sync,dax=always");
        let closed = ["ro,sync", "rw,sync,emergency_ro", "rw,shutdown"].map(|words| wrong(&ext4, "pmem0", words));
        count("3\n");
        let errors = wrong(&ext4, "pmem0", "rw,sync");
        let unread = wrong(&ext4, "pmem1", "rw,sync");
        fs::remove_dir_all(&ext4).expect("removed");
        assert_eq!(well, Vec::<String>::new());
        for closed in closed {
            assert!(closed.len() == 1 && closed[0].contains("takes nothing new"), "{closed:?}");
        }
        assert!(errors.len() == 1 && errors[0].contains("found 3 errors"), "{errors:?}");
        assert!(unread.len() == 1 && unread[0].contains("is not known"), "{unread:?}");
    }

    #[test]
    fn a_monitor_that_says_nothing_is_no_machine() {
        let (without, silent) = told("web-1\tno room\nmonitor 12\tno answer\n").expect("it reads");
        assert_eq!(without, Without::from([("web-1".into(), "no room".into())]));
        assert_eq!(silent, Silent::from([(12, "no answer".into())]));
        assert_eq!(told(""), Ok((Without::new(), Silent::new())));
        assert_eq!(told("web-1"), Err("raise-next says web-1".into()));
        assert!(told("monitor x\tno answer").is_err());
    }

    #[test]
    fn a_check_that_is_not_whole_is_a_reason() {
        let file = std::env::temp_dir().join(format!("raise-check-{}.sh", std::process::id()));
        let check = file.to_str().expect("a path");
        let last = "[ -z \"${RAISE_LOOKED:-}\" ] || echo \"$RAISE_LOOKED\"\n";
        let said = |text: &str| {
            fs::write(&file, text).expect("a script");
            script(check)
        };
        assert_eq!(said(&format!("bad=0\n{last}")), [""; 0]);
        let reason =
            format!("{check} check did not come to its end, so the file is not whole: call install.sh once more");
        for text in ["", "bad=0\n", "echo all is well\n"] {
            assert_eq!(said(text), [&*reason], "{text}");
        }
        assert_eq!(said("echo 'NOT PROTECTED: a'; exit 1"), ["a"]);
        fs::remove_file(&file).expect("removed");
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
