use std::os::fd::{AsRawFd, RawFd};
use std::sync::Mutex;
use std::sync::atomic::{AtomicU32, Ordering};
use std::time::{Duration, Instant};

use virtio_queue::QueueT;
use virtio_queue::desc::RawDescriptor;
use virtio_queue::desc::split::Descriptor as Split;
use virtio_queue::mock::MockSplitQueue;
use vm_memory::{Address, Bytes, GuestAddress, GuestMemoryMmap};
use vmm_sys_util::eventfd::EventFd;

use super::{HEADER, begin, pass};
use crate::hold::{Gate, Way};
use crate::keep::sent::{All, Sent};
use crate::vm::virtio::ring::Stop;

const NEXT: u16 = 1;
const WRITE: u16 = 2;
const BUFFER: u64 = 0x10_0000;
const SIZE: u16 = 16;

/// A frame that left: owner number, queue, place, bytes.
type Left = (u64, u16, u64, Vec<u8>);

/// What left, in the order in which it left.
#[derive(Default)]
struct Seen(Mutex<Vec<Left>>);

impl Way for Seen {
    fn send(&self, owner: u64, queue: u16, place: u64, frame: &[u8]) -> std::io::Result<()> {
        self.0
            .lock()
            .expect("unpoisoned")
            .push((owner, queue, place, frame.to_vec()));
        Ok(())
    }
}

impl Seen {
    fn places(&self) -> Vec<u64> {
        self.0
            .lock()
            .expect("unpoisoned")
            .iter()
            .map(|sent| sent.2)
            .collect()
    }
}

fn memory() -> GuestMemoryMmap {
    GuestMemoryMmap::from_ranges(&[(GuestAddress(0), 0x20_0000)]).expect("memory")
}

/// A frame of one part: its header, then `body`.
fn frame(memory: &GuestMemoryMmap, number: u16, body: &[u8]) -> RawDescriptor {
    let at = BUFFER + u64::from(number) * 0x1000;
    let mut bytes = vec![0u8; HEADER];
    bytes.extend_from_slice(body);
    memory
        .write_slice(&bytes, GuestAddress(at))
        .expect("room for a frame");
    RawDescriptor::from(Split::new(at, bytes.len() as u32, 0, 0))
}

fn used(queue: &MockSplitQueue<'_, GuestMemoryMmap>) -> u16 {
    queue.used().idx().load()
}

#[test]
fn a_closed_gate_sends_nothing_and_leaves_every_frame_waiting_in_the_ring() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..5).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(3);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    let took = pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );

    assert!(!took);
    assert_eq!(way.places(), Vec::<u64>::new(), "nothing left");
    assert_eq!(used(&mock), 0, "no frame is marked used");
    assert_eq!(queue.next_avail(), 0, "no frame is taken from the ring");
    assert_eq!(lane.waiting_to(), 5, "the gate knows how far frames wait");
}

#[test]
fn an_opened_gate_sends_the_frames_below_its_place_in_order_and_no_further() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..5).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(3);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );

    gate.open(3, "eth0", 0, 3).expect("opened to place 3");
    let took = pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );

    assert!(took);
    assert_eq!(way.places(), vec![0, 1, 2]);
    assert_eq!(used(&mock), 3);
    assert_eq!(queue.next_avail(), 3, "two frames still wait in the ring");
    let sent = way.0.lock().expect("unpoisoned");
    for (number, (owner, queue, _, bytes)) in sent.iter().enumerate() {
        assert_eq!(
            (*owner, *queue),
            (3, 0),
            "each frame leaves with its owner's number"
        );
        assert_eq!(bytes.len(), HEADER + 60);
        assert_eq!(
            bytes[HEADER..],
            [number as u8; 60],
            "the bytes of the frame, header first"
        );
    }
    drop(sent);

    gate.open(3, "eth0", 0, 5).expect("opened to place 5");
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    assert_eq!(
        way.places(),
        vec![0, 1, 2, 3, 4],
        "the rest follows in order"
    );
}

#[test]
fn a_frame_that_comes_to_wait_after_an_opening_waits_for_the_next_one() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, b"first")], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 1_000)
        .expect("an opening far past what waits");
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    assert_eq!(way.places(), vec![0]);

    mock.add_desc_chains(&[frame(&memory, 1, b"later")], 1)
        .expect("a later frame");
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );

    assert_eq!(
        way.places(),
        vec![0],
        "the later frame did not leave on the old opening"
    );
    assert_eq!(lane.waiting_to(), 2);
}

#[test]
fn a_frame_of_several_parts_leaves_as_one() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    memory
        .write_slice(&[0u8; HEADER], GuestAddress(BUFFER))
        .expect("room");
    memory
        .write_slice(b"abc", GuestAddress(BUFFER + 0x1000))
        .expect("room");
    memory
        .write_slice(b"defg", GuestAddress(BUFFER + 0x2000))
        .expect("room");
    let parts = [
        RawDescriptor::from(Split::new(BUFFER, HEADER as u32, NEXT, 1)),
        RawDescriptor::from(Split::new(BUFFER + 0x1000, 3, NEXT, 2)),
        RawDescriptor::from(Split::new(BUFFER + 0x2000, 4, 0, 0)),
    ];
    mock.add_desc_chains(&parts, 0)
        .expect("a frame of three parts");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 1).expect("opened");

    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );

    let sent = way.0.lock().expect("unpoisoned");
    assert_eq!(sent.len(), 1);
    assert_eq!(sent[0].3[HEADER..], *b"abcdefg");
}

/// A ring that cannot be followed ends the queue: nothing of the frame
/// leaves, the queue takes nothing more, and the monitor goes on.
fn ends_the_queue(parts: &[RawDescriptor]) {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(parts, 0)
        .expect("a frame written wrong");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 1).expect("opened");

    let took = pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );

    assert!(!took);
    assert_eq!(way.places(), Vec::<u64>::new(), "nothing of it left");
    assert!(!queue.ready(), "the queue takes nothing more");
    assert_eq!(used(&mock), 0);
    assert!(!pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new()
    ));
}

#[test]
fn a_frame_outside_the_machine_s_memory_ends_the_queue() {
    ends_the_queue(&[RawDescriptor::from(Split::new(0x7000_0000, 64, 0, 0))]);
}

#[test]
fn a_frame_that_crosses_the_end_of_the_machine_s_memory_ends_the_queue() {
    ends_the_queue(&[RawDescriptor::from(Split::new(0x20_0000 - 32, 64, 0, 0))]);
}

#[test]
fn a_frame_with_a_part_to_be_written_to_ends_the_queue() {
    ends_the_queue(&[RawDescriptor::from(Split::new(BUFFER, 64, WRITE, 0))]);
}

#[test]
fn a_frame_shorter_than_its_header_ends_the_queue() {
    ends_the_queue(&[RawDescriptor::from(Split::new(BUFFER, 4, 0, 0))]);
}

#[test]
fn a_frame_larger_than_the_card_takes_ends_the_queue() {
    let parts: Vec<RawDescriptor> = (0..3u16)
        .map(|n| {
            RawDescriptor::from(Split::new(
                BUFFER,
                0x8000,
                if n < 2 { NEXT } else { 0 },
                n + 1,
            ))
        })
        .collect();
    ends_the_queue(&parts);
}

#[test]
fn a_frame_whose_parts_link_in_a_circle_is_cut_at_as_many_parts_as_the_queue_has_places() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    memory
        .write_slice(&[7u8; 8], GuestAddress(BUFFER))
        .expect("room");
    for index in 0..2u16 {
        let part = RawDescriptor::from(Split::new(BUFFER, 8, NEXT, (index + 1) % 2));
        mock.desc_table().store(index, part).expect("a part");
    }
    mock.avail().ring().ref_at(0).expect("the ring").store(0);
    mock.avail().idx().store(1);
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 1).expect("opened");

    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );

    // The circle harms the machine alone: its frame is its own bytes, as often as the queue has places.
    let sent = way.0.lock().expect("unpoisoned");
    assert_eq!(sent.len(), 1);
    assert_eq!(sent[0].3.len(), usize::from(SIZE) * 8);
    assert_eq!(lane.next(), 1, "the monitor goes on");
}

#[test]
fn a_ring_that_says_more_frames_wait_than_it_holds_ends_the_queue() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, b"one")], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    mock.avail().idx().store(SIZE + 9);
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );

    assert!(!queue.ready());
    assert_eq!(
        lane.waiting_to(),
        0,
        "a broken ring tells the gate of no frame"
    );
}

#[test]
fn a_frame_the_way_does_not_take_is_counted_lost_and_the_next_one_follows() {
    struct Refusing;
    impl Way for Refusing {
        fn send(&self, _: u64, _: u16, _: u64, _: &[u8]) -> std::io::Result<()> {
            Err(std::io::Error::other("the tap is down"))
        }
    }
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, b"x")).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let stop = Stop::new().expect("a stop");
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &Refusing,
        None,
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 2).expect("opened");

    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &Refusing,
        None,
        &mut Vec::new(),
    );

    assert_eq!(lane.lost(), 2);
    assert_eq!(
        lane.next(),
        2,
        "a lost frame keeps its place: the next one has the next place"
    );
    assert_eq!(used(&mock), 2);
}

#[test]
fn after_two_take_overs_in_a_row_a_frame_of_the_first_owner_is_not_sent_a_third_time() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, b"ping")], 0)
        .expect("a frame");
    let stop = Stop::new().expect("a stop");

    // Owner 1 made the frame. It waits when the state is taken.
    let first = Gate::closed(1);
    let lane = first.lane("eth0", 0).expect("a lane");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &Seen::default(),
        None,
        &mut Vec::new(),
    );
    let state = first.kept("eth0");
    assert_eq!((state.queues[0].next, state.queues[0].end), (0, 1));

    // Owner 2 takes the machine from that state and may send the frame: perhaps a second time.
    let second = Gate::closed(2);
    second.go_on_from("eth0", 1, state.clone()).expect("taken");
    let lane = second.lane("eth0", 0).expect("a lane");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let way = Seen::default();
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    assert_eq!(
        way.places(),
        Vec::<u64>::new(),
        "its gate is closed until it is opened"
    );
    second.open(2, "eth0", 0, 1).expect("opened");
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    assert_eq!(
        way.places(),
        vec![0],
        "the owner after the one that made it sends it"
    );
    assert_eq!(
        way.0.lock().expect("unpoisoned")[0].0,
        2,
        "under its own number"
    );

    // Owner 2 ends before any state says that the frame left. Owner 3 takes the machine from what owner 2
    // went on from: the frame still waits there, and it is taken from the ring without being sent.
    let accepted = state.taken_by(2).expect("what owner 2 went on from");
    let third = Gate::closed(3);
    third.go_on_from("eth0", 1, accepted).expect("taken");
    let lane = third.lane("eth0", 0).expect("a lane");
    memory
        .write_obj(0u16, GuestAddress(mock.used_addr().0 + 2))
        .expect("the used ring as the state had it");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let way = Seen::default();
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    third.open(3, "eth0", 0, 1).expect("opened");
    let took = pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    assert!(took, "the frame is taken from the ring");
    assert_eq!(way.places(), Vec::<u64>::new(), "and not sent a third time");
    assert_eq!((lane.next(), lane.skipped()), (1, 1));
    assert_eq!(used(&mock), 1, "the machine is told that the frame is gone");
}

/// The words of the net eth0 with one transmit queue, in a folder that lasts
/// as long as the test.
fn words() -> (tempfile::TempDir, Sent) {
    let directory = tempfile::tempdir().expect("a folder");
    let mut all = All::create(&directory.path().join("sent")).expect("the file");
    let sent = all.of("eth0", 1, ["eth0"].into_iter()).expect("room");
    (directory, sent)
}

/// A way that looks at the word at the moment a frame leaves.
struct Watching<'a> {
    sent: &'a Sent,
    seen: Mutex<Vec<(u64, u64, u16)>>,
}

impl Way for Watching<'_> {
    fn send(&self, _owner: u64, queue: u16, place: u64, _frame: &[u8]) -> std::io::Result<()> {
        let stood = self.sent.stood(queue).expect("a word");
        self.seen
            .lock()
            .expect("unpoisoned")
            .push((place, stood.place, stood.used));
        Ok(())
    }
}

#[test]
fn the_word_of_a_frame_is_written_before_the_frame_leaves() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..3).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let stop = Stop::new().expect("a stop");
    let (_directory, sent) = words();
    let way = Watching {
        sent: &sent,
        seen: Mutex::default(),
    };

    begin(&mut queue, &memory, &lane, Some(&sent));
    let stood = sent.stood(0).map(|stood| (stood.place, stood.used));
    assert_eq!(
        stood, None,
        "place 0 and index 0 are the word of a queue that sent nothing"
    );
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        Some(&sent),
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 3).expect("opened");
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        Some(&sent),
        &mut Vec::new(),
    );

    // As each frame left, the word already said: the next place, and the used index once this one is marked.
    assert_eq!(
        *way.seen.lock().expect("unpoisoned"),
        [(0, 1, 1), (1, 2, 2), (2, 3, 3)]
    );
    assert_eq!(used(&mock), 3);
}

#[test]
fn a_frame_that_may_have_left_under_the_monitor_before_is_marked_and_not_sent_again() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..3).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let (_directory, sent) = words();
    let stop = Stop::new().expect("a stop");
    {
        // The monitor before: it sent the first frame, wrote the word of the second and ended there, with
        // the second frame at the tap or not. Its record of the gate is older: it says place 0.
        let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
        let gate = Gate::closed(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        begin(&mut queue, &memory, &lane, Some(&sent));
        let way = Seen::default();
        pass(
            &mut queue,
            &memory,
            &stop,
            &lane,
            &way,
            Some(&sent),
            &mut Vec::new(),
        );
        gate.open(1, "eth0", 0, 1).expect("opened");
        pass(
            &mut queue,
            &memory,
            &stop,
            &lane,
            &way,
            Some(&sent),
            &mut Vec::new(),
        );
        assert_eq!(way.places(), [0]);
        sent.set(0, 2, 2);
    }
    assert_eq!(used(&mock), 1, "the second frame is not marked used");

    // The monitor after it, with a queue as an old record gives it: at the start of the ring.
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let way = Seen::default();
    begin(&mut queue, &memory, &lane, Some(&sent));

    assert_eq!(
        used(&mock),
        2,
        "the frame that may have left is marked used"
    );
    assert_eq!(
        (lane.next(), lane.skipped()),
        (2, 1),
        "and counted as not sent again"
    );
    let stood = sent.stood(0).expect("a word");
    assert_eq!((stood.place, stood.used), (2, 2));
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        Some(&sent),
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 3).expect("opened");
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        Some(&sent),
        &mut Vec::new(),
    );
    assert_eq!(
        way.places(),
        [2],
        "only the third frame leaves, under its own place"
    );
    assert_eq!(used(&mock), 3);
}

#[test]
fn a_ring_that_the_machine_set_up_again_has_no_frame_to_mark() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let (_directory, sent) = words();
    // The ring before stood at 77 when its last frame was taken; the new ring starts at 0.
    sent.set(0, 5, 77);
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    begin(&mut queue, &memory, &lane, Some(&sent));

    assert_eq!(used(&mock), 0, "nothing is marked");
    assert_eq!((lane.next(), lane.skipped()), (5, 0), "the places go on");
    let stood = sent.stood(0).expect("a word");
    assert_eq!(
        (stood.place, stood.used),
        (5, 0),
        "and the word says where this ring stands"
    );
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        Some(&sent),
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 7).expect("opened");
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        Some(&sent),
        &mut Vec::new(),
    );
    assert_eq!(way.places(), [5, 6]);
}

#[test]
fn a_word_one_ahead_of_a_ring_in_which_nothing_waits_marks_nothing() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let (_directory, sent) = words();
    sent.set(0, 9, 1);
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");

    begin(&mut queue, &memory, &lane, Some(&sent));

    assert_eq!(used(&mock), 0);
    assert_eq!((lane.next(), lane.skipped()), (9, 0));
}

#[test]
fn a_queue_without_words_starts_as_before() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");

    begin(&mut queue, &memory, &lane, None);

    assert_eq!((used(&mock), lane.next(), lane.skipped()), (0, 0, 0));
}

/// A way through which the machine publishes one more frame at the moment
/// the frame at `when` leaves: after the look at the ring, and before the
/// machine is told to say the next frame.
struct Late<'a> {
    memory: &'a GuestMemoryMmap,
    table: GuestAddress,
    ring: GuestAddress,
    when: u64,
    more: RawDescriptor,
    left: Seen,
}

impl Way for Late<'_> {
    fn send(&self, owner: u64, queue: u16, place: u64, frame: &[u8]) -> std::io::Result<()> {
        if place == self.when {
            // As a driver does: the descriptor, its place in the ring, then the index.
            let index = self.ring.unchecked_add(2);
            let available: u16 = self.memory.read_obj(index).expect("the index");
            let entry = self.table.unchecked_add(u64::from(available) * 16);
            self.memory.write_obj(self.more, entry).expect("the table");
            let slot = self.ring.unchecked_add(4 + u64::from(available % SIZE) * 2);
            self.memory.write_obj(available, slot).expect("the ring");
            self.memory
                .write_obj(available + 1, index)
                .expect("the index");
        }
        self.left.send(owner, queue, place, frame)
    }
}

/// One frame waits and may leave. As it leaves, the machine publishes a
/// second one, and no kick and no question of the gate follows.
fn knows_a_frame_published_as_the_last_one_leaves(event_indexes: bool) {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, b"first")], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    queue.set_event_idx(event_indexes);
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let stop = Stop::new().expect("a stop");
    let way = Late {
        memory: &memory,
        table: mock.desc_table_addr(),
        ring: mock.avail_addr(),
        when: 0,
        more: frame(&memory, 1, b"second"),
        left: Seen::default(),
    };
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 1).expect("opened to place 1");

    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );

    assert_eq!(way.left.places(), vec![0], "the first frame left");
    assert_eq!(mock.avail().idx().load(), 2, "the second one was published");
    assert_eq!(
        lane.waiting_to(),
        2,
        "the gate knows of the frame that came to wait as the first one left, without another kick"
    );
    assert_eq!(
        lane.open_to(),
        1,
        "and it does not leave on the opening that was asked before it was made"
    );
}

#[test]
fn a_frame_published_before_the_notice_is_armed_is_seen_without_another_kick_with_event_indexes() {
    knows_a_frame_published_as_the_last_one_leaves(true);
}

#[test]
fn a_frame_published_before_the_notice_is_armed_is_seen_without_another_kick_without_event_indexes()
{
    knows_a_frame_published_as_the_last_one_leaves(false);
}

#[test]
fn a_ring_in_which_nothing_came_to_wait_is_looked_at_once_in_a_pass() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..3).map(|n| frame(&memory, n, b"x")).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    queue.set_event_idx(true);
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );

    assert_eq!(lane.waiting_to(), 3);
    assert_eq!(
        lane.looks(),
        1,
        "frames that wait behind a closed gate are no reason to look twice"
    );
}

/// A way that says of its first `refuses` tries that it took nothing, with
/// `error`, and takes every frame after that. `room` is its word that it
/// takes frames again.
struct Slow {
    refuses: u32,
    error: i32,
    tries: AtomicU32,
    room: EventFd,
    left: Seen,
}

impl Slow {
    fn new(refuses: u32, error: i32) -> Self {
        Self {
            refuses,
            error,
            tries: AtomicU32::new(0),
            room: EventFd::new(0).expect("an event"),
            left: Seen::default(),
        }
    }

    /// Says from now on that it has no room: an event whose count is full
    /// cannot be written to.
    fn full(self) -> Self {
        self.room.write(u64::MAX - 1).expect("the event is filled");
        self
    }

    fn tries(&self) -> u32 {
        self.tries.load(Ordering::Acquire)
    }
}

impl Way for Slow {
    fn send(&self, owner: u64, queue: u16, place: u64, frame: &[u8]) -> std::io::Result<()> {
        if self.tries.fetch_add(1, Ordering::AcqRel) < self.refuses {
            return Err(std::io::Error::from_raw_os_error(self.error));
        }
        self.left.send(owner, queue, place, frame)
    }

    fn takes_again(&self) -> Option<RawFd> {
        Some(self.room.as_raw_fd())
    }
}

/// Two frames that may both leave, through `way`, with the words kept.
fn two_frames_leave(way: &Slow) -> (u64, u64, u16, Option<(u64, u16)>) {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let stop = Stop::new().expect("a stop");
    let (_directory, sent) = words();
    begin(&mut queue, &memory, &lane, Some(&sent));
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        way,
        Some(&sent),
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 2).expect("opened");

    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        way,
        Some(&sent),
        &mut Vec::new(),
    );

    let stood = sent.stood(0).map(|stood| (stood.place, stood.used));
    (lane.lost(), lane.next(), used(&mock), stood)
}

#[test]
fn a_frame_the_way_has_no_room_for_once_leaves_once_and_in_its_order() {
    let way = Slow::new(1, libc::EAGAIN);

    let (lost, next, used, stood) = two_frames_leave(&way);

    assert_eq!(
        way.left.places(),
        vec![0, 1],
        "each frame left once, the one that waited first"
    );
    assert_eq!(
        way.tries(),
        3,
        "the first frame was given twice, the second once"
    );
    assert_eq!(lost, 0, "a frame that waits for room is not lost");
    assert_eq!((next, used), (2, 2));
    assert_eq!(
        stood,
        Some((2, 2)),
        "the word is that of two frames that left"
    );
    let sent = way.left.0.lock().expect("unpoisoned");
    assert_eq!(
        sent[0].3[HEADER..],
        [0u8; 60],
        "the bytes of the first frame"
    );
    assert_eq!(
        sent[1].3[HEADER..],
        [1u8; 60],
        "the bytes of the second frame"
    );
}

#[test]
fn a_frame_the_way_has_no_memory_for_is_given_again_after_a_pause() {
    for error in [libc::ENOMEM, libc::ENOBUFS] {
        let way = Slow::new(2, error);
        let began = Instant::now();

        let (lost, next, used, _) = two_frames_leave(&way);

        assert_eq!(way.left.places(), vec![0, 1]);
        assert_eq!((lost, next, used), (0, 2, 2));
        assert!(
            began.elapsed() >= Duration::from_millis(15),
            "it was not given again at once, twice: {:?}",
            began.elapsed()
        );
    }
}

#[test]
fn a_frame_that_may_have_left_is_not_given_again_whatever_the_way_says_of_its_room() {
    let way = Slow::new(1, libc::EIO);

    let (lost, next, used, stood) = two_frames_leave(&way);

    assert_eq!(
        way.left.places(),
        vec![1],
        "the first frame is not tried twice"
    );
    assert_eq!(way.tries(), 2);
    assert_eq!((lost, next, used), (1, 2, 2));
    assert_eq!(stood, Some((2, 2)));
}

/// Tells a thread to stop when the test leaves it, also by a failed check:
/// a thread that waits for room would wait for ever.
struct Stopping<'a>(&'a Stop);

impl Drop for Stopping<'_> {
    fn drop(&mut self) {
        self.0.set();
    }
}

/// Waits until `there` is true, for five seconds at most.
fn until(there: impl Fn() -> bool) -> bool {
    let began = Instant::now();
    while !there() {
        if began.elapsed() > Duration::from_secs(5) {
            return false;
        }
        std::thread::sleep(Duration::from_millis(1));
    }
    true
}

#[test]
fn a_stop_and_a_question_of_the_gate_get_through_while_a_frame_waits_for_room() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let stop = Stop::new().expect("a stop");
    let (_directory, sent) = words();
    // It takes the first frame and has no room for the second, for as long as it is asked.
    let way = Slow {
        refuses: u32::MAX,
        ..Slow::new(0, libc::EAGAIN).full()
    };
    begin(&mut queue, &memory, &lane, Some(&sent));
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &Seen::default(),
        Some(&sent),
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 1).expect("opened to place 1");
    let first = Seen::default();
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &first,
        Some(&sent),
        &mut Vec::new(),
    );
    assert_eq!(first.places(), vec![0]);
    gate.open(1, "eth0", 0, 2).expect("opened to place 2");

    let ended = std::thread::scope(|scope| {
        let waiting = scope.spawn(|| {
            pass(
                &mut queue,
                &memory,
                &stop,
                &lane,
                &way,
                Some(&sent),
                &mut Vec::new(),
            )
        });
        let _stopping = Stopping(&stop);
        assert!(until(|| way.tries() == 1), "the frame was given once");
        // While it waits the word is the one written before it: a monitor after this one, ended
        // here, takes the frame for one that may have left.
        let stood = sent.stood(0).expect("a word");
        assert_eq!((stood.place, stood.used), (2, 2));
        assert!(stood.is_unmarked(used(&mock)));
        let looks = lane.looks();
        lane.look();
        assert!(
            until(|| lane.looks() > looks),
            "a question of the gate is answered while the frame waits"
        );
        assert_eq!(lane.waiting_to(), 2, "and the frame is one that waits");
        assert!(!waiting.is_finished(), "it waits on");
        stop.set();
        until(|| waiting.is_finished())
    });

    assert!(ended, "the stop got through");
    assert_eq!(way.tries(), 1, "the frame was not given again");
    assert_eq!(lane.lost(), 0);
    assert_eq!((lane.next(), used(&mock)), (1, 1), "it is not taken");
    assert_eq!(queue.next_avail(), 1, "it is the next frame of the ring");
    let stood = sent.stood(0).expect("a word");
    assert_eq!(
        (stood.place, stood.used),
        (1, 1),
        "the word says again where the queue stands"
    );

    // The same monitor goes on after the pause: the frame leaves, once.
    let (after, again) = (Seen::default(), Stop::new().expect("a stop"));
    begin(&mut queue, &memory, &lane, Some(&sent));
    pass(
        &mut queue,
        &memory,
        &again,
        &lane,
        &after,
        Some(&sent),
        &mut Vec::new(),
    );
    assert_eq!(after.places(), vec![1]);
    assert_eq!(
        lane.skipped(),
        0,
        "it is not taken for one that may have left"
    );
    assert_eq!(used(&mock), 2);
}

#[test]
fn a_refused_gate_ends_the_wait_for_room_at_the_next_question() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, b"only")], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let stop = Stop::new().expect("a stop");
    let way = Slow {
        refuses: u32::MAX,
        ..Slow::new(0, libc::EAGAIN).full()
    };
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    gate.open(1, "eth0", 0, 1).expect("opened");

    let ended = std::thread::scope(|scope| {
        let waiting = scope.spawn(|| {
            pass(
                &mut queue,
                &memory,
                &stop,
                &lane,
                &way,
                None,
                &mut Vec::new(),
            )
        });
        let _stopping = Stopping(&stop);
        assert!(until(|| way.tries() == 1), "the frame was given once");
        gate.refuse(1, "a test refuses it").expect("refused");
        lane.look();
        until(|| waiting.is_finished())
    });

    assert!(
        ended,
        "the thread does not wait for room behind a refused gate"
    );
    assert_eq!(way.tries(), 1);
    assert_eq!((lane.lost(), lane.next(), used(&mock)), (0, 0, 0));
    assert_eq!(queue.next_avail(), 0, "the frame stays in the ring");
}
