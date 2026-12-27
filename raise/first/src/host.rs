//! virtax's kernel module, which knows whose each page of the kept memory is. The second Linux loads the very same
//! build of it, with the same words for that memory, and it finds there again what it had before the crash.

use std::fs::{self, DirBuilder, File, OpenOptions};
use std::io::{self, Write};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt};
use std::path::Path;

use serde::Serialize;

pub const NAME: &str = "virtax_host";
pub const SYS: &str = "/sys/module/virtax_host";
const CONTROL: &str = "/dev/virtax-control";
/// Where the kept memory is and how it is laid out. A second Linux never gets `keep_anew`: with it the module would
/// throw away what is there.
const WORDS: [&str; 3] = ["keep_at", "keep_size", "keep_room"];

/// The module writes over what the crash path wrote when it loads, and again as soon as the first machine is kept
/// anew. So all of the crash path's room is copied here before, and whoever goes on with the machines reads the copy:
/// the same bytes from the room's start on. It has the registers of machines in it, so it is taken away after the last.
pub const ROOM: &str = "/run/raise/room";

/// The request VIRTAX_KEEP_STATUS of the module, whose number has the size of the answer in it.
const KEEP_STATUS: libc::Ioctl = 0xc030_7811_u32 as libc::Ioctl;

#[repr(C)]
#[derive(Debug, Default)]
struct Status {
    size: u64,
    /// The bytes that it can give out now, of `pages` bytes that it can give out at all.
    free: u64,
    layers: u64,
    regions: u64,
    pages: u64,
    armed: u32,
    found: u32,
}

/// What the module of the dead Linux had in the kept memory.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Found {
    pub regions: u64,
    pub layers: u64,
    /// The memory that these have in use.
    pub bytes: u64,
}

fn read(path: &Path) -> Result<String, String> {
    fs::read_to_string(path).map(|text| text.trim().to_owned()).map_err(|error| format!("{}: {error}", path.display()))
}

/// The words with which the module that runs has to load again, as `virtax_host.keep_at=N`.
pub fn settings(module: &Path) -> Result<Vec<String>, String> {
    let one = |word: &&str| Ok(format!("{NAME}.{word}={}", read(&module.join("parameters").join(word))?));
    WORDS.iter().map(one).collect()
}

/// How many bytes the crash path's room has, by these words.
pub fn room(settings: &str) -> Result<usize, String> {
    let mut found = settings.lines().filter_map(|line| line.strip_prefix(NAME)?.strip_prefix(".keep_room="));
    let bytes = found.next().ok_or("nothing says how large the crash path's room is")?;
    bytes.parse().map_err(|error| format!("the crash path's room of {bytes} bytes: {error}"))
}

/// The note that names the build of the module that runs. The file that it came from has the same bytes in it.
pub fn build(module: &Path) -> Result<Vec<u8>, String> {
    let path = module.join("notes/.note.gnu.build-id");
    match fs::read(&path) {
        Ok(note) if note.len() > 16 => Ok(note),
        Ok(_) => Err(format!("{} names no build", path.display())),
        Err(error) => Err(format!("{}: {error}", path.display())),
    }
}

/// Copies the crash path's room to a file that only root can read.
pub fn save(room: &[u8], copy: &Path) -> Result<(), String> {
    let failed = |error: io::Error| format!("{}: {error}", copy.display());
    if let Some(folder) = copy.parent() {
        DirBuilder::new().recursive(true).mode(0o700).create(folder).map_err(failed)?;
    }
    let mut file = OpenOptions::new().write(true).create_new(true).mode(0o600).open(copy).map_err(failed)?;
    file.write_all(room).map_err(failed)
}

/// Whether the copy has what is in the room now.
pub fn same(room: &[u8], copy: &Path) -> Result<(), String> {
    match fs::read(copy) {
        Ok(there) if there == room => Ok(()),
        Ok(_) => Err(format!("{} is not what the crash path wrote", copy.display())),
        Err(error) => Err(format!("{}: {error}", copy.display())),
    }
}

/// What the module found, once it has loaded. Anything but "all of it" is a reason not to go on.
pub fn found(module: &Path) -> Result<Found, String> {
    let state = read(&module.join("parameters/keep_state"))?;
    if state != "armed" {
        return Err(format!("the kept memory is not used again: {state}"));
    }
    let failed = |error: io::Error| format!("{CONTROL}: {error}");
    let control = File::options().read(true).write(true).open(CONTROL).map_err(failed)?;
    let mut status = Status::default();
    // SAFETY: the request's number has the size of this struct in it, so the module writes no more than that.
    if unsafe { libc::ioctl(control.as_raw_fd(), KEEP_STATUS, &raw mut status) } != 0 {
        return Err(failed(io::Error::last_os_error()));
    }
    judge(&status)
}

fn judge(status: &Status) -> Result<Found, String> {
    if status.armed != 1 || status.found != 1 {
        return Err("virtax's module found nothing of the dead Linux in the kept memory".into());
    }
    let bytes = status.pages.checked_sub(status.free);
    let bytes = bytes.ok_or("virtax's module says that more of the kept memory is free than there is")?;
    Ok(Found { regions: status.regions, layers: status.layers, bytes })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::PermissionsExt;
    use std::path::PathBuf;

    struct Folder(PathBuf);

    impl Folder {
        fn new(name: &str) -> Folder {
            let path = std::env::temp_dir().join(format!("raise-host-{name}-{}", std::process::id()));
            fs::create_dir_all(path.join("parameters")).expect("a new folder");
            Folder(path)
        }

        fn say(&self, word: &str, value: &str) {
            fs::write(self.0.join("parameters").join(word), value).expect("a file");
        }
    }

    impl Drop for Folder {
        fn drop(&mut self) {
            drop(fs::remove_dir_all(&self.0));
        }
    }

    #[test]
    fn the_words_are_those_of_the_module_that_runs() {
        let folder = Folder::new("words");
        for (word, value) in [("keep_at", "4294967296\n"), ("keep_size", "1073741824\n"), ("keep_anew", "Y\n")] {
            folder.say(word, value);
        }
        assert!(settings(&folder.0).expect_err("one is missing").contains("keep_room"));
        folder.say("keep_room", "16777216\n");
        let words = settings(&folder.0).expect("all are there");
        let wanted = ["keep_at=4294967296", "keep_size=1073741824", "keep_room=16777216"];
        assert_eq!(words, wanted.map(|word| format!("virtax_host.{word}")));
        assert_eq!(room(&words.join("\n")), Ok(16 << 20));
        assert!(room("virtax_host.keep_at=1").is_err());
        assert!(room("virtax_host.keep_room=x").is_err());
    }

    #[test]
    fn only_the_whole_room_is_a_copy() {
        let folder = Folder::new("room");
        let copy = folder.0.join("new/room");
        let mut room = vec![7; 100_000];
        assert!(same(&room, &copy).is_err());
        save(&room, &copy).expect("a copy");
        assert_eq!(fs::metadata(&copy).expect("the copy").permissions().mode() & 0o777, 0o600);
        assert_eq!(same(&room, &copy), Ok(()));
        assert!(save(&room, &copy).is_err(), "one that is there already is somebody else's");
        room[99_999] = 8;
        assert!(same(&room, &copy).expect_err("one byte").contains("is not what the crash path wrote"));
        assert!(same(&room[..99_999], &copy).is_err());
    }

    #[test]
    fn a_module_that_found_nothing_is_a_reason() {
        let status = |armed, found| Status { size: 9, free: 5, regions: 2, layers: 3, pages: 8, armed, found };
        assert_eq!(judge(&status(1, 1)), Ok(Found { regions: 2, layers: 3, bytes: 3 }));
        assert!(judge(&Status { free: 9, ..status(1, 1) }).is_err());
        assert!(judge(&status(1, 0)).is_err());
        assert!(judge(&status(0, 0)).is_err());
        let folder = Folder::new("state");
        folder.say("keep_state", "8 bytes at 0x10 are not used: it is too large\n");
        assert!(found(&folder.0).expect_err("not armed").ends_with("not used: it is too large"));
    }

    #[test]
    fn the_request_has_the_size_of_the_answer() {
        assert_eq!((KEEP_STATUS as usize >> 16) & 0x3fff, size_of::<Status>());
    }
}
