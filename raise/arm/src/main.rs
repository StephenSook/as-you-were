//! `raise arm` puts a second Linux to sleep in the memory that is set aside for it, `raise loaded` says whether it is
//! still exactly that one, `raise disarm` takes it out. `raise status` says all that is known about this server's
//! protection. `raise processor` prints what the second Linux will compare.
//! In the second Linux `raise old` says which of the dead one's memory is still in use by devices, and `raise read`
//! gives out a piece of that memory by the address that the dead one had for it. Both only as long as no memory of
//! the dead one was given away.

mod archive;
mod gap;
mod kernel;
mod line;
mod load;
mod pace;
mod release;
mod server;
mod status;
mod watch;

use std::collections::HashSet;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use raise_dead::{Dead, Vmcore};
use raise_first::devices::{self, Card};
use raise_first::keeps::Keeps;
use raise_first::{host, iommu, processor, spare, watchdogs};

use crate::line::Told;
use crate::release::Release;

const USAGE: &str = "usage: raise arm [--kernel <file>] [--image <file>]\n       raise loaded\n       raise status [--json]\n       raise watch\n       raise disarm\n       raise processor\n       raise old\n       raise read <build id> <address of _stext> <address> <bytes>";
/// Written by the installer.
const AREAS: &str = "/var/lib/raise/areas";

/// What raise/install/arm.sh could not do, a file for each part with a line for each reason. It takes a file away as soon
/// as that part is right.
const UNREADY: [&str; 2] = ["/run/raise/unready/state", "/run/raise/unready/image"];

/// Why nothing is loaded in a Linux that woke up after a crash. It runs in the place that there is for a second one.
const SECOND: &str =
    "this Linux is the second one, awake since a crash, and none waits behind it: restart the server when it suits";

/// Each is set only in a control of tests/rounds/still.sh.
const MEASURE_AGAIN: bool = cfg!(feature = "control-measure-again");
const STOP_WATCHDOG: bool = cfg!(feature = "control-stop-watchdog");

fn main() -> ExitCode {
    let words: Vec<String> = std::env::args().skip(1).collect();
    let words: Vec<&str> = words.iter().map(String::as_str).collect();
    // These two change what is loaded, and come to their end also when nobody reads what they say.
    let changes = matches!(words.first(), Some(&"arm" | &"disarm"));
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
        return watch::watch(comeback());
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
        ["arm", ref options @ ..] => arm(options),
        ["loaded"] => loaded(),
        ["processor"] => processor().map(|list| println!("{list}")).map_err(|reason| vec![reason]),
        ["disarm"] => disarm().map_err(|reason| vec![reason]),
        _ => {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    };
    if changes {
        // The file is about the load from before.
        judge();
    }
    match done {
        Ok(()) => ExitCode::SUCCESS,
        Err(reasons) => {
            for reason in reasons {
                say(&format!("NOT PROTECTED: {reason}"));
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

fn arm(options: &[&str]) -> Result<(), Vec<String>> {
    let read = |path: &str| fs::read_to_string(path).map_err(|error| format!("{path}: {error}"));
    let one = |reason: String| vec![reason];
    let release = load::release().map_err(one)?;
    let mut kernel = PathBuf::from(format!("/boot/vmlinuz-{release}"));
    let mut image = load::image(&release);
    let mut rest = options.iter();
    while let Some(option) = rest.next() {
        let to = match *option {
            "--kernel" => &mut kernel,
            "--image" => &mut image,
            _ => return Err(one(format!("{option} is no option of raise arm\n{USAGE}"))),
        };
        *to = PathBuf::from(rest.next().ok_or_else(|| one(format!("{option} needs a file")))?);
    }

    let keeps = server::keeps().map_err(one)?;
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
    let kernel_bytes = fs::read(&kernel).map_err(|error| one(format!("{}: {error}", kernel.display())))?;
    same_build(&kernel, &kernel_bytes, &read("/proc/sys/kernel/version").map_err(one)?, &release).map_err(one)?;
    // Whatever stays on the bus is a reason below.
    for line in devices::unused(Path::new(devices::PCI), |switch, to| fs::write(switch, to)).map_err(one)? {
        say(&line);
    }
    let cards = devices::writers(Path::new(devices::PCI)).map_err(one)?;
    let (dogs, strikes) = watchdogs::drivers(Path::new(watchdogs::SYS));
    let mut reasons: Vec<String> = cards.iter().filter_map(Card::unknown).collect();
    reasons.extend(strikes);
    reasons.extend(server::reasons(keeps, false));
    let own = if machines { for_machines() } else { for_connections() };
    let own = own.map_err(|reason| reasons.push(reason));
    let (Ok(own), true) = (own, reasons.is_empty()) else { return Err(reasons) };
    let rate = if MEASURE_AGAIN { None } else { processor::rate().ok() };
    let mut line = line::line(&running, &areas, &told, rate).map_err(one)?;
    if STOP_WATCHDOG {
        say("CONTROL BUILD: the kernel stops the watchdog when the second Linux restarts the server");
        line = line.replace(line::STRIKES, "");
    }

    let list = devices::list(&cards);
    let keep = format!("{:#x} {} {}\n", areas.keep.0, areas.keep.1, areas.keep_id);
    let dogs = dogs.join("\n");
    let mut files =
        vec![("raise/cards", list.as_bytes()), ("raise/keep", keep.as_bytes()), ("raise/watchdogs", dogs.as_bytes())];
    files.extend(own.files.iter().map(|(name, text)| (*name, text.as_bytes())));
    let front = archive::pack(&files);
    let switches = line::switches(&running);
    let plan = load::Plan {
        keeps,
        kernel: &kernel,
        kernel_bytes,
        image: &image,
        front: &front,
        line: &line,
        kvm: own.kvm,
        abilities: own.abilities,
        module: own.module,
        build: own.build,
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
    say(&format!("loaded: Linux {release} and {}, {} cards that can write", image.display(), cards.len()));
    say(&format!("line: {}", record.line));
    if !machines {
        say("this server keeps connections, no machines");
    }
    if MEASURE_AGAIN {
        say("CONTROL BUILD: the second Linux gets no rate of the time counter and measures it itself");
    }
    beside(&record).iter().for_each(|note| say(&format!("note: {note}")));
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
        (Err(_), _) if comeback() => return (vec![SECOND.into()], None),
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
    match server::keeps() {
        Ok(keeps) => {
            reasons.extend(record.iter().filter(|record| record.keeps != keeps.name()).map(|record| {
                format!("the second Linux was loaded to keep {}, and this server keeps {keeps}", record.keeps)
            }));
            reasons.extend(server::reasons(keeps, record.as_ref().is_some_and(|record| record.network)));
            reasons.extend(server::too_many());
            reasons.extend(server::no_room());
            // Only the module knows whether it was told. A reason that arm.sh wrote down about that says the same.
            if keeps == Keeps::Machines && !fs::read_to_string(UNREADY[0]).is_ok_and(|text| !text.trim().is_empty()) {
                reasons.extend(server::untold());
            }
            reasons.extend(server::unwatched());
        }
        Err(reason) => reasons.push(reason),
    }
    for file in UNREADY {
        match fs::read_to_string(file) {
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
            Err(error) => reasons.push(format!("{file}: {error}")),
            Ok(text) if text.trim().is_empty() => {
                reasons.push(format!("{file} is empty: somebody ended arm.sh while it wrote down what is wrong"));
            }
            Ok(text) => reasons.extend(text.lines().map(str::to_owned)),
        }
    }
    let mut said = HashSet::new();
    reasons.retain(|reason| said.insert(reason.clone()));
    (reasons, record)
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
