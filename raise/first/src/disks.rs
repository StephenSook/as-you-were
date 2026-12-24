//! virtax's storage server keeps what it knows of each open disk in the kept memory. After a crash it uses that only
//! with leave, which names the boot that crashed: without it everything there is put aside as left from an older time,
//! and the machines have no disks. The leave is given here, before that server starts.

use std::fs;
use std::io::{self, Write};
use std::path::Path;

/// Where the storage server keeps it (its VIRTAX_KEEP_STORAGE), and there the boot id of the Linux that kept it.
pub const KEPT: &str = "/keep/storage";
const LIFE: &str = "life";
/// Beside the storage server's sockets. It takes the file away when a worker asks it for the first time.
pub const LEAVE: &str = "/run/virtax/storage/raised";

/// Gives leave to use what the Linux of this boot kept, and says whether it kept anything. What another boot kept is
/// a reason not to go on: the disks of these machines were somewhere else then.
pub fn give_leave(kept: &Path, leave: &Path, boot: &str) -> Result<bool, String> {
    let failed = |what: &Path, error: io::Error| format!("{}: {error}", what.display());
    let mut entries = match fs::read_dir(kept) {
        Ok(entries) => entries,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(false),
        Err(error) => return Err(failed(kept, error)),
    };
    let life = kept.join(LIFE);
    let life = match fs::read_to_string(&life) {
        Ok(life) => life.trim().to_owned(),
        Err(error) if error.kind() == io::ErrorKind::NotFound => {
            return match entries.next() {
                None => Ok(false),
                Some(_) => Err(format!("{} does not say which boot kept the disks in it", kept.display())),
            };
        }
        Err(error) => return Err(failed(&life, error)),
    };
    if life != boot {
        return Err(format!("the disks in {} were kept by boot {life}, and boot {boot} crashed", kept.display()));
    }
    let folder = leave.parent().ok_or_else(|| format!("{} is no file", leave.display()))?;
    fs::create_dir_all(folder).map_err(|error| failed(folder, error))?;
    let part = leave.with_extension("part");
    fs::File::create(&part)
        .and_then(|mut file| writeln!(file, "{boot}"))
        .and_then(|()| fs::rename(&part, leave))
        .map_err(|error| failed(leave, error))?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicU32, Ordering};

    struct Folder(PathBuf);

    impl Folder {
        fn new() -> Folder {
            static NEXT: AtomicU32 = AtomicU32::new(0);
            let name = format!("raise-disks-{}-{}", std::process::id(), NEXT.fetch_add(1, Ordering::Relaxed));
            let path = std::env::temp_dir().join(name);
            fs::create_dir(&path).expect("a new folder");
            Folder(path)
        }

        /// What comes out for boot "b", and the leave that is there afterwards.
        fn leave(&self) -> (Result<bool, String>, Option<String>) {
            let leave = self.0.join("run/storage/raised");
            (give_leave(&self.0.join("kept"), &leave, "b"), fs::read_to_string(leave).ok())
        }

        fn keep(&self, name: &str, text: &str) {
            fs::create_dir_all(self.0.join("kept")).expect("folder");
            fs::write(self.0.join("kept").join(name), text).expect("file");
        }
    }

    impl Drop for Folder {
        fn drop(&mut self) {
            drop(fs::remove_dir_all(&self.0));
        }
    }

    #[test]
    fn the_boot_that_crashed_gets_leave() {
        let folder = Folder::new();
        folder.keep("life", "b\n");
        assert_eq!(folder.leave(), (Ok(true), Some("b\n".into())));
        // A second second Linux after it, whose leave has to be a new one.
        assert_eq!(folder.leave(), (Ok(true), Some("b\n".into())));
    }

    #[test]
    fn another_boot_does_not() {
        let folder = Folder::new();
        folder.keep("life", "a\n");
        let (why, leave) = folder.leave();
        assert!(why.expect_err("another boot").contains("kept by boot a, and boot b crashed"));
        assert_eq!(leave, None);
    }

    #[test]
    fn disks_of_nobody_do_not() {
        let folder = Folder::new();
        assert_eq!(folder.leave(), (Ok(false), None));
        folder.keep("0a1b", "");
        let (why, leave) = folder.leave();
        assert!(why.expect_err("no boot").contains("does not say which boot"));
        assert_eq!(leave, None);
        folder.keep("life", "");
        assert!(folder.leave().0.is_err());
    }
}
