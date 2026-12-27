//! A vmm ends at each step of a frame's way, and another one goes on.

use std::io::{Read, Seek, SeekFrom, Write};
use std::os::unix::process::ExitStatusExt;

use super::*;

/// Where a vmm is killed in the way of one frame.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum At {
    Taken,
    Written,
    Left,
    Marked,
}

/// What a vmm that comes after knows of the last frame.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Knows {
    /// What the words say.
    Words,
    /// Only the place: it takes the last frame for marked.
    Marked,
    /// Only the place: it takes the last frame for unmarked.
    Unmarked,
}

const FRAMES: u32 = 6;
/// The ring goes round while its frames are sent.
const FIRST: u16 = u16::MAX - 2;

struct Way {
    sent: Sent,
    /// The ring's used index. What lies there is the frame of that index.
    ring: Mapped,
    tap: std::fs::File,
}

impl Way {
    fn used(&self) -> u16 {
        self.ring.word(0).load(Ordering::Acquire) as u16
    }

    fn mark(&self, used: u16) {
        self.ring.word(0).store(u32::from(used), Ordering::Release);
    }

    /// Sends what is in the ring from `place` on. Nothing here needs memory:
    /// it runs in a process that was split off from one with many threads.
    fn serve(&mut self, mut place: u64, end: Option<(u32, At)>) {
        let kill = |frame, at| {
            if end == Some((frame, at)) {
                // SAFETY: ends this process.
                unsafe { libc::kill(libc::getpid(), libc::SIGKILL) };
            }
        };
        self.sent.set(3, place, self.used());
        while self.used() != FIRST.wrapping_add(FRAMES as u16) {
            let used = self.used();
            let frame = u32::from(used.wrapping_sub(FIRST));
            kill(frame, At::Taken);
            place += 1;
            self.sent.set(3, place, used.wrapping_add(1));
            kill(frame, At::Written);
            let _ = self.tap.write_all(&frame.to_le_bytes());
            kill(frame, At::Left);
            self.mark(used.wrapping_add(1));
            kill(frame, At::Marked);
        }
    }
}

/// The frames that left when a vmm is killed at `end` and one that `knows`
/// goes on.
fn left(end: (u32, At), knows: Knows) -> Vec<u32> {
    let directory = tempfile::tempdir().unwrap();
    let path = directory.path().join("sent");
    let words = |mut all: All| all.of("eth0", 4, ["eth0"].into_iter()).unwrap();
    let mut way = Way {
        sent: words(All::create(&path).unwrap()),
        ring: Mapped::create(&directory.path().join("ring"), PAGE).unwrap(),
        tap: tempfile::tempfile().unwrap(),
    };
    way.mark(FIRST);
    // SAFETY: the child only stores, writes and kills itself.
    let child = unsafe { libc::fork() };
    if child == 0 {
        way.serve(0, Some(end));
        // SAFETY: ends the child without what the parent would do at its end.
        unsafe { libc::_exit(1) };
    }
    assert!(child > 0);
    let mut status = 0;
    // SAFETY: the child made above, and a place for its status.
    assert_eq!(unsafe { libc::waitpid(child, &mut status, 0) }, child);
    let status = std::process::ExitStatus::from_raw(status);
    assert_eq!(status.signal(), Some(libc::SIGKILL));

    way.sent = words(All::open(&path).unwrap());
    let stood = way.sent.stood(3).unwrap();
    let used = way.used();
    let unmarked = match knows {
        Knows::Words => stood.is_unmarked(used),
        Knows::Marked => false,
        Knows::Unmarked => true,
    };
    if unmarked {
        way.mark(used.wrapping_add(1));
    }
    way.serve(stood.place, None);
    if knows == Knows::Words {
        assert_eq!(way.sent.stood(3).unwrap().place, u64::from(FRAMES));
    }
    let mut frames = Vec::new();
    way.tap.seek(SeekFrom::Start(0)).unwrap();
    way.tap.read_to_end(&mut frames).unwrap();
    let frame = |bytes: &[u8]| u32::from_le_bytes(bytes.try_into().unwrap());
    frames.chunks(4).map(frame).collect()
}

/// A frame is lost only where it cannot be known whether it left, and never
/// sent twice. Without the ring's index in the word one of both goes wrong.
#[test]
fn a_frame_leaves_at_most_once_wherever_its_vmm_ends() {
    let all: Vec<u32> = (0..FRAMES).collect();
    // The ring goes round behind frame 2.
    for frame in 0..FRAMES - 1 {
        let but: Vec<u32> = all.iter().copied().filter(|it| *it != frame).collect();
        for at in [At::Taken, At::Written, At::Left, At::Marked] {
            let right = match at {
                At::Written => &but,
                _ => &all,
            };
            assert_eq!(&left((frame, at), Knows::Words), right, "{frame} {at:?}");
        }
        let twice = left((frame, At::Left), Knows::Marked);
        assert_eq!(twice.iter().filter(|it| **it == frame).count(), 2);
        let lost = left((frame, At::Marked), Knows::Unmarked);
        assert!(!lost.contains(&(frame + 1)), "{lost:?}");
    }
}

#[test]
fn a_ring_that_was_set_up_again_has_no_frame_to_be_marked() {
    let stood = |used| Stood {
        place: 70_000,
        used,
    };
    assert!(stood(0).is_unmarked(u16::MAX));
    assert!(stood(58).is_unmarked(57));
    for used in [58, 0, 59, 56] {
        assert!(!stood(58).is_unmarked(used), "{used}");
    }
}

#[test]
fn each_net_has_words_of_its_own() {
    let directory = tempfile::tempdir().unwrap();
    let path = directory.path().join("sent");
    let mut has: Vec<String> = (0..NETS).map(|net| format!("net{net}")).collect();
    let mut all = All::create(&path).unwrap();
    let of = |all: &mut All, net: &str, has: &[String]| {
        all.of(net, QUEUES, has.iter().map(String::as_str))
    };
    for (at, net) in (0u16..).zip(&has) {
        let sent = of(&mut all, net, &has).unwrap();
        assert_eq!(sent.stood(at), None);
        sent.set(at, PLACES - 1 - u64::from(at), 65535 - at);
    }
    has.push(String::from("one more"));
    assert!(matches!(of(&mut all, "one more", &has), Err(NoRoom::Nets)));
    assert!(matches!(
        all.of("net0", QUEUES + 1, ["net0"].into_iter()),
        Err(NoRoom::Queues(_, 65))
    ));

    let mut all = All::open(&path).unwrap();
    for (at, net) in (0u16..).zip(&has[..NETS]) {
        let stood = of(&mut all, net, &has).unwrap().stood(at).unwrap();
        assert_eq!(
            (stood.place, stood.used),
            (PLACES - 1 - u64::from(at), 65535 - at)
        );
    }
    // A net that is gone leaves its words, and one of the same name as
    // before is another net.
    assert_eq!(of(&mut all, "net1", &has).unwrap().stood(1), None);
    has.remove(0);
    let more = of(&mut all, "one more", &has).unwrap();
    assert_eq!(more.stood(0), None);
    assert!(of(&mut all, "net7", &has).unwrap().stood(7).is_none());
}

/// A net that was not asked for since the comeback gave its place away.
#[test]
fn words_that_were_taken_are_not_those_of_the_net_before() {
    let directory = tempfile::tempdir().unwrap();
    let path = directory.path().join("sent");
    let nets: Vec<String> = (0..NETS).map(|net| format!("net{net}")).collect();
    let mut all = All::create(&path).unwrap();
    for net in &nets {
        let has = nets.iter().map(String::as_str);
        all.of(net, 1, has).unwrap().set(0, 9, 9);
    }
    let mut all = All::open(&path).unwrap();
    let rest = || nets[1..].iter().map(String::as_str);
    let new = all.of("new", 1, rest().chain(["new"])).unwrap();
    new.set(0, 5, 5);
    let back = all.of("net0", 1, rest().chain(["net0"])).unwrap();
    assert_eq!(back.stood(0), None);
}
