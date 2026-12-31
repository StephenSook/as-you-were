//! `raise patch`: this server gets another Linux while its machines run on. It is the way of a crash, but for its
//! beginning: somebody orders it, all that can be looked at is looked at before, and virtax's module stops the processors
//! in good order. The other Linux then wakes up in the place of the second one, and makes itself whole as after a crash.
//!
//! One thing cannot be known before: what the other Linux' KVM offers to machines on this processor. When it is not the
//! same, no machine goes on there. So only a change that was tried is made (`raise_state::kernels`).

use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Duration;

use raise_first::keeps::Keeps;
use raise_first::{host, limits};
use raise_state::{device, kernels, names};

use crate::server::{self, System};
use crate::{archive, grow, load, say};

/// Makes the image of another Linux.
const ARM: &str = "/usr/lib/raise/arm.sh";
/// Which kept memory the module that runs has made, and where the file of one names what it can take over.
const FORMAT: &str = "/sys/module/virtax_host/parameters/keep_format";
const FORMAT_IN_FILE: &[u8] = b"virtax_keep_format=";
/// And where a file names each setting that its module has.
const SETTING_IN_FILE: &[u8] = b"parmtype=";
/// And for which Linux it was built.
const LINUX_IN_FILE: &[u8] = b"vermagic=";
/// How a note begins with the build of the file that it is in: the lengths of its name and of what it says, and its kind.
const BUILD_NOTE: &[u8] = b"\x04\0\0\0\x14\0\0\0\x03\0\0\0GNU\0";
const KVM: [&str; 2] = ["kvm", "kvm_amd"];
/// How long all drives may take for what is still in memory alone. With a drive that hangs nothing is changed.
const PATIENCE: Duration = Duration::from_secs(60);

/// Comes back only when this server still runs the Linux from before, with the reasons.
pub fn run(version: &str) -> Vec<String> {
    let one = |reason: String| vec![reason];
    if !is_version(version) {
        return one(format!("{version:?} is no version of a kernel, as uname -r says it"));
    }
    // Nobody loads another second Linux meanwhile.
    let (_alone, running) = match grow::alone(Path::new(server::LOCK)).and_then(|lock| Ok((lock, load::release()?))) {
        Ok(both) => both,
        Err(reason) => return one(reason),
    };
    let ready = all_would_go_on().and_then(|()| kernels::may_change(&running, version).map_err(one));
    if let Err(reasons) = ready {
        return reasons;
    }
    let another = version != running;
    // What a program has written and not yet on a drive would be lost with this Linux, as in a crash. Most of it goes there
    // before the other one is loaded: a crash after that ends every machine.
    let ready = written().and_then(|()| if another { take_in(version, &running) } else { Ok(()) });
    let mut reasons = match ready.and_then(|()| written()) {
        Ok(()) => vec![change(&running, version)],
        Err(reasons) => reasons,
    };
    if another {
        reasons.extend(back(version));
    }
    reasons
}

/// It becomes a part of the names of files.
fn is_version(version: &str) -> bool {
    let usual = |byte: u8| byte.is_ascii_alphanumeric() || b".-_+~".contains(&byte);
    version.starts_with(|first: char| first.is_ascii_digit()) && version.bytes().all(usual)
}

/// What a crash would end ends here too. Nobody has to make this change now, so it is not made then.
fn all_would_go_on() -> Result<(), Vec<String>> {
    let (reasons, record) = crate::judge();
    let mut reasons: Vec<String> =
        reasons.iter().map(|reason| format!("this server is not protected now: {reason}")).collect();
    if record.is_some_and(|record| record.keeps != Keeps::Machines.name()) {
        reasons.push("only a server that keeps machines can do this so far".into());
    }
    match server::unprotected() {
        Ok((without, silent)) => {
            reasons.extend(without.iter().map(|(machine, why)| format!("the machine {machine} would end: {why}")));
            reasons.extend(silent.iter().map(|(process, why)| {
                format!(
                    "whether a machine of virtax's monitor with the process {process} would end is not known: {why}"
                )
            }));
        }
        Err(why) => reasons.push(format!("whether each machine here would go on is not known: {why}")),
    }
    if reasons.is_empty() { Ok(()) } else { Err(reasons) }
}

/// Loads the other Linux in the place of the second one, after everything about it that its files say.
fn take_in(version: &str, running: &str) -> Result<(), Vec<String>> {
    let one = |reason: String| vec![reason];
    let kernel = PathBuf::from(format!("/boot/vmlinuz-{version}"));
    let bytes = fs::read(&kernel).map_err(|error| one(format!("{}: {error}", kernel.display())))?;
    let made = Command::new("timeout").args(["--kill-after=2", "180", "bash", ARM, "image", version]).output();
    let made = made.map_err(|error| one(format!("{ARM}: {error}")))?;
    if !made.status.success() {
        let said = String::from_utf8_lossy(&[made.stdout, made.stderr].concat()).trim().replace('\n', "; ");
        return Err(one(format!("the image for Linux {version} cannot be made ({}): {said}", made.status)));
    }
    let image = load::image(version);
    let read = |path: &Path| fs::read(path).map_err(|error| one(format!("{}: {error}", path.display())));
    let ours = fs::read_to_string(FORMAT)
        .map_err(|error| one(format!("the module that runs does not say which kept memory it makes: {error}")))?;
    let wrong = fits(&read(&load::image(running))?, &read(&image)?, ours.trim(), version);
    if !wrong.is_empty() {
        return Err(wrong);
    }
    // Right after the change that Linux loads the next second one, and its drive with /boot is not there yet.
    crate::write_copy(&bytes, version).map_err(one)?;
    crate::arm(&kernel, &image, System::Runs, Some(version))
}

/// Why the Linux of the image `new` could not go on with what the one of `now` leaves. `ours` is the format of the kept
/// memory here.
fn fits(now: &[u8], new: &[u8], ours: &str, version: &str) -> Vec<String> {
    let (Some(now), Some(new)) = (archive::files(now), archive::files(new)) else {
        return vec!["one of the two images cannot be read".into()];
    };
    // The file of a module can have a dash where the module itself has a line below.
    let module = |files: &BTreeMap<&str, &[u8]>, name: &str| {
        let names = [name.to_owned(), name.replace('_', "-")].map(|name| format!("modules/{name}.ko"));
        names.iter().find_map(|name| files.get(name.as_str())).map(|file| file.to_vec()).unwrap_or_default()
    };
    let mut wrong = Vec::new();
    // Whichever part of the image it is for: that Linux would not take it, and a machine would miss what it does.
    let modules = new.iter().filter(|(name, _)| name.starts_with("modules/") && name.ends_with(".ko"));
    wrong.extend(modules.filter_map(|(name, file)| {
        let made_for =
            text_after(file, LINUX_IN_FILE).next().and_then(|words| words.split(' ').next()).unwrap_or("none");
        (made_for != version).then(|| format!("{name} in the image for Linux {version} is one for Linux {made_for}"))
    }));
    match text_after(&module(&new, host::NAME), FORMAT_IN_FILE).next() {
        Some(theirs) if theirs == ours => {}
        Some(theirs) => wrong.push(format!(
            "virtax's module for Linux {version} takes over kept memory of format {theirs}, and that of this server has \
             format {ours}"
        )),
        None => wrong.push(format!(
            "virtax's module for Linux {version} does not say which kept memory it can take over, and that of this server \
             has format {ours}"
        )),
    }
    let ids = KVM.map(|name| build(&module(&new, name)));
    let [kvm, kvm_amd] = ids.each_ref().map(Option::as_deref);
    if kvm.is_none() || kvm_amd.is_none() {
        wrong.push(format!("KVM for Linux {version} does not say which build it is"));
    }
    wrong.extend(kernels::compare(version, [None, kvm, kvm_amd]).err());
    // Each has to be set there as it is here, or machines would find another processor.
    for name in KVM {
        let (here, there) = (module(&now, name), module(&new, name));
        let [here, there] = [&here, &there].map(|file| settings(file));
        if let Some(setting) = here.symmetric_difference(&there).next() {
            let which = if here.contains(setting) { "no" } else { "the new" };
            wrong.push(format!("{name} for Linux {version} has {which} setting {setting}"));
        }
    }
    wrong
}

/// Everything that stands behind these words in a file, each up to the next zero.
fn text_after<'a>(file: &'a [u8], words: &'a [u8]) -> impl Iterator<Item = &'a str> {
    let starts = file.windows(words.len()).enumerate().filter(move |(_, part)| *part == words);
    starts.filter_map(move |(at, _)| {
        let rest = &file[at + words.len()..];
        std::str::from_utf8(&rest[..rest.iter().position(|byte| *byte == 0)?]).ok()
    })
}

fn settings(module: &[u8]) -> BTreeSet<String> {
    text_after(module, SETTING_IN_FILE).filter_map(|text| Some(text.split_once(':')?.0.to_owned())).collect()
}

/// The build of a module, from its file.
fn build(module: &[u8]) -> Option<String> {
    let at = module.windows(BUILD_NOTE.len()).position(|part| part == BUILD_NOTE)?;
    names::build_id(module.get(at..at + BUILD_NOTE.len() + 20)?)
}

/// Why it did not go over.
fn change(running: &str, version: &str) -> String {
    say(&format!(
        "this server goes over from Linux {running} to Linux {version} now, and its machines go on there. Whoever is logged \
         in here is not any more then: log in again and ask raise status"
    ));
    match File::options().read(true).write(true).open(device::PATH) {
        Ok(module) => device::change(&module),
        Err(error) => format!("{}: {error}", device::PATH),
    }
}

/// Waits until all drives have what is still in memory alone.
fn written() -> Result<(), Vec<String>> {
    // SAFETY: a call without arguments.
    let sync = || unsafe { libc::sync() };
    let late = || vec![format!("some drive did not take in {} s what is still to be written", PATIENCE.as_secs())];
    limits::within(PATIENCE, sync).ok_or_else(late)
}

/// All as it was: the second Linux of this one, and nothing more of the other. Says what of it did not work.
fn back(version: &str) -> Vec<String> {
    let mut wrong: Vec<String> =
        [load::image(version), crate::copy(version)].iter().filter_map(|file| grow::replaced(file).err()).collect();
    // Without a reason for it this server is not left without a second Linux, not even for a moment.
    if load::record().is_ok_and(|record| load::check(&record).is_empty()) {
        return wrong;
    }
    let again = crate::files(&[]).and_then(|(kernel, image)| crate::arm(&kernel, &image, System::Runs, None));
    if let Err(reasons) = again {
        wrong.extend(reasons.into_iter().map(|reason| format!("and this server is not protected any more: {reason}")));
    }
    wrong
}

#[cfg(test)]
mod tests {
    use super::*;

    const OURS: &str = "004 064";
    const VERSION: &str = "7.0.0-44-generic";

    #[test]
    fn a_version_is_a_part_of_a_name_and_nothing_else() {
        for right in ["7.0.0-56-generic", "6.17.0-42-generic", "7.1.0+a_b~1"] {
            assert!(is_version(right), "{right}");
        }
        for wrong in ["", "../7.0", "7.0/x", "generic", "7.0 0", "7.0\n", "-7"] {
            assert!(!is_version(wrong), "{wrong}");
        }
    }

    /// A module's file, as far as it is read here: the build in digits, and lines of its own words.
    fn module(build: &str, words: &[&str]) -> Vec<u8> {
        let mut file = b"\x7fELF and more\0vermagic=7.0.0-44-generic SMP preempt\0".to_vec();
        for word in words {
            file.extend([word.as_bytes(), b"\0"].concat());
        }
        file.extend(BUILD_NOTE);
        file.extend((0..40).step_by(2).map(|at| u8::from_str_radix(&build[at..at + 2], 16).expect("digits")));
        file.extend(b"code");
        file
    }

    /// The image of Linux 7.0.0-44 with these files in place of the right ones.
    fn image(others: &[(&str, Vec<u8>)]) -> Vec<u8> {
        let right = [
            ("modules/virtax_host.ko", module(&"0".repeat(40), &["virtax_keep_format=004 064"])),
            (
                "modules/kvm.ko",
                module(
                    "4ee072af9fbebf3f59c8928d24ef69a9b48281ae",
                    &["parmtype=ignore_msrs:bool", "parmtype=tdp_mmu:bool"],
                ),
            ),
            ("modules/kvm-amd.ko", module("0c089c347a14476003987f3599034744ef965286", &["parmtype=avic:bool"])),
        ];
        let files: Vec<(&str, &[u8])> = right
            .iter()
            .map(|(name, file)| {
                let other = others.iter().find(|(other, _)| other == name);
                (*name, other.map_or(&**file, |(_, file)| &**file))
            })
            .collect();
        archive::pack(&files)
    }

    fn refused(others: &[(&str, Vec<u8>)]) -> String {
        let wrong = fits(&image(&[]), &image(others), OURS, VERSION);
        assert_eq!(wrong.len(), 1, "{wrong:?}");
        wrong[0].clone()
    }

    #[test]
    fn a_linux_that_can_go_on_with_all_of_it_is_taken() {
        assert_eq!(fits(&image(&[]), &image(&[]), OURS, VERSION), Vec::<String>::new());
    }

    #[test]
    fn a_module_that_cannot_read_the_kept_memory_is_refused() {
        let with = |words: &[&str]| vec![("modules/virtax_host.ko", module(&"0".repeat(40), words))];
        for other in ["005 064", "004 056", "004 0640", ""] {
            let why = refused(&with(&[&format!("virtax_keep_format={other}")]));
            assert!(why.contains(&format!("format {other}, and that of this server has format 004 064")), "{why}");
        }
        assert!(refused(&with(&["a word"])).contains("does not say which kept memory"));
        // An image with no module in that file.
        let wrong = fits(&image(&[]), &image(&[("modules/virtax_host.ko", Vec::new())]), OURS, VERSION);
        assert!(wrong.iter().any(|why| why.contains("does not say which kept memory")), "{wrong:?}");
    }

    #[test]
    fn a_kvm_of_another_build_or_with_other_settings_is_refused() {
        let right = "0c089c347a14476003987f3599034744ef965286";
        let with = |build: &str, words: &[&str]| vec![("modules/kvm-amd.ko", module(build, words))];
        assert!(refused(&with(&right.replace("0c", "0d"), &["parmtype=avic:bool"])).contains("kvm_amd of this Linux"));
        let more = refused(&with(right, &["parmtype=avic:bool", "parmtype=other:int"]));
        assert!(more.ends_with("has the new setting other"), "{more}");
        assert!(refused(&with(right, &[])).ends_with("has no setting avic"));
        let silent = [("modules/kvm-amd.ko", b"parmtype=avic:bool\0vermagic=7.0.0-44-generic \0".to_vec())];
        assert!(refused(&silent).contains("does not say which build"));
    }

    #[test]
    fn a_module_for_another_linux_is_refused() {
        let ours = module(&"0".repeat(40), &["virtax_keep_format=004 064"]);
        let other = String::from_utf8_lossy(&ours).replace("7.0.0-44-generic", "7.0.0-56-generic").into_bytes();
        let why = refused(&[("modules/virtax_host.ko", other)]);
        assert_eq!(
            why,
            "modules/virtax_host.ko in the image for Linux 7.0.0-44-generic is one for Linux 7.0.0-56-generic"
        );
        // Whatever it is for.
        let more = |file: &'static [u8]| [image(&[]), archive::pack(&[("modules/tun.ko", file)])].concat();
        assert_eq!(fits(&image(&[]), &more(b"\0vermagic=7.0.0-44-generic SMP\0"), OURS, VERSION), Vec::<String>::new());
        assert_eq!(fits(&image(&[]), &more(b"\0vermagic=7.0.0-4 SMP\0"), OURS, VERSION).len(), 1);
        assert_eq!(fits(&image(&[]), &more(b"a module"), OURS, VERSION).len(), 1);
    }

    #[test]
    fn an_image_that_is_none_is_refused() {
        for (now, new) in
            [(b"no archive".to_vec(), image(&[])), (image(&[]), b"no archive".to_vec()), (image(&[]), Vec::new())]
        {
            assert_ne!(fits(&now, &new, OURS, VERSION), Vec::<String>::new());
        }
    }
}
