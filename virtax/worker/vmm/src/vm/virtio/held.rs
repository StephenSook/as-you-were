//! A net's transmit queue that the monitor serves itself, for a strict
//! machine (`crate::hold`, whose head has the rule).
//!
//! A frame that the machine hands over is taken off the ring at once: read
//! once into the monitor's own memory and checked there, marked used, and put
//! into the queue's buffer under the number of the next instant. It leaves
//! when an opening reaches it. When the buffer is full, frames stay in the
//! ring.
//!
//! The order for each frame matters: the number is read, then the frame is
//! taken, copied and marked used, and only then is its copy put where an
//! opening finds it. A copy can so carry a number that is one too high, and
//! then leaves one instant late; it never carries one that is too low.
//!
//! The machine is not trusted. A ring that cannot be followed ends the
//! queue, never the monitor.

use std::os::fd::AsRawFd;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread::JoinHandle;

use virtio_queue::{Queue, QueueT};
use vm_memory::{Bytes, GuestMemoryMmap};

use vmm_sys_util::eventfd::EventFd;

use super::Active;
use super::ring::{self, Stop};
use crate::hold::{Lane, Way};
use crate::keep::sent::Sent;

/// The header each frame begins with, as the tap is told to expect it.
const HEADER: usize = 12;
/// The largest frame the card takes, with its header: one of the largest
/// sizes TCP is cut into, and the Ethernet header.
const LARGEST: usize = crate::hold::LARGEST_FRAME as usize;

/// The thread of one held transmit queue. It cannot be let go of while it
/// runs: whoever drops this stops the thread and waits for its end, on every
/// way out, also that of an error. A thread that nothing can stop would go on
/// sending for a queue that the machine has set up again.
pub struct Held {
    stop: Stop,
    /// Set when the whole card stands ([`Held::go`]): before that the
    /// thread takes no frame.
    stands: Stop,
    /// The thread is stopped for an instant or a pause, and its machine
    /// goes on later: it sends nothing more on its way out.
    pausing: Arc<AtomicBool>,
    thread: Option<JoinHandle<Queue>>,
}

impl Held {
    #[cfg(test)]
    pub(super) fn of(stop: Stop, thread: JoinHandle<Queue>) -> Self {
        Self {
            stop,
            stands: Stop::new().expect("an event"),
            pausing: Arc::default(),
            thread: Some(thread),
        }
    }

    /// The whole card stands, every queue and its control thread: from now
    /// the thread takes frames. A thread that is stopped before this was
    /// said has taken none, so a card whose start failed half way leaves no
    /// copy behind that nothing would send.
    pub fn go(&self) {
        self.stands.set();
    }

    /// Stops the thread for an instant or a pause, and gives back its queue
    /// as it stands, after a last look. None for a thread that panicked.
    pub fn end(mut self) -> Option<Queue> {
        self.pausing.store(true, Ordering::Release);
        self.stop.set();
        self.thread.take().and_then(|thread| thread.join().ok())
    }

    /// Tells the thread to stop because its ring goes: the machine sets the
    /// card up again, or the machine is stopped. It gives the thread to
    /// whoever waits for its end. On its way out the thread sends every copy
    /// that an opening reaches: those are agreed, and nothing else would
    /// send them when the machine is stopped.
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

/// Starts the thread of one transmit queue.
pub fn start(
    memory: Arc<GuestMemoryMmap>,
    active: Active,
    lane: Arc<Lane>,
    way: Arc<dyn Way>,
    sent: Option<Sent>,
) -> std::io::Result<Held> {
    let Active {
        queue,
        kick,
        interrupt,
    } = active;
    serving(
        memory,
        queue,
        kick,
        move || interrupt.trigger(),
        lane,
        way,
        sent,
    )
}

/// The same, with `tell` for what tells the machine that frames were taken.
/// From before the thread is made until it has ended, the lane says that it
/// is served: whoever takes a state asks that, whatever the driver's status
/// says of the device.
pub(super) fn serving(
    memory: Arc<GuestMemoryMmap>,
    mut queue: Queue,
    kick: EventFd,
    tell: impl Fn() + Send + 'static,
    lane: Arc<Lane>,
    way: Arc<dyn Way>,
    sent: Option<Sent>,
) -> std::io::Result<Held> {
    let stop = Stop::new()?;
    let watching = stop.clone();
    let stands = Stop::new()?;
    let standing = stands.clone();
    let pausing = Arc::new(AtomicBool::new(false));
    let paused = pausing.clone();
    begin(&mut queue, &memory, &lane, sent.as_ref());
    let served = lane.serve();
    let thread = std::thread::Builder::new()
        .name("virtax-net-held".into())
        .spawn(move || {
            // Let go of as the thread ends, on every way out.
            let _served = served;
            let sent = sent.as_ref();
            serve(
                &memory, queue, &kick, &tell, &watching, &standing, &paused, &lane, &*way, sent,
            )
        })?;
    Ok(Held {
        stop,
        stands,
        pausing,
        thread: Some(thread),
    })
}

#[allow(clippy::too_many_arguments)]
fn serve(
    memory: &GuestMemoryMmap,
    mut queue: Queue,
    kick: &EventFd,
    tell: &dyn Fn(),
    stop: &Stop,
    stands: &Stop,
    pausing: &AtomicBool,
    lane: &Lane,
    way: &dyn Way,
    sent: Option<&Sent>,
) -> Queue {
    // Nothing is taken before the whole card stands: the thread waits for that word, or for its stop.
    while !stands.is_set() && !stop.is_set() {
        let mut polled = [stands.fd(), stop.fd()].map(|fd| libc::pollfd {
            fd,
            events: libc::POLLIN,
            revents: 0,
        });
        // SAFETY: polled is a valid array of two pollfd that outlives the call.
        unsafe { libc::poll(polled.as_mut_ptr(), 2, -1) };
    }
    // Frames may wait already: after a pause, or in a machine that came from a save.
    let _ = kick.write(1);
    loop {
        let mut polled = [kick.as_raw_fd(), stop.fd(), lane.wake()].map(|fd| libc::pollfd {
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
                &mut queue,
                memory,
                lane,
                way,
                pausing.load(Ordering::Acquire),
            );
            return queue;
        }
        let _ = kick.read();
        lane.woken();
        if pass(&mut queue, memory, stop, lane, way, sent)
            && queue.needs_notification(memory).unwrap_or(true)
        {
            tell();
        }
    }
}

/// What a queue's thread does as it is stopped. Always a last look, so that
/// a state taken now says how far frames wait in the ring. And unless it is
/// stopped only for an instant or a pause, it sends the copies that an
/// opening reaches.
pub(super) fn stopping(
    queue: &mut Queue,
    memory: &GuestMemoryMmap,
    lane: &Lane,
    way: &dyn Way,
    pausing: bool,
) {
    look(queue, memory, lane);
    if !pausing {
        leave(lane, way);
    }
}

/// The machine set the queue's ring up again, or took it down, and the
/// queue's thread has ended. What waited in the ring is gone with it; the
/// copies stay, and leave when their instant is agreed.
pub(super) fn ring_gone(lane: &Lane) {
    lane.ring_gone();
}

/// Where the queue goes on as its thread starts, for a machine that is kept
/// (`crate::keep::sent`). After a pause it stands where it stopped. After a
/// monitor that ended, the ring in the machine's memory says how far that
/// monitor marked frames used, and the word it wrote before it marked each
/// frame says how many it had taken. A frame that is not marked used was
/// never put where it could leave, so it is taken again from the ring like
/// any other. Its place is the word's: when the word is one ahead of the
/// ring, one number stays unused, because that distance can also be a ring
/// that the machine set up again, and then the number below the word's was
/// another frame's. Then the word is set to where the queue stands.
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
    // Every frame is marked used as it is taken: both stand at the used index.
    if used != queue.next_used() {
        queue.set_next_used(used);
        queue.set_next_avail(used);
    }
    if let Some(stood) = sent.stood(lane.queue()) {
        lane.not_before(stood.place);
    }
    sent.set(lane.queue(), lane.taken_to(), queue.next_used());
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
    lane: &Lane,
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
        lane.read_a_part();
    }
    if frame.len() < HEADER {
        return Err("a frame is shorter than its header");
    }
    Ok(frame)
}

/// Sends the copies that an opening reaches, in order.
pub(super) fn leave(lane: &Lane, way: &dyn Way) {
    while lane.leave(|copy| way.send(lane.owner(), lane.queue(), copy.place, &copy.frame)) {}
}

/// One turn of the queue: the copies that may leave are sent, and the frames
/// that the machine handed over are taken off the ring into the buffer while
/// it has room. Whether it took any, which the machine is then told.
pub(super) fn pass(
    queue: &mut Queue,
    memory: &GuestMemoryMmap,
    stop: &Stop,
    lane: &Lane,
    way: &dyn Way,
    sent: Option<&Sent>,
) -> bool {
    leave(lane, way);
    let mut took = false;
    loop {
        if !ring::reachable(queue, memory) {
            return took;
        }
        let _ = queue.disable_notification(memory);
        took |= take(queue, memory, stop, lane, sent);
        look(queue, memory, lane);
        lane.before_it_waits();
        // So that the machine says when the next frame comes to wait. A frame that came between the last
        // look at the ring and this would wait for a word that the machine does not say again: it has
        // said it, or was told that none is wanted. So the ring is looked at once more, as long as this
        // queue can take a frame at all.
        let more = queue.enable_notification(memory).unwrap_or(false);
        if !more || stop.is_set() || !queue.ready() || !lane.has_room() || lane.number().is_none() {
            return took;
        }
    }
}

/// Takes the frames that wait in the ring into the buffer, while it has room
/// and the gate gives a number. Whether it took any.
fn take(
    queue: &mut Queue,
    memory: &GuestMemoryMmap,
    stop: &Stop,
    lane: &Lane,
    sent: Option<&Sent>,
) -> bool {
    let mut took = false;
    let mut pass = ring::Pass::new(stop);
    while lane.has_room() {
        if lane.taken_to() + 1 >= crate::hold::PLACES {
            // More frames than a place counts: a queue would need years for that at any pace a card has.
            ring::wrong(queue, "the queue has sent more frames than are counted");
            break;
        }
        // Read before the frame is taken: see the head of this file. Without a number no frame is taken:
        // the gate has no life, or its instants are used up.
        let Some(number) = lane.number() else {
            break;
        };
        let Some(chain) = pass.next(queue, memory) else {
            break;
        };
        let head = chain.head_index();
        // A frame that is not taken stays the next one of the ring: the queue ends at it, and whatever
        // serves this ring later, after a pause or in another monitor, finds it there first. Left behind
        // as taken, it would never be marked used while the frames after it were.
        let put_back = |queue: &mut Queue, why: &str| {
            queue.set_next_avail(queue.next_avail().wrapping_sub(1));
            ring::wrong(queue, why);
        };
        let frame = match read(chain, queue.size(), memory, lane) {
            Ok(frame) => frame,
            Err(why) => {
                put_back(queue, why);
                break;
            }
        };
        // Written down before the frame is marked used: a monitor after this one goes on counting from it.
        if let Some(sent) = sent {
            sent.set(
                lane.queue(),
                lane.taken_to() + 1,
                queue.next_used().wrapping_add(1),
            );
        }
        if queue.add_used(memory, head, 0).is_err() {
            put_back(queue, "the used ring lies outside the machine's memory");
            break;
        }
        // Only now can an opening find it.
        lane.take(number, frame);
        took = true;
    }
    took
}

#[cfg(test)]
#[path = "held_tests.rs"]
mod tests;
