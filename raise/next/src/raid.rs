//! A file system that lies on two drives with the same content (RAID1 of md), as rented servers often have it. The
//! running server writes down which drives those are. The second Linux puts them together by what md offers in /sys, so
//! nothing of the server's own system has to be there for it.
//!
//! The two drives may differ in what was on its way at the crash. md makes them equal again, and that is hours of work
//! for a drive. It is held back until the machines go on: they come first.

use serde::{Deserialize, Serialize};
use std::fs::{self, File};
use std::os::unix::fs::FileExt;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

/// Makes an array by its name. md is a part of Ubuntu's kernel, and only the module for RAID1 is loaded.
const NEW: &str = "/sys/module/md_mod/parameters/new_array";
const BLOCK: &str = "/sys/class/block";
/// The module of the kernel that knows RAID1.
pub const DRIVER: &str = "raid1";
/// How long the other drives are waited for when one is there. A drive that comes later has to be made equal as a whole.
const ALONE: Duration = Duration::from_secs(3);

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Raid {
    /// As the dead Linux called it. The new one gives it the same name.
    pub name: String,
    /// Where on a drive its record lies, as md counts it: 1.0 at the end, 1.1 at the begin, 1.2 at 4096.
    pub version: String,
    /// The own ids of the drives that were good. A drive of another array has another one.
    pub drives: Vec<String>,
}

/// 16 bytes, as such ids are written.
pub fn text(bytes: &[u8]) -> String {
    let mut id = String::new();
    for (at, byte) in bytes.iter().enumerate() {
        if matches!(at, 4 | 6 | 8 | 10) {
            id.push('-');
        }
        id.push_str(&format!("{byte:02x}"));
    }
    id
}

/// The drive's own id in md's record on it. `None`: there is no record, or the drive cannot be read.
fn record(drive: &Path, version: &str) -> Option<String> {
    let file = File::open(drive).ok()?;
    let at = match version {
        "1.1" => 0,
        "1.2" => 4096,
        "1.0" => {
            // The last 8 KiB that begin at a multiple of 4 KiB.
            let size = std::io::Seek::seek(&mut &file, std::io::SeekFrom::End(0)).ok()?;
            (size.checked_sub(8192)?) & !4095
        }
        _ => return None,
    };
    let mut head = [0; 184];
    file.read_exact_at(&mut head, at).ok()?;
    let good = head[..4] == 0xa92b_4efc_u32.to_le_bytes() && head[4..8] == 1_u32.to_le_bytes();
    good.then(|| text(&head[168..]))
}

/// Whether a part with these words of the kernel has all that was written. One can be "faulty" and "in_sync" at once,
/// while a block that it could not write is not noted yet (drivers/md/md.c, state_show).
fn is_good(state: &str) -> bool {
    let has = |word| state.trim().split(',').any(|one| one == word);
    has("in_sync") && !has("faulty")
}

impl Raid {
    /// The array that this block device of the running server is, and the drives it is made of. `device` is its folder
    /// in /sys, and `dev` is /dev. One that this program could not bring back is an error.
    pub fn describe(device: &Path, dev: &Path) -> Result<(Self, Vec<PathBuf>), String> {
        let name = device.file_name().unwrap_or_default().to_string_lossy().into_owned();
        let about = |what: &str| {
            let path = device.join("md").join(what);
            fs::read_to_string(&path)
                .map(|text| text.trim().to_owned())
                .map_err(|error| format!("{name}: {what}: {error}"))
        };
        let level = about("level")?;
        if level != "raid1" {
            return Err(format!("{name} is a {level}, and of drives that are put together only a raid1 is known here"));
        }
        let version = about("metadata_version")?;
        if !matches!(version.as_str(), "1.0" | "1.1" | "1.2") {
            return Err(format!(
                "{name} has its record in the form {version}, and only 1.0, 1.1 and 1.2 are known here"
            ));
        }
        let shape = about("reshape_position")?;
        if shape != "none" {
            return Err(format!("{name} is being given another shape. Wait until that is done"));
        }
        let folder = device.join("md");
        let parts = fs::read_dir(&folder).map_err(|error| format!("{}: {error}", folder.display()))?;
        let mut raid = Self { name, version, drives: Vec::new() };
        let mut ways = Vec::new();
        for part in parts.filter_map(|part| Some(part.ok()?.path())) {
            if !part.file_name().unwrap_or_default().as_encoded_bytes().starts_with(b"dev-") {
                continue;
            }
            let state = fs::read_to_string(part.join("state")).unwrap_or_default();
            if !is_good(&state) {
                continue;
            }
            let way = part.join("block").canonicalize().map_err(|error| format!("{}: {error}", part.display()))?;
            let drive = dev.join(way.file_name().unwrap_or_default());
            let own = record(&drive, &raid.version);
            raid.drives.push(own.ok_or_else(|| format!("{} has no record of {}", drive.display(), raid.name))?);
            ways.push(way);
        }
        let all = fs::read_to_string(folder.join("raid_disks")).unwrap_or_default();
        if all.trim().parse() != Ok(raid.drives.len()) || raid.drives.is_empty() {
            let (name, good) = (&raid.name, raid.drives.len());
            return Err(format!("{name} runs on {good} of its {} drives. Put that right first", all.trim()));
        }
        Ok((raid, ways))
    }

    /// Those of its drives that are there now, as devices.
    fn there(&self) -> Vec<PathBuf> {
        let Ok(blocks) = fs::read_dir(BLOCK) else { return Vec::new() };
        let mut found: Vec<(String, bool, PathBuf)> = Vec::new();
        for entry in blocks.filter_map(Result::ok).filter(|entry| *entry.file_name() != *self.name) {
            let device = Path::new("/dev").join(entry.file_name());
            if let Some(own) = record(&device, &self.version)
                && self.drives.contains(&own)
            {
                found.push((own, !entry.path().join("partition").exists(), device));
            }
        }
        // A record at the end of the last partition can stand at the end of the whole drive too. The partition is meant.
        found.sort();
        found.dedup_by(|next, first| next.0 == first.0);
        found.into_iter().map(|(_, _, device)| device).collect()
    }

    /// Puts it together. Nothing is written on it before somebody mounts it, and the drives are not made equal before
    /// `release`. The second one says what is wrong with it although it runs.
    pub fn start(&self, patience: Duration) -> Result<(PathBuf, Option<String>), String> {
        let (since, mut first) = (Instant::now(), None);
        let drives = loop {
            let drives = self.there();
            if drives.len() >= self.drives.len() {
                break drives;
            }
            if !drives.is_empty() && first.get_or_insert_with(Instant::now).elapsed() > ALONE {
                break drives;
            }
            if since.elapsed() > patience {
                return Err(format!("none of the {} drives of {} came up", self.drives.len(), self.name));
            }
            std::thread::sleep(Duration::from_millis(2));
        };
        let folder = Path::new(BLOCK).join(&self.name).join("md");
        let put = |path: PathBuf, value: &str| {
            fs::write(&path, value).map_err(|error| format!("{}: {value}: {error}", path.display()))
        };
        put(NEW.into(), &self.name)?;
        put(folder.join("metadata_version"), &self.version)?;
        let mut taken = 0;
        let mut trouble = Vec::new();
        for drive in &drives {
            let number = Path::new(BLOCK).join(drive.file_name().unwrap_or_default()).join("dev");
            let number = fs::read_to_string(&number).map_err(|error| format!("{}: {error}", number.display()));
            match number.and_then(|number| put(folder.join("new_dev"), number.trim())) {
                Ok(()) => taken += 1,
                Err(why) => trouble.push(why),
            }
        }
        if taken == 0 {
            return Err(format!("{} takes none of its drives: {}", self.name, trouble.join("; ")));
        }
        put(folder.join("array_state"), "read-auto")?;
        put(folder.join("sync_action"), "frozen")?;
        // md itself leaves out a drive that missed what the others got.
        let missing = fs::read_to_string(folder.join("degraded")).unwrap_or_default();
        if missing.trim() != "0" {
            let of = self.drives.len();
            trouble.insert(0, format!("{} RUNS WITHOUT {} OF ITS {of} DRIVES", self.name, missing.trim()));
        }
        let trouble = (!trouble.is_empty()).then(|| trouble.join("; "));
        Ok((Path::new("/dev").join(&self.name), trouble))
    }

    /// Its drives may be made equal again from now on.
    pub fn release(&self) -> Result<(), String> {
        let path = Path::new(BLOCK).join(&self.name).join("md/sync_action");
        fs::write(&path, "idle").map_err(|error| format!("{}: {error}", path.display()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn drive(name: &str, version: &str, size: usize) -> PathBuf {
        let mut bytes = vec![0; size];
        let at = match version {
            "1.0" => (size - 8192) & !4095,
            "1.1" => 0,
            _ => 4096,
        };
        bytes[at..at + 4].copy_from_slice(&[0xfc, 0x4e, 0x2b, 0xa9]);
        bytes[at + 4] = 1;
        bytes[at + 168..at + 184].copy_from_slice(&[0xbb; 16]);
        let path = std::env::temp_dir().join(format!("raise-next-raid-{name}-{}", std::process::id()));
        fs::write(&path, bytes).expect("a drive");
        path
    }

    #[test]
    fn the_record_is_found_where_each_form_has_it() {
        let own = text(&[0xbb; 16]);
        // 1.0 stands at the end, and the end of a drive is no multiple of 4 KiB at times.
        for (version, size) in [("1.0", 65536), ("1.0", 65536 + 512), ("1.1", 65536), ("1.2", 65536)] {
            let path = drive("place", version, size);
            assert_eq!(record(&path, version).as_ref(), Some(&own), "{version} {size}");
            let others = ["1.0", "1.1", "1.2", "0.90"].into_iter().filter(|other| *other != version);
            for other in others {
                assert_eq!(record(&path, other), None, "{version} read as {other}");
            }
            fs::remove_file(&path).expect("the drive");
        }
        assert_eq!(record(Path::new("/nowhere"), "1.2"), None);
        // Smaller than the place at the end.
        let small = std::env::temp_dir().join(format!("raise-next-raid-small-{}", std::process::id()));
        fs::write(&small, [0; 512]).expect("a drive");
        assert_eq!(record(&small, "1.0"), None);
        fs::remove_file(&small).expect("the drive");
    }

    #[test]
    fn a_part_with_an_error_is_no_good_one() {
        for (state, good) in [
            ("in_sync\n", true),
            ("in_sync,write_mostly\n", true),
            ("faulty,in_sync,blocked\n", false),
            ("faulty\n", false),
            ("spare\n", false),
            ("", false),
        ] {
            assert_eq!(is_good(state), good, "{state}");
        }
    }

    #[test]
    fn an_id_is_written_as_everybody_writes_it() {
        assert_eq!(text(&(1..17).collect::<Vec<u8>>()), "01020304-0506-0708-090a-0b0c0d0e0f10");
    }
}
