//! One storage server at a local store. After a crash of the server's Linux
//! the one that brought the machines back still serves their disks when the
//! server's own system starts its unit. The unit's takes over from it, and
//! never runs beside it: two that write to one disk destroy it.

use std::fs::{File, TryLockError};
use std::io;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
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

fn taken(local: &Path) -> io::Error {
    io::Error::new(
        io::ErrorKind::ResourceBusy,
        format!(
            "another storage server has the local store {}, and two that write to one disk destroy it: stop that one first",
            local.display()
        ),
    )
}

/// Takes the store at `local` for this server, as long as the file answered
/// is open. Another server that has it keeps it, unless this one is to take
/// `over`: then the one that listens at `blocks` is told to stop, and its end
/// is waited for at most `within`. None when `stop` comes before that.
pub async fn take(
    local: &Path,
    blocks: &Path,
    over: bool,
    within: Duration,
    stop: &CancellationToken,
) -> io::Result<Option<File>> {
    let store = File::open(local).map_err(|error| {
        let what = format!(
            "the local store {} is not there: mount its disk and start again: {error}",
            local.display()
        );
        io::Error::new(error.kind(), what)
    })?;
    let began = Instant::now();
    let mut told = false;
    loop {
        match store.try_lock() {
            Ok(()) => break,
            Err(TryLockError::WouldBlock) if over => {}
            Err(TryLockError::WouldBlock) => return Err(taken(local)),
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
            end(&other)?;
            told = true;
            tracing::warn!(blocks = %blocks.display(), "another storage server has the local store: it is told to stop, and this one takes over from it");
        }
        tokio::select! {
            () = stop.cancelled() => return Ok(None),
            () = tokio::time::sleep(LOOKS) => {}
        }
    }
    if told {
        tracing::info!(took = ?began.elapsed(), "the storage server before this one has ended");
    }
    Ok(Some(store))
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

    #[tokio::test]
    async fn a_store_that_another_has_is_waited_for_only_so_long() {
        let local = tempfile::tempdir().unwrap();
        let none = local.path().join("blocks.sock");
        let stop = CancellationToken::new();
        let moment = Duration::from_millis(50);
        let take = |over| take(local.path(), &none, over, moment, &stop);
        let first = take(false).await.unwrap().expect("nobody has it");
        assert_eq!(
            share(local.path()).unwrap_err().kind(),
            io::ErrorKind::ResourceBusy
        );
        assert_eq!(
            take(false).await.unwrap_err().kind(),
            io::ErrorKind::ResourceBusy
        );
        assert_eq!(
            take(true).await.unwrap_err().kind(),
            io::ErrorKind::TimedOut
        );
        stop.cancel();
        assert!(take(true).await.unwrap().is_none(), "told to stop itself");
        drop(first);
        let (one, two) = (share(local.path()).unwrap(), share(local.path()).unwrap());
        assert!(one.is_some() && two.is_some());
        drop(one);
        assert_eq!(
            take(false).await.unwrap_err().kind(),
            io::ErrorKind::ResourceBusy
        );
        drop(two);
        assert!(take(false).await.unwrap().is_some());
    }
}
