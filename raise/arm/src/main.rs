//! `raise arm` puts a second Linux to sleep in the memory that is set aside for it, `raise loaded` says whether it is
//! still exactly that one, `raise disarm` takes it out. `raise processor` prints what the second Linux will compare.

mod archive;
mod kernel;
mod line;
mod load;
mod server;

use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use raise_first::devices::{self, Card};
use raise_first::{processor, watchdogs};

const USAGE: &str = "usage: raise arm [--kernel <file>] [--image <file>]\n       raise loaded\n       raise disarm\n       raise processor";
/// Written by the installer.
const AREAS: &str = "/var/lib/raise/areas";

fn main() -> ExitCode {
    let words: Vec<String> = std::env::args().skip(1).collect();
    let words: Vec<&str> = words.iter().map(String::as_str).collect();
    let done = match words[..] {
        ["arm", ref options @ ..] => arm(options),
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

fn arm(options: &[&str]) -> Result<(), Vec<String>> {
    let read = |path: &str| fs::read_to_string(path).map_err(|error| format!("{path}: {error}"));
    let one = |reason: String| vec![reason];
    // Whatever was loaded before is out of date from here on, also when this fails.
    load::unload().map_err(one)?;

    let release = read("/proc/sys/kernel/osrelease").map_err(one)?.trim().to_owned();
    let mut kernel = PathBuf::from(format!("/boot/vmlinuz-{release}"));
    let mut image = PathBuf::from(format!("/usr/lib/raise/second-{release}.img"));
    let mut rest = options.iter();
    while let Some(option) = rest.next() {
        let to = match *option {
            "--kernel" => &mut kernel,
            "--image" => &mut image,
            _ => return Err(one(format!("{option} is no option of raise arm\n{USAGE}"))),
        };
        *to = PathBuf::from(rest.next().ok_or_else(|| one(format!("{option} needs a file")))?);
    }

    let areas = line::Areas::read(&read(AREAS).map_err(one)?).map_err(one)?;
    let order = load::order().map_err(one)?;
    let running = read("/proc/cmdline").map_err(one)?;
    let line = line::line(&running, &areas, &order).map_err(one)?;
    same_build(&kernel, &read("/proc/sys/kernel/version").map_err(one)?, &release).map_err(one)?;
    let cards = devices::writers(Path::new(devices::PCI)).map_err(one)?;
    let (dogs, strikes) = watchdogs::drivers(Path::new(watchdogs::SYS));
    let mut reasons: Vec<String> = cards.iter().filter_map(Card::unknown).collect();
    reasons.extend(strikes);
    reasons.extend(server::reasons());
    let same = processor().map_err(|reason| reasons.push(reason));
    let (Ok(same), true) = (same, reasons.is_empty()) else { return Err(reasons) };

    let list = devices::list(&cards);
    let keep = format!("{:#x} {} {}\n", areas.keep.0, areas.keep.1, areas.keep_id);
    let front = archive::pack(&[
        ("raise/cards", list.as_bytes()),
        ("raise/keep", keep.as_bytes()),
        ("raise/kvm", same.as_bytes()),
        ("raise/watchdogs", dogs.join("\n").as_bytes()),
    ]);
    let kvm = processor::settings(Path::new(processor::MODULES)).map_err(one)?;
    let switches = line::switches(&running);
    let plan = load::Plan {
        kernel: &kernel,
        image: &image,
        front: &front,
        line: &line,
        kvm,
        switches,
        cards: list.lines().map(str::to_owned).collect(),
        watchdogs: dogs.iter().map(|driver| (*driver).to_owned()).collect(),
    };
    let loaded = load::load(plan);
    let record = loaded.map_err(|reason| {
        let mut reasons = one(reason);
        reasons.extend(load::unload().err());
        reasons
    })?;
    println!("loaded: Linux {release} and {}, {} cards that can write", image.display(), cards.len());
    println!("line: {}", record.line);
    Ok(())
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
    reasons.extend(server::reasons());
    if reasons.is_empty() {
        println!("loaded: {} and {}, as written down", record.kernel.path.display(), record.initramfs.path.display());
        Ok(())
    } else {
        Err(reasons)
    }
}
