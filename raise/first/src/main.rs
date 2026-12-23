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
use raise_first::{devices, still};
use serde::Serialize;

/// What the loader puts beside this program: the cards, and the kept disk's place, size and id.
const CARDS: &str = "/raise/cards";
const KEEP: &str = "/raise/keep";
/// The image's kernel modules, named in the order in which they load.
const MODULES: &str = "/modules/order";
/// What goes on with the machines. It runs only after every check here has passed.
const NEXT: &str = "/next";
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
    if let Err(reason) = begin(&mut wake) {
        wake.reasons.push(reason);
    }
    let kept = keep_disk();
    if let Err(reason) = &kept {
        wake.reasons.push(reason.clone());
    }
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
    for (kind, to, options) in [
        ("devtmpfs", "/dev", "mode=0755"),
        ("proc", "/proc", ""),
        ("sysfs", "/sys", ""),
        ("tmpfs", "/run", "mode=0755"),
    ] {
        fs::create_dir_all(to).map_err(|error| format!("{to}: {error}"))?;
        sys::mount(kind, to, kind, 0, options)?;
    }

    let list = fs::read_to_string(CARDS).map_err(|error| format!("{CARDS}: {error}"));
    let quiet = if LEAVE_CARDS {
        say("CONTROL BUILD: the cards are left alone and write on");
        devices::Quiet::default()
    } else {
        devices::quiet(Path::new(devices::PCI), list.as_deref().unwrap_or_default())
    };
    wake.cards = quiet.said;
    wake.reasons.extend(quiet.reasons);
    wake.reasons.extend(list.err());

    let line = fs::read_to_string("/proc/cmdline").map_err(|error| format!("/proc/cmdline: {error}"))?;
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

/// Mounts the kept disk, and only the one that the loader named.
fn keep_disk() -> Result<(), String> {
    let text = fs::read_to_string(MODULES).map_err(|error| format!("{MODULES}: {error}"))?;
    for name in text.lines() {
        sys::load(&format!("/modules/{name}"))?;
    }
    let text = fs::read_to_string(KEEP).map_err(|error| format!("{KEEP}: {error}"))?;
    let words: Vec<&str> = text.split_whitespace().collect();
    let [at, size, id] = words[..] else { return Err(format!("{KEEP} is not place, size and id")) };
    let read = |disk: &Path, name: &str| fs::read_to_string(disk.join(name)).unwrap_or_default().trim().to_owned();
    let disks = fs::read_dir("/sys/block").map_err(|error| format!("/sys/block: {error}"))?;
    let disk = disks
        .filter_map(|disk| Some(disk.ok()?.path()))
        .find(|disk| read(disk, "device/resource") == at)
        .ok_or(format!("there is no kept disk at {at}"))?;
    let sectors: u64 = read(&disk, "size").parse().map_err(|error| format!("{}: {error}", disk.display()))?;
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

fn go_on(wake: &Wake) {
    if !Path::new(NEXT).exists() {
        say("nothing in this image goes on with the machines; the server starts again in the old way");
        return;
    }
    match Command::new(NEXT).env("RAISE_BOOT", &wake.boot).status() {
        Ok(status) => say(&format!("{NEXT} ended: {status}; the server starts again")),
        Err(error) => say(&format!("{NEXT}: {error}; the server starts again")),
    }
}

fn say(text: &str) {
    println!("raise-first: {text}");
}
