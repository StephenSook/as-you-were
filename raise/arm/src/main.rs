//! `raise arm` puts a second Linux to sleep in the memory that is set aside for it, `raise loaded` says whether it is
//! still exactly that one, `raise disarm` takes it out. `raise status` says all that is known about this server's
//! protection. `raise processor` prints what the second Linux will compare.
//! In the second Linux `raise grow` takes the dead one's memory and loads the next second Linux into a piece of it,
//! with --early when the server's own system does not run yet.
//! `raise patch` has this server go over to another Linux on purpose, and its machines go on there.
//! Before that `raise old` says which of the dead one's memory is still in use by devices, and `raise read`
//! gives out a piece of that memory by the address that the dead one had for it.

mod archive;
mod gap;
// It writes with `say`: ended by a reader who has gone it would leave a part of the memory to nobody.
#[deny(clippy::print_stdout)]
mod grow;
mod kernel;
mod line;
mod load;
mod pace;
#[deny(clippy::print_stdout)]
mod patch;
mod release;
mod server;
mod status;
mod watch;

use std::collections::HashSet;
use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use raise_dead::{Dead, Vmcore};
use raise_first::counted::Places;
use raise_first::devices::{self, Card};
use raise_first::keeps::Keeps;
use raise_first::{host, iommu, processor, spare, watchdogs};

use crate::line::Told;
use crate::release::Release;
use crate::server::System;

const USAGE: &str = "usage: raise arm [--kernel <file>] [--image <file>]\n       raise grow [--early] [--kernel <file>] [--image <file>]\n       raise patch --kernel <version>\n       raise loaded\n       raise status [--json]\n       raise watch\n       raise disarm\n       raise processor\n       raise old\n       raise read <build id> <address of _stext> <address> <bytes>";
/// Beside what the installer puts there.
const COPIES: &str = "/usr/lib/raise";
const COPY: &str = "vmlinuz-";
/// Written by the installer.
const AREAS: &str = "/var/lib/raise/areas";

/// What raise/install/arm.sh and `raise grow` could not do, a file for each part with a line for each reason. The file goes
/// away as soon as that part is right.
const UNREADY: [&str; 3] = ["/run/raise/unready/state", "/run/raise/unready/image", grow::WRONG];

/// Each is set only in a control of tests/rounds/still.sh.
const MEASURE_AGAIN: bool = cfg!(feature = "control-measure-again");
const STOP_WATCHDOG: bool = cfg!(feature = "control-stop-watchdog");
const WRITE_ZEROS: bool = cfg!(feature = "control-write-zeros");

fn main() -> ExitCode {
    let words: Vec<String> = std::env::args().skip(1).collect();
    let words: Vec<&str> = words.iter().map(String::as_str).collect();
    // These change what is loaded, and come to their end also when nobody reads what they say.
    let changes = matches!(words.first(), Some(&"arm" | &"disarm" | &"grow" | &"patch"));
    if !changes {
        // As every program that a person puts before `head`: Rust would call a reader who has gone a defect.
        // SAFETY: nothing else runs in this program yet, and it sets no handler.
        unsafe { libc::signal(libc::SIGPIPE, libc::SIG_DFL) };
    }
    if words[..] == ["old"] {
        return old();
    }
    if let ["status", ref format @ ..] = words[..]
        && matches!(format, [] | ["--json"])
    {
        return show(!format.is_empty());
    }
    if words[..] == ["watch"] {
        return watch::watch(alone());
    }
    if let ["read", build, beginning, at, bytes] = words[..] {
        return match read_dead(build, beginning, at, bytes) {
            Ok(()) => ExitCode::SUCCESS,
            Err(reason) => {
                eprintln!("{reason}");
                ExitCode::FAILURE
            }
        };
    }
    let done = match words[..] {
        ["arm", ref options @ ..] => placed()
            .and_then(|()| files(options))
            .and_then(|(kernel, image)| arm(&kernel, &image, System::Runs, None))
            .and_then(|()| grow::replaced(Path::new(grow::WRONG)).map_err(|reason| vec![reason])),
        ["grow", "--early", ref options @ ..] => files(options)
            .and_then(|(kernel, image)| grow::run(&kernel, &image, || arm(&kernel, &image, System::Comes, None))),
        ["grow", ref options @ ..] => files(options)
            .and_then(|(kernel, image)| grow::run(&kernel, &image, || arm(&kernel, &image, System::Runs, None))),
        ["patch", "--kernel", version] => Err(patch::run(version)),
        ["loaded"] => loaded(),
        ["processor"] => processor().map(|list| println!("{list}")).map_err(|reason| vec![reason]),
        ["disarm"] => disarm().map_err(|reason| vec![reason]),
        _ => {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    };
    // Before the server's own system starts most of this cannot be asked.
    if changes && words.get(1) != Some(&"--early") {
        // The file is about the load from before.
        judge();
    }
    match done {
        Ok(()) => ExitCode::SUCCESS,
        Err(reasons) => {
            let what = if words.first() == Some(&"patch") { "NOT CHANGED" } else { "NOT PROTECTED" };
            for reason in reasons {
                say(&format!("{what}: {reason}"));
            }
            if words.first() == Some(&"arm") && fs::read_to_string(load::LOADED).is_ok_and(|text| text.trim() == "1") {
                say("note: the second Linux from before is still loaded, raise loaded says whether it fits");
            }
            ExitCode::FAILURE
        }
    }
}

/// A line for whoever reads. Nobody has to.
fn say(line: &str) {
    // ignored: what was done stays done, and the caller learns from the exit code how it went.
    let _ = writeln!(std::io::stdout(), "{line}");
}

/// After a crash `raise grow` makes the place for the next second Linux. Before that is done nothing can be loaded, and
/// what is missing is no memory of this server.
fn placed() -> Result<(), Vec<String>> {
    if alone() { Err(grow::missing(Path::new(grow::WRONG), grow::busy())) } else { Ok(()) }
}

/// Whether this Linux woke up after a crash and has no place yet for the next second one.
fn alone() -> bool {
    comeback() && (grow::busy().is_some() || server::has_no_place())
}

/// Whether it stays that way: nobody makes that place now, and only a restart of the server does then.
fn is_stuck() -> bool {
    alone() && grow::busy().is_none()
}

/// The kernel and the image to load.
fn files(options: &[&str]) -> Result<(PathBuf, PathBuf), Vec<String>> {
    let one = |reason: String| vec![reason];
    let release = load::release().map_err(one)?;
    let mut kernel = PathBuf::from(format!("/boot/vmlinuz-{release}"));
    let copy = copy(&release);
    // Right after a crash the drive with /boot is not there yet.
    if !kernel.exists() && copy.exists() {
        kernel = copy;
    }
    let mut image = load::image(&release);
    let mut rest = options.iter();
    // `raise loaded` looks for the image again, from whatever folder it is asked.
    while let Some(option) = rest.next() {
        let to = match *option {
            "--kernel" => &mut kernel,
            "--image" => &mut image,
            _ => return Err(one(format!("{option} is no option here\n{USAGE}"))),
        };
        let file = rest.next().ok_or_else(|| one(format!("{option} needs a file")))?;
        *to = std::path::absolute(file).map_err(|error| one(format!("{option} {file}: {error}")))?;
    }
    Ok((kernel, image))
}

/// Where the kernel of this release lies once more, beside the image.
fn copy(release: &str) -> PathBuf {
    PathBuf::from(format!("{COPIES}/{COPY}{release}"))
}

/// Puts the kernel of this release where it is found right after a crash.
fn write_copy(bytes: &[u8], release: &str) -> Result<(), String> {
    let copy = copy(release);
    let failed = |error: std::io::Error| format!("{COPIES}: {error}");
    if fs::read(&copy).ok().as_deref() != Some(bytes) {
        load::write(&copy, bytes).map_err(failed)?;
        // A crash a moment later has to find it whole.
        fs::File::open(&copy).and_then(|file| file.sync_all()).map_err(failed)?;
    }
    Ok(())
}

/// The same for the kernel that was loaded, and takes older ones away.
fn keep_copy(bytes: &[u8], release: &str) -> Result<(), String> {
    write_copy(bytes, release)?;
    let (copy, folder) = (copy(release), Path::new(COPIES));
    let failed = |error: std::io::Error| format!("{COPIES}: {error}");
    for entry in fs::read_dir(folder).map_err(failed)? {
        let path = entry.map_err(failed)?.path();
        if path != copy && path.file_name().is_some_and(|name| name.to_string_lossy().starts_with(COPY)) {
            fs::remove_file(path).map_err(failed)?;
        }
    }
    Ok(())
}

/// `another` is the version of the Linux to load when it is not the one that runs (`raise patch`).
fn arm(kernel: &Path, image: &Path, system: System, another: Option<&str>) -> Result<(), Vec<String>> {
    let read = |path: &str| fs::read_to_string(path).map_err(|error| format!("{path}: {error}"));
    let one = |reason: String| vec![reason];
    let release = load::release().map_err(one)?;
    let keeps = server::keeps(system).map_err(one)?;
    let machines = keeps == Keeps::Machines;
    let areas = line::Areas::read(&read(AREAS).map_err(one)?).map_err(one)?;
    let told = match keeps {
        Keeps::Machines => load::order().map(Told::Answers),
        Keeps::Connections => load::boot().map(Told::Boot),
    };
    let told = told.map_err(one)?;
    let running = read("/proc/cmdline").map_err(one)?;
    let running = line::on_known_buses(&running, &read("/proc/cpuinfo").map_err(one)?, Path::new("/sys/devices"));
    // Once: an upgrade can put another file there at any time, and what is loaded has to be what was looked at.
    let kernel_bytes = fs::read(kernel).map_err(|error| one(format!("{}: {error}", kernel.display())))?;
    match another {
        None => same_build(kernel, &kernel_bytes, &read("/proc/sys/kernel/version").map_err(one)?, &release),
        Some(version) => same_version(kernel, &kernel_bytes, version),
    }
    .map_err(one)?;
    let mut reasons = if system == System::Comes { server::switch_on() } else { Vec::new() };
    // Whatever stays on the bus is a reason below.
    for line in devices::unused(Path::new(devices::PCI), |switch, to| fs::write(switch, to)).map_err(one)? {
        say(&line);
    }
    let cards = devices::writers(Path::new(devices::PCI)).map_err(one)?;
    let (dogs, strikes) = watchdogs::drivers(Path::new(watchdogs::SYS));
    reasons.extend(cards.iter().filter_map(Card::unknown));
    reasons.extend(strikes);
    reasons.extend(server::reasons(keeps, false, system));
    let own = if machines { for_machines() } else { for_connections() };
    let own = own.map_err(|reason| reasons.push(reason));
    let (Ok(own), true) = (own, reasons.is_empty()) else { return Err(reasons) };
    let rate = if MEASURE_AGAIN { None } else { processor::rate().ok() };
    let mut line = line::line(&running, &areas, &told, rate).map_err(one)?;
    if STOP_WATCHDOG {
        say("CONTROL BUILD: the kernel stops the watchdog when the second Linux restarts the server");
        line = line.replace(line::STRIKES, "");
    }
    if WRITE_ZEROS {
        say(
            "CONTROL BUILD: the second Linux looks for its image where the firmware's list names one, and writes zeros there",
        );
        line = line.replace(line::NOWHERE, "");
    }

    let mut list = devices::list(&cards);
    if system == System::Comes {
        let told = read(devices::CARDS).map_err(one)?;
        list += &devices::told_before(Path::new(devices::PCI), &told, &cards).map_err(one)?;
    }
    let keep = format!("{:#x} {} {}\n", areas.keep.0, areas.keep.1, areas.keep_id);
    let dogs = dogs.join("\n");
    let mut files =
        vec![("raise/cards", list.as_bytes()), ("raise/keep", keep.as_bytes()), ("raise/watchdogs", dogs.as_bytes())];
    let checks = count_of_checks(kernel::hardware());
    files.extend(checks.iter().map(|(name, places)| (*name, places.as_bytes())));
    let left = match fs::read(grow::LEFT) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => None,
        text => Some(text.map_err(|error| one(format!("{}: {error}", grow::LEFT)))?),
    };
    files.extend(left.as_deref().map(|left| (grow::LEFT.trim_start_matches("/run/"), left)));
    let before = grow::before_places().map(|places| places.to_string());
    match &before {
        Ok(before) => files.push((grow::BEFORE.trim_start_matches("/run/"), before.as_bytes())),
        // Another Linux could not find them by itself, and would take none of this one's memory.
        Err(why) if another.is_some() => return Err(one(why.clone())),
        Err(why) => say(&format!("note: after a crash this server may stay without all of its memory: {why}")),
    }
    files.extend(own.files.iter().map(|(name, text)| (*name, text.as_bytes())));
    let front = archive::pack(&files);
    let switches = line::switches(&running);
    let own_copy = (system == System::Runs && another.is_none()).then(|| kernel_bytes.clone());
    let plan = load::Plan {
        keeps,
        kernel,
        kernel_bytes,
        image,
        front: &front,
        line: &line,
        kvm: own.kvm,
        abilities: own.abilities,
        module: own.module,
        // The module of another Linux is another build. Whether that one reads the kept memory was asked before.
        build: own.build.filter(|_| another.is_none()),
        release: Release::open().map_err(one)?,
        switches,
        cards: list.lines().map(str::to_owned).collect(),
        reach: devices::reach(Path::new(devices::PCI)).map_err(one)?,
        watchdogs: dogs.lines().map(str::to_owned).collect(),
    };
    // Without it some machines may still come back, and without a second Linux none, so this does not keep it from loading.
    if server::is_kept()
        && let Err(why) = spare::keep(Path::new(spare::FILE))
    {
        say(&format!("NOT PROTECTED: {why}"));
    }
    let record = load::load(plan)?;
    let loaded = another.unwrap_or(&release);
    say(&format!("loaded: Linux {loaded} and {}, {} cards that can write", image.display(), record.cards.len()));
    say(&format!("line: {}", record.line));
    if !machines {
        say("this server keeps connections, no machines");
    }
    if MEASURE_AGAIN {
        say("CONTROL BUILD: the second Linux gets no rate of the time counter and measures it itself");
    }
    beside(&record).iter().for_each(|note| say(&format!("note: {note}")));
    if let Err(note) = &checks {
        say(&format!("note: {note}"));
    }
    if let Some(Err(why)) = own_copy.map(|bytes| keep_copy(&bytes, &release)) {
        say(&format!("note: after a crash the next second Linux is not loaded before somebody asks for it: {why}"));
    }
    Ok(())
}

/// What goes into the front of the image for one kind of server alone, and what is written down of it.
#[derive(Default)]
struct Own {
    files: Vec<(&'static str, String)>,
    kvm: Vec<String>,
    abilities: Option<String>,
    module: Vec<String>,
    build: Option<Vec<u8>>,
}

/// Their processor and KVM have to be the same after a crash, and virtax's module has to find them again.
fn for_machines() -> Result<Own, String> {
    let module = host::settings(Path::new(host::SYS))?;
    let (kvm, abilities) = (processor::settings(Path::new(processor::MODULES))?, processor::abilities()?);
    Ok(Own {
        files: vec![("raise/kvm", [&kvm[..], &abilities].concat().join("\n")), ("raise/host", module.join("\n"))],
        kvm,
        abilities: Some(load::offered(&abilities)),
        module,
        build: Some(host::build(Path::new(host::SYS))?),
    })
}

/// Nothing but the kernel itself says there whether all processors stopped.
fn for_connections() -> Result<Own, String> {
    let places = kernel::counted(load::running()?)?;
    Ok(Own { files: vec![("raise/counted", places.to_string())], ..Own::default() })
}

/// Where this kernel counts its machine checks, as a file of the image, or what a person should know. No reason against
/// protection: without the file all goes on after a crash, and `raise status` says then that a person has to look.
fn count_of_checks(places: Result<Places<2>, String>) -> Result<(&'static str, String), String> {
    let only = "after a crash only the words in its log can tell whether a machine check ended this Linux";
    places.map(|places| ("raise/hardware", places.to_string())).map_err(|why| format!("{only}: {why}"))
}

/// What is no reason against protection, but what a person should know.
fn beside(record: &load::Record) -> Vec<String> {
    let machines = record.keeps == Keeps::Machines.name();
    let mut notes = Vec::new();
    if machines && !record.line.contains(line::RATE) {
        let why = processor::rate().err().unwrap_or("its own words for the processor leave no room for ours".into());
        notes.push(format!("after a crash the clocks of machines run a little too fast or too slow: {why}"));
    }
    if machines && !record.network {
        notes.push("the image has no bin/raise-net, so after a crash machines come back without their network".into());
    }
    if machines
        && let Ok((kept, written)) = server::written_down()
        && (1..kept).contains(&written)
    {
        notes.push(format!("a crash would write down {written} of {kept} machines, and the others would not go on"));
    }
    if matches!(Release::open(), Ok(None)) {
        notes
            .push(format!("{} is not there, so nothing says whether these programs were made together", release::LIST));
    }
    notes.extend(record.reach.iter().cloned());
    for card in load::taken_away(&[&record.gone], Path::new(devices::PCI)) {
        notes.push(format!(
            "this card was taken away from this Linux: {card}. If it is still in the server and writes after a crash, no machine goes on: echo 1 > /sys/bus/pci/rescan"
        ));
    }
    notes.extend(devices::left_off(Path::new(devices::PCI)));
    notes.extend(server::notes());
    notes
}

/// What has to be left alone when the dead Linux' memory is given to this one, a line for each area: address, bytes and
/// what it is. Without a whole answer none of that memory may be given away.
fn old() -> ExitCode {
    let cards = devices::without_driver(Path::new(devices::PCI));
    for card in &cards.said {
        println!("{card}");
    }
    let mut reasons = cards.reasons;
    let areas = Vmcore::open().and_then(|(dead, _)| {
        let areas = iommu::areas(&dead)?;
        dead.is_untouched().map(|()| areas)
    });
    match areas {
        Ok(areas) => {
            for area in &areas {
                println!("{:#x} {} {}", area.at, area.bytes, area.what);
            }
            println!("{} areas with {} bytes", areas.len(), areas.iter().map(|area| area.bytes).sum::<u64>());
        }
        Err(reason) => reasons.push(reason),
    }
    for reason in &reasons {
        println!("NOTHING MAY BE GIVEN AWAY: {reason}");
    }
    if reasons.is_empty() { ExitCode::SUCCESS } else { ExitCode::FAILURE }
}

/// Bytes of the dead Linux as they are, to standard output.
fn read_dead(build: &str, beginning: &str, at: &str, bytes: &str) -> Result<(), String> {
    let address = |text: &str| {
        let hex = text.strip_prefix("0x").ok_or(format!("{text} is no address like 0xffffffff81000000"))?;
        u64::from_str_radix(hex, 16).map_err(|error| format!("{text}: {error}"))
    };
    let bytes: usize = bytes.parse().map_err(|error| format!("{bytes}: {error}"))?;
    let mut memory = vec![0; bytes];
    let dead = Dead::open(build, address(beginning)?)?;
    dead.read(address(at)?, &mut memory)?;
    dead.is_untouched()?;
    std::io::stdout().write_all(&memory).map_err(|error| error.to_string())
}

/// How KVM is set on this server and what it offers to machines, a line for each.
fn processor() -> Result<String, String> {
    let mut list = processor::settings(Path::new(processor::MODULES))?;
    list.extend(processor::abilities()?);
    Ok(list.join("\n"))
}

/// The second Linux reads structures of the first one, so it has to be the very same build of it.
fn same_build(kernel: &Path, bytes: &[u8], version: &str, release: &str) -> Result<(), String> {
    let found = load::version(bytes).ok_or(format!("{} is no kernel", kernel.display()))?;
    // "<release> (<who built it>) <version>"
    if found.split(' ').next() == Some(release) && found.trim_end().ends_with(version.trim()) {
        Ok(())
    } else {
        Err(format!("{} is \"{found}\", and this server runs {release} {}", kernel.display(), version.trim()))
    }
}

/// The same for another Linux, of which only its version is known here.
fn same_version(kernel: &Path, bytes: &[u8], version: &str) -> Result<(), String> {
    let found = load::version(bytes).ok_or(format!("{} is no kernel", kernel.display()))?;
    if found.split(' ').next() == Some(version) {
        Ok(())
    } else {
        Err(format!("{} is \"{found}\", and not Linux {version}", kernel.display()))
    }
}

fn disarm() -> Result<(), String> {
    load::unload()?;
    if Path::new(server::WATCH).exists() {
        say("this server loads it again in some minutes, unless you say: systemctl stop raise-watch.timer");
    }
    Ok(())
}

/// Whether this is a Linux that woke up after a crash.
fn comeback() -> bool {
    fs::read_to_string("/proc/cmdline")
        .is_ok_and(|line| line.split_whitespace().any(|word| word.starts_with("raise.boot=")))
}

/// Every reason against protection as this server is now, and the record of the load when there is one. The answer is also
/// left in a file. Who reads that has to see how old it is: nobody may have looked since.
fn judge() -> (Vec<String>, Option<load::Record>) {
    let (reasons, record) = reasons();
    if let Err(error) = gap::tell(&reasons) {
        eprintln!("{error}");
    }
    (reasons, record)
}

fn reasons() -> (Vec<String>, Option<load::Record>) {
    let record = load::record();
    let making = server::making();
    let mut reasons = match (&record, &making) {
        // What else is missing does not count while there is no place for one.
        (Err(_), _) if comeback() && server::has_no_place() => {
            return (grow::missing(Path::new(grow::WRONG), grow::busy()), None);
        }
        // To load one is no way out then, and the reason that is one comes from the server.
        (Err(_), _) if server::has_no_place() => Vec::new(),
        (Err(reason), Some(how)) if reason == load::NONE => {
            vec![format!("no second Linux is loaded yet. One is being made ready {how}")]
        }
        (Err(reason), _) => vec![reason.clone()],
        (Ok(_), _) if server::is_early() => vec![format!(
            "the second Linux that is loaded is of an earlier time, and whether it still fits this server is {}",
            making.map_or("not known".into(), |how| format!("being looked at {how}"))
        )],
        (Ok(_), _) => Vec::new(),
    };
    let record = record.ok();
    reasons.extend(record.iter().flat_map(load::check));
    reasons.extend(grow::busy());
    match server::keeps(System::Runs) {
        Ok(keeps) => {
            reasons.extend(record.iter().filter(|record| record.keeps != keeps.name()).map(|record| {
                format!("the second Linux was loaded to keep {}, and this server keeps {keeps}", record.keeps)
            }));
            reasons.extend(server::reasons(keeps, record.as_ref().is_some_and(|record| record.network), System::Runs));
            reasons.extend(server::too_many());
            reasons.extend(server::no_room());
            reasons.extend(server::worn());
            // Only the module knows whether it was told. A reason that arm.sh wrote down about that says the same.
            let said = fs::read_to_string(UNREADY[0]).is_ok_and(|text| !text.trim().is_empty());
            let untold = if said { None } else { server::untold() };
            if keeps == Keeps::Machines {
                reasons.extend(untold.or_else(server::unwritten));
            }
            reasons.extend(server::unwatched());
            reasons.extend(server::never_ends());
        }
        Err(reason) => reasons.push(reason),
    }
    reasons.extend(UNREADY.iter().flat_map(|file| unready(Path::new(file))));
    let mut said = HashSet::new();
    reasons.retain(|reason| said.insert(reason.clone()));
    (reasons, record)
}

/// What is written down there, a line for each reason.
fn unready(file: &Path) -> Vec<String> {
    match fs::read_to_string(file) {
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Vec::new(),
        Err(error) => vec![format!("{}: {error}", file.display())],
        Ok(text) if text.trim().is_empty() => {
            vec![format!("{} is empty: somebody ended arm.sh while it wrote down what is wrong", file.display())]
        }
        Ok(text) => text.lines().map(str::to_owned).collect(),
    }
}

fn loaded() -> Result<(), Vec<String>> {
    match judge() {
        (reasons, Some(record)) if reasons.is_empty() => {
            println!(
                "loaded: {} and {}, as written down",
                record.kernel.path.display(),
                record.initramfs.path.display()
            );
            beside(&record).iter().for_each(|note| println!("note: {note}"));
            Ok(())
        }
        (reasons, _) => Err(reasons),
    }
}

/// Ends with 0 only when this server is protected.
fn show(as_json: bool) -> ExitCode {
    let (reasons, record) = judge();
    let known = reasons.clone();
    let status = status::status(reasons, record.as_ref().map_or_else(server::notes, beside), comeback());
    let shown = status.and_then(|status| {
        if as_json {
            println!("{}", serde_json::to_string(&status).map_err(|error| error.to_string())?);
        } else {
            status::print(&status);
        }
        Ok(status.protected)
    });
    match shown {
        Ok(true) => ExitCode::SUCCESS,
        Ok(false) => ExitCode::FAILURE,
        Err(reason) => {
            // The rest of the answer is missing, and what is known already is not.
            let why: Vec<String> = known.into_iter().chain([reason]).collect();
            if as_json {
                println!("{}", serde_json::json!({ "protected": false, "why": why }));
            } else {
                why.iter().for_each(|why| println!("NOT PROTECTED: {why}"));
            }
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_file_keeps_its_place_when_it_is_looked_at_from_another_folder() {
        let (_, image) = files(&["--image", "second.img"]).expect("two files");
        assert_eq!(image, std::env::current_dir().expect("a folder").join("second.img"));
        assert!(files(&["--image"]).is_err());
    }

    #[test]
    fn a_kernel_without_a_count_of_machine_checks_is_only_worth_a_note() {
        let (name, text) = count_of_checks(Ok(Places { build: "ab0c".into(), at: [0x1000, 0x2004] })).expect("a file");
        assert_eq!((name, text.as_str()), ("raise/hardware", "ab0c 0x1000 0x2004"));
        let read = Places::read(&text, raise_first::hardware::NAMES).expect("as the first program reads it");
        assert_eq!(read.at, [0x1000, 0x2004]);
        let note = count_of_checks(Err("this kernel has no mce_panicked".into())).expect_err("no file");
        assert!(note.ends_with("whether a machine check ended this Linux: this kernel has no mce_panicked"), "{note}");
    }
}
