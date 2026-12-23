//! The gate of a strict machine: nothing it sends leaves before the save that
//! holds the sending is agreed.
//!
//! A frame that waits is not copied anywhere. It stays what the machine made
//! it, a waiting entry of its own transmit ring, so every save of the machine
//! carries its unsent frames by itself, and a full ring brakes the machine
//! instead of losing a frame. The monitor serves such a ring itself
//! (`vm/virtio/held.rs`); the kernel's vhost never sees it.
//!
//! A place counts the frames of one transmit queue since the machine was made
//! and never goes back: the ring's own index is 16 bits and wraps.
//!
//! The gate never opens by itself. Whoever opens it names a place.

use std::io::Write;
use std::os::fd::{AsRawFd, RawFd};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, PoisonError};

use vmm_sys_util::eventfd::{EFD_NONBLOCK, EventFd};

/// Where a frame goes once it may leave. Every frame leaves through here with
/// its identity: the owner number of the sender, the queue and its place.
/// The only form today writes the frame to the tap, where that identity ends.
/// The form to come hands all four to a receiver outside this server, which
/// compares the owner number and passes a place on once.
pub trait Way: Send + Sync {
    fn send(&self, owner: u64, queue: u16, place: u64, frame: &[u8]) -> std::io::Result<()>;
}

/// The frame as vhost would write it: to the machine's tap, header first.
pub struct ToTap(pub std::fs::File);

impl Way for ToTap {
    fn send(&self, _owner: u64, _queue: u16, _place: u64, frame: &[u8]) -> std::io::Result<()> {
        let wrote = (&self.0).write(frame)?;
        if wrote == frame.len() {
            Ok(())
        } else {
            Err(std::io::Error::other("the tap took a part of a frame"))
        }
    }
}

/// One transmit queue of a strict machine, as the gate sees it.
pub struct Lane {
    net: String,
    queue: u16,
    owner: u64,
    next: AtomicU64,
    waiting_to: AtomicU64,
    open_to: AtomicU64,
    lost: AtomicU64,
    looks: AtomicU64,
    wake: EventFd,
}

impl Lane {
    pub fn net(&self) -> &str {
        &self.net
    }

    pub fn queue(&self) -> u16 {
        self.queue
    }

    pub fn owner(&self) -> u64 {
        self.owner
    }

    /// The place of the next frame to leave.
    pub fn next(&self) -> u64 {
        self.next.load(Ordering::Acquire)
    }

    pub fn waiting_to(&self) -> u64 {
        self.waiting_to.load(Ordering::Acquire)
    }

    pub fn open_to(&self) -> u64 {
        self.open_to.load(Ordering::Acquire)
    }

    pub fn lost(&self) -> u64 {
        self.lost.load(Ordering::Acquire)
    }

    /// Told by the queue's thread at each look at the ring: `waiting` frames
    /// wait now. The gate closes behind them: a frame that comes to wait
    /// later does not leave on an opening that was asked before it was made.
    pub fn seen(&self, waiting: u16) {
        let end = self.next() + u64::from(waiting);
        self.waiting_to.store(end, Ordering::Release);
        self.open_to.fetch_min(end, Ordering::AcqRel);
        self.looks.fetch_add(1, Ordering::AcqRel);
    }

    /// How often the queue's thread has looked at the ring.
    pub fn looks(&self) -> u64 {
        self.looks.load(Ordering::Acquire)
    }

    /// Asks the queue's thread to look at the ring now. The machine does not
    /// say of every frame that it waits: it says so once, and then only when
    /// the frames before were taken.
    pub fn look(&self) {
        let _ = self.wake.write(1);
    }

    /// The place of the next frame, if it may leave now.
    pub fn may_send(&self) -> Option<u64> {
        let next = self.next();
        (next < self.open_to()).then_some(next)
    }

    /// The frame at the next place was taken from the ring.
    pub fn taken(&self) {
        self.next.fetch_add(1, Ordering::AcqRel);
    }

    /// The way did not take a frame.
    pub fn lose(&self) {
        self.lost.fetch_add(1, Ordering::AcqRel);
    }

    /// What wakes the queue's thread when the gate opens further.
    pub fn wake(&self) -> RawFd {
        self.wake.as_raw_fd()
    }

    pub fn woken(&self) {
        let _ = self.wake.read();
    }
}

#[derive(Debug, PartialEq, Eq, thiserror::Error)]
pub enum Unopened {
    #[error("the gate belongs to owner {has}: owner {asked} opens nothing")]
    NotTheOwner { has: u64, asked: u64 },
    #[error("the machine has no transmit queue {queue} of a net {net}")]
    NoSuchLane { net: String, queue: u16 },
}

/// The name of the setting by which a monitor is told, where its worker
/// cannot tell it yet, that each machine it gets is strict.
///
/// TO BE REMOVED when the worker passes a machine's recovery mode itself and
/// calls `Gate.Close`: `docs/LIMITS.md` names this setting until then.
pub const STRICT_OWNER: &str = "VIRTAX_STRICT_OWNER";

/// The owner number in the setting [`STRICT_OWNER`]. Anything but a number
/// above 0 is refused by name: a setting written wrong stops the monitor,
/// it never leaves it running a machine without a gate.
pub fn owner_from(value: &std::ffi::OsStr) -> Result<u64, String> {
    match value.to_str().map(str::parse::<u64>) {
        Some(Ok(owner)) if owner > 0 => Ok(owner),
        _ => Err(format!(
            "{STRICT_OWNER} is {value:?}: it has to be an owner number above 0"
        )),
    }
}

/// The gate of one machine. Closed when it is made.
pub struct Gate {
    owner: u64,
    lanes: Mutex<Vec<Arc<Lane>>>,
}

impl Gate {
    pub fn closed(owner: u64) -> Arc<Self> {
        Arc::new(Self {
            owner,
            lanes: Mutex::default(),
        })
    }

    pub fn owner(&self) -> u64 {
        self.owner
    }

    /// The lane of one transmit queue. It is made at the first asking and
    /// kept, so that its places go on when the queue is stopped and started
    /// again around a pause.
    pub fn lane(&self, net: &str, queue: u16) -> std::io::Result<Arc<Lane>> {
        let mut lanes = self.lanes.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some(lane) = lanes
            .iter()
            .find(|lane| lane.net == net && lane.queue == queue)
        {
            return Ok(lane.clone());
        }
        let lane = Arc::new(Lane {
            net: net.to_owned(),
            queue,
            owner: self.owner,
            next: AtomicU64::new(0),
            waiting_to: AtomicU64::new(0),
            open_to: AtomicU64::new(0),
            lost: AtomicU64::new(0),
            looks: AtomicU64::new(0),
            wake: EventFd::new(EFD_NONBLOCK)?,
        });
        lanes.push(lane.clone());
        Ok(lane)
    }

    pub fn lanes(&self) -> Vec<Arc<Lane>> {
        self.lanes
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .clone()
    }

    /// Lets the frames of one queue below `place` leave. An opening is never
    /// taken back, and it reaches no frame that comes to wait after the
    /// queue's thread has looked at the ring for it.
    pub fn open(&self, owner: u64, net: &str, queue: u16, place: u64) -> Result<(), Unopened> {
        if owner != self.owner {
            return Err(Unopened::NotTheOwner {
                has: self.owner,
                asked: owner,
            });
        }
        let lanes = self.lanes.lock().unwrap_or_else(PoisonError::into_inner);
        let Some(lane) = lanes
            .iter()
            .find(|lane| lane.net == net && lane.queue == queue)
        else {
            return Err(Unopened::NoSuchLane {
                net: net.to_owned(),
                queue,
            });
        };
        lane.open_to.fetch_max(place, Ordering::AcqRel);
        let _ = lane.wake.write(1);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_gate_is_closed_when_it_is_made_and_opens_only_to_the_place_named_by_its_owner() {
        let gate = Gate::closed(7);
        let lane = gate.lane("eth0", 0).expect("a lane");
        lane.seen(5);
        assert_eq!(lane.may_send(), None, "a new gate lets nothing leave");
        assert_eq!(
            gate.open(8, "eth0", 0, 5),
            Err(Unopened::NotTheOwner { has: 7, asked: 8 })
        );
        assert_eq!(lane.may_send(), None, "another owner opens nothing");
        assert_eq!(
            gate.open(7, "eth1", 0, 5),
            Err(Unopened::NoSuchLane {
                net: "eth1".into(),
                queue: 0
            })
        );
        gate.open(7, "eth0", 0, 3).expect("its owner opens it");
        for place in 0..3 {
            assert_eq!(lane.may_send(), Some(place));
            lane.taken();
        }
        assert_eq!(lane.may_send(), None, "it opens to the place named");
        gate.open(7, "eth0", 0, 2).expect("a lower place");
        assert_eq!(lane.open_to(), 3, "an opening is not taken back");
    }

    #[test]
    fn an_opening_does_not_reach_a_frame_that_came_to_wait_after_the_ring_was_looked_at() {
        let gate = Gate::closed(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        lane.seen(2);
        gate.open(1, "eth0", 0, 100)
            .expect("an opening past what waits");
        lane.seen(2);
        assert_eq!(lane.open_to(), 2, "the gate closes behind what waits");
        lane.taken();
        lane.taken();
        lane.seen(4);
        assert_eq!(lane.waiting_to(), 6);
        assert_eq!(lane.may_send(), None, "frames made later wait");
    }

    #[test]
    fn the_strict_setting_is_an_owner_number_above_0_or_it_is_refused_by_name() {
        use std::ffi::OsStr;
        assert_eq!(owner_from(OsStr::new("3")), Ok(3));
        for wrong in ["", "0", "-1", "one", " 3", "3 "] {
            let refused = owner_from(OsStr::new(wrong)).expect_err("refused");
            assert!(refused.contains(STRICT_OWNER), "{refused}");
        }
    }

    #[test]
    fn a_lane_keeps_its_places_when_it_is_asked_for_again() {
        let gate = Gate::closed(1);
        let lane = gate.lane("eth0", 1).expect("a lane");
        lane.seen(1);
        gate.open(1, "eth0", 1, 1).expect("opened");
        lane.taken();
        let again = gate.lane("eth0", 1).expect("the same lane");
        assert_eq!(again.next(), 1);
        assert_eq!(gate.lanes().len(), 1);
    }
}
