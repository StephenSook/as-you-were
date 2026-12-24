//! A kept directory is one vmm's for as long as that vmm lives: another one
//! would take away files that the first has mapped, or run its machine twice.

use std::fs::{File, TryLockError};
use std::io;
use std::os::unix::fs::MetadataExt;
use std::path::Path;
use std::sync::{Arc, Mutex, Weak};
use std::time::{Duration, Instant};

use crate::vm::bus::lock;

/// How long the end of the vmm before is waited for: a kill lets go of its
/// files only when its machine's memory is given back.
const PATIENCE: Duration = Duration::from_secs(2);

/// A directory, by its file system and number.
type Is = (u64, u64);

/// What this vmm holds: it holds a directory through every start of its
/// machine.
static HOLDS: Mutex<Vec<(Is, Weak<File>)>> = Mutex::new(Vec::new());

#[derive(Debug, thiserror::Error)]
pub enum NotHeld {
    #[error("another vmm that lives keeps its machine there")]
    ByAnother,
    /// So no other vmm has it either.
    #[error("there is no such directory, and it cannot be made: {0}")]
    Nowhere(io::Error),
    #[error(transparent)]
    Failed(#[from] io::Error),
}

/// Holds `directory` until what is given here is dropped, and makes it when it
/// is not there. A vmm does it before it runs a machine that is to be kept
/// there, whether that machine can then be kept or not.
pub fn own(directory: &Path) -> Result<Arc<File>, NotHeld> {
    loop {
        if let Err(error) = std::fs::create_dir_all(directory) {
            let none = directory.symlink_metadata().is_err_and(|error| {
                matches!(
                    error.kind(),
                    io::ErrorKind::NotFound | io::ErrorKind::NotADirectory
                )
            });
            return Err(match none {
                true => NotHeld::Nowhere(error),
                false => NotHeld::Failed(error),
            });
        }
        match hold(directory) {
            // Another vmm took it away since: its machine is over.
            Err(NotHeld::Failed(error)) if error.kind() == io::ErrorKind::NotFound => {}
            held => return held,
        }
    }
}

/// Lets go of `directory`, which has nothing of a machine any more, and takes
/// it away. A crash before that leaves an empty one, which is no machine.
pub fn leave(directory: &Path, owned: Arc<File>) {
    if let Err(error) = std::fs::remove_dir(directory) {
        tracing::warn!(directory = %directory.display(), %error, "the directory of a machine that is over cannot be taken away");
    }
    drop(owned);
}

/// As [`own`], of a directory that is there.
pub fn hold(directory: &Path) -> Result<Arc<File>, NotHeld> {
    let file = File::open(directory)?;
    let metadata = file.metadata()?;
    let is: Is = (metadata.dev(), metadata.ino());
    let mut holds = lock(&HOLDS);
    holds.retain(|(_, held)| held.strong_count() > 0);
    let known = holds.iter().find(|(held, _)| *held == is);
    if let Some(held) = known.and_then(|(_, held)| held.upgrade()) {
        return Ok(held);
    }
    let since = Instant::now();
    while let Err(error) = file.try_lock() {
        match error {
            TryLockError::WouldBlock if since.elapsed() < PATIENCE => {
                std::thread::sleep(Duration::from_millis(5));
            }
            TryLockError::WouldBlock => return Err(NotHeld::ByAnother),
            TryLockError::Error(error) => return Err(error.into()),
        }
    }
    // The vmm before may have taken it away as it let go of it.
    let there = directory.metadata()?;
    if (there.dev(), there.ino()) != is {
        return Err(io::Error::from(io::ErrorKind::NotFound).into());
    }
    let held = Arc::new(file);
    holds.push((is, Arc::downgrade(&held)));
    Ok(held)
}

/// Has this vmm not know that it holds `directory`, as another one does not.
#[cfg(test)]
pub fn forget(directory: &Path) {
    let metadata = std::fs::metadata(directory).unwrap();
    let is: Is = (metadata.dev(), metadata.ino());
    lock(&HOLDS).retain(|(held, _)| *held != is);
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A vmm can wait for a directory that the one before takes away with the
    /// last of its machine: it would hold one that no other vmm can see.
    #[test]
    fn a_directory_that_was_taken_away_meanwhile_is_made_and_held_anew() {
        let machines = tempfile::tempdir().unwrap();
        let directory = machines.path().join("one");
        let before = own(&directory).unwrap();
        forget(&directory);
        let waits = std::thread::spawn({
            let directory = directory.clone();
            move || own(&directory)
        });
        // Until it has opened it.
        let is = std::fs::metadata(&directory).unwrap().ino();
        while opened(is) < 2 {
            std::thread::sleep(Duration::from_millis(1));
        }
        std::fs::remove_dir(&directory).unwrap();
        drop(before);
        let held = waits.join().unwrap().unwrap();
        let (holds, there) = (held.metadata().unwrap(), directory.metadata().unwrap());
        assert_eq!((holds.dev(), holds.ino()), (there.dev(), there.ino()));
        forget(&directory);
        let another = own(&directory);
        assert!(matches!(another, Err(NotHeld::ByAnother)), "{another:?}");
    }

    /// How often this process has the file with the number `is` open.
    fn opened(is: u64) -> usize {
        let files = std::fs::read_dir("/proc/self/fd").unwrap();
        files
            .filter(|file| {
                let metadata = std::fs::metadata(file.as_ref().unwrap().path());
                metadata.is_ok_and(|metadata| metadata.ino() == is)
            })
            .count()
    }
}
