//! The first program of the second Linux. It wakes in memory of a server whose own Linux just died, and decides
//! whether that server's machines may go on. If anybody else could still write into their memory they may not: then
//! the reason is kept and the server starts again in the old way.

mod sys;

use std::cell::Cell;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;
use std::process::Command;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use raise_dead::{Vmcore, words};
use raise_first::keeps::{self, Keeps};
use raise_first::last::{LAST, Last};
use raise_first::order::Order;
use raise_first::went::Went;
use raise_first::{
    apic, consoles, counted, devices, disks, hardware, host, last, limits, monitors, named, needed, order, processor,
    spare, still, watchdogs, went,
};
use serde::Serialize;

/// What the loader puts beside this program: the cards; the kept disk's place, size and id; the drivers of the
/// watchdogs; how KVM was set and what it offered; the words of virtax's own module; and where the dead kernel counts the
/// processors that ended it for a machine check.
const CARDS: &str = "/raise/cards";
const KEEP: &str = "/raise/keep";
const WATCHDOGS: &str = "/raise/watchdogs";
const KVM: &str = "/raise/kvm";
const HOST: &str = "/raise/host";
const HARDWARE: &str = "/raise/hardware";
/// And on a server without that module: where the dead kernel has what it counted at the stop.
const COUNTED: &str = "/raise/counted";
/// The image's kernel modules. Beside them is a list for each driver, with what it needs, in the order of loading.
const MODULES: &str = "/modules";
/// Whether a driver takes a card as soon as it loads.
const TAKE_CARDS: &str = "/sys/bus/pci/drivers_autoprobe";
/// Which processors run.
const ONLINE: &str = "/sys/devices/system/cpu/online";
/// What goes on with the machines. It runs only after every check here has passed.
const NEXT: &str = "/next";
/// Where that program mounts the server's own system, with everything that belongs under it. It is the only one that
/// knows how: this one never looks for the drive.
const REAL: &str = "/real";
/// Does nothing but that, for a server on which no machine goes on.
const MOUNT: &str = "/mount";
/// How long that may take before the server starts again without it, and how long the reason for it or what is still to
/// be written may take on a drive.
const PATIENCE: Duration = Duration::from_secs(10);
/// How long `NEXT` may take, and that much more for each folder in `KEPT`: it gives the network time for each machine.
const LIMIT: Duration = Duration::from_secs(180);
const EACH: Duration = Duration::from_millis(200);
const KEPT: &str = "/keep/machines";
/// What `NEXT` has done so far, a line for each step.
const STEPS: &str = "/run/raise/steps.txt";
/// Which machines run, as `NEXT` says it when it is asked, and where their monitors listen.
const LIVING: &str = "/run/raise/living";
const MONITORS: &str = "/run/virtax/vmm";
/// One line for each time a second Linux woke up.
const WAKES: &str = "/keep/raise/wakes.jsonl";

/// Said beside the reason when not every processor is known to stand still.
const ALONE: &str = "the kept disk is left alone, so the reasons are on the console only";

/// Set only in the controls of tests/rounds/still.sh.
const ANYWAY: bool = cfg!(feature = "control-go-on-anyway");
const LEAVE_CARDS: bool = cfg!(feature = "control-leave-cards");

#[derive(Debug, Default, Serialize)]
struct Wake {
    /// The boot id of the Linux that died.
    boot: String,
    utc: u64,
    /// "machines" or "connections". Empty when the image does not say it.
    keeps: &'static str,
    /// Whether all processors of the dead Linux stand still.
    #[serde(skip)]
    stopped: bool,
    /// Milliseconds from the stop of the processors to the check of it. Only virtax's module writes down when that was.
    after_ms: Option<u64>,
    processors: Option<usize>,
    /// The APIC id of the processor that sleeps until the server restarts: the one that a server starts with, when the
    /// crash was on another one. This Linux cannot use it.
    asleep: Option<u32>,
    /// What the dead Linux left in the local APIC of each processor that runs.
    interrupts: Vec<apic::Found>,
    cards: Vec<String>,
    /// Whether every card was found and can write no more.
    #[serde(skip)]
    quiet: bool,
    /// What this Linux' KVM offers to machines and the dead one's did not, and the other way round.
    differences: Vec<String>,
    /// How fast the time counter runs for the clocks of machines, in kHz.
    counter_khz: Option<u32>,
    /// What virtax's module found in the kept memory. Empty when it was not loaded, because there was a reason before.
    found: Option<host::Found>,
    went_on: bool,
    /// Why nothing says what ended the dead Linux, so that a person looks at the hardware.
    unclear: Option<String>,
    /// How long it took to look at that.
    looked_us: Option<u128>,
    /// Why the machines may not go on; empty when they may.
    reasons: Vec<String>,
}

fn main() {
    if std::process::id() != 1 {
        eprintln!("raise-first: this is the first program of the second Linux and does nothing else");
        std::process::exit(2);
    }
    sys::close();
    let mut wake = Wake::default();
    // Without that word it is judged as a server with machines, which has more to lose.
    let keeps = read(&format!("/{}", keeps::FILE)).and_then(|word| Keeps::read(&word));
    let machines = keeps != Ok(Keeps::Connections);
    wake.keeps = keeps.as_ref().map_or("", |keeps| keeps.name());
    let begun = begin(&mut wake, machines);
    let wound = take_watchdogs();
    // Mounting it writes there already, and a processor that still runs can be at work in it.
    let kept = if wake.stopped || ANYWAY { keep_disk() } else { Err(ALONE.into()) };
    if kept.is_ok() {
        // Before anything is written there: on a full disk the first file would end every machine.
        match spare::give_back(Path::new(spare::FILE)) {
            Ok(true) => say(&format!("{} MiB of the kept disk are free for what is written now", spare::BYTES >> 20)),
            Ok(false) => say(&format!("{} was not there, so what is written now has only what is left", spare::FILE)),
            Err(error) => say(&error),
        }
    }
    let same = if machines { same_processor(&mut wake) } else { Ok(()) };
    let sound = no_error_of_the_hardware(&mut wake);
    // Without the kept disk or the boot id nothing is known about disks, and the reason for that is there already.
    let leave = if machines && kept.is_ok() && !wake.boot.is_empty() {
        let give = || disks::give_leave(Path::new(disks::KEPT), Path::new(disks::LEAVE), &wake.boot);
        sys::usual(give).map(drop)
    } else {
        Ok(())
    };
    wake.reasons
        .extend([keeps.map(drop), begun, wound, kept.clone(), same, sound, leave].into_iter().filter_map(Result::err));
    if machines && wake.reasons.is_empty() {
        match machine_devices() {
            Ok(found) => wake.found = Some(found),
            Err(reason) => wake.reasons.push(reason),
        }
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
    let why = if wake.went_on {
        if ANYWAY {
            say("CONTROL BUILD: the check is taken out, it goes on whatever was found");
        }
        let why = sys::usual(|| go_on(&wake));
        say(&format!("{why}; the server starts again"));
        note(&wake, Some(&why), None, Vec::new());
        why
    } else {
        say("nothing goes on; the server starts again in the old way");
        wake.reasons.join("; ")
    };
    // Whoever gets here does not go on with machines, or no longer.
    if fs::remove_file(host::ROOM).is_ok() {
        say("the copy of the crash path's room is taken away");
    }
    match tell(&wake, &why) {
        Ok(()) => say(&format!("the reason is in {LAST}")),
        Err(error) => say(&format!("the reason is not on the server's own drive: {error}")),
    }
    // What is in /keep is there already. A drive that does not answer must not keep the server from starting again.
    if limits::within(PATIENCE, sys::sync).is_none() {
        say("some drive does not take what is still to be written");
    }
    // From here on a driver can hang. Its own load may do so as well.
    match limits::within(PATIENCE, || watchdogs::strike(|driver| load(driver, ""))) {
        Some(Ok(name)) => say(&format!("{name} ends this restart if it hangs")),
        Some(Err(error)) => say(&format!("no watchdog ends this restart if it hangs: {error}")),
        None => say("no watchdog ends this restart if it hangs: its driver does not answer"),
    }
    consoles::finish();
    sys::restart()
}

/// The loader's lists for `raise grow`: which cards there were, and what earlier ones left of the memory. A server's
/// first Linux has left nothing.
fn hand_on() -> std::io::Result<()> {
    fs::create_dir_all("/run/raise")?;
    [CARDS, "/raise/left.json"]
        .into_iter()
        .filter(|name| Path::new(name).exists())
        .try_for_each(|name| fs::copy(name, format!("/run{name}")).map(drop))
}

/// Every check that needs nothing but memory and the bus, the most urgent one first.
fn begin(wake: &mut Wake, machines: bool) -> Result<(), String> {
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
    consoles::open();
    // The first of all: until then no card and no serial port may be heard on this processor.
    end_interrupts(wake);
    // Without it nothing is taken from the machines.
    let log = named::log().unwrap_or_else(|error| {
        say(&error);
        Vec::new()
    });
    for line in named::lines(log.iter().map(String::as_str)) {
        consoles::say(&line);
    }

    let list = read(CARDS);
    let quiet = if LEAVE_CARDS {
        say("CONTROL BUILD: the cards are left alone and write on");
        devices::Quiet::default()
    } else {
        devices::quiet(Path::new(devices::PCI), list.as_deref().unwrap_or_default())
    };
    wake.quiet = !LEAVE_CARDS && list.is_ok() && quiet.reasons.is_empty();
    wake.cards = quiet.said;
    wake.reasons.extend(quiet.reasons);
    // Without it `raise grow` takes nothing, and says so.
    if let Err(error) = hand_on() {
        say(&format!("the loader's lists cannot be handed on: {error}"));
    }
    wake.reasons.extend(list.err());

    let line = read("/proc/cmdline")?;
    order::boot(&line)?.clone_into(&mut wake.boot);
    if machines {
        answered(wake, &line)?
    } else {
        counted_out(wake)?
    }
    wake.stopped = true;
    match sys::log() {
        Ok(log) => wake.asleep = still::asleep(&log),
        Err(error) => say(&format!("whether a processor stays asleep is not known: {error}")),
    }
    if let Some(apic) = wake.asleep {
        say(&format!("the processor with APIC id {apic} sleeps until the server restarts, and nothing uses it before"));
    }
    Ok(())
}

/// Ends the interrupts of the dead Linux that nobody ended. After most crashes there is none, so a server on which that
/// cannot be seen goes on all the same.
fn end_interrupts(wake: &mut Wake) {
    let online = read(ONLINE).unwrap_or_else(|error| error);
    let (found, wrong) = apic::look(&online, || load("msr", ""));
    // The first line is made of what is written down, so the one is not there without the other.
    wake.interrupts = found;
    for line in [apic::text(&wake.interrupts)].into_iter().chain(wrong) {
        say(&line);
        // From there the server's own system takes it into its journal.
        if let Err(error) = fs::write("/dev/kmsg", format!("<6>raise-first: {line}")) {
            say(&format!("/dev/kmsg: {error}"));
        }
    }
}

/// Every processor has written its answer to the stop into kept memory.
fn answered(wake: &mut Wake, line: &str) -> Result<(), String> {
    let order = Order::read(line)?;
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

/// The dead kernel itself has counted how many of its processors still have to stop.
fn counted_out(wake: &mut Wake) -> Result<(), String> {
    let places = counted::Places::read(&read(COUNTED)?, counted::NAMES)?;
    let (memory, told) = Vmcore::open()?;
    let processors = counted::judge(memory, &told, &places)?;
    wake.processors = Some(processors);
    say(&format!("all {processors} processors of the dead Linux stopped, as it counted itself"));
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
    match processor::rate() {
        Ok(rate) => wake.counter_khz = Some(rate),
        Err(error) => say(&format!("the clocks of machines may be a little wrong: {error}")),
    }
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

/// Nothing goes on after an error of the hardware that ended the dead Linux, no machine and no connection. When it is not
/// known what ended it, or that cannot be read, they go on, and `raise status` says so afterwards.
fn no_error_of_the_hardware(wake: &mut Wake) -> Result<(), String> {
    let begun = Instant::now();
    let count = || {
        let places = counted::Places::read(&read(HARDWARE)?, hardware::NAMES)?;
        let (memory, told) = Vmcore::open()?;
        hardware::checks(memory, &told, &places)
    };
    let judged = hardware::judge(count(), words::last());
    wake.looked_us = Some(begun.elapsed().as_micros());
    wake.unclear = judged?;
    if let Some(unclear) = &wake.unclear {
        say(unclear);
    }
    Ok(())
}

/// Gets every device that machines need, virtax's own last: its module writes into kept memory, so it loads only when
/// every processor has stopped and nothing else is wrong.
fn machine_devices() -> Result<host::Found, String> {
    let found = Cell::new(None);
    needed::provide(Path::new("/dev"), |module| match module {
        host::NAME => same_module().map(|there| found.set(Some(there))),
        _ => load(module, ""),
    })?;
    found.take().ok_or("virtax's module was there before it was loaded".into())
}

/// Loads virtax's module as the dead Linux had it, which takes over the kept memory. Before that it copies what the
/// crash path wrote there.
fn same_module() -> Result<host::Found, String> {
    let words = read(HOST)?;
    let order = Order::read(&read("/proc/cmdline")?)?;
    let (size, copy) = (host::room(&words)?, Path::new(host::ROOM));
    host::save(&sys::memory(order.at, size)?, copy)?;
    host::same(&sys::memory(order.at, size)?, copy)?;
    load(host::NAME, &words)?;
    let found = host::found(Path::new(host::SYS))?;
    let host::Found { regions, layers, bytes } = &found;
    say(&format!(
        "virtax's module found {regions} regions and {layers} layers of the dead Linux again, with {bytes} bytes"
    ));
    Ok(found)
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
/// for a machine whose way is not there yet is answered with an error, then the machines, then the usual system. On a
/// server that keeps connections it is the network alone. It comes back only when that did not work, and says why.
fn go_on(wake: &Wake) -> String {
    if !Path::new(NEXT).exists() {
        return format!("nothing in this image goes on with the {}", wake.keeps);
    }
    let folders = fs::read_dir(KEPT).map_or(0, Iterator::count);
    let limit = LIMIT + EACH * u32::try_from(folders).unwrap_or(u32::MAX);
    // Before anything goes on: the folder of one that ends later has nothing in it any more that says it was kept. On a
    // server that keeps connections a folder can be left from before.
    let kept = if wake.keeps == Keeps::Machines.name() { went::kept(Path::new(KEPT)) } else { Ok(Vec::new()) };
    let kept = kept.unwrap_or_else(|why| {
        say(&format!("{why}, so a machine that no step names is not counted"));
        Vec::new()
    });
    let mut next = Command::new(NEXT);
    let next = next.env("RAISE_BOOT", &wake.boot).env(keeps::VARIABLE, wake.keeps).spawn();
    let ended = next.and_then(|mut child| limits::ended(&mut child, limit));
    let steps = fs::read_to_string(STEPS).unwrap_or_default();
    let wrong = match ended {
        Ok(Some(status)) if status.success() => None,
        Ok(Some(status)) => {
            // Without that file it was killed, and then how it ended is all that can be said.
            let own = fs::File::open(went::WHY).and_then(went::own_words).unwrap_or(None);
            Some(went::why(own.as_deref(), &format!("{NEXT} ended: {status}"), &steps))
        }
        Ok(None) => Some(format!("{NEXT} did not end in {} s", limit.as_secs())),
        Err(error) => Some(format!("{NEXT}: {error}")),
    };
    let mounted = is_mounted();
    let living = if wrong.is_some() || went::silent(&kept, &steps) { living() } else { None };
    match wrong {
        // A machine that runs again must not end because of something else, nor because nobody can say that it runs.
        Some(why) if mounted && living.as_ref().is_none_or(|living| !living.is_empty()) => {
            let known = if living.is_some() { "there are" } else { "there may be" };
            say(&format!("{why}, but {known} machines that run again"));
        }
        Some(why) => return why,
        None if !mounted => return format!("{NEXT} did not mount the server's own system on {REAL}"),
        None => {}
    }
    note(wake, None, living, kept);
    say(&format!("the server's own system starts beside the {}", wake.keeps));
    consoles::finish();
    sys::switch(REAL, &["/dev", "/proc", "/sys", "/run", "/keep"], "/sbin/init")
}

/// Which machines run now. `NEXT` can have been ended between the start of a machine and its line about it, that line can
/// have found no room, and a machine that has one can have ended since. So the monitors are asked, by a second start of
/// that program. When this one does not get there either, every machine counts whose monitor listens. None when that
/// cannot be found out as well.
fn living() -> Option<Vec<String>> {
    let ask = || -> std::io::Result<Option<String>> {
        let mut asking = Command::new(NEXT).arg("living").stdout(fs::File::create(LIVING)?).spawn()?;
        match limits::ended(&mut asking, PATIENCE)? {
            Some(status) if status.success() => fs::read_to_string(LIVING).map(Some),
            _ => Ok(None),
        }
    };
    match ask() {
        Ok(Some(living)) => return Some(living.lines().map(str::to_owned).collect()),
        Ok(None) => say("the monitors could not be asked which machines run"),
        Err(error) => say(&format!("the monitors could not be asked which machines run: {error}")),
    }
    match monitors::listening(Path::new(MONITORS), PATIENCE) {
        Ok(machines) => Some(machines),
        Err(error) => {
            say(&format!("{MONITORS}: {error}, so every machine that went on counts"));
            None
        }
    }
}

/// Writes down how it went on after the checks, or why it did not, and gives the steps to the kernel's log, from where
/// the server's own system takes them into its journal.
fn note(wake: &Wake, ended: Option<&str>, living: Option<Vec<String>>, kept: Vec<String>) {
    let steps = fs::read_to_string(STEPS).unwrap_or_default();
    let mut went = Went { boot: wake.boot.clone(), ended: ended.map(str::to_owned), ..Went::read(&steps) };
    if let Some(living) = living {
        went.only(living);
    }
    went.whole(kept, &steps);
    say(&went.text());
    for line in steps.lines().map(str::trim_start).chain([&*went.text()]) {
        // Opened for each line: the kernel takes ten at once from an open file, and throws the next ones away.
        if let Err(error) = fs::write("/dev/kmsg", format!("<6>raise-first: {line}")) {
            say(&format!("/dev/kmsg: {error}"));
            break;
        }
    }
    let write = || -> std::io::Result<()> {
        let new = format!("{}.new", went::FILE);
        let mut file = fs::File::create(&new)?;
        writeln!(file, "{}", serde_json::to_string(&went)?)?;
        file.sync_all()?;
        fs::rename(new, went::FILE)
    };
    if let Err(error) = write() {
        say(&format!("{}: {error}", went::FILE));
    }
}

fn is_mounted() -> bool {
    limits::within(PATIENCE, || Path::new(REAL).join("sbin/init").exists()).unwrap_or(false)
}

/// Leaves the reason for the server's own system. Only when nobody of the dead Linux can write to that drive any more,
/// and the restart does not wait for a drive that does not come.
fn tell(wake: &Wake, why: &str) -> Result<(), String> {
    if !wake.stopped || !wake.quiet {
        return Err("somebody else may still write there".into());
    }
    if !is_mounted() {
        let mount = Command::new(MOUNT).spawn().and_then(|mut mount| limits::ended(&mut mount, PATIENCE));
        if mount.map_err(|error| format!("{MOUNT}: {error}"))?.is_none() {
            return Err(format!("{MOUNT} did not end in {} s", PATIENCE.as_secs()));
        }
        if !is_mounted() {
            return Err(format!("{MOUNT} did not mount it on {REAL}"));
        }
    }
    let (boot, utc, why) = (wake.boot.clone(), wake.utc, why.to_owned());
    limits::within(PATIENCE, move || last::leave(Path::new(REAL), &Last { boot: &boot, utc, why: &why }))
        .unwrap_or_else(|| Err(format!("the drive did not take it in {} s", PATIENCE.as_secs())))
}

fn say(text: &str) {
    consoles::say(&format!("raise-first: {text}"));
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_the_local_apic_held_is_written_down_with_each_wake() -> Result<(), Box<dyn std::error::Error>> {
        let wake = Wake { interrupts: vec![apic::Found::default()], ..Wake::default() };
        let line: serde_json::Value = serde_json::from_str(&serde_json::to_string(&wake)?)?;
        assert_eq!(
            line["interrupts"],
            serde_json::json!([{"processor": 0, "way": "", "version": 0, "ended": [], "stuck": null, "wrong": null}])
        );
        Ok(())
    }
}
