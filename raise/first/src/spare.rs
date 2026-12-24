//! Room on the kept disk that nothing takes until a crash. What brings machines back writes there before it does anything
//! else, and on a full disk its first file would end all of them. So a file waits there whose only use is to be deleted.

use std::ffi::CString;
use std::fs::{self, DirBuilder, File};
use std::io;
use std::mem::MaybeUninit;
use std::os::fd::AsRawFd;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt};
use std::path::Path;

pub const FILE: &str = "/keep/raise/spare";
/// The storage server keeps no further disk with less room than this (`RESERVE` in virtax/worker/storage/src/keep.rs).
pub const LEAST: u64 = 16 << 20;
/// That much for the storage server, and as much again for the records of the comeback.
pub const BYTES: u64 = 2 * LEAST;

/// Puts the file there with all its blocks. What fails leaves nothing behind that takes room.
pub fn keep(file: &Path) -> Result<(), String> {
    let make = || -> io::Result<()> {
        let folder = file.parent().unwrap_or(Path::new("/"));
        DirBuilder::new().recursive(true).mode(0o700).create(folder)?;
        let spare = File::options().write(true).create(true).truncate(false).mode(0o600).open(file)?;
        // SAFETY: an open file. The kernel gives it the blocks that it does not have yet.
        if unsafe { libc::fallocate(spare.as_raw_fd(), 0, 0, BYTES.cast_signed()) } != 0 {
            return Err(io::Error::last_os_error());
        }
        spare.sync_all()?;
        File::open(folder)?.sync_all()
    };
    make().map_err(|error| {
        let left = match fs::remove_file(file) {
            Err(left) if left.kind() != io::ErrorKind::NotFound => format!(", and it stays there half made: {left}"),
            _ => String::new(),
        };
        format!("{}, which makes room for what is written after a crash: {error}{left}", file.display())
    })
}

/// Deletes it, which takes no free block, and says whether it was there. Its room is there when this comes back.
pub fn give_back(file: &Path) -> Result<bool, String> {
    let failed = |error: io::Error| format!("{}: {error}", file.display());
    match fs::remove_file(file) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(false),
        done => done.map_err(failed)?,
    }
    // Its blocks are free only when the file system has written down that it is gone.
    File::open(file.parent().unwrap_or(Path::new("/"))).and_then(|folder| folder.sync_all()).map_err(failed)?;
    Ok(true)
}

/// Why there would not be room enough after a crash, or for one more machine now.
pub fn lacks(file: &Path) -> Vec<String> {
    let mut lacks = Vec::new();
    // Its blocks and not its length: a file can be long and have none.
    let has = fs::metadata(file).map(|file| file.blocks() * 512);
    let why = match &has {
        Ok(has) if *has >= BYTES => None,
        Ok(has) => Some(format!("has {} MiB instead of {}", has >> 20, BYTES >> 20)),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Some("is not there".into()),
        Err(error) => Some(format!("cannot be looked at: {error}")),
    };
    lacks.extend(why.map(|why| {
        let file = file.display();
        format!("{file}, which makes room for what is written after a crash, {why}: systemctl restart raise-arm")
    }));
    let disk = file.parent().and_then(Path::parent).unwrap_or(Path::new("/"));
    match free(disk) {
        Ok(free) if free >= LEAST => {}
        Ok(free) => lacks.push(format!(
            "{} has {} MiB left, and with less than {} the disk of one more machine is not kept",
            disk.display(),
            free >> 20,
            LEAST >> 20
        )),
        Err(error) => lacks.push(format!("{}: {error}", disk.display())),
    }
    lacks
}

/// As the storage server counts it.
fn free(disk: &Path) -> io::Result<u64> {
    let path = CString::new(disk.as_os_str().as_bytes())?;
    let mut room = MaybeUninit::<libc::statvfs>::uninit();
    // SAFETY: a string with its end, and a place for the answer.
    if unsafe { libc::statvfs(path.as_ptr(), room.as_mut_ptr()) } != 0 {
        return Err(io::Error::last_os_error());
    }
    // SAFETY: the call has filled it.
    let room = unsafe { room.assume_init() };
    Ok(room.f_bavail * room.f_frsize)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_room_is_real_until_it_is_given_back() {
        let folder = std::env::temp_dir().join(format!("raise-spare-{}", std::process::id()));
        let file = folder.join("raise/spare");
        let lacks = || lacks(&file).into_iter().find(|why| why.contains("spare")).unwrap_or_default();
        assert!(lacks().contains("is not there"), "{}", lacks());
        assert_eq!(give_back(&file), Ok(false));

        keep(&file).expect("made");
        assert_eq!(lacks(), "");
        assert!(fs::metadata(&file).expect("it").blocks() * 512 >= BYTES);
        // Of the right length, and with no room behind it.
        fs::remove_file(&file).expect("removed");
        File::create(&file).and_then(|file| file.set_len(BYTES)).expect("a hole");
        assert!(lacks().contains("has 0 MiB instead of 32"), "{}", lacks());
        keep(&file).expect("made whole");
        assert_eq!(lacks(), "");

        assert_eq!(give_back(&file), Ok(true));
        assert!(!file.exists());
        fs::remove_dir_all(folder).expect("removed");
    }

    #[test]
    fn what_cannot_be_made_is_named() {
        let file = Path::new("/proc/none/raise/spare");
        assert!(keep(file).is_err_and(|why| why.starts_with("/proc/none/raise/spare, which makes room")));
        assert_eq!(lacks(file).len(), 2, "neither the file nor the disk is there");
    }
}
