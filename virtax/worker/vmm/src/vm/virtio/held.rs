//! A net's transmit queue that the monitor serves itself, for a strict
//! machine (`crate::hold`). A frame stays a waiting entry of the machine's
//! ring until the gate lets it leave; only then is it read, sent and marked
//! used.
//!
//! The machine is not trusted. Each part of a frame is read once into the
//! monitor's own memory and checked there; a ring that cannot be followed
//! ends the queue, never the monitor. The bytes that leave are those in the
//! machine's memory when the gate opens: a machine that changes a frame while
//! it waits changes what it sends itself, and nothing else.

use std::os::fd::AsRawFd;
use std::sync::Arc;
use std::sync::atomic::Ordering;
use std::thread::JoinHandle;

use virtio_queue::{Queue, QueueT};
use vm_memory::{Bytes, GuestMemoryMmap};

use super::Active;
use super::ring::{self, Stop};
use crate::hold::{Lane, Way};
use crate::keep::sent::Sent;

/// The header each frame begins with, as the tap is told to expect it.
const HEADER: usize = 12;
/// The largest frame the card takes, with its header: one of the largest
/// sizes TCP is cut into, and the Ethernet header.
const LARGEST: usize = HEADER + 65_535 + 14;

pub struct Held {
    pub stop: Stop,
    pub thread: JoinHandle<Queue>,
    /// The queue at the gate: whoever stops the thread for a reset of the
    /// card says so there first ([`Lane::resets`]).
    pub lane: Arc<Lane>,
}

pub fn start(
    memory: Arc<GuestMemoryMmap>,
    active: Active,
    lane: Arc<Lane>,
    way: Arc<dyn Way>,
    sent: Option<Sent>,
) -> std::io::Result<Held> {
    let stop = Stop::new()?;
    let (watching, served) = (stop.clone(), lane.clone());
    let thread = std::thread::Builder::new()
        .name("virtax-net-held".into())
        .spawn(move || serve(&memory, active, &watching, &served, &*way, sent.as_ref()))?;
    Ok(Held { stop, thread, lane })
}

fn serve(
    memory: &GuestMemoryMmap,
    mut active: Active,
    stop: &Stop,
    lane: &Lane,
    way: &dyn Way,
    sent: Option<&Sent>,
) -> Queue {
    begin(&mut active.queue, memory, lane, sent);
    // Frames may wait already: after a pause, or in a machine that came from a save.
    let _ = active.kick.write(1);
    let mut frame = Vec::new();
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
            last(&mut active.queue, memory, lane);
            return active.queue;
        }
        let _ = active.kick.read();
        lane.woken();
        if pass(&mut active.queue, memory, stop, lane, way, sent, &mut frame)
            && active.queue.needs_notification(memory).unwrap_or(true)
        {
            active.interrupt.trigger();
        }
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

/// Tells the gate how far frames wait in the ring now, and answers the
/// ring's available index as it was read for that. None for a ring that
/// cannot be followed.
fn look(queue: &mut Queue, memory: &GuestMemoryMmap, lane: &Lane) -> Option<u16> {
    if !ring::reachable(queue, memory) {
        return None;
    }
    let next = queue.next_avail();
    let available = queue
        .avail_idx(memory, Ordering::Acquire)
        .map_or(next, |available| available.0);
    lane.seen(available.wrapping_sub(next));
    Some(available)
}

/// The queue's thread ends: a last look, so that a state taken now says how
/// far frames wait. When it ends for a reset of the card, the frames that
/// wait go with their ring ([`Lane::ended`]).
pub(super) fn last(queue: &mut Queue, memory: &GuestMemoryMmap, lane: &Lane) {
    look(queue, memory, lane);
    let gone = lane.ended();
    if gone != 0 {
        tracing::warn!(
            net = lane.net(),
            queue = lane.queue(),
            gone,
            "the machine set its card up anew while frames waited behind the gate: they went with their ring and do not leave"
        );
    }
}

/// Tells the machine to say when a frame comes to wait beyond `seen`, the
/// ring's index at the last look, and looks again for as long as one came
/// meanwhile.
///
/// The library arms the notice at the index up to which frames were TAKEN,
/// and compares with that. Behind a closed gate frames were seen and not
/// taken: a machine that is told the lower index owes no word for a frame it
/// publishes beyond what was seen, where event indexes are agreed, and the
/// gate would not hear of it. So the queue's own index is lent to the one
/// call. Only this thread has the queue, and the machine sees nothing of
/// it but what the call writes into the ring.
fn arm(queue: &mut Queue, memory: &GuestMemoryMmap, lane: &Lane, mut seen: u16) {
    // A ring is full after as many frames as it has places, and one that says more is ended
    // by the look: so many looks are enough.
    for _ in 0..=queue.size() {
        let taken = queue.next_avail();
        queue.set_next_avail(seen);
        let more = queue.enable_notification(memory).unwrap_or(false);
        queue.set_next_avail(taken);
        if !more {
            return;
        }
        match look(queue, memory, lane) {
            Some(now) => seen = now,
            None => return,
        }
    }
}

/// One look at the ring: tells the gate how far frames wait, and sends those
/// that may leave, in the order of the ring. Whether it took any.
pub(super) fn pass(
    queue: &mut Queue,
    memory: &GuestMemoryMmap,
    stop: &Stop,
    lane: &Lane,
    way: &dyn Way,
    sent: Option<&Sent>,
    frame: &mut Vec<u8>,
) -> bool {
    let Some(seen) = look(queue, memory, lane) else {
        return false;
    };
    let mut took = false;
    let mut pass = ring::Pass::new(stop);
    while let Some(place) = lane.may_send() {
        let Some(chain) = pass.next(queue, memory) else {
            break;
        };
        let head = chain.head_index();
        let Some(parts) = ring::parts(chain, queue.size()) else {
            ring::wrong(queue, "a frame links more parts than the queue has places");
            break;
        };
        frame.clear();
        let mut wrong = None;
        for part in &parts {
            let length = part.len() as usize;
            if part.is_write_only() {
                wrong = Some("a frame to send has a part to be written to");
            } else if frame.len() + length > LARGEST {
                wrong = Some("a frame is larger than the card takes");
            } else {
                let at = frame.len();
                frame.resize(at + length, 0);
                if memory.read_slice(&mut frame[at..], part.addr()).is_err() {
                    wrong = Some("a frame lies outside the machine's memory");
                }
            }
            if wrong.is_some() {
                break;
            }
        }
        if wrong.is_none() && frame.len() < HEADER {
            wrong = Some("a frame is shorter than its header");
        }
        if let Some(why) = wrong {
            ring::wrong(queue, why);
            break;
        }
        // Written down before the frame leaves or is dropped: a monitor after this one does not send it again.
        if let Some(sent) = sent {
            sent.set(lane.queue(), place + 1, queue.next_used().wrapping_add(1));
        }
        if !lane.sends(place) {
            lane.skip();
        } else if way.send(lane.owner(), lane.queue(), place, frame).is_err() {
            lane.lose();
        }
        if queue.add_used(memory, head, 0).is_err() {
            ring::wrong(queue, "the used ring lies outside the machine's memory");
            break;
        }
        lane.taken();
        took = true;
    }
    arm(queue, memory, lane, seen);
    took
}

#[cfg(test)]
#[path = "held_tests.rs"]
mod tests;
