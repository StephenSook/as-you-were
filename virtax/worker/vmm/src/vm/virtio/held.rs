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

use virtio_queue::{Queue, QueueOwnedT, QueueT};
use vm_memory::{Bytes, GuestMemoryMmap};

use super::Active;
use super::ring::{self, Stop};
use crate::hold::{Lane, Way, took_nothing};
use crate::keep::sent::Sent;

/// The header each frame begins with, as the tap is told to expect it.
const HEADER: usize = 12;
/// The largest frame the card takes, with its header: one of the largest
/// sizes TCP is cut into, and the Ethernet header.
const LARGEST: usize = HEADER + 65_535 + 14;
/// How long a frame waits before it is given again to a way that has no
/// memory for it, or before the way is asked again whether it has room when
/// it said so and then took nothing, in milliseconds.
const AGAIN: libc::c_int = 10;

pub struct Held {
    pub stop: Stop,
    pub thread: JoinHandle<Queue>,
}

pub fn start(
    memory: Arc<GuestMemoryMmap>,
    active: Active,
    lane: Arc<Lane>,
    way: Arc<dyn Way>,
    sent: Option<Sent>,
) -> std::io::Result<Held> {
    let stop = Stop::new()?;
    let watching = stop.clone();
    let thread = std::thread::Builder::new()
        .name("virtax-net-held".into())
        .spawn(move || serve(&memory, active, &watching, &lane, &*way, sent.as_ref()))?;
    Ok(Held { stop, thread })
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
            // A last look, so that a state taken now says how far frames wait.
            look(&mut active.queue, memory, lane);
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

/// Waits with a frame that the way did not take, and of which nothing left,
/// until the way may take it: until the way says that it takes frames again
/// when `room` is its word for that, after [`AGAIN`] first when `pause`
/// says so, and for [`AGAIN`] alone when it has no such word for this
/// error. The frame is the next one of the ring meanwhile, so a question of
/// the gate is answered as ever. False when the frame is not to be given
/// again now: the thread is told to stop, or the gate lets the frame at
/// `place` leave no more.
fn until_taken(
    queue: &mut Queue,
    memory: &GuestMemoryMmap,
    stop: &Stop,
    lane: &Lane,
    room: Option<std::os::fd::RawFd>,
    mut pause: bool,
    place: u64,
) -> bool {
    loop {
        let watched = room.filter(|_| !pause);
        let mut polled = [stop.fd(), lane.wake(), watched.unwrap_or(-1)].map(|fd| libc::pollfd {
            fd,
            events: libc::POLLIN,
            revents: 0,
        });
        polled[2].events = libc::POLLOUT;
        let most = if watched.is_some() { -1 } else { AGAIN };
        // SAFETY: polled is a valid array of three pollfd that outlives the call.
        let ready = unsafe { libc::poll(polled.as_mut_ptr(), 3, most) };
        if stop.is_set() || polled[0].revents != 0 {
            return false;
        }
        if ready < 0 {
            continue;
        }
        if polled[1].revents != 0 {
            lane.woken();
            if look(queue, memory, lane).is_none() || lane.may_send() != Some(place) {
                return false;
            }
        }
        if polled[2].revents != 0 {
            return true;
        }
        if ready == 0 {
            if room.is_none() {
                return true;
            }
            pause = false;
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
    let Some(looked_at) = look(queue, memory, lane) else {
        return false;
    };
    let mut took = false;
    // How often the frame that is the next one now was put back into the ring.
    let mut put_back = 0u32;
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
        } else if let Err(error) = way.send(lane.owner(), lane.queue(), place, frame) {
            if let Some(room) = way.takes_again().filter(|_| took_nothing(&error)) {
                // Nothing of it left, and the way can be given it again. It goes back into the
                // ring, where it is the next frame as before, and is taken from there once more
                // when the way takes frames. The word above stays as it is meanwhile: a monitor
                // that comes after this one, ended here, takes the frame for one that may have
                // left and does not send it.
                queue.go_to_previous_position();
                // Only "no room now" is an error that the way itself says the end of.
                let room = (error.raw_os_error() == Some(libc::EAGAIN)).then_some(room);
                let pause = put_back != 0 || room.is_none();
                put_back = put_back.saturating_add(1);
                if until_taken(queue, memory, stop, lane, room, pause, place) {
                    continue;
                }
                break;
            }
            lane.lose();
        }
        put_back = 0;
        if queue.add_used(memory, head, 0).is_err() {
            ring::wrong(queue, "the used ring lies outside the machine's memory");
            break;
        }
        lane.taken();
        took = true;
    }
    // A frame that was put back and has not left since: nothing of it left, so the word says
    // again where the queue stands, as at its start. Otherwise this monitor would take the frame
    // for one that may have left when the queue goes on after a pause.
    if put_back != 0
        && let Some(sent) = sent
    {
        sent.set(lane.queue(), lane.next(), queue.next_used());
    }
    // So that the machine says when the next frame comes to wait. It says so only from now on:
    // a frame that came to wait between the look at the ring and here is told to the gate now,
    // as no kick may come for it, and none at all where event indexes are agreed.
    if queue.enable_notification(memory).unwrap_or(false)
        && queue
            .avail_idx(memory, Ordering::Acquire)
            .is_ok_and(|available| available.0 != looked_at)
    {
        look(queue, memory, lane);
    }
    took
}

#[cfg(test)]
#[path = "held_tests.rs"]
mod tests;
