//! A vmm ends at each step of a frame's way, and another one goes on.

use std::io::{Read, Seek, SeekFrom, Write};
use std::os::unix::process::ExitStatusExt;

use super::*;

/// Where a vmm is killed in the way of one frame.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum At {
    /// Before anything of the frame is written.
    Taken,
    /// The word is written, the frame is not marked used.
    Written,
    /// The frame is marked used: the machine is told "sent". Its copy has not left.
    Marked,
    /// The copies that wait may leave, and none has.
    Opened,
    /// They have left.
    Left,
}

/// What a vmm that comes after goes on from.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Knows {
    /// The ring: a frame that is marked used there was taken, any other is
    /// still to be taken. The word gives the place to go on counting.
    Ring,
    /// The word alone: it takes the frame whose word is written for taken.
    Word,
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

    /// Serves what is in the ring from `place` on, as the queue of a strict
    /// net does: each frame is taken into a buffer and marked used at once,
    /// and the copies leave with an opening, here after every second frame.
    /// Nothing here needs memory: it runs in a process that was split off
    /// from one with many threads.
    fn serve(&mut self, mut place: u64, end: Option<(u32, At)>) {
        let kill = |frame, at| {
            if end == Some((frame, at)) {
                // SAFETY: ends this process.
                unsafe { libc::kill(libc::getpid(), libc::SIGKILL) };
            }
        };
        let (mut buffer, mut held) = ([0u32; FRAMES as usize], 0);
        self.sent.set(3, place, self.used());
        while self.used() != FIRST.wrapping_add(FRAMES as u16) {
            let used = self.used();
            let frame = u32::from(used.wrapping_sub(FIRST));
            kill(frame, At::Taken);
            place += 1;
            self.sent.set(3, place, used.wrapping_add(1));
            kill(frame, At::Written);
            self.mark(used.wrapping_add(1));
            kill(frame, At::Marked);
            buffer[held] = frame;
            held += 1;
            if frame % 2 == 1 {
                kill(frame, At::Opened);
                self.leave(&buffer[..held]);
                held = 0;
                kill(frame, At::Left);
            }
        }
        self.leave(&buffer[..held]);
    }

    fn leave(&mut self, copies: &[u32]) {
        for copy in copies {
            let _ = self.tap.write_all(&copy.to_le_bytes());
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
    if knows == Knows::Word {
        way.mark(stood.used);
    }
    way.serve(stood.place, None);
    if knows == Knows::Ring {
        // A frame whose word was written and that was not marked used is taken again under the word's place:
        // one number stays unused.
        let unused = u64::from(end.1 == At::Written);
        assert_eq!(way.sent.stood(3).unwrap().place, u64::from(FRAMES) + unused);
    }
    let mut frames = Vec::new();
    way.tap.seek(SeekFrom::Start(0)).unwrap();
    way.tap.read_to_end(&mut frames).unwrap();
    let frame = |bytes: &[u8]| u32::from_le_bytes(bytes.try_into().unwrap());
    frames.chunks(4).map(frame).collect()
}

/// No frame leaves twice, wherever its vmm ends. What is missing is what the
/// vmm that ended held as copies: frames that the machine was told were sent
/// and that had not left. A frame that was not marked used is taken by the
/// vmm after it and leaves. Who believes the word and not the ring loses a
/// frame that no vmm ever took.
#[test]
fn a_frame_leaves_at_most_once_wherever_its_vmm_ends() {
    let all: Vec<u32> = (0..FRAMES).collect();
    // The ring goes round behind frame 2.
    for frame in 0..FRAMES {
        for at in [At::Taken, At::Written, At::Marked, At::Opened, At::Left] {
            if matches!(at, At::Opened | At::Left) && frame % 2 == 0 {
                continue;
            }
            // The copies of the vmm that ended: taken since the last opening, and not yet out.
            let since = frame - frame % 2;
            let lost: Vec<u32> = match at {
                At::Taken | At::Written => (since..frame).collect(),
                At::Marked | At::Opened => (since..=frame).collect(),
                At::Left => Vec::new(),
            };
            let right: Vec<u32> = all
                .iter()
                .copied()
                .filter(|it| !lost.contains(it))
                .collect();
            assert_eq!(left((frame, at), Knows::Ring), right, "{frame} {at:?}");
        }
        let believed = left((frame, At::Written), Knows::Word);
        assert!(!believed.contains(&frame), "{frame} {believed:?}");
    }
}

/// The words of a vmm that sent a frame before it marked the frame used are
/// not taken up: this vmm follows the ring's own index, and would take the
/// frame that had left from the ring and send it again.
#[test]
fn the_words_of_the_form_before_are_refused_by_name() {
    let directory = tempfile::tempdir().unwrap();
    let path = directory.path().join("sent");
    drop(All::create(&path).unwrap());
    assert!(All::open(&path).is_ok(), "its own form is taken up");
    let file = std::fs::File::options().write(true).open(&path).unwrap();
    std::os::unix::fs::FileExt::write_all_at(&file, &1u32.to_le_bytes(), 8).unwrap();
    let Err(why) = All::open(&path) else {
        panic!("the form before is taken up");
    };
    assert!(matches!(why, Unreadable::WordsBeforeUsed(1)), "{why:?}");
    assert!(why.to_string().contains("before it marked the frame used"));
    // Any other number is a form that this vmm does not know.
    std::os::unix::fs::FileExt::write_all_at(&file, &9u32.to_le_bytes(), 8).unwrap();
    assert!(matches!(All::open(&path), Err(Unreadable::Version(9))));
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
