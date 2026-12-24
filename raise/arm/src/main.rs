//! `raise arm` puts a second Linux to sleep in the memory that is set aside for it, `raise loaded` says whether it is
//! still exactly that one, `raise disarm` takes it out. `raise processor` prints what the second Linux will compare.
//! In the second Linux `raise grow` takes the dead one's memory and loads the next second Linux into a piece of it,
//! with --early when the server's own system does not run yet.
//! Before that `raise old` says which of the dead one's memory is still in use by devices, and `raise read`
//! gives out a piece of that memory by the address that the dead one had for it.

mod archive;
mod grow;
mod kernel;
mod line;
mod load;
mod release;
mod server;

use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use raise_dead::{Dead, Vmcore};
use raise_first::devices::{self, Card};
use raise_first::keeps::Keeps;
use raise_first::{host, iommu, processor, watchdogs};

use crate::line::Told;
use crate::release::Release;
use crate::server::System;

const USAGE: &str = "usage: raise arm [--kernel <file>] [--image <file>]\n       raise grow [--early] [--kernel <file>] [--image <file>]\n       raise loaded\n       raise disarm\n       raise processor\n       raise old\n       raise read <build id> <address of _stext> <address> <bytes>";
/// Written by the installer.
const AREAS: &str = "/var/lib/raise/areas";

/// Set only in a control of tests/rounds/still.sh.
const MEASURE_AGAIN: bool = cfg!(feature = "control-measure-again");

fn main() -> ExitCode {
    let words: Vec<String> = std::env::args().skip(1).collect();
    let words: Vec<&str> = words.iter().map(String::as_str).collect();
    if words[..] == ["old"] {
        return old();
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
        ["arm", ref options @ ..] => files(options).and_then(|(kernel, image)| arm(&kernel, &image, System::Runs)),
        ["grow", "--early", ref options @ ..] => files(options)
            .and_then(|(kernel, image)| grow::run(&kernel, &image, || arm(&kernel, &image, System::Comes))),
        ["grow", ref options @ ..] => {
            files(options).and_then(|(kernel, image)| grow::run(&kernel, &image, || arm(&kernel, &image, System::Runs)))
        }
        ["loaded"] => loaded(),
        ["processor"] => processor().map(|list| println!("{list}")).map_err(|reason| vec![reason]),
        ["disarm"] => load::unload().map_err(|reason| vec![reason]),
        _ => {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    };
    match done {
        Ok(()) => ExitCode::SUCCESS,
        Err(reasons) => {
            for reason in reasons {
                println!("NOT PROTECTED: {reason}");
            }
            ExitCode::FAILURE
        }
    }
}

/// The kernel and the image to load.
fn files(options: &[&str]) -> Result<(PathBuf, PathBuf), Vec<String>> {
    let one = |reason: String| vec![reason];
    let release = release().map_err(one)?;
    let mut kernel = PathBuf::from(format!("/boot/vmlinuz-{release}"));
    let mut image = PathBuf::from(format!("/usr/lib/raise/second-{release}.img"));
    let mut rest = options.iter();
    while let Some(option) = rest.next() {
        let to = match *option {
            "--kernel" => &mut kernel,
            "--image" => &mut image,
            _ => return Err(one(format!("{option} is no option here\n{USAGE}"))),
        };
        *to = PathBuf::from(rest.next().ok_or_else(|| one(format!("{option} needs a file")))?);
    }
    Ok((kernel, image))
}

/// Of the Linux that runs.
fn release() -> Result<String, String> {
    const RELEASE: &str = "/proc/sys/kernel/osrelease";
    fs::read_to_string(RELEASE).map(|text| text.trim().to_owned()).map_err(|error| format!("{RELEASE}: {error}"))
}

fn arm(kernel: &Path, image: &Path, system: System) -> Result<(), Vec<String>> {
    let read = |path: &str| fs::read_to_string(path).map_err(|error| format!("{path}: {error}"));
    let one = |reason: String| vec![reason];
    // Whatever was loaded before is out of date from here on, also when this fails.
    load::unload().map_err(one)?;

    let release = release().map_err(one)?;
    let keeps = server::keeps(system).map_err(one)?;
    let machines = keeps == Keeps::Machines;
    let areas = line::Areas::read(&read(AREAS).map_err(one)?).map_err(one)?;
    let told = match keeps {
        Keeps::Machines => load::order().map(Told::Answers),
        Keeps::Connections => load::boot().map(Told::Boot),
    };
    let told = told.map_err(one)?;
    let running = read("/proc/cmdline").map_err(one)?;
    same_build(kernel, &read("/proc/sys/kernel/version").map_err(one)?, &release).map_err(one)?;
    let cards = devices::writers(Path::new(devices::PCI)).map_err(one)?;
    let (dogs, strikes) = watchdogs::drivers(Path::new(watchdogs::SYS));
    let mut reasons: Vec<String> = cards.iter().filter_map(Card::unknown).collect();
    reasons.extend(strikes);
    reasons.extend(server::reasons(keeps, system));
    let own = if machines { for_machines() } else { for_connections() };
    let own = own.map_err(|reason| reasons.push(reason));
    let (Ok(own), true) = (own, reasons.is_empty()) else { return Err(reasons) };
    let rate = if MEASURE_AGAIN { None } else { processor::rate().ok() };
    let line = line::line(&running, &areas, &told, rate).map_err(one)?;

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
        kernel,
        image,
        front: &front,
        line: &line,
        kvm: own.kvm,
        module: own.module,
        build: own.build,
        release: Release::open().map_err(one)?,
        switches,
        cards: list.lines().map(str::to_owned).collect(),
        reach: devices::reach(Path::new(devices::PCI)).map_err(one)?,
        watchdogs: dogs.lines().map(str::to_owned).collect(),
    };
    let loaded = load::load(plan);
    let record = loaded.map_err(|reason| {
        let mut reasons = one(reason);
        reasons.extend(load::unload().err());
        reasons
    })?;
    println!("loaded: Linux {release} and {}, {} cards that can write", image.display(), cards.len());
    println!("line: {}", record.line);
    if !machines {
        println!("this server keeps connections, no machines");
    }
    if MEASURE_AGAIN {
        println!("CONTROL BUILD: the second Linux gets no rate of the time counter and measures it itself");
    }
    notes(&record);
    Ok(())
}

/// What goes into the front of the image for one kind of server alone, and what is written down of it.
#[derive(Default)]
struct Own {
    files: Vec<(&'static str, String)>,
    kvm: Vec<String>,
    module: Vec<String>,
    build: Option<Vec<u8>>,
}

/// Their processor and KVM have to be the same after a crash, and virtax's module has to find them again.
fn for_machines() -> Result<Own, String> {
    let module = host::settings(Path::new(host::SYS))?;
    Ok(Own {
        files: vec![("raise/kvm", processor()?), ("raise/host", module.join("\n"))],
        kvm: processor::settings(Path::new(processor::MODULES))?,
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
fn notes(record: &load::Record) {
    let machines = record.keeps == Keeps::Machines.name();
    if machines && !record.line.contains(line::RATE) {
        let why = processor::rate().err().unwrap_or("its own words for the processor leave no room for ours".into());
        println!("note: after a crash the clocks of machines run a little too fast or too slow: {why}");
    }
    if machines && !record.network {
        println!("note: the image has no bin/raise-net, so after a crash machines come back without their network");
    }
    if matches!(Release::open(), Ok(None)) {
        println!("note: {} is not there, so nothing says whether these programs were made together", release::LIST);
    }
    for note in record.reach.iter().chain(&server::notes()) {
        println!("note: {note}");
    }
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
fn same_build(kernel: &Path, version: &str, release: &str) -> Result<(), String> {
    let bytes = fs::read(kernel).map_err(|error| format!("{}: {error}", kernel.display()))?;
    let found = load::version(&bytes).ok_or(format!("{} is no kernel", kernel.display()))?;
    // "<release> (<who built it>) <version>"
    if found.split(' ').next() == Some(release) && found.trim_end().ends_with(version.trim()) {
        Ok(())
    } else {
        Err(format!("{} is \"{found}\", and this server runs {release} {}", kernel.display(), version.trim()))
    }
}

fn loaded() -> Result<(), Vec<String>> {
    let record = load::record().map_err(|reason| vec![reason])?;
    let mut reasons = load::check(&record);
    reasons.extend(grow::busy());
    match server::keeps(System::Runs) {
        Ok(keeps) if keeps.name() == record.keeps => {
            reasons.extend(server::reasons(keeps, System::Runs));
            reasons.extend(server::too_many());
        }
        Ok(keeps) => {
            reasons.push(format!("the second Linux was loaded to keep {}, and this server keeps {keeps}", record.keeps))
        }
        Err(reason) => reasons.push(reason),
    }
    if reasons.is_empty() {
        println!("loaded: {} and {}, as written down", record.kernel.path.display(), record.initramfs.path.display());
        notes(&record);
        Ok(())
    } else {
        Err(reasons)
    }
}
