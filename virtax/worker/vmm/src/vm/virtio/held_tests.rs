use std::sync::Mutex;

use virtio_queue::QueueT;
use virtio_queue::desc::RawDescriptor;
use virtio_queue::desc::split::Descriptor as Split;
use virtio_queue::mock::MockSplitQueue;
use vm_memory::{Address, Bytes, GuestAddress, GuestMemoryMmap};

use super::{HEADER, begin, last, pass};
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

/// The index from which the machine is told to say that a frame waits
/// (the avail_event of a ring with event indexes): behind the used ring's
/// entries.
fn told(memory: &GuestMemoryMmap, mock: &MockSplitQueue<'_, GuestMemoryMmap>) -> u16 {
    memory
        .read_obj(mock.used_addr().unchecked_add(4 + 8 * u64::from(SIZE)))
        .expect("the event index")
}

/// Whether a driver that moved the ring's index from `old` to `new` owes a
/// kick, by the rule of event indexes.
fn owes_a_kick(told: u16, old: u16, new: u16) -> bool {
    new.wrapping_sub(told).wrapping_sub(1) < new.wrapping_sub(old)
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
    if event_indexes {
        assert_eq!(
            told(&memory, &mock),
            2,
            "the machine is told to say the frame after the last one that was seen"
        );
        assert!(owes_a_kick(told(&memory, &mock), 2, 3));
    }
    assert_eq!(
        queue.next_avail(),
        1,
        "the queue stands where it took its last frame"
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
    assert_eq!(told(&memory, &mock), 3);
    assert_eq!(queue.next_avail(), 0, "nothing was taken from the ring");
}

#[test]
fn a_frame_published_behind_a_closed_gate_after_the_notice_is_armed_owes_a_kick() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, b"first")], 0)
        .expect("a frame");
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
    // The pass is over. Now the machine publishes a second frame: the index goes from 1 to 2.
    let told = told(&memory, &mock);
    mock.add_desc_chains(&[frame(&memory, 1, b"second")], 1)
        .expect("a second frame");

    assert_eq!(way.places(), Vec::<u64>::new(), "the gate is closed");
    assert_eq!(lane.waiting_to(), 1, "the gate knows of the first frame");
    assert!(
        owes_a_kick(told, 1, 2),
        "the machine owes no word for the second frame: it was told index {told}, and the gate would not hear of the frame"
    );
    assert_eq!(queue.next_avail(), 0, "nothing was taken from the ring");
}

#[test]
fn a_ring_that_says_more_frames_wait_than_it_holds_while_the_notice_is_armed_ends_the_queue() {
    /// A way through which the machine writes a wrong index as its frame leaves.
    struct Breaking<'a> {
        memory: &'a GuestMemoryMmap,
        ring: GuestAddress,
    }
    impl Way for Breaking<'_> {
        fn send(&self, _: u64, _: u16, _: u64, _: &[u8]) -> std::io::Result<()> {
            self.memory
                .write_obj(SIZE + 9, self.ring.unchecked_add(2))
                .expect("the index");
            Ok(())
        }
    }
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, b"one")], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    queue.set_event_idx(true);
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let stop = Stop::new().expect("a stop");
    let way = Breaking {
        memory: &memory,
        ring: mock.avail_addr(),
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

    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );

    assert!(!queue.ready(), "the queue takes nothing more");
    assert_eq!(
        queue.next_avail(),
        1,
        "and stands where it took its last frame"
    );
    assert_eq!(
        lane.waiting_to(),
        1,
        "a broken ring tells the gate of no frame"
    );
}

/// The ring that a machine sets up after a reset of its card, with one
/// frame in it: in another place of its memory, and counted from 0 again.
fn anew<'a>(memory: &'a GuestMemoryMmap, body: &[u8]) -> MockSplitQueue<'a, GuestMemoryMmap> {
    let mock = MockSplitQueue::create(memory, GuestAddress(0x8_0000), SIZE);
    mock.add_desc_chains(&[frame(memory, 9, body)], 0)
        .expect("a frame");
    mock
}

#[test]
fn after_a_reset_of_the_card_no_opening_for_the_old_ring_reaches_a_frame_of_the_new_one() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, b"held by a save")], 0)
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
    // The save that holds the first frame is agreed, and the gate is opened for it.
    gate.open(1, "eth0", 0, 1).expect("opened to place 1");
    // Before the queue's thread has taken the frame, the machine resets its card: the card
    // says so at the gate and stops the thread, which ends with a last look (net.rs, `reset`).
    lane.resets();
    stop.set();
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    last(&mut queue, &memory, &lane);
    assert_eq!(
        way.places(),
        Vec::<u64>::new(),
        "a stopped thread takes no frame"
    );

    // The machine sets the card up anew, with a frame that no save holds. The card asks the
    // gate for the queue of the same name, and gets the same one.
    let mock = anew(&memory, b"held by no save");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let stop = Stop::new().expect("a stop");
    let lane = gate.lane("eth0", 0).expect("the same lane");
    begin(&mut queue, &memory, &lane, None);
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
        "the opening for the frame of the old ring lets no frame of the new one leave"
    );

    // The same opening once more, as from a saver that asked before the reset and opens late.
    gate.open(1, "eth0", 0, 1).expect("opened to place 1 again");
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
        "nor does one that arrives after the reset"
    );
    assert_eq!(used(&mock), 0);

    // An opening for the new frame's own place, which a save after the reset holds.
    assert_eq!((lane.next(), lane.waiting_to()), (1, 2));
    gate.open(1, "eth0", 0, 2).expect("opened to place 2");
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    assert_eq!(way.places(), vec![1], "it leaves under a place of its own");
    let sent = way.0.lock().expect("unpoisoned");
    assert_eq!(sent[0].3[HEADER..], *b"held by no save");
}

#[test]
fn a_queue_whose_thread_ends_for_a_save_keeps_its_opening() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, b"held by a save")], 0)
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
    gate.open(1, "eth0", 0, 1).expect("opened to place 1");
    // The thread is stopped for a save, with no word of a reset, and ends with its last look.
    stop.set();
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    last(&mut queue, &memory, &lane);
    assert_eq!(way.places(), Vec::<u64>::new());

    // The machine goes on: the same ring, the same queue, a new thread.
    let stop = Stop::new().expect("a stop");
    begin(&mut queue, &memory, &lane, None);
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
        "the frame leaves on the opening it had"
    );
    assert_eq!(used(&mock), 1);
}

#[test]
fn a_last_look_at_a_ring_that_is_being_taken_apart_opens_no_hole_after_a_reset() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2)
        .map(|n| frame(&memory, n, b"held by a save"))
        .collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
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
    assert_eq!(lane.waiting_to(), 2, "a saver is told that two frames wait");
    // The machine resets its card and has set the old ring's index to 0 before the thread's
    // last look.
    lane.resets();
    stop.set();
    mock.avail().idx().store(0);
    last(&mut queue, &memory, &lane);
    assert_eq!(
        lane.next(),
        2,
        "both places are used up, whatever the last look read"
    );

    let mock = anew(&memory, b"held by no save");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let stop = Stop::new().expect("a stop");
    begin(&mut queue, &memory, &lane, None);
    pass(
        &mut queue,
        &memory,
        &stop,
        &lane,
        &way,
        None,
        &mut Vec::new(),
    );
    // The saver that was told of two frames opens for them now.
    gate.open(1, "eth0", 0, 2).expect("opened to place 2");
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
        "the frame of the new ring does not leave on it"
    );
    assert_eq!((lane.next(), lane.waiting_to()), (2, 3));
}
