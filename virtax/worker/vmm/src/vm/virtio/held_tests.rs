use std::sync::Mutex;

use virtio_queue::QueueT;
use virtio_queue::desc::RawDescriptor;
use virtio_queue::desc::split::Descriptor as Split;
use virtio_queue::mock::MockSplitQueue;
use vm_memory::{Bytes, GuestAddress, GuestMemoryMmap};

use super::{HEADER, Held, begin, copy, pass, ring_gone, starting, stopping};
use crate::hold::{Gate, Lane, Way};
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

/// One instant of a save: the machine stands, the queue's thread is stopped
/// for it, the instant ends by its number, and the thread is started again.
fn instant(
    gate: &Gate,
    queue: &mut virtio_queue::Queue,
    memory: &GuestMemoryMmap,
    lane: &Lane,
) -> u64 {
    let number = gate.begin_instant();
    stopping(queue, memory, lane, true);
    assert!(gate.end_instant(number), "an instant ends by its number");
    starting(queue, memory, lane, None, None);
    number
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

    let took = pass(&mut queue, &memory, &stop, &lane, &way, None);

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
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    let now = instant(&gate, &mut queue, &memory, &lane);

    gate.open(3, now, "eth0", 0, 3).expect("opened to place 3");
    let took = pass(&mut queue, &memory, &stop, &lane, &way, None);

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

    let now = instant(&gate, &mut queue, &memory, &lane);

    gate.open(3, now, "eth0", 0, 5).expect("opened to place 5");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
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
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open(1, now, "eth0", 0, 1_000)
        .expect("an opening far past what waits");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    assert_eq!(way.places(), vec![0]);

    mock.add_desc_chains(&[frame(&memory, 1, b"later")], 1)
        .expect("a later frame");
    pass(&mut queue, &memory, &stop, &lane, &way, None);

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
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open(1, now, "eth0", 0, 1).expect("opened");

    pass(&mut queue, &memory, &stop, &lane, &way, None);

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
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open(1, now, "eth0", 0, 1).expect("opened");

    let took = pass(&mut queue, &memory, &stop, &lane, &way, None);

    assert!(!took);
    assert_eq!(way.places(), Vec::<u64>::new(), "nothing of it left");
    assert!(!queue.ready(), "the queue takes nothing more");
    assert_eq!(used(&mock), 0);
    assert!(!pass(&mut queue, &memory, &stop, &lane, &way, None,));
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
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open(1, now, "eth0", 0, 1).expect("opened");

    pass(&mut queue, &memory, &stop, &lane, &way, None);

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

    pass(&mut queue, &memory, &stop, &lane, &way, None);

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
    pass(&mut queue, &memory, &stop, &lane, &Refusing, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open(1, now, "eth0", 0, 2).expect("opened");

    pass(&mut queue, &memory, &stop, &lane, &Refusing, None);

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
    pass(&mut queue, &memory, &stop, &lane, &Seen::default(), None);
    let state = first.kept("eth0");
    assert_eq!((state.queues[0].next, state.queues[0].end), (0, 1));

    // Owner 2 takes the machine from that state and may send the frame: perhaps a second time.
    let second = Gate::closed(2);
    second.go_on_from("eth0", 1, state.clone()).expect("taken");
    let lane = second.lane("eth0", 0).expect("a lane");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let way = Seen::default();
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    assert_eq!(
        way.places(),
        Vec::<u64>::new(),
        "its gate is closed until it is opened"
    );
    let now = instant(&second, &mut queue, &memory, &lane);
    second.open(2, now, "eth0", 0, 1).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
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
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&third, &mut queue, &memory, &lane);
    third.open(3, now, "eth0", 0, 1).expect("opened");
    let took = pass(&mut queue, &memory, &stop, &lane, &way, None);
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
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open(1, now, "eth0", 0, 3).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));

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
        pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
        let now = instant(&gate, &mut queue, &memory, &lane);
        gate.open(1, now, "eth0", 0, 1).expect("opened");
        pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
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
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open(1, now, "eth0", 0, 3).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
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
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open(1, now, "eth0", 0, 7).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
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

#[test]
fn what_leaves_is_what_the_machine_held_at_the_instant_and_not_what_it_wrote_since() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[0xAA; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    // The instant: the machine stands, and its save holds 60 bytes of 0xAA in each frame. Then it goes on,
    // and the queue's thread starts again.
    let now = instant(&gate, &mut queue, &memory, &lane);
    // The machine runs on and writes into the first frame while it waits, as it does with a page of a file
    // that it sends, and puts a third frame behind.
    memory
        .write_slice(&[0x55; 60], GuestAddress(BUFFER + HEADER as u64))
        .expect("the frame's page");
    mock.add_desc_chains(&[frame(&memory, 2, &[0xBB; 60])], 2)
        .expect("a third frame");
    // The save is agreed: the gate opens, by mistake as far as anything waits.
    gate.open(1, now, "eth0", 0, 3).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    let left = way.0.lock().expect("unpoisoned");
    assert_eq!(left.len(), 2, "the frame that came after the instant stays");
    assert_eq!(
        left[0].3[HEADER..],
        [0xAA; 60],
        "the bytes of the instant leave, not the later ones"
    );
    assert_eq!(left[1].3[HEADER..], [0xAA; 60]);
    assert_eq!((lane.next(), lane.open_to(), lane.copied_to()), (2, 2, 2));
}

#[test]
fn a_frame_that_an_opening_reaches_keeps_the_copy_of_the_instant_that_was_agreed() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[0xAA; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    // The first instant, and its save is agreed for the first frame: the gate opens to it, but the queue's
    // thread does not come to send it before the machine stands again.
    let first = instant(&gate, &mut queue, &memory, &lane);
    gate.open(1, first, "eth0", 0, 1).expect("opened");
    for number in 0..2 {
        let at = GuestAddress(BUFFER + number * 0x1000 + HEADER as u64);
        memory
            .write_slice(&[0x55; 60], at)
            .expect("the frame's page");
    }
    // The second instant, whose save nothing has agreed yet.
    let second = instant(&gate, &mut queue, &memory, &lane);
    // A word for the first instant that arrives late names the second frame too: it reaches no frame whose
    // copy is of the later instant.
    gate.open(1, first, "eth0", 0, 2)
        .expect("the order is taken");
    assert_eq!(
        lane.open_to(),
        1,
        "the first instant's word lets only its own frame go"
    );
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    let left = way.0.lock().expect("unpoisoned");
    assert_eq!(left.len(), 1);
    assert_eq!(
        left[0].3[HEADER..],
        [0xAA; 60],
        "it leaves as the agreed save holds it"
    );
    drop(left);
    // The second frame was not let go before: it leaves as the second instant holds it.
    gate.open(1, second, "eth0", 0, 2).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    assert_eq!(way.0.lock().expect("unpoisoned")[1].3[HEADER..], [0x55; 60]);
}

#[test]
fn a_frame_that_no_instant_copied_does_not_leave() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, &[1; 60])], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    pass(&mut queue, &memory, &stop, &lane, &way, None);
    gate.open(1, u64::MAX, "eth0", 0, 1)
        .expect("the order is taken");
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    assert_eq!(way.places(), Vec::<u64>::new());
    assert_eq!(
        (lane.waiting_to(), lane.open_to()),
        (1, 0),
        "it waits, and nothing reaches it"
    );
}

#[test]
fn a_ring_that_changes_under_a_frame_that_waited_ends_the_queue() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open(1, now, "eth0", 0, 2).expect("opened");

    // The machine puts another chain where the first frame's was.
    mock.avail()
        .ring()
        .ref_at(0)
        .expect("the entry")
        .store(1u16.to_le());
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    assert_eq!(
        way.places(),
        Vec::<u64>::new(),
        "nothing leaves under another frame's place"
    );
    assert!(!queue.ready(), "the queue takes nothing more");
}

/// What the copy at an instant costs. Not a judgement, a number: run with --nocapture to read it.
#[test]
fn the_copy_of_a_full_ring_of_large_frames_is_timed() {
    const LARGE: usize = 0xF000;
    let memory = GuestMemoryMmap::from_ranges(&[(GuestAddress(0), 0x200_0000)]).expect("memory");
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), 256);
    let frames: Vec<RawDescriptor> = (0..256u64)
        .map(|n| {
            let at = 0x10_0000 + n * 0x1_0000;
            memory
                .write_slice(&vec![n as u8; LARGE], GuestAddress(at))
                .expect("room for a frame");
            RawDescriptor::from(Split::new(at, LARGE as u32, 0, 0))
        })
        .collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    let started = std::time::Instant::now();
    copy(&mut queue, &memory, &lane, 1);
    let took = started.elapsed();

    assert_eq!(lane.copied_to(), 256);
    let megabytes = (256 * LARGE) as f64 / f64::from(1 << 20);
    println!(
        "COPY {{\"frames\": 256, \"megabytes\": {megabytes:.2}, \"microseconds\": {}, \"microseconds_per_megabyte\": {:.0}}}",
        took.as_micros(),
        took.as_micros() as f64 / megabytes
    );
}

#[test]
fn a_queue_s_thread_ends_when_what_holds_it_is_dropped() {
    let stop = Stop::new().expect("a stop");
    let watching = stop.clone();
    let (told, ended) = std::sync::mpsc::channel();
    // A thread as that of a queue: it runs until it is told to stop, and then gives its queue back.
    let thread = std::thread::spawn(move || {
        let mut polled = libc::pollfd {
            fd: watching.fd(),
            events: libc::POLLIN,
            revents: 0,
        };
        // SAFETY: polled is one valid pollfd that outlives the call.
        while unsafe { libc::poll(&mut polled, 1, -1) } < 0 {}
        let _ = told.send(());
        virtio_queue::Queue::new(SIZE).expect("a queue")
    });
    let held = Held::of(stop, thread);
    assert!(
        ended
            .recv_timeout(std::time::Duration::from_millis(200))
            .is_err(),
        "it runs while it is held"
    );

    // As when a later queue of the net cannot be started, or one cannot be made quiet: the way out is an
    // error, and what was started is only dropped.
    drop(held);

    ended
        .recv_timeout(std::time::Duration::from_secs(5))
        .expect("the thread was told to stop and has ended: nothing sends for this queue any more");
}

#[test]
fn a_queue_that_starts_again_after_a_pause_keeps_the_copies_of_its_stop() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, &[0xAA; 60])], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    let now = gate.begin_instant();
    stopping(&mut queue, &memory, &lane, true);
    assert!(gate.end_instant(now));
    // The processors run again before the queue's thread does, and the machine writes into the frame at once.
    memory
        .write_slice(&[0x55; 60], GuestAddress(BUFFER + HEADER as u64))
        .expect("the frame's page");
    starting(&mut queue, &memory, &lane, None, None);
    gate.open(1, now, "eth0", 0, 1).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    let left = way.0.lock().expect("unpoisoned");
    assert_eq!(left.len(), 1);
    assert_eq!(
        left[0].3[HEADER..],
        [0xAA; 60],
        "what the instant held leaves"
    );
}

#[test]
fn a_queue_from_a_state_copies_what_the_state_holds_before_it_is_started() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, &[0xAA; 60])], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    let of_the_state = gate.instant();
    starting(&mut queue, &memory, &lane, None, Some(of_the_state));
    memory
        .write_slice(&[0x55; 60], GuestAddress(BUFFER + HEADER as u64))
        .expect("the frame's page");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    // A word that names an instant of the monitor before this one: its numbers lie below this gate's.
    gate.open(1, of_the_state - 1, "eth0", 0, 1)
        .expect("the order is taken");
    assert_eq!(lane.open_to(), 0, "it names none of this gate's instants");
    gate.open(1, of_the_state, "eth0", 0, 1).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    let left = way.0.lock().expect("unpoisoned");
    assert_eq!(left.len(), 1);
    assert_eq!(
        left[0].3[HEADER..],
        [0xAA; 60],
        "what the state held leaves"
    );
}

#[test]
fn a_queue_that_is_stopped_without_an_instant_copies_nothing() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, &[1; 60])], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");

    // Stopped for a state while no instant is begun: the machine may run.
    stopping(&mut queue, &memory, &lane, true);
    assert_eq!((lane.waiting_to(), lane.copied_to()), (1, 0));
    // Stopped because its ring goes, while the machine stands for an instant.
    let now = gate.begin_instant();
    stopping(&mut queue, &memory, &lane, false);
    assert_eq!(lane.copied_to(), 0);
    // Stopped for that instant.
    stopping(&mut queue, &memory, &lane, true);
    assert_eq!(lane.copied_to(), 1);
    assert!(gate.end_instant(now));
}

#[test]
fn an_opening_does_not_reach_the_frames_of_a_ring_that_the_machine_set_up_anew() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[0xAA; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let old = instant(&gate, &mut queue, &memory, &lane);
    gate.open(1, old, "eth0", 0, 2).expect("opened");
    assert_eq!(lane.open_to(), 2);

    // The machine sets its card up again before the two frames have left: the ring is gone.
    lane.ring_gone();
    assert_eq!(
        (lane.open_to(), lane.copied_to(), lane.waiting_to()),
        (0, 0, 0)
    );
    // Its new ring holds two other frames, and an instant copies them.
    let memory = self::memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[0xBB; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let new = instant(&gate, &mut queue, &memory, &lane);
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    assert_eq!(
        way.places(),
        Vec::<u64>::new(),
        "what was opened of the old ring opens nothing here"
    );
    // The word for the old ring's instant arrives once more, late.
    gate.open(1, old, "eth0", 0, 2).expect("the order is taken");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    assert_eq!(
        way.places(),
        Vec::<u64>::new(),
        "and it does not reach frames of a later instant"
    );

    gate.open(1, new, "eth0", 0, 2).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    assert_eq!(way.places(), [0, 1]);
}

#[test]
fn a_new_ring_s_first_frame_is_not_taken_for_one_that_may_have_left() {
    let stop = Stop::new().expect("a stop");
    let (_directory, sent) = words();
    let gate = Gate::closed(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    {
        // The old ring sent exactly one frame: its word says place 1, used index 1.
        let memory = memory();
        let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
        mock.add_desc_chains(&[frame(&memory, 0, &[1; 60])], 0)
            .expect("a frame");
        let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
        let way = Seen::default();
        begin(&mut queue, &memory, &lane, Some(&sent));
        pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
        let now = instant(&gate, &mut queue, &memory, &lane);
        gate.open(1, now, "eth0", 0, 1).expect("opened");
        pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
        assert_eq!(way.places(), [0]);
        let stood = sent.stood(0).expect("a word");
        assert_eq!((stood.place, stood.used), (1, 1));
    }
    // The machine sets the card up again. Its new ring stands at 0, one behind the old word.
    ring_gone(&lane, Some(&sent));
    let stood = sent.stood(0).expect("a word");
    assert_eq!(
        (stood.place, stood.used),
        (1, 0),
        "the word says at once that the ring stands at its beginning"
    );

    // The monitor ends here, before the new ring's thread has started. The monitor that comes after it
    // finds a frame in the new ring.
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, &[2; 60])], 0)
        .expect("the new ring's first frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let after = Gate::closed(1);
    let lane = after.lane("eth0", 0).expect("a lane");
    let way = Seen::default();
    begin(&mut queue, &memory, &lane, Some(&sent));

    assert_eq!(used(&mock), 0, "the frame is not marked used");
    assert_eq!(
        (lane.next(), lane.skipped()),
        (1, 0),
        "and not counted as sent"
    );
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    let now = instant(&after, &mut queue, &memory, &lane);
    after.open(1, now, "eth0", 0, 2).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    assert_eq!(way.places(), [1], "it leaves, under the next place");
}
