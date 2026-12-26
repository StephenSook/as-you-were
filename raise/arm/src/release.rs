//! Whether the programs of this server were made together. Each writes down for the next one what it needs after a crash,
//! and an older one does not know all of that: a worker from before took the disk away from a machine that had just come
//! back, and said nothing.

use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File};
use std::io::{self, Read};
use std::os::unix::fs::MetadataExt;
use std::path::Path;

use raise_first::host;
use raise_first::keeps::Keeps;
use sha2::{Digest, Sha256};

use crate::{archive, pace};

/// The programs of the release that was installed: a line for each, `<sha256>  <name>`. For virtax's module, which each
/// server builds for its own kernel, it is the hash of what it is made from.
pub const LIST: &str = "/usr/lib/raise/release";
/// Where the second Linux starts virtax's programs from.
const PROGRAMS: &str = "/usr/local/bin";
/// Where ours are, from which a new image is made.
const OURS: &str = "/usr/lib/raise";
/// The one that carries the connections of a server without machines.
const INGRESS: &str = "virtax-ingress";
/// A list that leaves one of these out says too little.
const NEEDED: [&str; 5] = ["raise", "raise-first", "virtax-vmm", "virtax-worker", host::NAME];
/// What a program has to know to go on with machines after a crash. Where there is no list this is all that can be asked.
const WORDS: [(&str, &[&str]); 2] =
    [("virtax-vmm", &["VIRTAX_KEEP_MACHINES"]), ("virtax-worker", &["VIRTAX_KEEP_MACHINES", "VIRTAX_RAISED_MACHINES"])];
/// Where a module names the hash of what it was made from.
const SOURCE: &[u8] = b"virtax_source=";

#[derive(Debug)]
pub struct Release(BTreeMap<String, String>);

impl Release {
    /// None where there is no list, as on a server that was put together by hand.
    pub fn open() -> Result<Option<Release>, String> {
        match fs::read_to_string(LIST) {
            Ok(text) => Release::read(&text).map(Some),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
            Err(error) => Err(format!("{LIST}: {error}")),
        }
    }

    fn read(text: &str) -> Result<Release, String> {
        let hash = |word: &str| word.len() == 64 && word.bytes().all(|byte| byte.is_ascii_hexdigit());
        let mut all = BTreeMap::new();
        for line in text.lines() {
            let (sha256, name) = line
                .split_once("  ")
                .filter(|(sha256, name)| hash(sha256) && !name.is_empty())
                .ok_or_else(|| format!("{LIST}: this line is no hash and a name: {line}"))?;
            all.insert(name.to_owned(), sha256.to_owned());
        }
        match NEEDED.iter().find(|name| !all.contains_key(**name)) {
            Some(name) => Err(format!("{LIST} does not have {name}")),
            None => Ok(Release(all)),
        }
    }

    /// The reason, when this is not what the list has under that name.
    fn other(&self, name: &str, what: &str, sha256: &str) -> Option<String> {
        (self.0.get(name).map(String::as_str) != Some(sha256)).then(|| format!("{what} is of another build"))
    }

    /// The programs that run, those that the second Linux would start, and those from which its image is made.
    pub fn strangers(&self, keeps: Keeps) -> Vec<String> {
        let mut reasons = Vec::new();
        match sha256(Path::new("/proc/self/exe")) {
            Ok(own) => reasons.extend(self.other("raise", "raise itself", &own)),
            Err(error) => reasons.push(format!("raise itself: {error}")),
        }
        reasons.extend(self.on_drive(Path::new(PROGRAMS), "virtax-", |name| needed(name, keeps)));
        reasons.extend(self.on_drive(Path::new(OURS), "raise-", |name| needed(name, keeps)));
        reasons
    }

    /// The same for the programs in one folder whose names begin like that.
    fn on_drive(&self, folder: &Path, begin: &str, needed: impl Fn(&str) -> bool) -> Vec<String> {
        let mut reasons = Vec::new();
        for name in self.0.keys().filter(|name| name.starts_with(begin)) {
            let file = folder.join(name);
            match sha256(&file) {
                Ok(there) => reasons.extend(self.other(name, &format!("{} on the drive", file.display()), &there)),
                // A release has programs too that not every server needs.
                Err(error) if error.kind() == io::ErrorKind::NotFound && !needed(name) => {}
                Err(error) => reasons.push(format!("{}: {error}", file.display())),
            }
        }
        reasons
    }

    /// What the image brings: its first program, the module that this Linux runs too, and what else the list has of it.
    pub fn image(&self, image: &[u8], keeps: Keeps) -> Vec<String> {
        let Some(files) = archive::files(image) else { return vec!["the image cannot be read".into()] };
        let mut reasons = Vec::new();
        for (file, content) in &files {
            let name = match *file {
                // Lists of kernel modules, each with the name of what needs them. Virtax's own module comes below.
                list if list.starts_with("modules/") => continue,
                "init" => "raise-first",
                "next" => "raise-next",
                other => other.rsplit('/').next().unwrap_or_default(),
            };
            if self.0.contains_key(name) {
                reasons.extend(self.other(name, &format!("{name} in the image"), &pace::sha256(content)));
            }
        }
        if keeps == Keeps::Connections {
            return reasons;
        }
        let module = files.get(format!("modules/{}.ko", host::NAME).as_str()).copied().unwrap_or_default();
        match made_from(module) {
            Some(source) => reasons.extend(self.other(host::NAME, "the kernel module", source)),
            None => reasons.push("the kernel module does not say what it was made from".into()),
        }
        reasons
    }
}

/// Whether a server has to have this program of virtax or of ours. The one for the network says so itself, where it is
/// asked for.
fn needed(name: &str, keeps: Keeps) -> bool {
    match keeps {
        Keeps::Machines => NEEDED.contains(&name) || ["raise-next", "raise-state"].contains(&name),
        Keeps::Connections => [INGRESS, "raise-first", "raise-next"].contains(&name),
    }
}

/// The programs of virtax that run. One that was started before an update runs on as what it was, so it is not enough
/// to look at the drive.
pub fn running(processes: &Path, release: Option<&Release>) -> Vec<String> {
    let all = match fs::read_dir(processes) {
        Ok(all) => all,
        Err(error) => return vec![format!("{}: {error}", processes.display())],
    };
    let (mut reasons, mut right) = (Vec::new(), BTreeSet::new());
    for process in all.flatten() {
        let number = process.file_name().to_string_lossy().into_owned();
        let exe = process.path().join("exe");
        let Ok(path) = fs::read_link(&exe) else { continue };
        let path = path.to_string_lossy().into_owned();
        let name = path.strip_suffix(" (deleted)").unwrap_or(&path).rsplit('/').next().unwrap_or_default();
        if !name.starts_with("virtax-") || by_another(&process.path()) {
            continue;
        }
        // Many monitors run from one file.
        let place = fs::metadata(&exe).ok().map(|found| (found.dev(), found.ino()));
        if place.is_some_and(|place| right.contains(&place)) {
            continue;
        }
        let words = fs::read_to_string(process.path().join("cmdline")).unwrap_or_default();
        let what = format!("{}, process {number},", called(name, &words));
        let judged = match release {
            // One that is no part of the release is somebody else's.
            Some(release) if !release.0.contains_key(name) => continue,
            Some(release) => sha256(&exe).map(|there| release.other(name, &what, &there)),
            None => fs::read(&exe).map(|program| ignorant(name, &what, &program)),
        };
        match judged {
            Ok(None) => right.extend(place),
            Ok(Some(reason)) => reasons.push(reason),
            // It ended while we looked.
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => reasons.push(format!("{what} {error}")),
        }
    }
    reasons
}

/// Whether it says that another user than root runs it. All of virtax's run as root, and any user can give a program one of
/// their names too. One that says nothing may be virtax's.
pub fn by_another(process: &Path) -> bool {
    let status = fs::read(process.join("status")).unwrap_or_default();
    // The name of the process stands there too, and its user can take any bytes for that.
    let status = String::from_utf8_lossy(&status);
    let users = status.lines().find_map(|line| line.strip_prefix("Uid:"));
    users.is_some_and(|users| users.split_whitespace().any(|user| user != "0"))
}

/// The reason, when a program does not have a word that it needs for machines that come back.
fn ignorant(name: &str, what: &str, program: &[u8]) -> Option<String> {
    let (_, words) = WORDS.iter().find(|(known, _)| *known == name)?;
    let word = words.iter().find(|word| find(program, word.as_bytes()).is_none())?;
    Some(format!("{what} is of a build that does not know {word}, so it cannot go on with machines after a crash"))
}

fn find(bytes: &[u8], word: &[u8]) -> Option<usize> {
    bytes.windows(word.len()).position(|part| part == word)
}

/// The storage server is the worker's program with another word.
fn called(name: &str, words: &str) -> String {
    match name {
        "virtax-worker" if words.split('\0').nth(1) == Some("storage") => "the storage server".into(),
        "virtax-worker" => "the worker".into(),
        "virtax-vmm" => "the monitor".into(),
        _ => name.into(),
    }
}

fn made_from(module: &[u8]) -> Option<&str> {
    let at = find(module, SOURCE)? + SOURCE.len();
    std::str::from_utf8(module.get(at..at + 64)?).ok()
}

fn sha256(path: &Path) -> io::Result<String> {
    let (mut file, mut hash, mut part) = (File::open(path)?, Sha256::new(), vec![0; 1 << 20]);
    loop {
        let size = pace::piece(|| {
            let size = file.read(&mut part)?;
            hash.update(&part[..size]);
            Ok::<usize, io::Error>(size)
        })?;
        if size == 0 {
            return Ok(pace::hex(hash));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn list(leave_out: &str) -> String {
        let names = NEEDED.iter().chain(&["raise-net"]).filter(|name| **name != leave_out);
        names.enumerate().map(|(number, name)| format!("{:064x}  {name}\n", number + 1)).collect()
    }

    #[test]
    fn a_list_without_one_of_them_is_none() {
        assert!(Release::read(&list("")).is_ok());
        for name in NEEDED {
            assert!(Release::read(&list(name)).expect_err(name).contains(name));
        }
        assert!(Release::read("").is_err());
        assert!(
            Release::read(&format!("{}12  raise-next\n", list(""))).expect_err("no hash").contains("12  raise-next")
        );
    }

    #[test]
    fn a_server_needs_the_programs_of_what_it_keeps() {
        assert!(needed("virtax-vmm", Keeps::Machines) && !needed("virtax-vmm", Keeps::Connections));
        assert!(!needed(INGRESS, Keeps::Machines) && needed(INGRESS, Keeps::Connections));
        assert!(!needed("virtax-control", Keeps::Machines) && !needed("virtax-control", Keeps::Connections));
    }

    #[test]
    fn another_build_is_named() {
        let release = Release::read(&list("")).expect("a list");
        assert_eq!(release.other("virtax-worker", "the worker", &format!("{:064x}", 4)), None);
        let reason = release.other("virtax-worker", "the worker", &format!("{:064x}", 3)).expect("a reason");
        assert_eq!(reason, "the worker is of another build");
        assert!(release.other("raise-next", "raise-next in the image", &format!("{:064x}", 3)).is_some());
    }

    #[test]
    fn what_another_user_runs_is_not_judged_and_what_cannot_be_looked_at_is() {
        let folder = std::env::temp_dir().join(format!("raise-running-{}", std::process::id()));
        let process = |number: u32, status: Option<&[u8]>| {
            let process = folder.join("proc").join(number.to_string());
            fs::create_dir_all(&process).expect("a folder");
            // Each is a file of its own, or the second one would not be read again.
            let program = folder.join(number.to_string()).join("virtax-vmm");
            fs::create_dir(program.parent().expect("a folder")).expect("a folder");
            fs::write(&program, "an older one").expect("a program");
            std::os::unix::fs::symlink(program, process.join("exe")).expect("a link");
            if let Some(status) = status {
                fs::write(process.join("status"), status).expect("a status");
            }
            process
        };
        process(1, Some(b"Name:\tvirtax-vmm\nUid:\t0\t0\t0\t0\nGid:\t0\t0\t0\t0\n"));
        process(2, Some(b"Name:\tvirtax-vmm\nUid:\t1000\t1000\t1000\t1000\nGid:\t0\t0\t0\t0\n"));
        process(3, Some(b"Name:\tvirtax-vmm\nUid:\t1000\t0\t0\t0\n"));
        process(4, None);
        // A user can give a process any bytes for a name.
        process(5, Some(b"Name:\t\xff\nUid:\t1000\t1000\t1000\t1000\n"));
        // It has ended.
        fs::remove_file(process(6, None).join("exe")).expect("removed");
        let release = Release::read(&list("")).expect("a list");
        let mut said = running(&folder.join("proc"), Some(&release));
        said.sort();
        assert_eq!(said, [1, 4].map(|number| format!("the monitor, process {number}, is of another build")));
        fs::remove_dir_all(&folder).expect("removed");
    }

    #[test]
    fn the_image_is_looked_into() {
        let first = b"the first program";
        let sum = pace::sha256(first);
        let source = "ab".repeat(32);
        let text = list("raise-net").replace(&format!("{:064x}  raise-first", 2), &format!("{sum}  raise-first"));
        let text = text.replace(&format!("{:064x}  {}", 5, host::NAME), &format!("{source}  {}", host::NAME));
        let module = format!("license=GPL\0virtax_source={source}\0");
        let name = format!("modules/{}.ko", host::NAME);
        let order = format!("modules/{}", host::NAME);
        let network = b"the network's program";
        let text = format!("{}  raise-net\n{:064x}  raise-next\n{text}", pace::sha256(network), 9);
        let release = Release::read(&text).expect("a list");
        let with = |first: &[u8], module: &str, network: &[u8]| {
            archive::pack(&[
                ("init", first),
                (&order, b"virtax_host.ko\n"),
                (&name, module.as_bytes()),
                ("bin/raise-net", network),
                ("modules/raise-net", b"dummy.ko\n"),
            ])
        };
        let image = |first: &[u8], module: &str| with(first, module, network);
        let judged = |image: Vec<u8>| release.image(&image, Keeps::Machines);
        assert_eq!(judged(image(first, &module)), [""; 0]);
        assert_eq!(judged(image(b"older", &module)), ["raise-first in the image is of another build"]);
        assert_eq!(judged(with(first, &module, b"older")), ["raise-net in the image is of another build"]);
        // One that is there and empty is no folder.
        assert_eq!(judged(with(first, &module, b"")), ["raise-net in the image is of another build"]);
        assert_eq!(judged(image(b"", &module)), ["raise-first in the image is of another build"]);
        let folder = archive::pack(&[("raise-net/a", b"a file in a folder of that name")]);
        assert_eq!(judged([image(first, &module), folder].concat()), [""; 0]);
        // Linux unpacks an archive behind the first one over it, so a program in there is the one that would run.
        let behind = |name: &str| [image(first, &module), archive::pack(&[(name, b"planted")])].concat();
        assert_eq!(judged(behind("init")), ["raise-first in the image is of another build"]);
        assert_eq!(judged(behind("next")), ["raise-next in the image is of another build"]);
        let other = module.replace("ab", "ac");
        assert_eq!(judged(image(first, &other)), ["the kernel module is of another build"]);
        assert!(judged(image(first, "license=GPL\0"))[0].contains("does not say"));
        // A server without machines has no such module, and all the rest counts there too.
        let bare = |first: &[u8]| archive::pack(&[("init", first)]);
        assert_eq!(release.image(&bare(first), Keeps::Connections), [""; 0]);
        assert_eq!(release.image(&bare(b"older"), Keeps::Connections).len(), 1);
        assert_eq!(judged(bare(first)).len(), 1);
    }

    #[test]
    fn a_program_of_ours_on_the_drive_is_looked_at_too() {
        let root = std::env::temp_dir().join(format!("raise-strangers-{}", std::process::id()));
        fs::create_dir_all(&root).expect("a folder");
        let ours = ["raise-first", "raise-net", "raise-next", "raise-state"];
        let right = pace::sha256(b"right");
        let names: BTreeSet<&str> = NEEDED.into_iter().chain(ours).collect();
        let text: String = names.iter().map(|name| format!("{right}  {name}\n")).collect();
        let release = Release::read(&text).expect("a list");
        for name in ours.iter().chain(&["raise-other", "virtax-vmm"]) {
            fs::write(root.join(name), "right").expect("a program");
        }
        let kept = |keeps| release.on_drive(&root, "raise-", |name| needed(name, keeps));
        let said = || kept(Keeps::Machines);
        assert_eq!(said(), [""; 0]);
        for name in ours {
            for wrong in ["", "older"] {
                fs::write(root.join(name), wrong).expect("a program");
                assert_eq!(said(), [format!("{} on the drive is of another build", root.join(name).display())]);
            }
            fs::write(root.join(name), "right").expect("a program");
        }
        // Without it the next image could not be made, and nothing would say so before that.
        for (name, connections_too) in [("raise-first", true), ("raise-next", true), ("raise-state", false)] {
            fs::remove_file(root.join(name)).expect("removed");
            let reason = format!("{}: No such file or directory (os error 2)", root.join(name).display());
            assert_eq!(said(), [&*reason]);
            assert_eq!(kept(Keeps::Connections).len(), usize::from(connections_too), "{name}");
            fs::write(root.join(name), "right").expect("a program");
        }
        // Who asks this one says that it is not there.
        fs::remove_file(root.join("raise-net")).expect("removed");
        assert_eq!(said(), [""; 0]);
        fs::remove_dir_all(&root).expect("removed");
    }

    #[test]
    fn without_a_list_its_words_tell_an_older_program() {
        let new = b"..VIRTAX_KEEP_MACHINES\0VIRTAX_RAISED_MACHINES\0..";
        assert_eq!(ignorant("virtax-worker", "the worker", new), None);
        assert_eq!(ignorant("virtax-vmm", "the monitor", b"VIRTAX_KEEP_MACHINES"), None);
        assert_eq!(ignorant("virtax-control", "virtax-control", b"nothing of this"), None);
        let reason = ignorant("virtax-worker", "the worker", b"VIRTAX_KEEP_MACHINES").expect("a reason");
        assert!(reason.starts_with("the worker is of a build that does not know VIRTAX_RAISED_MACHINES"));
        assert!(ignorant("virtax-vmm", "the monitor", b"").is_some());
    }

    #[test]
    fn worker_and_storage_server_are_one_program() {
        assert_eq!(
            called("virtax-worker", "/usr/local/bin/virtax-worker\0storage\0--config\0x\0"),
            "the storage server"
        );
        assert_eq!(called("virtax-worker", "/usr/local/bin/virtax-worker\0--config\0x\0"), "the worker");
        assert_eq!(called("virtax-vmm", ""), "the monitor");
    }
}
