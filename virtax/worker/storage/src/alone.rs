//! One storage server at a local store. After a crash of the server's Linux
//! the one that brought the machines back still serves their disks when the
//! server's own system starts its unit. The unit's takes over from it, and
//! never runs beside it: two that write to one disk destroy it.

use std::fs::{self, File, TryLockError};
use std::io;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::os::unix::fs::MetadataExt as _;
use std::os::unix::net::UnixStream;
use std::path::Path;
use std::time::{Duration, Instant};

use tokio_util::sync::CancellationToken;

const LOOKS: Duration = Duration::from_millis(5);

/// What a storage server that keeps nothing through a crash has of the store
/// at `local` for as long as it runs. Others like it may have it too, as in
/// virtax; one that keeps disks has it alone.
pub fn share(local: &Path) -> io::Result<Option<File>> {
    let Ok(store) = File::open(local) else {
        // Said where the store is opened.
        return Ok(None);
    };
    match store.try_lock_shared() {
        Ok(()) => Ok(Some(store)),
        Err(TryLockError::WouldBlock) => Err(taken(local)),
        Err(TryLockError::Error(error)) => Err(error),
    }
}

pub fn taken(local: &Path) -> io::Error {
    io::Error::new(
        io::ErrorKind::ResourceBusy,
        format!(
            "another storage server has the local store {}, and two that write to one disk destroy it: stop that one first",
            local.display()
        ),
    )
}

/// The store at `local`, and whether this server has it alone now: until the
/// file is closed. If not, another has it.
pub fn open(local: &Path) -> io::Result<(File, bool)> {
    let store = File::open(local).map_err(|error| {
        let what = format!(
            "the local store {} is not there: mount its disk and start again: {error}",
            local.display()
        );
        io::Error::new(error.kind(), what)
    })?;
    match store.try_lock() {
        Ok(()) => Ok((store, true)),
        Err(TryLockError::WouldBlock) => Ok((store, false)),
        Err(TryLockError::Error(error)) => Err(error),
    }
}

/// Takes `store`, the one at `local`, over from the server that has it: that
/// one is told to stop once it listens at `blocks`, and its end is waited for
/// at most `within`. False when `stop` comes before that.
pub async fn take_over(
    store: &File,
    local: &Path,
    blocks: &Path,
    within: Duration,
    stop: &CancellationToken,
) -> io::Result<bool> {
    let began = Instant::now();
    let (mut told, mut strange) = (false, false);
    loop {
        match store.try_lock() {
            Ok(()) => break,
            Err(TryLockError::WouldBlock) => {}
            Err(TryLockError::Error(error)) => return Err(error),
        }
        if began.elapsed() > within {
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                format!(
                    "the storage server that has the local store {} did not end within {within:?}",
                    local.display()
                ),
            ));
        }
        // It may not listen yet, or not any more. Told once: a second signal
        // has it end without its stop.
        if !told && let Ok(other) = listening(blocks) {
            if has_open(&other, store)? {
                end(&other)?;
                told = true;
                tracing::warn!(blocks = %blocks.display(), "another storage server has the local store: it is told to stop, and this one takes over from it");
            } else if !strange {
                strange = true;
                tracing::error!(blocks = %blocks.display(), local = %local.display(), "what listens there does not have the local store, and what has it is not known: nothing is told to stop");
            }
        }
        tokio::select! {
            () = stop.cancelled() => return Ok(false),
            () = tokio::time::sleep(LOOKS) => {}
        }
    }
    if told {
        tracing::info!(took = ?began.elapsed(), "the storage server before this one has ended");
    }
    Ok(true)
}

/// Whether `process` has the directory `store` open, as each storage server
/// that has it for itself does.
fn has_open(process: &OwnedFd, store: &File) -> io::Result<bool> {
    let about = fs::read_to_string(format!("/proc/self/fdinfo/{}", process.as_raw_fd()))?;
    let pid = about.lines().find_map(|line| line.strip_prefix("Pid:"));
    let pid = pid.map(str::trim).ok_or(io::ErrorKind::NotFound)?;
    let store = store.metadata()?;
    let files = match fs::read_dir(format!("/proc/{pid}/fd")) {
        Ok(files) => files,
        // It has ended.
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(false),
        Err(error) => return Err(error),
    };
    // One that is closed meanwhile is not the store: that is open to the end.
    Ok(files
        .filter_map(|file| fs::metadata(file.ok()?.path()).ok())
        .any(|file| (file.dev(), file.ino()) == (store.dev(), store.ino())))
}

/// The process that listens at `socket`, by a descriptor that no other process
/// can come to stand for.
fn listening(socket: &Path) -> io::Result<OwnedFd> {
    let stream = UnixStream::connect(socket)?;
    let mut fd: libc::c_int = -1;
    let mut size = size_of::<libc::c_int>() as libc::socklen_t;
    // SAFETY: the kernel writes at most `size` bytes, which `fd` has.
    let got = unsafe {
        libc::getsockopt(
            stream.as_raw_fd(),
            libc::SOL_SOCKET,
            libc::SO_PEERPIDFD,
            (&raw mut fd).cast(),
            &raw mut size,
        )
    };
    match got {
        // SAFETY: the kernel just returned this descriptor, and nothing else owns it.
        0 => Ok(unsafe { OwnedFd::from_raw_fd(fd) }),
        _ => Err(io::Error::last_os_error()),
    }
}

fn end(process: &OwnedFd) -> io::Result<()> {
    // SAFETY: it takes a descriptor, a signal, no details and no flags.
    let sent = unsafe {
        libc::syscall(
            libc::SYS_pidfd_send_signal,
            process.as_raw_fd(),
            libc::SIGTERM,
            std::ptr::null::<libc::siginfo_t>(),
            0,
        )
    };
    match io::Error::last_os_error() {
        _ if sent == 0 => Ok(()),
        // It has ended by itself.
        error if error.raw_os_error() == Some(libc::ESRCH) => Ok(()),
        error => Err(error),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn is_taken<T>(answer: io::Result<T>) -> bool {
        matches!(answer, Err(error) if error.kind() == io::ErrorKind::ResourceBusy)
    }

    #[tokio::test]
    async fn a_store_that_another_has_is_waited_for_only_so_long() {
        let dir = tempfile::tempdir().unwrap();
        let (local, none) = (dir.path(), dir.path().join("blocks.sock"));
        let (first, alone) = open(local).unwrap();
        assert!(alone);
        assert!(is_taken(share(local)));
        let (second, alone) = open(local).unwrap();
        assert!(!alone);
        let stop = CancellationToken::new();
        let moment = Duration::from_millis(50);
        let take = async || take_over(&second, local, &none, moment, &stop).await;
        assert_eq!(take().await.unwrap_err().kind(), io::ErrorKind::TimedOut);
        stop.cancel();
        assert!(!take().await.unwrap(), "told to stop itself");
        drop(first);
        assert!(take().await.unwrap());
        assert!(is_taken(share(local)));
    }

    #[test]
    fn those_that_keep_nothing_share_a_store_and_keep_the_others_out() {
        let dir = tempfile::tempdir().unwrap();
        let (one, two) = (share(dir.path()).unwrap(), share(dir.path()).unwrap());
        assert!(one.is_some() && two.is_some());
        drop(one);
        assert!(!open(dir.path()).unwrap().1);
        drop(two);
        assert!(open(dir.path()).unwrap().1);
        assert!(share(&dir.path().join("none")).unwrap().is_none());
    }
}
