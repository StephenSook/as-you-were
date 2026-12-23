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

/// The header each frame begins with, as the tap is told to expect it.
const HEADER: usize = 12;
/// The largest frame the card takes, with its header: one of the largest
/// sizes TCP is cut into, and the Ethernet header.
const LARGEST: usize = HEADER + 65_535 + 14;

pub struct Held {
    pub stop: Stop,
    pub thread: JoinHandle<Queue>,
}

pub fn start(
    memory: Arc<GuestMemoryMmap>,
    active: Active,
    lane: Arc<Lane>,
    way: Arc<dyn Way>,
) -> std::io::Result<Held> {
    let stop = Stop::new()?;
    let watching = stop.clone();
    let thread = std::thread::Builder::new()
        .name("virtax-net-held".into())
        .spawn(move || serve(&memory, active, &watching, &lane, &*way))?;
    Ok(Held { stop, thread })
}

fn serve(
    memory: &GuestMemoryMmap,
    mut active: Active,
    stop: &Stop,
    lane: &Lane,
    way: &dyn Way,
) -> Queue {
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
        if pass(&mut active.queue, memory, stop, lane, way, &mut frame)
            && active.queue.needs_notification(memory).unwrap_or(true)
        {
            active.interrupt.trigger();
        }
    }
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

/// One look at the ring: tells the gate how far frames wait, and sends those
/// that may leave, in the order of the ring. Whether it took any.
pub(super) fn pass(
    queue: &mut Queue,
    memory: &GuestMemoryMmap,
    stop: &Stop,
    lane: &Lane,
    way: &dyn Way,
    frame: &mut Vec<u8>,
) -> bool {
    if !look(queue, memory, lane) {
        return false;
    }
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
    // So that the machine says when the next frame comes to wait.
    let _ = queue.enable_notification(memory);
    took
}

#[cfg(test)]
#[path = "held_tests.rs"]
mod tests;
