use std::sync::Mutex;

use virtio_queue::QueueT;
use virtio_queue::desc::RawDescriptor;
use virtio_queue::desc::split::Descriptor as Split;
use virtio_queue::mock::MockSplitQueue;
use vm_memory::{Bytes, GuestAddress, GuestMemoryMmap};

use super::{HEADER, Held, begin, pass, ring_gone, serving, stopping};
use crate::hold::{BUFFER_BYTES, Gate, LARGEST_FRAME, Lane, PLACES, Way};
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
/// for it, the instant ends by its number, and the thread starts again.
fn instant(
    gate: &Gate,
    queue: &mut virtio_queue::Queue,
    memory: &GuestMemoryMmap,
    lane: &Lane,
) -> u64 {
    let number = gate.begin_instant().expect("an instant");
    stopping(queue, memory, lane, &Seen::default(), true);
    assert!(gate.end_instant(number), "an instant ends by its number");
    begin(queue, memory, lane, None);
    number
}

fn used(queue: &MockSplitQueue<'_, GuestMemoryMmap>) -> u16 {
    queue.used().idx().load()
}

#[test]
fn a_closed_gate_sends_nothing_and_takes_what_the_machine_hands_over_into_its_buffer() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..5).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(3);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    let took = pass(&mut queue, &memory, &stop, &lane, &way, None);

    assert!(took, "the machine is told that its frames are taken");
    assert_eq!(way.places(), Vec::<u64>::new(), "nothing left");
    assert_eq!(used(&mock), 5, "each frame is marked used");
    assert_eq!(
        (
            lane.next(),
            lane.taken_to(),
            lane.waiting_to(),
            lane.open_to()
        ),
        (0, 5, 5, 0),
        "five copies wait, and none may leave"
    );
    assert_eq!(lane.buffered_bytes(), 5 * (HEADER as u64 + 60));
}

#[test]
fn an_opening_sends_the_copies_of_its_instant_in_order_and_none_of_a_later_one() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..5).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(3);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    // The machine goes on and hands over two more frames before the save of the instant is agreed.
    let later: Vec<RawDescriptor> = (5..7).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&later, 5).expect("two more");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    assert_eq!(way.places(), Vec::<u64>::new(), "nothing leaves by itself");

    gate.open_own(3, now)
        .expect("the save of the instant is agreed");
    let took = pass(&mut queue, &memory, &stop, &lane, &way, None);

    assert!(!took, "nothing new was handed over");
    {
        let left = way.0.lock().expect("unpoisoned");
        assert_eq!(
            left.len(),
            5,
            "the copies of the instant, and none of the later two"
        );
        for (place, sent) in left.iter().enumerate() {
            assert_eq!((sent.0, sent.1, sent.2), (3, 0, place as u64));
            assert_eq!(sent.3[HEADER..], [place as u8; 60]);
        }
    }
    assert_eq!((lane.next(), lane.taken_to(), lane.open_to()), (5, 7, 5));

    let next = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(3, now).expect("the older word once more");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    assert_eq!(
        way.places().len(),
        5,
        "an opening for an older instant reaches no later copy"
    );
    gate.open_own(3, next).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    assert_eq!(way.places(), [0, 1, 2, 3, 4, 5, 6]);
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
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");

    pass(&mut queue, &memory, &stop, &lane, &way, None);

    let sent = way.0.lock().expect("unpoisoned");
    assert_eq!(sent.len(), 1);
    assert_eq!(sent[0].3[HEADER..], *b"abcdefg");
}

/// A ring that cannot be followed ends the queue: nothing of the frame is
/// taken or leaves, the queue takes nothing more, and the monitor goes on.
fn ends_the_queue(parts: &[RawDescriptor]) {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(parts, 0)
        .expect("a frame written wrong");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    let took = pass(&mut queue, &memory, &stop, &lane, &way, None);

    assert!(!took);
    assert!(!queue.ready(), "the queue takes nothing more");
    assert_eq!(used(&mock), 0);
    assert_eq!(lane.taken_to(), 0, "nothing of it is in the buffer");
    assert_eq!(
        (queue.next_avail(), queue.next_used()),
        (0, 0),
        "the frame stays the next one of the ring: both indexes stand before it"
    );
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");
    assert!(!pass(&mut queue, &memory, &stop, &lane, &way, None));
    assert_eq!(way.places(), Vec::<u64>::new(), "nothing of it left");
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
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");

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
    let gate = Gate::alive(1);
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
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let stop = Stop::new().expect("a stop");
    pass(&mut queue, &memory, &stop, &lane, &Refusing, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");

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

    // Owner 1's machine made the frame. It still waits in the ring when the state is taken: the queue had not
    // come to it.
    let first = Gate::alive(1);
    let lane = first.lane("eth0", 0).expect("a lane");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    stopping(&mut queue, &memory, &lane, &Seen::default(), true);
    let state = first.kept("eth0");
    assert_eq!((state.queues[0].next, state.queues[0].end), (0, 1));

    // Owner 2 takes the machine from that state and may send the frame: perhaps a second time.
    let second = Gate::alive(2);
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
    second.open_own(2, now).expect("opened");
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

    // Owner 2 ends before any state says that the frame was taken. Owner 3 takes the machine from what owner 2
    // went on from: the frame still waits there, and it is taken from the ring without being sent.
    let accepted = state.taken_by(2).expect("what owner 2 went on from");
    let third = Gate::alive(3);
    third.go_on_from("eth0", 1, accepted).expect("taken");
    let lane = third.lane("eth0", 0).expect("a lane");
    memory
        .write_obj(0u16, GuestAddress(mock.used_addr().0 + 2))
        .expect("the used ring as the state had it");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let way = Seen::default();
    let took = pass(&mut queue, &memory, &stop, &lane, &way, None);
    assert!(took, "the frame is taken from the ring");
    let now = instant(&third, &mut queue, &memory, &lane);
    third.open_own(3, now).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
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

#[test]
fn what_leaves_is_what_the_machine_held_when_it_handed_the_frame_over() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[0xAA; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    // The machine writes into the first frame's page afterwards, as it does with a page of a file that it
    // sends: before the instant or after it, it makes no difference to what leaves.
    memory
        .write_slice(&[0x55; 60], GuestAddress(BUFFER + HEADER as u64))
        .expect("the frame's page");
    let now = instant(&gate, &mut queue, &memory, &lane);
    memory
        .write_slice(&[0x66; 60], GuestAddress(BUFFER + 0x1000 + HEADER as u64))
        .expect("the frame's page");
    gate.open_own(1, now).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    let left = way.0.lock().expect("unpoisoned");
    assert_eq!(left.len(), 2);
    assert_eq!(
        left[0].3[HEADER..],
        [0xAA; 60],
        "read once, when it was handed over"
    );
    assert_eq!(left[1].3[HEADER..], [0xAA; 60]);
}

#[test]
fn a_monitor_that_ends_with_copies_has_sent_none_of_them_and_the_next_one_goes_on_counting() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..5).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames[..2], 0).expect("two frames");
    let (_directory, sent) = words();
    let stop = Stop::new().expect("a stop");
    let way = Seen::default();
    {
        // The machine lives in kept memory. Its first monitor sends two frames whose instant is agreed, takes
        // three more, tells the machine "sent" for each, and ends: a crash between "sent" and the leaving.
        let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        begin(&mut queue, &memory, &lane, Some(&sent));
        pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
        let now = instant(&gate, &mut queue, &memory, &lane);
        gate.open_own(1, now).expect("opened");
        mock.add_desc_chains(&frames[2..], 2).expect("three more");
        pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
        assert_eq!(way.places(), [0, 1]);
        assert_eq!((lane.next(), lane.taken_to()), (2, 5), "three copies wait");
    }
    assert_eq!(used(&mock), 5, "the machine was told of all five");

    // The monitor after it: the ring says that nothing waits, the word says how many were taken.
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    begin(&mut queue, &memory, &lane, Some(&sent));
    assert_eq!(
        (lane.next(), lane.taken_to()),
        (5, 5),
        "it goes on counting"
    );
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    assert_eq!(
        way.places(),
        [0, 1],
        "the three copies that were lost are sent by no monitor: packets lost on the way"
    );
    // The machine's next frame leaves under the next place.
    mock.add_desc_chains(&[frame(&memory, 5, &[9; 60])], 5)
        .expect("one more");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    assert_eq!(way.places(), [0, 1, 5]);
    assert_eq!(lane.skipped(), 0);
}

#[test]
fn the_word_of_a_queue_says_how_many_frames_were_taken_and_where_the_ring_stood() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..3).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    let (_directory, sent) = words();

    begin(&mut queue, &memory, &lane, Some(&sent));
    let stood = sent.stood(0).map(|stood| (stood.place, stood.used));
    assert_eq!(
        stood, None,
        "place 0 and index 0 are the word of a queue that took nothing"
    );
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));

    let stood = sent.stood(0).expect("a word");
    assert_eq!(
        (stood.place, stood.used),
        (3, 3),
        "before any of them has left"
    );
    assert_eq!(way.places(), Vec::<u64>::new());
}

#[test]
fn a_frame_whose_word_is_written_and_that_is_not_marked_used_is_taken_again_under_the_word_s_place()
{
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames[..1], 0).expect("a frame");
    let (_directory, sent) = words();
    let stop = Stop::new().expect("a stop");
    {
        // The monitor before took the first frame. Of the second it wrote the word and ended before it marked
        // the frame used: its copy was never where an opening could find it.
        let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        begin(&mut queue, &memory, &lane, Some(&sent));
        pass(
            &mut queue,
            &memory,
            &stop,
            &lane,
            &Seen::default(),
            Some(&sent),
        );
        mock.add_desc_chains(&frames[1..], 1)
            .expect("a second frame");
        sent.set(0, 2, 2);
    }
    assert_eq!(used(&mock), 1, "the second frame is not marked used");

    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let way = Seen::default();
    begin(&mut queue, &memory, &lane, Some(&sent));
    assert_eq!(used(&mock), 1, "nothing is marked without being taken");
    let took = pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    assert!(took, "it is taken from the ring like any other frame");
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));

    // One number stays unused: the same distance can be a ring that the machine set up again, and then the
    // number below the word's was another frame's.
    assert_eq!(way.places(), [2], "it leaves, under the word's place");
    assert_eq!(way.0.lock().expect("unpoisoned")[0].3[HEADER..], [1; 60]);
    assert_eq!((used(&mock), lane.skipped()), (2, 0));
}

#[test]
fn a_ring_that_the_machine_set_up_again_goes_on_counting_where_the_old_one_stood() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let (_directory, sent) = words();
    // The ring before stood at 77 when its last frame was taken; the new ring starts at 0.
    sent.set(0, 5, 77);
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    begin(&mut queue, &memory, &lane, Some(&sent));

    assert_eq!(used(&mock), 0, "nothing is marked");
    assert_eq!((lane.next(), lane.taken_to()), (5, 5), "the places go on");
    let stood = sent.stood(0).expect("a word");
    assert_eq!(
        (stood.place, stood.used),
        (5, 0),
        "and the word says where this ring stands"
    );
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    assert_eq!(way.places(), [5, 6]);
}

#[test]
fn a_queue_without_words_starts_as_before() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");

    begin(&mut queue, &memory, &lane, None);

    assert_eq!((used(&mock), lane.next(), lane.taken_to()), (0, 0, 0));
}

#[test]
fn a_full_buffer_leaves_frames_in_the_ring_until_copies_have_left() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    // The buffer is full of large frames that the machine handed over before.
    let mut full = 0u64;
    while lane.has_room() {
        lane.take(
            lane.number().expect("a number"),
            vec![0; LARGEST_FRAME as usize],
        );
        full += 1;
    }
    assert!(lane.buffered_bytes() <= BUFFER_BYTES);

    let took = pass(&mut queue, &memory, &stop, &lane, &way, None);

    assert!(
        !took,
        "the machine is not told that these are sent: it is slowed, and nothing is lost"
    );
    assert_eq!(used(&mock), 0, "the two frames stay in the ring");
    assert_eq!((lane.taken_to(), lane.waiting_to()), (full, full + 2));
    assert_eq!(
        gate.kept("eth0").queues[0].end,
        full + 2,
        "a state taken now holds them as waiting"
    );
    // The save of an instant is agreed: the copies leave, and the queue takes the two frames in the same turn,
    // without another word of the machine.
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");
    let took = pass(&mut queue, &memory, &stop, &lane, &way, None);
    assert!(took);
    assert_eq!(way.places().len() as u64, full);
    assert_eq!(
        (used(&mock), lane.next(), lane.taken_to()),
        (2, full, full + 2)
    );
}

#[test]
fn a_thread_stopped_for_good_sends_what_an_opening_reaches_and_one_stopped_for_an_instant_does_not()
{
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..3).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames[..2], 0).expect("two frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    mock.add_desc_chains(&frames[2..], 2).expect("one more");
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    gate.open_own(1, now).expect("the save is agreed");

    // Stopped for the next instant: sending is not this stop's work.
    stopping(&mut queue, &memory, &lane, &way, true);
    assert_eq!(way.places(), Vec::<u64>::new());
    // Stopped because the machine is stopped, as after a planned hand-over: what is agreed leaves first.
    stopping(&mut queue, &memory, &lane, &way, false);
    assert_eq!(
        way.places(),
        [0, 1],
        "and the copy whose instant is not agreed does not"
    );
    assert_eq!((lane.next(), lane.taken_to()), (2, 3));
}

#[test]
fn a_ring_that_goes_keeps_the_copies_that_were_handed_over_before() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..3).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames[..2], 0).expect("two frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    // A third frame waits in the ring when the machine sets its card up again.
    mock.add_desc_chains(&frames[2..], 2).expect("one more");
    stopping(&mut queue, &memory, &lane, &way, true);
    assert_eq!((lane.taken_to(), lane.waiting_to()), (2, 3));

    ring_gone(&lane);

    assert_eq!(
        (lane.taken_to(), lane.waiting_to()),
        (2, 2),
        "what waited in the ring is gone"
    );
    gate.open_own(1, now).expect("opened");
    stopping(&mut queue, &memory, &lane, &way, false);
    assert_eq!(
        way.places(),
        [0, 1],
        "the copies leave when their instant is agreed"
    );
}

/// What taking frames into the buffer costs. Not a judgement, a number: run with --nocapture to read it.
#[test]
fn the_taking_of_a_full_ring_of_large_frames_is_timed() {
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
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    let started = std::time::Instant::now();
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let took = started.elapsed();

    assert_eq!(lane.taken_to(), 256);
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
fn a_queue_that_has_counted_all_its_places_ends_and_the_monitor_goes_on() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, &[1; 60])], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    let (_directory, sent) = words();
    lane.not_before(PLACES - 1);

    let took = pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));

    assert!(!took);
    assert!(!queue.ready(), "the queue takes nothing more");
    assert_eq!(used(&mock), 0);
}

#[test]
fn a_machine_that_sets_its_used_index_back_sends_its_own_frames_again_under_new_places() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    let frames: Vec<RawDescriptor> = (0..2).map(|n| frame(&memory, n, &[n as u8; 60])).collect();
    mock.add_desc_chains(&frames, 0).expect("the frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    let (_directory, sent) = words();
    begin(&mut queue, &memory, &lane, Some(&sent));
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    assert_eq!(way.places(), [0, 1]);

    // The machine writes 0 over its used index, and its queue's thread starts again.
    memory
        .write_obj(0u16, GuestAddress(mock.used_addr().0 + 2))
        .expect("the used index");
    begin(&mut queue, &memory, &lane, Some(&sent));
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));

    // It harms the machine alone: the frames are its own, and it could hand them over again in any case.
    assert_eq!(way.places(), [0, 1, 2, 3], "the places never go back");
    assert_eq!(sent.stood(0).map(|stood| stood.place), Some(4));
}

#[test]
fn every_byte_of_a_copy_is_one_that_the_machine_held_before_the_instant() {
    // A frame of two parts. The machine writes into both while the queue reads them: the copy can then hold a
    // byte of one moment and a byte of another, as a card would read it. What it never holds is a byte that
    // the machine wrote after the instant.
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    memory
        .write_slice(&[0u8; HEADER], GuestAddress(BUFFER))
        .expect("room");
    memory
        .write_slice(&[0xA0; 8], GuestAddress(BUFFER + 0x1000))
        .expect("room");
    memory
        .write_slice(&[0xA1; 8], GuestAddress(BUFFER + 0x2000))
        .expect("room");
    let parts = [
        RawDescriptor::from(Split::new(BUFFER, HEADER as u32, NEXT, 1)),
        RawDescriptor::from(Split::new(BUFFER + 0x1000, 8, NEXT, 2)),
        RawDescriptor::from(Split::new(BUFFER + 0x2000, 8, 0, 0)),
    ];
    mock.add_desc_chains(&parts, 0)
        .expect("a frame of three parts");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    pass(&mut queue, &memory, &stop, &lane, &way, None);
    let now = instant(&gate, &mut queue, &memory, &lane);
    // After the instant the machine writes other bytes into both parts.
    for part in [BUFFER + 0x1000, BUFFER + 0x2000] {
        memory
            .write_slice(&[0xFF; 8], GuestAddress(part))
            .expect("the part");
    }
    gate.open_own(1, now).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, None);

    let left = way.0.lock().expect("unpoisoned");
    let body = &left[0].3[HEADER..];
    assert!(
        body.iter().all(|byte| [0xA0, 0xA1].contains(byte)),
        "no byte from after the instant: {body:02x?}"
    );
}

#[test]
fn a_ring_whose_index_goes_round_is_followed_by_the_monitor_after_as_by_the_one_before() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    // The ring has gone round almost once: both indexes stand two below their end.
    const START: u16 = u16::MAX - 1;
    mock.avail().idx().store(START);
    mock.used().idx().store(START);
    // The machine hands over the frame `n`: the mock's own way does not go round with the index.
    let hands_over = |n: u16| {
        mock.desc_table()
            .store(n, frame(&memory, n, &[n as u8; 60]))
            .expect("the frame's entry");
        let at = mock.avail().idx().load();
        let slot = mock.avail().ring().ref_at(usize::from(at % SIZE));
        slot.expect("the ring").store(n);
        mock.avail().idx().store(at.wrapping_add(1));
    };
    (0..3).for_each(hands_over);
    let (_directory, sent) = words();
    sent.set(0, 100, START);
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    {
        let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        begin(&mut queue, &memory, &lane, Some(&sent));
        assert!(pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent)));
        assert_eq!(used(&mock), 1, "three frames on, past the end of the index");
        let stood = sent.stood(0).expect("a word");
        assert_eq!((stood.place, stood.used), (103, 1));
    }

    // The monitor after it. One more frame is handed over.
    hands_over(3);
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    begin(&mut queue, &memory, &lane, Some(&sent));
    assert!(pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent)));
    let now = instant(&gate, &mut queue, &memory, &lane);
    gate.open_own(1, now).expect("opened");
    pass(&mut queue, &memory, &stop, &lane, &way, Some(&sent));

    assert_eq!(
        way.places(),
        [103],
        "the one frame of its own, under the next place"
    );
    assert_eq!(way.0.lock().expect("unpoisoned")[0].3[HEADER..], [3; 60]);
    assert_eq!((used(&mock), lane.skipped()), (2, 0));
}

/// A thread of the monitor, a real one, is in the middle of a frame when an
/// instant begins: it has read the number and one part of the frame. The
/// instant cannot take the queue's state before that thread has ended, and
/// then the state, the machine's memory and the buffer say the same of the
/// frame. A thread that an instant did not wait for would mark the frame
/// used after the state was read, and its copy would leave on the word for
/// that state.
#[test]
fn an_instant_waits_for_a_thread_that_is_in_the_middle_of_a_frame() {
    use std::sync::mpsc::channel;
    use std::time::Duration;
    let memory = std::sync::Arc::new(memory());
    let mock = MockSplitQueue::create(&*memory, GuestAddress(0), SIZE);
    memory
        .write_slice(&[0u8; HEADER], GuestAddress(BUFFER))
        .expect("room");
    memory
        .write_slice(&[0xA0; 8], GuestAddress(BUFFER + 0x1000))
        .expect("room");
    memory
        .write_slice(&[0xA1; 8], GuestAddress(BUFFER + 0x2000))
        .expect("room");
    let parts = [
        RawDescriptor::from(Split::new(BUFFER, HEADER as u32, NEXT, 1)),
        RawDescriptor::from(Split::new(BUFFER + 0x1000, 8, NEXT, 2)),
        RawDescriptor::from(Split::new(BUFFER + 0x2000, 8, 0, 0)),
    ];
    mock.add_desc_chains(&parts, 0)
        .expect("a frame of three parts");
    let queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let way = std::sync::Arc::new(Seen::default());
    // The thread stands after the second part that it read, until it is let go.
    let (reached, in_the_frame) = channel();
    let (let_go, held_up) = channel::<()>();
    let mut read = 0;
    lane.after_a_part(move || {
        read += 1;
        if read == 2 {
            let _ = reached.send(());
            let _ = held_up.recv();
        }
    });
    let kick =
        vmm_sys_util::eventfd::EventFd::new(vmm_sys_util::eventfd::EFD_NONBLOCK).expect("a kick");
    let held = going(
        memory.clone(),
        queue,
        kick,
        || {},
        lane.clone(),
        way.clone(),
        None,
    )
    .expect("a thread");
    // Let go of before `held` on every way out of this test: a test that fails must not wait for its thread.
    let let_go = let_go;
    in_the_frame
        .recv_timeout(Duration::from_secs(5))
        .expect("the thread reads the frame");
    assert_eq!(gate.served(), [("eth0".to_owned(), 0)]);
    assert!(
        crate::hold::still_served(&gate).is_some_and(|why| why.contains("eth0 queue 0")),
        "a state taken now is refused, and the queue is named"
    );

    // The instant begins as `Still` begins it: the number rises, then the queue is stopped and waited for.
    let instant = gate.begin_instant().expect("an instant");
    let (done, ended) = channel();
    let ending = std::thread::spawn(move || {
        let _ = done.send(held.end());
    });
    assert!(
        ended.recv_timeout(Duration::from_millis(150)).is_err(),
        "the queue is not given back while its thread is in a frame"
    );
    assert_eq!((used(&mock), lane.taken_to()), (0, 0));

    let_go.send(()).expect("let go");
    let mut queue = ended
        .recv_timeout(Duration::from_secs(5))
        .expect("the thread has ended")
        .expect("and gives its queue back");
    ending.join().expect("ended");
    assert!(gate.served().is_empty() && crate::hold::still_served(&gate).is_none());
    // The queue as it is given back, the machine's memory and the gate's own count are one.
    assert_eq!(
        (used(&mock), queue.next_used(), queue.next_avail()),
        (1, 1, 1)
    );
    let stood = gate.kept("eth0").queues[0];
    assert_eq!(
        (stood.next, stood.end),
        (1, 1),
        "the state holds the frame as sent"
    );
    assert!(gate.end_instant(instant));
    assert_eq!(way.places(), Vec::<u64>::new(), "and nothing has left");

    // The frame carries the number that was read before the instant began: the word for this instant
    // lets it leave, with the bytes that the machine held.
    gate.open_own(1, instant).expect("opened");
    let stop = Stop::new().expect("a stop");
    pass(&mut queue, &memory, &stop, &lane, &*way, None);
    let left = way.0.lock().expect("unpoisoned");
    assert_eq!(left.len(), 1);
    assert_eq!(left[0].3[HEADER..HEADER + 8], [0xA0; 8]);
    assert_eq!(left[0].3[HEADER + 8..], [0xA1; 8]);
}

#[test]
fn a_queue_is_served_from_before_its_thread_is_made_until_the_thread_has_ended() {
    let memory = std::sync::Arc::new(memory());
    let mock = MockSplitQueue::create(&*memory, GuestAddress(0), SIZE);
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    assert!(gate.served().is_empty());
    let start = || {
        let queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
        let kick = vmm_sys_util::eventfd::EventFd::new(vmm_sys_util::eventfd::EFD_NONBLOCK)
            .expect("a kick");
        let way = std::sync::Arc::new(Seen::default());
        going(memory.clone(), queue, kick, || {}, lane.clone(), way, None).expect("a thread")
    };
    let held = start();
    assert_eq!(gate.served(), [("eth0".to_owned(), 0)]);
    // Stopped for an instant.
    assert!(held.end().is_some());
    assert!(gate.served().is_empty());
    // Told to end because its ring goes: served until whoever has the thread has waited for its end.
    let thread = start().ending().expect("a thread");
    thread.join().expect("ended");
    assert!(gate.served().is_empty());
    // Only let go of.
    drop(start());
    assert!(gate.served().is_empty());
}

/// A frame that cannot be taken, and a good one behind it. The queue ends at
/// the bad one, and so does whatever serves this ring later from the
/// positions that a state holds: the good frame is not marked used while
/// the one before it is not. A queue that had counted the bad frame as taken
/// would, set going again, mark the frame behind it used and leave the bad
/// one unmarked for ever.
#[test]
fn a_frame_that_cannot_be_taken_stays_the_next_one_also_for_who_serves_the_ring_later() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    // The first frame has a part to be written to; the second is as it should be.
    let bad = RawDescriptor::from(Split::new(BUFFER, 60, WRITE, 0));
    mock.add_desc_chains(&[bad, frame(&memory, 1, &[1; 60])], 0)
        .expect("two frames");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    assert!(!pass(&mut queue, &memory, &stop, &lane, &way, None));
    assert!(!queue.ready());
    let stood = (queue.next_avail(), queue.next_used());
    assert_eq!(stood, (0, 0), "what a state says of the queue");
    assert_eq!((used(&mock), lane.taken_to()), (0, 0));

    // After a pause, or in the monitor that goes on from the state: a queue made anew at these positions.
    let mut later = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    later.set_next_avail(stood.0);
    later.set_next_used(stood.1);
    assert!(later.ready());
    assert!(!pass(&mut later, &memory, &stop, &lane, &way, None));
    assert!(!later.ready(), "it ends at the same frame");
    assert_eq!(
        (used(&mock), lane.taken_to()),
        (0, 0),
        "and the frame behind it is not marked used"
    );
}

/// A frame that comes to wait after the queue's last look at the ring and
/// before the queue says that it waits for the machine's word. The machine
/// has said its word for that frame already, or was told that none is
/// wanted, and says none again: the queue has to look once more by itself.
#[test]
fn a_frame_that_comes_while_the_queue_goes_to_wait_is_taken_without_another_word() {
    let memory = std::sync::Arc::new(memory());
    let mock = MockSplitQueue::create(&*memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, &[0; 60])], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::alive(1);
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));
    // The machine hands over a second frame at that very moment. What it writes is the ring's own words:
    // the entry, and the index that says how many wait.
    let later = frame(&memory, 1, &[1; 60]);
    let (table, available) = (mock.desc_table_addr(), mock.avail_addr());
    let machine = memory.clone();
    lane.once_before_it_waits(move || {
        let entry: [u8; 16] = {
            let mut bytes = [0u8; 16];
            let descriptor = Split::from(later);
            bytes[..8].copy_from_slice(&descriptor.addr().0.to_le_bytes());
            bytes[8..12].copy_from_slice(&descriptor.len().to_le_bytes());
            bytes
        };
        machine
            .write_slice(&entry, GuestAddress(table.0 + 16))
            .expect("the entry");
        machine
            .write_obj(1u16, GuestAddress(available.0 + 4 + 2))
            .expect("the ring's second place");
        machine
            .write_obj(2u16, GuestAddress(available.0 + 2))
            .expect("the index");
    });

    assert!(pass(&mut queue, &memory, &stop, &lane, &way, None));

    assert_eq!(
        (used(&mock), lane.taken_to()),
        (2, 2),
        "both are taken in this turn: no word of the machine follows for the second"
    );
}

#[test]
fn a_queue_of_a_gate_without_a_life_takes_no_frame_until_the_life_begins() {
    let memory = memory();
    let mock = MockSplitQueue::create(&memory, GuestAddress(0), SIZE);
    mock.add_desc_chains(&[frame(&memory, 0, &[7; 60])], 0)
        .expect("a frame");
    let mut queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
    let gate = Gate::closed(1);
    gate.given_a_machine("m");
    let lane = gate.lane("eth0", 0).expect("a lane");
    let (way, stop) = (Seen::default(), Stop::new().expect("a stop"));

    assert!(!pass(&mut queue, &memory, &stop, &lane, &way, None));
    assert!(queue.ready(), "the queue is as it was");
    assert_eq!(
        (used(&mock), lane.taken_to(), lane.waiting_to()),
        (0, 0, 1),
        "the frame waits in the machine's ring, and the gate says so"
    );

    // Its machine's kept memory is known, and its life begins: written first, then frames are taken.
    let written = std::sync::Arc::new(std::sync::atomic::AtomicU32::new(0));
    let word = written.clone();
    gate.before_a_machine(Some(crate::hold::Written {
        life: 41,
        write: Box::new(move |life| word.store(life, std::sync::atomic::Ordering::Release)),
    }));
    let lane = gate.lane("eth0", 0).expect("a lane");
    assert!(!pass(&mut queue, &memory, &stop, &lane, &way, None));
    gate.begin_life().expect("a life");
    assert_eq!(written.load(std::sync::atomic::Ordering::Acquire), 42);
    assert!(pass(&mut queue, &memory, &stop, &lane, &way, None));
    assert_eq!((used(&mock), lane.taken_to()), (1, 1));
}

/// The real thread of a queue, told at once that its card stands.
fn going(
    memory: std::sync::Arc<GuestMemoryMmap>,
    queue: virtio_queue::Queue,
    kick: vmm_sys_util::eventfd::EventFd,
    tell: impl Fn() + Send + 'static,
    lane: std::sync::Arc<Lane>,
    way: std::sync::Arc<dyn Way>,
    sent: Option<Sent>,
) -> std::io::Result<Held> {
    let held = serving(memory, queue, kick, tell, lane, way, sent)?;
    held.go();
    Ok(held)
}

/// A card is started queue by queue, and its start can fail after a queue's thread is made. Until the
/// whole card stands, such a thread takes nothing of what waits in its ring: it is stopped as it began,
/// and leaves no copy that no thread would send. Told that the card stands, the same thread takes the
/// frame.
#[test]
fn a_queue_s_thread_takes_no_frame_before_its_whole_card_stands() {
    for stands in [false, true] {
        let memory = std::sync::Arc::new(memory());
        let mock = MockSplitQueue::create(&*memory, GuestAddress(0), SIZE);
        mock.add_desc_chains(&[frame(&memory, 0, &[1; 60])], 0)
            .expect("a frame");
        let queue = mock.create_queue::<virtio_queue::Queue>().expect("a queue");
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        let kick = vmm_sys_util::eventfd::EventFd::new(vmm_sys_util::eventfd::EFD_NONBLOCK)
            .expect("a kick");
        let way = std::sync::Arc::new(Seen::default());
        let held =
            serving(memory.clone(), queue, kick, || {}, lane.clone(), way, None).expect("a thread");
        if stands {
            held.go();
        }
        std::thread::sleep(std::time::Duration::from_millis(300));
        let taken = (used(&mock), lane.taken_to(), lane.buffered_bytes() > 0);
        assert_eq!(
            taken,
            (u16::from(stands), u64::from(stands), stands),
            "stands: {stands}"
        );
        // Stopped as a card is whose start failed: its ring goes.
        let ended = held.ending().expect("its thread").join().expect("ended");
        assert_eq!(ended.next_avail(), u16::from(stands));
        assert_eq!(
            lane.taken_to(),
            u64::from(stands),
            "and it took nothing on its way out"
        );
        assert!(gate.served().is_empty());
    }
}
