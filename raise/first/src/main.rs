//! The first program of the second Linux. It wakes in memory of a server whose own Linux just died, and decides
//! whether that server's machines may go on. If anybody else could still write into their memory they may not: then
//! the reason is kept and the server starts again in the old way.

mod sys;

use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

use raise_first::order::Order;
use raise_first::{devices, disks, processor, still, watchdogs};
use serde::Serialize;

/// What the loader puts beside this program: the cards; the kept disk's place, size and id; the drivers of the
/// watchdogs; and how KVM was set and what it offered.
const CARDS: &str = "/raise/cards";
const KEEP: &str = "/raise/keep";
const WATCHDOGS: &str = "/raise/watchdogs";
const KVM: &str = "/raise/kvm";
/// The image's kernel modules. Beside them is a list for each driver, with what it needs, in the order of loading.
const MODULES: &str = "/modules";
/// Whether a driver takes a card as soon as it loads.
const TAKE_CARDS: &str = "/sys/bus/pci/drivers_autoprobe";
/// What goes on with the machines. It runs only after every check here has passed.
const NEXT: &str = "/next";
/// Where that program mounts the server's own system, if it wants it to start.
const REAL: &str = "/real";
/// One line for each time a second Linux woke up.
const WAKES: &str = "/keep/raise/wakes.jsonl";

/// Set only in the controls of tests/rounds/still.sh.
const ANYWAY: bool = cfg!(feature = "control-go-on-anyway");
const LEAVE_CARDS: bool = cfg!(feature = "control-leave-cards");

#[derive(Debug, Default, Serialize)]
struct Wake {
    /// The boot id of the Linux that died.
    boot: String,
    utc: u64,
    /// Milliseconds from the stop of the processors to the check of it.
    after_ms: Option<u64>,
    processors: Option<usize>,
    cards: Vec<String>,
    /// What this Linux' KVM offers to machines and the dead one's did not, and the other way round.
    differences: Vec<String>,
    went_on: bool,
    /// Why the machines may not go on; empty when they may.
    reasons: Vec<String>,
}

fn main() {
    if std::process::id() != 1 {
        eprintln!("raise-first: this is the first program of the second Linux and does nothing else");
        std::process::exit(2);
    }
    let mut wake = Wake::default();
    let begun = begin(&mut wake);
    let wound = take_watchdogs();
    let kept = keep_disk();
    let same = same_processor(&mut wake);
    // Without the kept disk or the boot id nothing is known about disks, and the reason for that is there already.
    let leave = if kept.is_ok() && !wake.boot.is_empty() {
        disks::give_leave(Path::new(disks::KEPT), Path::new(disks::LEAVE), &wake.boot).map(drop)
    } else {
        Ok(())
    };
    wake.reasons.extend([begun, wound, kept.clone(), same, leave].into_iter().filter_map(Result::err));
    wake.utc = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |since| since.as_secs());
    wake.went_on = wake.reasons.is_empty() || ANYWAY;
    for reason in &wake.reasons {
        say(&format!("NOT GOING ON: {reason}"));
    }
    if kept.is_ok()
        && let Err(error) = write_down(&wake)
    {
        say(&format!("{WAKES}: {error}"));
    }
    if wake.went_on {
        if ANYWAY {
            say("CONTROL BUILD: the check is taken out, it goes on whatever was found");
        }
        go_on(&wake);
    } else {
        say("no machine is started; the server starts again in the old way");
    }
    sys::restart()
}

/// Every check that needs nothing but memory and the bus, the most urgent one first.
fn begin(wake: &mut Wake) -> Result<(), String> {
    sys::own_root()?;
    for (kind, to, options) in [
        ("devtmpfs", "/dev", "mode=0755"),
        ("proc", "/proc", ""),
        ("sysfs", "/sys", ""),
        ("tmpfs", "/run", "mode=0755"),
        // With the words that systemd would use. A monitor belongs into a group before the server's own system starts:
        // systemd takes along whatever it finds in none.
        ("cgroup2", "/sys/fs/cgroup", "nsdelegate,memory_recursiveprot"),
    ] {
        fs::create_dir_all(to).map_err(|error| format!("{to}: {error}"))?;
        sys::mount(kind, to, kind, 0, options)?;
    }

    let list = read(CARDS);
    let quiet = if LEAVE_CARDS {
        say("CONTROL BUILD: the cards are left alone and write on");
        devices::Quiet::default()
    } else {
        devices::quiet(Path::new(devices::PCI), list.as_deref().unwrap_or_default())
    };
    wake.cards = quiet.said;
    wake.reasons.extend(quiet.reasons);
    wake.reasons.extend(list.err());

    let line = read("/proc/cmdline")?;
    let order = Order::read(&line)?;
    wake.boot.clone_from(&order.boot);
    let stopped = still::judge(&sys::memory(order.at, still::ROOM)?, order.number)?;
    let after = sys::time_counter().saturating_sub(stopped.asked) / u64::from(stopped.khz.max(1));
    wake.after_ms = Some(after);
    wake.processors = Some(stopped.processors);
    say(&format!(
        "all {} processors of the dead Linux stopped, {after} ms ago; processor {} had crashed",
        stopped.processors, stopped.crashed
    ));
    Ok(())
}

fn read(path: &str) -> Result<String, String> {
    fs::read_to_string(path).map_err(|error| format!("{path}: {error}"))
}

/// Loads a driver of this image and what it needs, each module with the settings that `settings` has for it.
fn load(driver: &str, settings: &str) -> Result<(), String> {
    for file in read(&format!("{MODULES}/{driver}"))?.lines() {
        let module = file.trim_end_matches(".ko").replace('-', "_");
        sys::load(&format!("{MODULES}/{file}"), &processor::options(settings, &module))?;
    }
    Ok(())
}

/// Takes over the watchdogs that the dead Linux may have left running.
fn take_watchdogs() -> Result<(), String> {
    let list = read(WATCHDOGS)?;
    list.lines().try_for_each(|driver| load(driver, ""))?;
    let (there, _) = watchdogs::drivers(Path::new(watchdogs::SYS));
    match list.lines().find(|driver| !there.contains(driver)) {
        Some(driver) => Err(format!("{driver} did not find its watchdog, which may restart the server")),
        None => Ok(()),
    }
}

/// Loads KVM as the dead Linux had it. Machines go on only when it offers them the very same processor.
fn same_processor(wake: &mut Wake) -> Result<(), String> {
    let there = read(KVM)?;
    let maker = processor::maker(&there).ok_or(format!("{KVM} names no module of KVM"))?;
    // KVM for AMD needs a module that is also the driver of a card, and no driver may give a card the bus again here.
    let take = |cards| fs::write(TAKE_CARDS, cards).map_err(|error| format!("{TAKE_CARDS}: {error}"));
    take("0")?;
    let loaded = load(maker, &there);
    take("1")?;
    loaded?;
    let mut here = processor::settings(Path::new(processor::MODULES))?;
    here.extend(processor::abilities()?);
    wake.differences = processor::differences(&there, &here.join("\n"));
    match wake.differences.len() {
        0 => Ok(()),
        count => Err(format!(
            "the processor is not the same for machines as before the crash, in {count} lines, first {}",
            wake.differences[0]
        )),
    }
}

/// Mounts the kept disk, and only the one that the loader named.
fn keep_disk() -> Result<(), String> {
    load("nd_pmem", "")?;
    let text = read(KEEP)?;
    let words: Vec<&str> = text.split_whitespace().collect();
    let [at, size, id] = words[..] else { return Err(format!("{KEEP} is not place, size and id")) };
    let about = |disk: &Path, name: &str| fs::read_to_string(disk.join(name)).unwrap_or_default().trim().to_owned();
    let disks = fs::read_dir("/sys/block").map_err(|error| format!("/sys/block: {error}"))?;
    let disk = disks
        .filter_map(|disk| Some(disk.ok()?.path()))
        .find(|disk| about(disk, "device/resource") == at)
        .ok_or(format!("there is no kept disk at {at}"))?;
    let sectors: u64 = about(&disk, "size").parse().map_err(|error| format!("{}: {error}", disk.display()))?;
    if (sectors * 512).to_string() != size {
        return Err(format!("the kept disk at {at} has {} bytes, not {size}", sectors * 512));
    }
    let device = format!("/dev/{}", disk.file_name().unwrap_or_default().to_string_lossy());
    let found = sys::ext4_id(&device)?;
    if found != id {
        return Err(format!("the file system on the kept disk is {found}, not {id}"));
    }
    fs::create_dir_all("/keep").map_err(|error| format!("/keep: {error}"))?;
    sys::mount(&device, "/keep", "ext4", libc::MS_SYNCHRONOUS, "dax=always")
}

fn write_down(wake: &Wake) -> Result<(), Box<dyn std::error::Error>> {
    fs::create_dir_all("/keep/raise")?;
    let mut line = serde_json::to_string(wake)?;
    line.push('\n');
    let mut file = OpenOptions::new().create(true).append(true).open(WAKES)?;
    file.write_all(line.as_bytes())?;
    file.sync_all()?;
    Ok(())
}

/// Everything the machines need to go on has to be done here, in this order: their network first, because a packet
/// for a machine whose way is not there yet is answered with an error, then the machines, then the usual system.
fn go_on(wake: &Wake) {
    if !Path::new(NEXT).exists() {
        say("nothing in this image goes on with the machines; the server starts again in the old way");
        return;
    }
    match Command::new(NEXT).env("RAISE_BOOT", &wake.boot).status() {
        Ok(status) if status.success() && Path::new(REAL).join("sbin/init").exists() => {
            say("the server's own system starts beside the machines");
            let error = sys::switch(REAL, &["/dev", "/proc", "/sys", "/run", "/keep"], "/sbin/init");
            say(&format!("{error}; the server starts again"));
        }
        Ok(status) => say(&format!("{NEXT} ended: {status}; the server starts again")),
        Err(error) => say(&format!("{NEXT}: {error}; the server starts again")),
    }
}

fn say(text: &str) {
    println!("raise-first: {text}");
}
