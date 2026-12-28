//! Keeps the list of the network up to date while the server runs, and says what is not in it.
//!
//! The kernel sends a message for each change of a device, an address or a route. A public port changes nothing but
//! entries in virtax' own tables, and of those nobody is told, so they are looked at again and again.

use std::convert::Infallible;
use std::fs::File;
use std::io::Write;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};
use std::{fs, io, thread};

use crate::known::{self, Card, Known, Look};
use crate::left;
use crate::living;
use crate::shape::Shape;

/// How long a new public port can stay unseen.
const LOOK: Duration = Duration::from_millis(200);
/// How long a change of the kernel's settings or of virtax' own files can. They are read as seldom because they are many
/// and hardly ever change.
const LOOK_AT_ALL: Duration = Duration::from_secs(5);
/// On a slow server a look costs more, and its machines need the processors most. So this has at most one part in so many of
/// the time of one processor, whatever a look costs there.
const PART: u32 = 50;
/// So much time without a use of its part it may use at once. A list after a quiet while does not wait then, and on a fast
/// server the next ones do not either: many ports are often made together.
const SAVED: Duration = Duration::from_secs(10);
/// The list must not get older by more than this, whatever a look costs.
const MOST: Duration = Duration::from_secs(10);
/// The messages of one change come together, and one list is enough for them.
const BURST: Duration = Duration::from_millis(20);
/// The list that this server itself needs after a crash (raise-net.service).
const OWN: &str = "/keep/raise/net.json";
/// Says when that list was last found right, or made right. Whoever asks each minute whether somebody looks after it reads
/// this, and needs not hold the whole network against it once more.
const FOLLOWED: &str = "/run/raise/followed";
/// The sign is not left more often than this, also when there is one new list after the other.
const SIGN_EACH: Duration = LOOK_AT_ALL;

/// Writes the list whenever something of it changed.
#[derive(Debug)]
pub struct Keeper {
    file: PathBuf,
    /// Open for as long as this one writes.
    alone: File,
    /// Where things lie in the kernel. To ask for it takes most of the time, so it is kept also when a list fails.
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
        match fs::set_permissions(file, fs::Permissions::from_mode(known::OWNERS)) {
            Err(error) if error.kind() != io::ErrorKind::NotFound => Err(format!("{}: {error}", file.display())),
            _ => Ok(Self { file: file.to_owned(), alone, kernel: None }),
        }
    }

    /// Writes the list with virtax' tables as they were at this look, if the file does not say that already, and gives it
    /// then.
    pub fn take(&mut self, look: &Look) -> Result<Option<Known>, String> {
        self.take_if(look, |_, _| Ok(()))
    }

    /// The same right after `raise-net put` has made the network out of the list in this file. What the new list takes from
    /// the server's own drive, and its cards, have to be what that list says. Else it would not be the network that was put
    /// back, and a crash before virtax's network is open again would bring another one.
    pub fn take_after_put(&mut self, look: &Look) -> Result<Option<Known>, String> {
        self.take_if(look, as_put)
    }

    fn take_if(
        &mut self,
        look: &Look,
        fits: impl FnOnce(Result<&Known, &String>, &Known) -> Result<(), String>,
    ) -> Result<Option<Known>, String> {
        let kernel = match self.kernel.take() {
            Some(kernel) if known::stands(&kernel) => kernel,
            _ => known::kernel()?,
        };
        self.kernel = Some(kernel.clone());
        // One of an earlier start too: it says what the owner had set before a crash.
        let last = Known::read(&self.file);
        let now = Known::of(kernel, look, last.as_ref().map_or(&[], |last| last.settings.as_slice()))?;
        fits(last.as_ref(), &now)?;
        let Some(new) = next(last.ok(), now) else { return Ok(None) };
        new.write(&self.file).map(|()| Some(new))
    }
}

/// What a list takes from the server's own drive and not from the network: virtax's settings of the way out for machines
/// and of an ingress node of its own. And with a way out the size of the kernel's table of connections, which put sets
/// from the list before.
fn from_the_drive(known: &Known) -> serde_json::Value {
    let outside = known.worker.as_ref().map(|worker| &worker.outside);
    let alone = known.alone.as_ref().map(|alone| (&alone.up, &alone.namespace));
    serde_json::json!([outside, alone, known.connections])
}

/// Its cards with their names, addresses and routes, in the order of their names: the kernel may number them otherwise
/// at another start.
fn cards(known: &Known) -> serde_json::Value {
    let mut cards: Vec<&Card> = known.cards.iter().collect();
    cards.sort_by(|one, other| one.name.cmp(&other.name));
    serde_json::json!(cards)
}

const NOT_AS_PUT: &str = "virtax's settings are not those of the list that the network was put back from";
const OTHER_CARDS: &str = "the server has other cards than the list that the network was put back from";

fn as_put(last: Result<&Known, &String>, now: &Known) -> Result<(), String> {
    let last = last.map_err(|why| format!("there is no list that the network was put back from: {why}"))?;
    if from_the_drive(last) != from_the_drive(now) {
        return Err(NOT_AS_PUT.into());
    }
    if cards(last) != cards(now) {
        return Err(OTHER_CARDS.into());
    }
    Ok(())
}

/// The list to write when there is this now, or none if the last one still says it. There may be no last one, and one of an
/// earlier start is none.
fn next(last: Option<Known>, now: Known) -> Option<Known> {
    let last = last.filter(|last| last.boot == now.boot);
    if last.as_ref().is_some_and(|last| last.still(&now)) {
        return None;
    }
    Some(Known { number: last.map_or(0, |last| last.number) + 1, ..now })
}

impl Drop for Keeper {
    /// To close the file is not enough: a program that another thread is just starting has it too until it is loaded.
    fn drop(&mut self) {
        let mut asked = whole(libc::F_UNLCK);
        // SAFETY: the file is open, and the kernel reads one such structure.
        // ignored: then it is free as soon as the last one that has it is loaded or ends
        let _ = unsafe { libc::fcntl(self.alone.as_raw_fd(), libc::F_OFD_SETLK, &raw mut asked) };
    }
}

/// Goes on for ever. `say` gets each new list, and each new reason why there is none.
pub fn follow(file: &Path, mut say: impl FnMut(Result<&Known, &str>)) -> Result<Infallible, String> {
    let mut sign = Sign::of(file);
    let mut keeper = begin(file, &mut sign)?;
    let messages = Messages::open()?;
    let mut said = None;
    // What changes while virtax' tables are read may be missing in the list, so the time from before that counts.
    let look = || (since_start(), Look::now());
    let still = |(_, before): &(Duration, Look), (_, now): &(Duration, Look)| before.still(now);
    turns(&messages, look, still, |(from, look)| {
        let taken = keeper.take(look);
        sign.after(*from, taken.is_ok());
        match taken {
            Err(why) if said.as_ref() == Some(&why) => {}
            Err(why) => {
                say(Err(&why));
                said = Some(why);
            }
            Ok(new) => {
                said = None;
                if let Some(new) = new {
                    say(Ok(&new));
                }
            }
        }
    })
}

/// A sign counts for whoever has the lock. So one from before is gone when this one gets it, and once more after that: the
/// program that had the lock may have left another one while this one waited.
fn begin(file: &Path, sign: &mut Sign) -> Result<Keeper, String> {
    sign.after(Duration::ZERO, false);
    let keeper = Keeper::new(file, true)?;
    sign.after(Duration::ZERO, false);
    Ok(keeper)
}

/// Nothing in it says which list was followed, so whoever follows another one leaves none and takes none away.
struct Sign {
    file: Option<PathBuf>,
    last: Option<Duration>,
}

impl Sign {
    fn of(list: &Path) -> Self {
        Self::at((list == Path::new(OWN)).then(|| FOLLOWED.into()))
    }

    fn at(file: Option<PathBuf>) -> Self {
        Self { file, last: None }
    }

    /// After each try to make the list right, which began at this time.
    fn after(&mut self, at: Duration, right: bool) {
        // ignored: a sign that stays as it is gets old, and whoever reads it asks for the reasons then.
        let _ = if right { self.leave(at) } else { self.take_away() };
    }

    /// Whoever reads it finds the old time or the new one, in milliseconds.
    fn leave(&mut self, at: Duration) -> io::Result<()> {
        let Some(sign) = &self.file else { return Ok(()) };
        if self.last.is_some_and(|last| at < last + SIGN_EACH) {
            return Ok(());
        }
        if let Some(folder) = sign.parent() {
            fs::DirBuilder::new().recursive(true).mode(0o700).create(folder)?;
        }
        let new = sign.with_extension("new");
        let mut file = File::options().create(true).truncate(true).write(true).mode(known::OWNERS).open(&new)?;
        writeln!(file, "{}", at.as_millis())?;
        fs::rename(&new, sign)?;
        self.last = Some(at);
        Ok(())
    }

    /// Whoever looks next asks for the reasons at once.
    fn take_away(&mut self) -> io::Result<()> {
        self.last = None;
        match self.file.as_ref().map(fs::remove_file) {
            Some(Err(error)) if error.kind() != io::ErrorKind::NotFound => Err(error),
            _ => Ok(()),
        }
    }
}

/// On the clock that begins with this Linux and goes on while it sleeps.
fn since_start() -> Duration {
    clock(libc::CLOCK_BOOTTIME)
}

/// The processor time of this thread and of the programs that it ran to their end. To wait for a processor, or for a computer
/// that stands still, is no work and takes nothing from a machine.
fn worked() -> Duration {
    // SAFETY: a structure of numbers, for which zeros are a value.
    let mut others: libc::rusage = unsafe { std::mem::zeroed() };
    // SAFETY: the kernel writes one such structure, and of its own children a process may always ask.
    unsafe { libc::getrusage(libc::RUSAGE_CHILDREN, &raw mut others) };
    let of = |time: libc::timeval| {
        Duration::from_secs(time.tv_sec.unsigned_abs()) + Duration::from_micros(time.tv_usec.unsigned_abs())
    };
    clock(libc::CLOCK_THREAD_CPUTIME_ID) + of(others.ru_utime) + of(others.ru_stime)
}

fn clock(which: libc::clockid_t) -> Duration {
    let mut time = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    // SAFETY: the kernel writes one such structure, and with the clocks above the call cannot fail.
    unsafe { libc::clock_gettime(which, &raw mut time) };
    Duration::from_secs(time.tv_sec.unsigned_abs()) + Duration::from_nanos(time.tv_nsec.unsigned_abs())
}

/// Looks again and again, and takes everything when a look does not say what the last one that was taken `still` says, when
/// the kernel says so, or after a while. `take` gets what the look found and reads none of it again: or what is there for a
/// moment alone could get into the list, and the next look would find all as before.
fn turns<T>(
    messages: &Messages,
    look: impl Fn() -> T,
    still: impl Fn(&T, &T) -> bool,
    mut take: impl FnMut(&T),
) -> Result<Infallible, String> {
    // The first list asks the kernel where things lie, and that costs more than hundreds of looks. It is made once in a start
    // and is not counted: or what comes right after a start would not be seen for ten seconds.
    let mut before = look();
    take(&before);
    let mut share = Share::new();
    loop {
        let from = Instant::now();
        before = loop {
            let told = messages.wait(share.owed().max(LOOK))?;
            if told {
                thread::sleep(share.owed().max(BURST));
                messages.forget()?;
            }
            // What changes from here on is seen by the next look, also while the list is written.
            let now = share.of(&look);
            if told || !still(&before, &now) || from.elapsed() >= LOOK_AT_ALL {
                break now;
            }
        };
        // What the look before this found is not old yet, so this does not wait for its part: it is counted afterwards.
        share.of(|| take(&before));
    }
}

/// How much this program did, against the time in which it may do so.
struct Share {
    /// Up to here the time is used up.
    paid: Instant,
}

impl Share {
    /// It begins as after a quiet while: most changes come when the server has just started.
    fn new() -> Self {
        let now = Instant::now();
        Self { paid: now.checked_sub(SAVED).unwrap_or(now) }
    }

    /// Does this and counts what it cost.
    fn of<T>(&mut self, work: impl FnOnce() -> T) -> T {
        let (from, before) = (Instant::now(), worked());
        let done = work();
        let cost = worked().saturating_sub(before);
        let begins = from.checked_sub(SAVED).map_or(self.paid, |saved| saved.max(self.paid));
        self.paid = (begins + cost * PART).min(Instant::now() + MOST);
        done
    }

    /// How long nothing may be done.
    fn owed(&self) -> Duration {
        self.paid.saturating_duration_since(Instant::now())
    }
}

/// What `raise-net status` says, line by line, and whether it ends with 0. Only a reason keeps a second Linux from being
/// loaded, and without one all machines are lost for certain. So what comes back later than the rest is a note.
pub fn status(file: &Path, left_out: &Path) -> (Vec<String>, bool) {
    // `reasons` says when there is no list.
    told(&reasons(file), notes(file).unwrap_or_default(), left::said(left_out))
}

fn told(reasons: &[String], notes: Vec<String>, left: Result<Vec<String>, String>) -> (Vec<String>, bool) {
    let mut lines: Vec<String> = reasons.iter().map(|why| format!("NOT PROTECTED: {why}")).collect();
    lines.extend(notes);
    // This is over and says nothing about the next crash.
    match left {
        Ok(left) => lines.extend(left.iter().map(|line| format!("LEFT OUT: {line}"))),
        Err(why) => lines.push(format!("LEFT OUT: it cannot be known: {why}")),
    }
    (lines, reasons.is_empty())
}

/// What a person should know of this list although it is no reason. It only reads the file.
pub fn notes(file: &Path) -> Result<Vec<String>, String> {
    Ok(Known::read(file)?.waits().iter().map(|note| format!("NOTE: {note}")).collect())
}

/// Why this server's network would not come back as it is now, one reason each. None means that it would.
fn reasons(file: &Path) -> Vec<String> {
    let mut found = Vec::new();
    let kept = is_kept(file);
    match &kept {
        Ok(true) => {}
        Ok(false) => found.push("no program follows the changes of the network: start raise-net.service".to_owned()),
        Err(why) => found.push(why.clone()),
    }
    let lacks = || {
        let last = Known::read(file).map_err(|why| format!("there is no list of the network: {why}"))?;
        Known::now(&last).map(|now| last.lacks(&now))
    };
    match settled(kept == Ok(true), lacks, thread::sleep) {
        Ok(missing) => found.extend(missing),
        Err(why) => {
            found.push(why);
            return found;
        }
    }
    let read = || living::check(&Known::now(&Known::read(file)?)?);
    // Something can change while it is read, so one look that finds everything is enough.
    if let Err(why) = read().or_else(|_| read()).or_else(|_| read()) {
        found.push(format!(
            "after a crash this server's tables could not be read, and machines would wait for virtax: {why}"
        ));
    }
    found
}

/// What changed a moment ago is about to be written, on a slow server some seconds later. So only what is still missing
/// after that counts, and without a program that writes it there is nothing to wait for.
fn settled(
    is_kept: bool,
    lacks: impl Fn() -> Result<Vec<String>, String>,
    rest: impl Fn(Duration),
) -> Result<Vec<String>, String> {
    let (mut missing, mut waited) = (lacks(), Duration::ZERO);
    while is_kept && waited < MOST && missing.as_ref().is_ok_and(|missing| !missing.is_empty()) {
        rest(2 * LOOK);
        waited += 2 * LOOK;
        missing = lacks();
    }
    missing
}

/// Whether a program that may write the list is there. To ask makes nothing, and what cannot be asked is not kept.
fn is_kept(file: &Path) -> Result<bool, String> {
    let beside = file.with_extension("lock");
    let failed = |error: io::Error| format!("{}: {error}", beside.display());
    let lock = match File::open(&beside) {
        Ok(lock) => lock,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(false),
        Err(error) => return Err(failed(error)),
    };
    // Whoever can only read the file can lock it as well, but only for reading. Against such a question no lock stands
    // but that of the one who writes.
    let mut asked = whole(libc::F_RDLCK);
    // SAFETY: the file is open, and the kernel writes one such structure.
    if unsafe { libc::fcntl(lock.as_raw_fd(), libc::F_OFD_GETLK, &raw mut asked) } != 0 {
        return Err(failed(io::Error::last_os_error()));
    }
    Ok(i32::from(asked.l_type) == libc::F_WRLCK)
}

/// The list itself is exchanged each time, so what stands for the right to write it is a file beside it.
fn beside(file: &Path) -> Result<File, String> {
    let beside = file.with_extension("lock");
    if let Some(folder) = file.parent() {
        fs::DirBuilder::new()
            .recursive(true)
            .mode(0o700)
            .create(folder)
            .map_err(|error| format!("{}: {error}", folder.display()))?;
    }
    let failed = |error: io::Error| format!("{}: {error}", beside.display());
    let lock = File::options()
        .create(true)
        .truncate(false)
        .write(true)
        .read(true)
        .mode(known::OWNERS)
        .open(&beside)
        .map_err(failed)?;
    // One that was there already keeps its mode.
    lock.set_permissions(fs::Permissions::from_mode(known::OWNERS)).map_err(failed)?;
    Ok(lock)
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
    use std::cell::Cell;
    use std::sync::atomic::{AtomicU32, Ordering};
    use std::sync::{Arc, Mutex, RwLock};

    use super::*;
    use crate::known::made_up::{a_list, a_net, harmful, table, with_nets};
    use crate::known::{Alone, Card, Outside};
    use virtax_network_maps::Net;

    /// Right after a comeback a new list is written only when it has what was put back: else the list before stays.
    #[test]
    fn a_list_after_put_has_the_settings_and_cards_that_were_put_back() {
        let card = |name: &str, hardware: &str| Card {
            name: name.to_owned(),
            hardware: hardware.to_owned(),
            mtu: 1500,
            addresses: vec!["192.0.2.7/24 brd +".to_owned()],
            routes: vec!["default via 192.0.2.1 dev eth0".to_owned()],
        };
        let last = Known {
            cards: vec![card("eth0", "02:00:00:00:00:07"), card("eth1", "02:00:00:00:00:08")],
            ..a_list(Shape::of(&[], &[]))
        };
        let ok = |list: &Known| Ok::<_, &String>(list);
        assert_eq!(as_put(ok(&last), &last), Ok(()));
        // The network itself may say more or less: that is what a new list is for. And the kernel may number the cards anew.
        let fewer = Known { taps: Vec::new(), cards: last.cards.iter().rev().cloned().collect(), ..last.clone() };
        assert_eq!(as_put(ok(&last), &fewer), Ok(()));
        let refused = Err(NOT_AS_PUT.to_owned());
        let mut outside = last.clone();
        outside.worker.as_mut().expect("a worker").outside = Some(Outside { card: "eth0".to_owned(), ports: None });
        assert_eq!(as_put(ok(&last), &outside), refused);
        assert_eq!(as_put(ok(&Known { connections: Some([4096, 1024]), ..outside.clone() }), &outside), refused);
        let alone = |up: &str, namespace: &str| Alone {
            up: vec![up.to_owned()],
            namespace: namespace.to_owned(),
            hardware: "02:00:00:00:00:01".to_owned(),
            ports: table("ports", &[]),
        };
        let before = Known { alone: Some(alone("--a", "vx-ingress")), ..last.clone() };
        assert_eq!(as_put(ok(&before), &Known { alone: Some(alone("--b", "vx-ingress")), ..last.clone() }), refused);
        assert_eq!(as_put(ok(&before), &Known { alone: Some(alone("--a", "other")), ..last.clone() }), refused);
        assert_eq!(as_put(ok(&before), &before), Ok(()));
        // A card that the comeback did not put back, or one with another address, is no part of the network it made.
        let other = Err(OTHER_CARDS.to_owned());
        let more =
            Known { cards: [last.cards.clone(), vec![card("eth2", "02:00:00:00:00:09")]].concat(), ..last.clone() };
        assert_eq!(as_put(ok(&last), &more), other);
        let mut moved = last.clone();
        moved.cards[0].addresses = vec!["192.0.2.8/24 brd +".to_owned()];
        assert_eq!(as_put(ok(&last), &moved), other);
        let why = "/keep/raise/net.json: expected value at line 1 column 1".to_owned();
        let none = Err(format!("there is no list that the network was put back from: {why}"));
        assert_eq!(as_put(Err(&why), &last), none);
    }

    /// After a comeback a person asks while the list is written. It has to be seen soon after it is there.
    #[test]
    fn who_asks_waits_for_the_list_and_not_much_longer() {
        let asked = |right: u64, is_kept: bool| {
            let at = Cell::new(Duration::ZERO);
            let lacks = || {
                Ok(if at.get() < Duration::from_millis(right) {
                    vec!["tap7 is not in it".to_owned()]
                } else {
                    Vec::new()
                })
            };
            let found = settled(is_kept, lacks, |pause| at.set(at.get() + pause)).expect("it can be read");
            (found.len(), at.get())
        };
        assert_eq!(asked(0, true), (0, Duration::ZERO));
        for right in [300, 500, 2_700, 9_900] {
            let (missing, waited) = asked(right, true);
            assert_eq!(missing, 0, "{right} ms");
            assert!(waited < Duration::from_millis(right) + 2 * LOOK, "right after {right} ms, seen after {waited:?}");
        }
        // One that stays wrong is said, and not before a slow server had its time.
        let (missing, waited) = asked(60_000, true);
        assert_eq!(missing, 1);
        assert!((MOST..MOST + 4 * LOOK).contains(&waited), "{waited:?}");
        assert_eq!(asked(500, false), (1, Duration::ZERO));
    }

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
    fn a_program_that_is_just_started_does_not_keep_the_list() {
        let folder = std::env::temp_dir().join(format!("raise-net-started-{}", std::process::id()));
        let file = folder.join("net.json");
        let first = Keeper::new(&file, false).expect("the first one");
        let as_a_child_has_it = first.alone.try_clone().expect("the same open file");
        drop(first);
        assert_eq!(is_kept(&file), Ok(false));
        assert!(Keeper::new(&file, false).is_ok());
        drop(as_a_child_has_it);
        fs::remove_dir_all(&folder).expect("the folder goes away");
    }

    #[test]
    fn who_only_reads_is_not_taken_for_the_one_who_writes() {
        let folder = std::env::temp_dir().join(format!("raise-net-reader-{}", std::process::id()));
        let file = folder.join("net.json");
        drop(Keeper::new(&file, false).expect("it makes the file beside the list"));
        let reader = File::open(file.with_extension("lock")).expect("the file is there");
        let mut asked = whole(libc::F_RDLCK);
        // SAFETY: the file is open, and the kernel reads one such structure.
        assert_eq!(unsafe { libc::fcntl(reader.as_raw_fd(), libc::F_OFD_SETLK, &raw mut asked) }, 0);
        assert_eq!(is_kept(&file), Ok(false));
        fs::remove_dir_all(&folder).expect("the folder goes away");
    }

    #[test]
    fn only_the_owner_can_read_what_is_written() {
        let folder = std::env::temp_dir().join(format!("raise-net-modes-{}", std::process::id()));
        let file = folder.join("net.json");
        let mode = |path: &Path| fs::metadata(path).expect("it is there").permissions().mode() & 0o777;
        drop(Keeper::new(&file, false).expect("it makes the file beside the list"));
        let beside = file.with_extension("lock");
        assert_eq!((mode(&folder), mode(&beside)), (0o700, 0o600));
        // Those that were made before this was so.
        fs::write(&file, "{}").expect("a file");
        for one in [&beside, &file] {
            fs::set_permissions(one, fs::Permissions::from_mode(0o644)).expect("a mode");
        }
        drop(Keeper::new(&file, false).expect("it is free"));
        assert_eq!((mode(&beside), mode(&file)), (0o600, 0o600));
        fs::remove_dir_all(&folder).expect("the folder goes away");
    }

    #[test]
    fn the_sign_has_the_time_and_is_left_each_five_seconds_at_most() {
        let folder = std::env::temp_dir().join(format!("raise-net-sign-{}", std::process::id()));
        let file = folder.join("followed");
        let mut sign = Sign::at(Some(file.clone()));
        let read = || fs::read_to_string(&file).expect("it is there");
        for (at, found) in [(1234, "1234\n"), (6233, "1234\n"), (6234, "6234\n")] {
            sign.leave(Duration::from_millis(at)).expect("it is left");
            assert_eq!(read(), found, "at {at}");
        }
        assert_eq!(fs::metadata(&file).expect("it is there").permissions().mode() & 0o777, 0o600);
        assert_eq!(fs::read_dir(&folder).expect("the folder").count(), 1, "nothing stays beside it");
        // One that cannot be left counts as not left, so the next one does not wait.
        fs::create_dir(folder.join("followed.new")).expect("a folder in its place");
        assert!(sign.leave(Duration::from_millis(20_000)).is_err());
        fs::remove_dir(folder.join("followed.new")).expect("it goes");
        sign.leave(Duration::from_millis(20_001)).expect("it is left");
        assert_eq!(read(), "20001\n");
        fs::remove_dir_all(&folder).expect("the folder goes away");
    }

    #[test]
    fn a_list_that_cannot_be_made_takes_the_sign_away() {
        let folder = std::env::temp_dir().join(format!("raise-net-failed-{}", std::process::id()));
        let file = folder.join("followed");
        let mut sign = Sign::at(Some(file.clone()));
        sign.after(Duration::from_millis(1000), true);
        assert!(file.exists());
        sign.after(Duration::from_millis(1200), false);
        assert!(!file.exists(), "nobody is told that all is well");
        sign.after(Duration::from_millis(1400), false);
        // The next right one is said at once, although the last sign is not five seconds old.
        sign.after(Duration::from_millis(1600), true);
        assert_eq!(fs::read_to_string(&file).expect("it is there"), "1600\n");
        fs::remove_dir_all(&folder).expect("the folder goes away");
    }

    #[test]
    fn only_who_follows_the_list_of_this_server_leaves_a_sign() {
        assert_eq!(Sign::of(Path::new(OWN)).file.as_deref(), Some(Path::new(FOLLOWED)));
        assert_eq!(Sign::of(Path::new("/root/net.json")).file, None);
        assert_eq!(Sign::of(Path::new("net.json")).file, None);
        let service = include_str!("../raise-net.service");
        assert!(service.contains(&format!("/raise-net follow {OWN}\n")), "{service}");
    }

    #[test]
    fn a_sign_from_before_is_gone_when_a_program_begins() {
        let folder = std::env::temp_dir().join(format!("raise-net-begin-{}", std::process::id()));
        let [list, file] = ["net.json", "followed"].map(|name| folder.join(name));
        let first = Keeper::new(&list, false).expect("the first one");
        let left = |text: &str| fs::write(&file, text).expect("a sign");
        let gone = || {
            (0..200).any(|_| {
                thread::sleep(Duration::from_millis(10));
                !file.exists()
            })
        };
        left("1\n");
        let second = thread::spawn({
            let (list, file) = (list.clone(), file.clone());
            move || {
                let keeper = begin(&list, &mut Sign::at(Some(file.clone()))).expect("its turn comes");
                (file.exists(), keeper)
            }
        });
        assert!(gone(), "before it has the lock");
        // The first one still has the lock and goes on with its own.
        left("2\n");
        drop(first);
        let (there, _keeper) = second.join().expect("it begins");
        assert!(!there, "what the first one left while the second one waited");
        fs::remove_dir_all(&folder).expect("the folder goes away");
    }

    #[test]
    fn only_a_reason_makes_the_status_a_no() {
        let one = |text: &str| vec![text.to_owned()];
        assert_eq!(told(&[], Vec::new(), Ok(Vec::new())), (Vec::new(), true));
        let (lines, right) = told(&[], one("NOTE: later"), Ok(one("a machine")));
        assert_eq!((&lines[..], right), (&["NOTE: later".to_owned(), "LEFT OUT: a machine".to_owned()][..], true));
        let (lines, right) = told(&[], Vec::new(), Err("no right to read".to_owned()));
        assert_eq!((&lines[..], right), (&["LEFT OUT: it cannot be known: no right to read".to_owned()][..], true));
        let (lines, right) = told(&one("no list"), one("NOTE: later"), Ok(Vec::new()));
        assert_eq!((&lines[..], right), (&["NOT PROTECTED: no list".to_owned(), "NOTE: later".to_owned()][..], false));
    }

    #[test]
    fn a_node_on_a_device_that_is_no_card_is_a_note_and_no_reason() {
        let folder = std::env::temp_dir().join(format!("raise-net-devices-{}", std::process::id()));
        fs::create_dir_all(&folder).expect("a folder");
        let file = folder.join("net.json");
        // This computer has no network of virtax, so there are other reasons too, and always the same ones.
        let said = |address: &str, edge: &str| {
            let mut list = a_list(Shape::of(&[], &[]));
            list.cards = vec![Card {
                name: "enp1s0".to_owned(),
                hardware: "02:01".to_owned(),
                mtu: 1500,
                addresses: vec![address.to_owned()],
                routes: Vec::new(),
            }];
            // An ingress node of a cluster is alone on its server.
            list.worker = None;
            list.ingress.as_mut().expect("it has one").edges = vec![edge.to_owned()];
            list.write(&file).expect("a list");
            status(&file, &folder.join("left"))
        };
        let on_cards = said("192.0.2.7/24 brd +", "enp1s0");
        assert!(!on_cards.0.iter().any(|line| line.contains("card")), "{on_cards:?}");
        let new = |now: (Vec<String>, bool)| {
            assert_eq!(now.1, on_cards.1);
            now.0.into_iter().filter(|line| !on_cards.0.contains(line)).collect::<Vec<_>>()
        };
        // The address in the cluster is on a VLAN of the card.
        let one = &new(said("198.51.100.7/24 brd +", "enp1s0"))[..];
        assert!(matches!(one, [note] if note.starts_with("NOTE: 192.0.2.7, this server's address")), "{one:?}");
        // The callers come in on one.
        let one = &new(said("192.0.2.7/24 brd +", "enp1s0.2063"))[..];
        assert!(matches!(one, [note] if note.starts_with("NOTE: enp1s0.2063, on which")), "{one:?}");
        fs::remove_dir_all(&folder).expect("the folder goes away");
    }

    #[test]
    fn a_server_without_a_list_is_told_so() {
        let folder = std::env::temp_dir().join(format!("raise-net-reasons-{}", std::process::id()));
        let found = reasons(&folder.join("net.json"));
        assert!(found[0].contains("no program follows"), "{found:?}");
        assert!(found[1].contains("there is no list"), "{found:?}");
        assert!(!folder.exists(), "to ask makes nothing");
    }

    #[test]
    fn a_list_is_written_for_each_change_and_for_no_position_alone() {
        let list = with_nets(a_net(5), a_net(5));
        let number = |now: Known| next(Some(list.clone()), now).map(|new| new.number);
        assert_eq!(number(with_nets(a_net(6), a_net(9))), None);
        assert_eq!(number(with_nets(a_net(4), a_net(5))), Some(4), "one that went back");
        for at in [4, 5, 6] {
            for (what, net) in harmful(at) {
                for now in [with_nets(net, a_net(6)), with_nets(a_net(6), net)] {
                    let new = next(Some(list.clone()), now.clone()).expect(what);
                    assert_eq!((new.number, new.still(&now), list.still(&now)), (4, true, false), "{what}, {at}");
                }
            }
        }
        // Without a list of this start there is a new one, whatever it says.
        assert_eq!(next(None, list.clone()).map(|new| new.number), Some(1));
        let earlier = Known { boot: "another".to_owned(), ..list.clone() };
        assert_eq!(next(Some(earlier), list.clone()).map(|new| new.number), Some(1));
    }

    /// A server with one net, whose position goes on between any two looks. `during` gets the net while a list is being made,
    /// after all for it was read, with the number of the list before. Gives the last list, and the net a moment later.
    fn followed(during: impl Fn(u64, &mut Net) + Send + 'static) -> (Known, Net) {
        let _together = COUNTED.read();
        let net = Arc::new(Mutex::new(a_net(5)));
        let list = Arc::new(Mutex::new(None));
        let (of_it, written) = (Arc::clone(&net), Arc::clone(&list));
        thread::spawn(move || {
            let messages = Messages::open().expect("a socket");
            let look = || {
                let mut net = of_it.lock().expect("a net");
                net.at += 1;
                *net
            };
            let still = |before: &Net, now: &Net| with_nets(*before, a_net(5)).still(&with_nets(*now, a_net(5)));
            turns(&messages, look, still, |seen| {
                let mut list = written.lock().expect("a list");
                during(list.as_ref().map_or(0, |list: &Known| list.number), &mut of_it.lock().expect("a net"));
                if let Some(new) = next(list.clone(), with_nets(*seen, a_net(5))) {
                    *list = Some(new);
                }
            })
        });
        thread::sleep(6 * LOOK);
        let list = list.lock().expect("a list").clone().expect("the first one");
        let net = *net.lock().expect("a net");
        (list, net)
    }

    #[test]
    fn a_change_that_comes_while_the_list_is_written_gets_into_the_next_one() {
        for which in 0..4 {
            let (list, net) = followed(move |number, net| {
                if number == 0 {
                    *net = harmful(net.at + 1)[which].1;
                }
            });
            let (what, _) = harmful(0)[which];
            assert!(list.still(&with_nets(net, a_net(5))), "{what}: {net:?} and {list:?}");
            assert_eq!(list.number, 2, "{what}");
        }
    }

    #[test]
    fn positions_that_go_on_write_no_list() {
        let (list, net) = followed(|_, _| {});
        assert!(net.at >= 8, "it was looked at again and again: {net:?}");
        assert_eq!((list.number, list.still(&with_nets(net, a_net(5)))), (1, true));
    }

    /// What a program costs is counted for the whole process, so for all tests that run at that moment. The one that runs
    /// such a program holds this alone.
    static COUNTED: RwLock<()> = RwLock::new(());

    /// Keeps a processor for so long.
    fn work(time: Duration) {
        let from = clock(libc::CLOCK_THREAD_CPUTIME_ID);
        while clock(libc::CLOCK_THREAD_CPUTIME_ID) - from < time {
            std::hint::spin_loop();
        }
    }

    /// How often `turns` looked and took within this time, when each of both does this and each look finds something new.
    fn played(time: Duration, look: impl Fn() + Send + 'static, take: impl Fn() + Send + 'static) -> (u32, u32) {
        let _together = COUNTED.read();
        let counts = Arc::new([AtomicU32::new(0), AtomicU32::new(0)]);
        let of_it = Arc::clone(&counts);
        // It never ends by itself, so it goes with the program of the test.
        thread::spawn(move || {
            let messages = Messages::open().expect("a socket");
            let looked = || {
                look();
                of_it[0].fetch_add(1, Ordering::Relaxed)
            };
            let still = |before: &u32, now: &u32| before == now;
            turns(&messages, looked, still, |_| {
                take();
                of_it[1].fetch_add(1, Ordering::Relaxed);
            })
        });
        thread::sleep(time);
        (counts[0].load(Ordering::Relaxed), counts[1].load(Ordering::Relaxed))
    }

    #[test]
    fn on_a_slow_server_it_takes_a_fiftieth_of_a_processor() {
        let [time, look, take] = [4000, 10, 20].map(Duration::from_millis);
        let (looks, takes) = played(time, move || work(look), move || work(take));
        // What may be used at once comes on top, the work with which it goes over that, and the first list.
        let most = time / PART + SAVED / PART + 2 * (look + take);
        let worked = look * looks + take * takes;
        assert!(worked <= most, "{looks} looks and {takes} lists took {worked:?} of {time:?}, at most {most:?}");
        assert!(takes >= 2, "it still goes on: {takes}");
    }

    #[test]
    fn on_a_fast_server_a_change_is_seen_as_soon_as_before() {
        let [time, look, take] = [4000, 1, 2].map(Duration::from_millis);
        let (_, takes) = played(time, move || work(look), move || work(take));
        // Each look finds something here, so there is one list for each pause of 200 ms.
        assert!(takes >= 16, "{takes} lists in {time:?}");
    }

    #[test]
    fn many_changes_right_after_a_start_wait_no_longer_than_later() {
        let [time, look, take] = [2000, 2, 10].map(Duration::from_millis);
        let (_, takes) = played(time, move || work(look), move || work(take));
        // Without what it saved there would be one list in 600 ms.
        assert!(takes >= 7, "{takes} lists in {time:?}");
    }

    #[test]
    fn what_the_first_list_costs_holds_nothing_up() {
        let [time, first, take] = [3000, 200, 1].map(Duration::from_millis);
        let begun = AtomicU32::new(0);
        let cost = move || work(if begun.fetch_add(1, Ordering::Relaxed) == 0 { first } else { take });
        let (_, takes) = played(time, || {}, cost);
        assert!(takes >= 6, "{takes} lists in {time:?}");
    }

    #[test]
    fn to_wait_for_a_processor_is_no_work() {
        let [time, pause] = [4000, 100].map(Duration::from_millis);
        let (_, takes) = played(time, move || thread::sleep(pause), move || thread::sleep(pause));
        // Counted as work, one such look would keep it from the next one for five seconds.
        assert!(takes >= 6, "{takes} lists in {time:?}");
    }

    #[test]
    fn what_a_program_costs_that_it_runs_is_counted() {
        let _alone = COUNTED.write();
        let before = worked();
        known::run("sh", &["-c", "i=0; while [ $i -lt 100000 ]; do i=$((i + 1)); done"], "").expect("it counts");
        assert!(worked() - before >= Duration::from_millis(5), "{:?}", worked() - before);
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
