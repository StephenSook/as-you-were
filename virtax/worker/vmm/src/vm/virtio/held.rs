//! A net's transmit queue that the monitor serves itself, for a strict
//! machine (`crate::hold`). A frame stays a waiting entry of the machine's
//! ring until the gate lets it leave; only then is it sent and marked used.
//!
//! The machine is not trusted. Each part of a frame is read once into the
//! monitor's own memory and checked there; a ring that cannot be followed
//! ends the queue, never the monitor.
//!
//! The bytes that leave are those in the machine's memory at the instant of
//! the save that holds the frame, not those at the opening: the machine runs
//! on in between and may write into a frame that waits. The frames are
//! copied while the machine stands and under the number of that instant: as
//! the queue's thread is stopped for an instant, and before a queue that
//! comes from a state is started. A frame without such a copy does not
//! leave. A thread that starts again after a pause copies nothing: the
//! processors may run by then, and the copies of the stop are the right ones.

use std::os::fd::AsRawFd;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread::JoinHandle;

use virtio_queue::{Queue, QueueT};
use vm_memory::{Bytes, GuestMemoryMmap};

use super::Active;
use super::ring::{self, Stop};
use crate::hold::{Copied, Lane, Way};
use crate::keep::sent::Sent;

/// The header each frame begins with, as the tap is told to expect it.
const HEADER: usize = 12;
/// The largest frame the card takes, with its header: one of the largest
/// sizes TCP is cut into, and the Ethernet header.
const LARGEST: usize = HEADER + 65_535 + 14;

/// The thread of one held transmit queue. It cannot be let go of while it
/// runs: whoever drops this stops the thread and waits for its end, on every
/// way out, also that of an error. A thread that nothing can stop would go on
/// sending for a queue that the machine has set up again.
pub struct Held {
    stop: Stop,
    /// The thread is stopped for an instant, with the machine standing.
    instant: Arc<AtomicBool>,
    thread: Option<JoinHandle<Queue>>,
}

impl Held {
    #[cfg(test)]
    pub(super) fn of(stop: Stop, thread: JoinHandle<Queue>) -> Self {
        Self {
            stop,
            instant: Arc::default(),
            thread: Some(thread),
        }
    }

    /// Stops the thread for an instant, with the machine standing, and gives
    /// back its queue as it stands: after a last look, and with what waits
    /// copied under the instant's number if the gate has begun one. None for
    /// a thread that panicked.
    pub fn end(mut self) -> Option<Queue> {
        self.instant.store(true, Ordering::Release);
        self.stop.set();
        self.thread.take().and_then(|thread| thread.join().ok())
    }

    /// Tells the thread to stop because its ring goes, as when the machine
    /// sets the card up again while it runs, and gives the thread to whoever
    /// waits for its end. Nothing is copied: no instant holds what waits.
    pub fn ending(mut self) -> Option<JoinHandle<Queue>> {
        self.stop.set();
        self.thread.take()
    }
}

impl Drop for Held {
    fn drop(&mut self) {
        self.stop.set();
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

/// Starts the thread of one transmit queue. `from_state` is the number
/// under which the frames of a state are copied, for a queue that comes from
/// one: that copy is made here, before this returns, because the machine
/// stands only until whoever called lets its processors run.
pub fn start(
    memory: Arc<GuestMemoryMmap>,
    mut active: Active,
    lane: Arc<Lane>,
    way: Arc<dyn Way>,
    sent: Option<Sent>,
    from_state: Option<u64>,
) -> std::io::Result<Held> {
    let stop = Stop::new()?;
    let watching = stop.clone();
    let instant = Arc::new(AtomicBool::new(false));
    let for_instant = instant.clone();
    starting(&mut active.queue, &memory, &lane, sent.as_ref(), from_state);
    let thread = std::thread::Builder::new()
        .name("virtax-net-held".into())
        .spawn(move || {
            let sent = sent.as_ref();
            serve(&memory, active, &watching, &for_instant, &lane, &*way, sent)
        })?;
    Ok(Held {
        stop,
        instant,
        thread: Some(thread),
    })
}

fn serve(
    memory: &GuestMemoryMmap,
    mut active: Active,
    stop: &Stop,
    instant: &AtomicBool,
    lane: &Lane,
    way: &dyn Way,
    sent: Option<&Sent>,
) -> Queue {
    // Frames may wait already: after a pause, or in a machine that came from a save.
    let _ = active.kick.write(1);
    loop {
        let mut polled = [active.kick.as_raw_fd(), stop.fd(), lane.wake()].map(|fd| libc::pollfd {
            fd,
            events: libc::POLLIN,
            revents: 0,
        });
        // SAFETY: polled is a valid array of three pollfd that outlives the call.
        if unsafe { libc::poll(polled.as_mut_ptr(), 3, -1) } < 0 {
            continue;
        }
        if polled[1].revents != 0 {
            stopping(
                &mut active.queue,
                memory,
                lane,
                instant.load(Ordering::Acquire),
            );
            return active.queue;
        }
        let _ = active.kick.read();
        lane.woken();
        if pass(&mut active.queue, memory, stop, lane, way, sent)
            && active.queue.needs_notification(memory).unwrap_or(true)
        {
            active.interrupt.trigger();
        }
    }
}

/// What is done to a queue before its thread starts, by whoever starts it and
/// before that one returns. `from_state` is the number for the copies of a
/// queue that comes from a state: the machine stands then, and the state is
/// the instant of what waits. A queue that goes on after a pause copies
/// nothing here: the processors may run before its thread does, and the
/// copies that its stop took are the ones that the instant holds.
pub(super) fn starting(
    queue: &mut Queue,
    memory: &GuestMemoryMmap,
    lane: &Lane,
    sent: Option<&Sent>,
    from_state: Option<u64>,
) {
    begin(queue, memory, lane, sent);
    if let Some(number) = from_state {
        copy(queue, memory, lane, number);
    }
}

/// What a queue's thread does as it is stopped. Always a last look, so that
/// a state taken now says how far frames wait. And the copy of what waits,
/// when it is stopped for an instant that the gate has begun: only then does
/// the machine stand, and only then is there a number for the copy. A queue
/// that is stopped because its ring goes copies nothing.
pub(super) fn stopping(
    queue: &mut Queue,
    memory: &GuestMemoryMmap,
    lane: &Lane,
    for_instant: bool,
) {
    look(queue, memory, lane);
    if for_instant && let Some(number) = lane.stands() {
        copy(queue, memory, lane, number);
    }
}

/// The machine set the queue's ring up again, or took it down, and the
/// queue's thread has ended. What waited in the ring is gone with it. And
/// the word of a machine that is kept is set to a ring that stands at its
/// beginning: the old word could be one ahead of the new ring by chance (a
/// ring that had sent exactly one frame), and a monitor that came after this
/// one would then take the new ring's first frame for one that may have left.
pub(super) fn ring_gone(lane: &Lane, sent: Option<&Sent>) {
    lane.ring_gone();
    if let Some(sent) = sent {
        sent.set(lane.queue(), lane.next(), 0);
    }
}

/// Where the queue goes on as its thread starts, for a machine that is kept
/// (`crate::keep::sent`). After a pause it stands where it stopped. After a
/// monitor that ended in the middle of a frame, the ring in the machine's
/// memory says how far that monitor marked frames used, and the word it wrote
/// before each frame says whether the frame at that index may have left: such
/// a frame is marked used and not sent again. Then the word is set to where
/// the queue stands, so that a ring that the machine sets up again later is
/// not taken for one that is one frame behind.
pub(super) fn begin(queue: &mut Queue, memory: &GuestMemoryMmap, lane: &Lane, sent: Option<&Sent>) {
    let Some(sent) = sent else {
        return;
    };
    if !ring::reachable(queue, memory) {
        return;
    }
    let Ok(used) = queue.used_idx(memory, Ordering::Acquire).map(|used| used.0) else {
        return;
    };
    // Every frame is marked used before the next one is taken: both stand at the used index.
    if used != queue.next_used() {
        queue.set_next_used(used);
        queue.set_next_avail(used);
    }
    if let Some(stood) = sent.stood(lane.queue()) {
        // A ring in which nothing waits at that index gives no frame: then nothing is marked.
        if stood.is_unmarked(used)
            && let Some(chain) = queue.pop_descriptor_chain(memory)
        {
            if queue.add_used(memory, chain.head_index(), 0).is_err() {
                ring::wrong(queue, "the used ring lies outside the machine's memory");
                return;
            }
            lane.skip();
        }
        lane.not_before(stood.place);
    }
    sent.set(lane.queue(), lane.next(), queue.next_used());
}

/// Tells the gate how far frames wait in the ring now. False for a ring that
/// cannot be followed.
fn look(queue: &mut Queue, memory: &GuestMemoryMmap, lane: &Lane) -> bool {
    if !ring::reachable(queue, memory) {
        return false;
    }
    let waiting = queue
        .avail_idx(memory, Ordering::Acquire)
        .map_or(0, |available| available.0.wrapping_sub(queue.next_avail()));
    lane.seen(waiting);
    true
}

/// One frame of the ring, read into the monitor's own memory and checked
/// there, or why the ring cannot be followed at it.
fn read(
    chain: virtio_queue::DescriptorChain<&GuestMemoryMmap>,
    size: u16,
    memory: &GuestMemoryMmap,
) -> Result<Vec<u8>, &'static str> {
    let parts =
        ring::parts(chain, size).ok_or("a frame links more parts than the queue has places")?;
    let mut frame = Vec::new();
    for part in &parts {
        let length = part.len() as usize;
        if part.is_write_only() {
            return Err("a frame to send has a part to be written to");
        }
        if frame.len() + length > LARGEST {
            return Err("a frame is larger than the card takes");
        }
        let at = frame.len();
        frame.resize(at + length, 0);
        if memory.read_slice(&mut frame[at..], part.addr()).is_err() {
            return Err("a frame lies outside the machine's memory");
        }
    }
    if frame.len() < HEADER {
        return Err("a frame is shorter than its header");
    }
    Ok(frame)
}

/// Copies the frames that wait in the ring, for the gate, under the number
/// of the instant for which the machine stands: to be called only while it
/// stands. The ring itself is left as it is. Behind a frame at which the ring
/// cannot be followed nothing is copied.
pub(super) fn copy(queue: &mut Queue, memory: &GuestMemoryMmap, lane: &Lane, instant: u64) {
    if !ring::reachable(queue, memory) {
        return;
    }
    let from = queue.next_avail();
    let mut frames = Vec::new();
    for at in 0..u64::from(queue.size()) {
        let Some(chain) = queue.pop_descriptor_chain(memory) else {
            break;
        };
        let head = chain.head_index();
        let frame = read(chain, queue.size(), memory);
        let ends = frame.is_err();
        frames.push(Copied {
            place: lane.next() + at,
            instant,
            head,
            frame,
        });
        if ends {
            break;
        }
    }
    queue.set_next_avail(from);
    lane.copied(frames);
}

/// One look at the ring: tells the gate how far frames wait, and sends those
/// that may leave, in the order of the ring, from their copies. Whether it
/// took any.
pub(super) fn pass(
    queue: &mut Queue,
    memory: &GuestMemoryMmap,
    stop: &Stop,
    lane: &Lane,
    way: &dyn Way,
    sent: Option<&Sent>,
) -> bool {
    if !look(queue, memory, lane) {
        return false;
    }
    let mut took = false;
    let mut pass = ring::Pass::new(stop);
    while let Some(place) = lane.may_send() {
        // Only a frame that was copied at an instant leaves, and its copy is what leaves.
        let Some(copied) = lane.copy_at(place) else {
            break;
        };
        let Some(chain) = pass.next(queue, memory) else {
            break;
        };
        let head = chain.head_index();
        if head != copied {
            ring::wrong(queue, "the ring changed under a frame that waited");
            break;
        }
        let bytes = match lane.take_copy(place).map(|copy| copy.frame) {
            Some(Ok(bytes)) => bytes,
            Some(Err(why)) => {
                ring::wrong(queue, why);
                break;
            }
            None => break,
        };
        // Written down before the frame leaves or is dropped: a monitor after this one does not send it again.
        if let Some(sent) = sent {
            sent.set(lane.queue(), place + 1, queue.next_used().wrapping_add(1));
        }
        if !lane.sends(place) {
            lane.skip();
        } else if way.send(lane.owner(), lane.queue(), place, &bytes).is_err() {
            lane.lose();
        }
        if queue.add_used(memory, head, 0).is_err() {
            ring::wrong(queue, "the used ring lies outside the machine's memory");
            break;
        }
        lane.taken();
        took = true;
    }
    // So that the machine says when the next frame comes to wait.
    let _ = queue.enable_notification(memory);
    took
}

#[cfg(test)]
#[path = "held_tests.rs"]
mod tests;
