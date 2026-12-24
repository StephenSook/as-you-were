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
    #[error(transparent)]
    Failed(#[from] io::Error),
}

/// Holds `directory` until what is given here is dropped.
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
