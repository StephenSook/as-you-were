//! Keeps the list of the network up to date while the server runs, and says what is not in it.
//!
//! The kernel sends a message for each change of a device, an address or a route. A public port changes nothing but
//! entries in virtax' own tables, and of those nobody is told, so they are looked at again and again.

use std::convert::Infallible;
use std::fs::File;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};
use std::{fs, io, thread};

use crate::known::{self, Known};
use crate::shape::Shape;

/// How long a new public port can stay unseen.
const LOOK: Duration = Duration::from_millis(200);
/// How long a change of the kernel's settings or of virtax' own files can. They are read as seldom because they are many
/// and hardly ever change.
const LOOK_AT_ALL: Duration = Duration::from_secs(5);
/// The messages of one change come together, and one list is enough for them.
const BURST: Duration = Duration::from_millis(20);

/// Writes the list whenever something of it changed.
#[derive(Debug)]
pub struct Keeper {
    file: PathBuf,
    /// Open for as long as this one writes.
    _alone: File,
    /// Where things lie in the kernel. To ask for it takes most of the time.
    kernel: Option<Shape>,
}

impl Keeper {
    /// Only one program at a time writes the list. This one waits until it is the one, or is refused.
    pub fn new(file: &Path, wait: bool) -> Result<Self, String> {
        let alone = beside(file)?;
        let mut asked = whole(libc::F_WRLCK);
        let how = if wait { libc::F_OFD_SETLKW } else { libc::F_OFD_SETLK };
        // SAFETY: the file is open, and the kernel reads one such structure.
        if unsafe { libc::fcntl(alone.as_raw_fd(), how, &raw mut asked) } != 0 {
            let error = io::Error::last_os_error();
            return Err(match error.kind() {
                io::ErrorKind::WouldBlock => format!("another program keeps {} up to date already", file.display()),
                _ => format!("{}: {error}", file.display()),
            });
        }
        Ok(Self { file: file.to_owned(), _alone: alone, kernel: None })
    }

    /// Writes the list if it is not what the file says, and gives it then.
    pub fn take(&mut self) -> Result<Option<Known>, String> {
        let kernel = match self.kernel.take() {
            Some(kernel) if kernel.stands() => kernel,
            _ => known::kernel()?,
        };
        let mut now = Known::now(kernel)?;
        self.kernel = Some(now.kernel.clone());
        // The file may have been taken away or be from an earlier start.
        let last = Known::read(&self.file).ok().filter(|last| last.boot == now.boot);
        now.number = last.as_ref().map_or(0, |last| last.number);
        if last.as_ref() == Some(&now) {
            return Ok(None);
        }
        now.number += 1;
        now.write(&self.file).map(|()| Some(now))
    }
}

/// Goes on for ever. `say` gets each new list, and each new reason why there is none.
pub fn follow(file: &Path, mut say: impl FnMut(Result<&Known, &str>)) -> Result<Infallible, String> {
    let mut keeper = Keeper::new(file, true)?;
    let messages = Messages::open()?;
    let mut said = None;
    loop {
        messages.forget()?;
        // What changes from here on is seen by the next look, also while the list is written.
        let before = known::look();
        match keeper.take() {
            Ok(None) => said = None,
            Ok(Some(new)) => {
                said = None;
                say(Ok(&new));
            }
            Err(why) if said.as_ref() == Some(&why) => {}
            Err(why) => {
                say(Err(&why));
                said = Some(why);
            }
        }
        let from = Instant::now();
        while from.elapsed() < LOOK_AT_ALL {
            if messages.wait(LOOK)? {
                thread::sleep(BURST);
                break;
            }
            if known::look() != before {
                break;
            }
        }
    }
}

/// Why this server's network would not come back as it is now, one reason each. None means that it would.
pub fn reasons(file: &Path) -> Vec<String> {
    let mut found = Vec::new();
    match is_kept(file) {
        Ok(true) => {}
        Ok(false) => found.push("no program follows the changes of the network: start raise-net.service".to_owned()),
        Err(why) => found.push(why),
    }
    let lacks = || {
        let last = Known::read(file).map_err(|why| format!("there is no list of the network: {why}"))?;
        Known::now(last.kernel.clone()).map(|now| last.lacks(&now))
    };
    // What changed a moment ago is about to be written, so only what is still missing after that counts.
    let missing = lacks().and_then(|missing| {
        if missing.is_empty() {
            return Ok(missing);
        }
        thread::sleep(2 * LOOK);
        lacks()
    });
    match missing {
        Ok(missing) => found.extend(missing),
        Err(why) => found.push(why),
    }
    found
}

fn is_kept(file: &Path) -> Result<bool, String> {
    let mut asked = whole(libc::F_WRLCK);
    // SAFETY: the file is open, and the kernel writes one such structure.
    if unsafe { libc::fcntl(beside(file)?.as_raw_fd(), libc::F_OFD_GETLK, &raw mut asked) } != 0 {
        return Err(format!("{}: {}", file.display(), io::Error::last_os_error()));
    }
    Ok(i32::from(asked.l_type) != libc::F_UNLCK)
}

/// The list itself is exchanged each time, so what stands for the right to write it is a file beside it.
fn beside(file: &Path) -> Result<File, String> {
    let beside = file.with_extension("lock");
    if let Some(folder) = file.parent() {
        fs::create_dir_all(folder).map_err(|error| format!("{}: {error}", folder.display()))?;
    }
    File::options()
        .create(true)
        .truncate(false)
        .write(true)
        .read(true)
        .open(&beside)
        .map_err(|error| format!("{}: {error}", beside.display()))
}

fn whole(kind: i32) -> libc::flock {
    // SAFETY: a structure of numbers, for which zeros are a value: from the first byte to the end, of this open file.
    let mut asked: libc::flock = unsafe { std::mem::zeroed() };
    asked.l_type = libc::c_short::try_from(kind).unwrap_or_default();
    asked
}

/// What the kernel sends when a device, an IPv4 address, a route or a rule for routes changes.
struct Messages(OwnedFd);

impl Messages {
    fn open() -> Result<Self, String> {
        let failed = || format!("the kernel's messages about the network: {}", io::Error::last_os_error());
        let kind = libc::SOCK_RAW | libc::SOCK_CLOEXEC | libc::SOCK_NONBLOCK;
        // SAFETY: no memory is involved.
        let made = unsafe { libc::socket(libc::AF_NETLINK, kind, libc::NETLINK_ROUTE) };
        if made < 0 {
            return Err(failed());
        }
        // SAFETY: the kernel just made this descriptor for us, and nothing else has it.
        let made = unsafe { OwnedFd::from_raw_fd(made) };
        // SAFETY: a structure of numbers, for which zeros are a value.
        let mut about: libc::sockaddr_nl = unsafe { std::mem::zeroed() };
        about.nl_family = libc::sa_family_t::try_from(libc::AF_NETLINK).unwrap_or_default();
        let groups = libc::RTMGRP_LINK | libc::RTMGRP_IPV4_IFADDR | libc::RTMGRP_IPV4_ROUTE | libc::RTMGRP_IPV4_RULE;
        about.nl_groups = groups.cast_unsigned();
        let length = libc::socklen_t::try_from(size_of_val(&about)).unwrap_or_default();
        // SAFETY: the socket is open, and the kernel reads one structure of this length.
        if unsafe { libc::bind(made.as_raw_fd(), (&raw const about).cast(), length) } != 0 {
            return Err(failed());
        }
        Ok(Self(made))
    }

    /// Whether one came within this time. What is in it does not matter: everything is read again.
    fn wait(&self, most: Duration) -> Result<bool, String> {
        let mut asked = libc::pollfd { fd: self.0.as_raw_fd(), events: libc::POLLIN, revents: 0 };
        // SAFETY: the kernel reads and writes one such structure.
        match unsafe { libc::poll(&raw mut asked, 1, i32::try_from(most.as_millis()).unwrap_or(i32::MAX)) } {
            0 => Ok(false),
            1.. => Ok(true),
            _ => match io::Error::last_os_error() {
                error if error.kind() == io::ErrorKind::Interrupted => Ok(false),
                error => Err(format!("the kernel's messages about the network: {error}")),
            },
        }
    }

    fn forget(&self) -> Result<(), String> {
        let mut bytes = [0_u8; 1 << 15];
        loop {
            // SAFETY: the kernel writes at most as many bytes as there are.
            if unsafe { libc::recv(self.0.as_raw_fd(), bytes.as_mut_ptr().cast(), bytes.len(), 0) } >= 0 {
                continue;
            }
            match io::Error::last_os_error() {
                error if error.kind() == io::ErrorKind::WouldBlock => return Ok(()),
                // Some were lost, because there were more than the socket holds. There was a change, and that is all.
                error if error.raw_os_error() == Some(libc::ENOBUFS) => {}
                error if error.kind() == io::ErrorKind::Interrupted => {}
                error => return Err(format!("the kernel's messages about the network: {error}")),
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_program_at_a_time_writes_the_list() {
        let folder = std::env::temp_dir().join(format!("raise-net-follow-{}", std::process::id()));
        let file = folder.join("net.json");
        assert_eq!(is_kept(&file), Ok(false));
        let first = Keeper::new(&file, false).expect("the first one");
        assert_eq!(is_kept(&file), Ok(true));
        let why = Keeper::new(&file, false).expect_err("a second one");
        assert!(why.contains("another program keeps"), "{why}");
        drop(first);
        assert_eq!(is_kept(&file), Ok(false));
        assert!(Keeper::new(&file, false).is_ok());
        fs::remove_dir_all(&folder).expect("the folder goes away");
    }

    #[test]
    fn a_server_without_a_list_is_told_so() {
        let folder = std::env::temp_dir().join(format!("raise-net-reasons-{}", std::process::id()));
        let found = reasons(&folder.join("net.json"));
        assert!(found[0].contains("no program follows"), "{found:?}");
        assert!(found[1].contains("there is no list"), "{found:?}");
        fs::remove_dir_all(&folder).expect("the folder goes away");
    }

    #[test]
    fn no_message_is_no_change() {
        let messages = Messages::open().expect("a socket");
        messages.forget().expect("nothing to forget is fine");
        let from = Instant::now();
        // Another test or program may change the network meanwhile, so only the waiting itself is looked at.
        if !messages.wait(Duration::from_millis(30)).expect("it waits") {
            assert!(from.elapsed() >= Duration::from_millis(29));
        }
    }
}
