//! The file for each machine that keeps virtax's worker from starting it from its disks (docs/RAISED.md). It is there
//! before anything can go wrong with the machine, and only the worker takes it away.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;
use std::fs::{self, File};
use std::io::Write;
use std::path::{Path, PathBuf};

pub const FOLDER: &str = "/keep/worker";

#[derive(Serialize)]
struct Record<'a> {
    machine: &'a str,
    mode: &'a str,
    from: &'a str,
    boot: &'a str,
    owner: Option<u64>,
    until: &'a str,
    why: Option<&'a str>,
    socket: Option<&'a Path>,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    handed_out: bool,
}

/// What counts of a file that was written after an earlier crash.
#[derive(Deserialize)]
struct Old {
    boot: String,
    why: Option<String>,
}

pub struct Files {
    pub folder: PathBuf,
    /// The boot id of the Linux that died, and of this one.
    pub from: String,
    pub boot: String,
    /// The machines whose state was handed out for a move, so that they may have run on another server since.
    pub handed_out: BTreeSet<String>,
}

impl Files {
    /// Why this machine had not gone on in the Linux that died now. The file is still there, so nobody has stopped it, and
    /// the worker did not start it: it did not run there, and nothing of it can go on.
    pub fn stayed_down(&self, machine: &str) -> Option<String> {
        let old = fs::read(self.folder.join(format!("{machine}.json"))).ok()?;
        let old: Old = serde_json::from_slice(&old).ok()?;
        old.why.filter(|_| old.boot == self.from)
    }

    /// Every processor of the dead Linux has stopped when this program runs, so a person's stop is enough to free a
    /// machine that does not go on.
    pub fn write(&self, machine: &str, why: Option<&str>, socket: Option<&Path>) -> Result<(), String> {
        let (from, boot) = (&*self.from, &*self.boot);
        let handed_out = self.handed_out.contains(machine);
        let record = Record { machine, mode: "keep", from, boot, owner: None, until: "stop", why, socket, handed_out };
        let path = self.folder.join(format!("{machine}.json"));
        let write = || -> std::io::Result<()> {
            fs::create_dir_all(&self.folder)?;
            let new = path.with_extension("new");
            let mut file = File::create(&new)?;
            file.write_all(&serde_json::to_vec(&record)?)?;
            file.sync_all()?;
            fs::rename(&new, &path)?;
            File::open(&self.folder)?.sync_all()
        };
        write().map_err(|error| format!("{}: {error}", path.display()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A file that the worker's own tests read.
    const EXAMPLE: &str = include_str!("../../../docs/raised/mch_comes_back.json");

    #[test]
    fn the_file_is_the_one_that_the_worker_reads() {
        let folder = std::env::temp_dir().join(format!("raise-next-files-{}", std::process::id()));
        let read = |text: &str| serde_json::from_str::<serde_json::Value>(text).expect("an object");
        let written = |name: &str| read(&fs::read_to_string(folder.join(format!("{name}.json"))).expect("a file"));
        let example = read(EXAMPLE);
        let field = |name: &str| example[name].as_str().expect("a text").to_owned();
        let handed_out = ["two".to_owned()].into();
        let files = Files { folder: folder.clone(), from: field("from"), boot: field("boot"), handed_out };
        files.write(&field("machine"), None, Some(Path::new(&field("socket")))).expect("written");
        assert_eq!(written(&field("machine")), example);

        files.write("two", Some("its tap is \"down\""), Some(Path::new("/run/virtax/vmm/two.sock"))).expect("written");
        let two = written("two");
        assert_eq!((two["why"].as_str(), two["until"].as_str()), (Some("its tap is \"down\""), Some("stop")));
        assert_eq!(two["socket"], "/run/virtax/vmm/two.sock");
        assert_eq!(two["handed_out"], true);
        // The worker reads every file that ends with .json, so nothing half written has that ending.
        assert_eq!(fs::read_dir(&folder).expect("the folder").count(), 2);
        fs::remove_dir_all(folder).expect("removed");
    }

    #[test]
    fn a_machine_that_was_down_when_the_server_crashed_again_stays_down() {
        let folder = std::env::temp_dir().join(format!("raise-next-down-{}", std::process::id()));
        let linux = |from: &str, boot: &str| Files {
            folder: folder.clone(),
            from: from.into(),
            boot: boot.into(),
            handed_out: [].into(),
        };
        let (second, third) = (linux("a", "b"), linux("b", "c"));
        assert_eq!(third.stayed_down("one"), None);
        second.write("one", Some("its tap is not there"), None).expect("written");
        assert_eq!(third.stayed_down("one").as_deref(), Some("its tap is not there"));
        // One that went on, and an old file about another Linux.
        second.write("two", None, None).expect("written");
        assert_eq!(third.stayed_down("two"), None);
        assert_eq!(linux("x", "y").stayed_down("one"), None);
        fs::write(folder.join("half.json"), "{\"boot\":").expect("written");
        assert_eq!(third.stayed_down("half"), None);
        fs::remove_dir_all(folder).expect("removed");
    }

    #[test]
    #[ignore = "needs root, for a file system of its own"]
    fn a_full_disk_has_room_for_every_machine_when_the_spare_file_is_deleted() {
        let base = std::env::temp_dir().join(format!("raise-next-full-{}", std::process::id()));
        let (image, disk) = (base.join("image"), base.join("keep"));
        fs::create_dir_all(&disk).expect("a folder");
        File::create(&image).and_then(|file| file.set_len(64 << 20)).expect("a file");
        let run = |program: &str, words: &[&std::ffi::OsStr]| {
            let done = std::process::Command::new(program).args(words).status();
            assert!(done.is_ok_and(|status| status.success()), "{program}");
        };
        // With the words of raise/install/keep.sh.
        let words = "-q -F -t ext4 -b 4096 -m 0".split(' ').map(std::ffi::OsStr::new);
        run("mke2fs", &words.chain([image.as_os_str()]).collect::<Vec<_>>());
        run("mount", &["-o".as_ref(), "loop,sync".as_ref(), image.as_os_str(), disk.as_os_str()]);

        let spare = disk.join("raise/spare");
        raise_first::spare::keep(&spare).expect("a spare file");
        let mut full = File::create(disk.join("full")).expect("a file");
        // The last blocks are taken one by one.
        for piece in [1 << 20, 4096] {
            while full.write_all(&vec![1; piece]).is_ok() {}
        }
        let files = Files { folder: disk.join("worker"), from: "a".into(), boot: "b".into(), handed_out: [].into() };
        let write = |machine: &&str| files.write(machine, None, Some(Path::new("/run/one.sock")));
        let machines = ["one", "two", "three"];
        let first = machines.iter().try_for_each(write);
        assert!(first.as_ref().is_err_and(|why| why.contains("No space left on device")), "{first:?}");

        assert_eq!(raise_first::spare::give_back(&spare), Ok(true));
        assert_eq!(machines.iter().try_for_each(write), Ok(()));
        for machine in machines {
            let text = fs::read_to_string(disk.join("worker").join(format!("{machine}.json"))).expect("its file");
            assert_eq!(serde_json::from_str::<serde_json::Value>(&text).expect("whole")["machine"], machine);
        }
        drop(full);
        run("umount", &[disk.as_os_str()]);
        fs::remove_dir_all(base).expect("removed");
    }

    #[test]
    fn a_folder_that_takes_nothing_is_named() {
        let files = Files { folder: "/proc/none".into(), from: "a".into(), boot: "b".into(), handed_out: [].into() };
        assert!(files.write("one", None, None).is_err_and(|why| why.starts_with("/proc/none/one.json: ")));
    }
}
