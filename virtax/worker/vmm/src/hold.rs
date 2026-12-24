//! The gate of a strict machine: nothing it sends leaves before the save that
//! holds the sending is agreed.
//!
//! THE RULE. An instant is one moment at which the machine stands with its
//! devices quiet; `Still` gives it a number, and `GoOn` ends it by that
//! number, once. A frame that the machine hands to its card is taken off the
//! ring at once: copied into a buffer of this monitor, marked used, and given
//! the number of the NEXT instant, whose state is the earliest that holds the
//! frame as sent. A copy leaves only on an opening that names its number or a
//! later one, and it is never part of a state: a monitor that ends takes its
//! copies with it, which for the world is a packet lost on the way.
//!
//! Why this is right: a queue's thread reads the number before it takes a
//! frame, and `Still` raises the number and waits for the thread's end before
//! the state is read. So a frame that a state holds as sent carries that
//! state's number or the one after it, never a lower one. Each byte of a copy
//! is read once, between the handing over and the instant, in the run that
//! led to the state: no byte comes from after the state. A copy is not said
//! to be the frame of one moment. A machine that writes into a frame while it
//! is read gets a mix, as it does from a card that reads while it runs.
//!
//! What must hold in this file: a copy is not changed after it is taken, and
//! whether it may leave is one comparison of its number with the highest
//! instant that an opening named, made under the lock of the buffer that the
//! copy is taken out of. An opening never names a place, and nothing stands
//! between "this opening reaches the copy" and "the copy is taken out".
//!
//! The buffer has a limit. When it is full, frames stay in the machine's own
//! ring (`vm/virtio/held.rs` serves it; the kernel's vhost never sees it), a
//! full ring brakes the machine, and nothing is lost or grows without end.
//! Frames that wait in the ring at an instant are part of that state, and a
//! new owner finds them there.
//!
//! A place counts the frames of one transmit queue since the machine was made
//! and never goes back: the ring's own index is 16 bits and wraps.
//!
//! The gate never opens by itself. Whoever opens it names an instant.

use std::collections::VecDeque;
use std::io::Write;
use std::os::fd::{AsRawFd, RawFd};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex, PoisonError};

use vmm_sys_util::eventfd::{EFD_NONBLOCK, EventFd};

pub mod given;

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

/// More frames than a queue sends: a place has 48 bits, because that is what
/// is written down of it before each frame is marked used
/// (`crate::keep::sent`).
pub const PLACES: u64 = 1 << 48;

/// An instant's number is the life of its gate in the upper 24 bits and a
/// count in the lower 40. A gate's life is one above the highest life that is
/// written down for its machine: in kept memory, and in the state that the
/// machine goes on from. So the numbers of a monitor that takes a machine up
/// lie above every number of the monitor before it, whatever the server's
/// clock says, and a word that names an instant of the monitor before names
/// none of this one's.
///
/// A gate of whose machine nothing is written down has no life. It takes no
/// frame, begins no instant and opens for no word: a monitor that cannot know
/// which numbers one before it used under the same owner number uses none.
/// Kept memory that is fresh says nothing either: it is made anew at each
/// fresh start, also under an owner number that had the machine before. The
/// one exception is an owner number that whoever gives the numbers out says
/// is new ([`Gate::owner_is_new`]): no word of an earlier monitor carries it,
/// so its first life needs nothing written down. The giver's rule is in
/// [`given`]: written down first, and never new unless above the last.
/// No number is 0, and neither a count nor the lives wrap: at the last count
/// of a life the next frame and the next instant are refused.
const COUNT_BITS: u32 = 40;
const LIVES: u32 = 1 << 24;
/// The last count of a life.
const LAST_COUNT: u64 = (1 << COUNT_BITS) - 1;

fn life_of(instant: u64) -> u32 {
    u32::try_from(instant >> COUNT_BITS).unwrap_or(u32::MAX)
}

/// Whose instants a gate counts: the machine, the owner number and the life,
/// as one. A word from outside names all three, the life in the upper bits
/// of its instant, and fits only when the whole of it is the gate's own. What
/// an opening changed is kept with the key that it was said for
/// ([`Opened`]): a gate that gets another machine or another life has
/// another key, and nothing is opened under it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Key {
    pub machine: String,
    pub owner: u64,
    pub life: u32,
}

/// The highest instant that an opening named, and the key that it was named
/// under. The number is read by the queues where a copy is about to leave;
/// it is only ever written here, together with its key.
#[derive(Default)]
struct Opened {
    key: Mutex<Option<Key>>,
    upto: Arc<AtomicU64>,
}

impl Opened {
    /// The gate has another key from now on, or none: nothing is opened.
    fn begin(&self, key: Option<Key>) {
        let mut under = self.key.lock().unwrap_or_else(PoisonError::into_inner);
        self.upto.store(0, Ordering::Release);
        *under = key;
    }

    /// An opening for `instant` under `key`: taken only when that is the
    /// whole key that the gate has now. What it has to be otherwise.
    fn agree(&self, key: &Key, instant: u64) -> Result<(), Option<Key>> {
        let under = self.key.lock().unwrap_or_else(PoisonError::into_inner);
        if under.as_ref() != Some(key) {
            return Err(under.clone());
        }
        self.upto.fetch_max(instant, Ordering::AcqRel);
        Ok(())
    }
}

/// Why a gate has no life.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum NoLife {
    #[error(
        "nothing is written down of this machine from which its gate's instants could begin above those of a monitor before it: neither kept memory nor a state says a life, and its owner number was not said to be new. Such a gate takes no frame and opens for no word; an owner number that was never used for this machine, said to be new by who gives it out, is what helps"
    )]
    NothingWritten,
    #[error(
        "the owner number {owner} was said to be new, and {last} is written down as given out for this machine before: a number that is not above the last one written is never new, and nothing else is written down of the machine from which its gate's instants could begin. A higher owner number is what helps"
    )]
    NotNew { owner: u64, last: u64 },
    #[error("no machine is built behind the gate yet: its life begins when one is")]
    NotYet,
    #[error(
        "the lives of this machine's gate are used up: {0} is written down, and there is none above it. A new owner number is what helps"
    )]
    LastLife(u32),
}

/// Why no instant begins.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum NoInstant {
    #[error("the gate has no life: {0}")]
    NoLife(#[from] NoLife),
    #[error(
        "the instants of the gate's life {life} are used up: no instant begins and no frame is taken until the gate has a new life"
    )]
    UsedUp { life: u32 },
}

/// What is written down of a gate's life with its machine, and how the next
/// one is written there.
pub struct Written {
    pub life: u32,
    pub write: Box<dyn Fn(u32) + Send + Sync>,
}

/// How many bytes of frames one queue's buffer holds at most. A limit that
/// is set, not measured: it is more than Linux lets one connection have on
/// its way at once.
pub const BUFFER_BYTES: u64 = 16 << 20;
/// How many frames one queue's buffer holds at most.
pub const BUFFER_FRAMES: usize = 8192;
/// The largest frame a card takes, with its header: no buffer takes a frame
/// when it has less room than this.
pub const LARGEST_FRAME: u64 = 12 + 65_535 + 14;

/// What a net got when it was registered at a gate: its number there, and
/// the lane of each of its transmit queues, by the queue's number.
pub struct Registered {
    pub instance: u64,
    pub lanes: Vec<Arc<Lane>>,
}

/// One transmit queue of a strict machine, as the gate sees it.
pub struct Lane {
    net: String,
    /// Which net of that name: the number that the gate gave the net when it
    /// was registered. A net that comes later under the same name has
    /// another, and the end of the one before ends nothing of it.
    instance: u64,
    queue: u16,
    owner: u64,
    /// The place of the next frame to leave: the first of the buffer, or
    /// where the next frame is taken when the buffer is empty.
    next: AtomicU64,
    /// The place up to which frames were taken off the ring.
    taken_to: AtomicU64,
    /// That, and the frames that waited in the ring at the last look.
    waiting_to: AtomicU64,
    lost: AtomicU64,
    looks: AtomicU64,
    skip: AtomicU64,
    began: AtomicU64,
    skipped: AtomicU64,
    /// The frames that were taken and have not left, in order.
    buffer: Mutex<VecDeque<Copied>>,
    buffered_bytes: AtomicU64,
    /// Copies that were thrown away when the gate was refused.
    thrown_away: AtomicU64,
    /// The gate's: the number of its last instant.
    instants: Arc<AtomicU64>,
    /// The gate's: the highest instant that an opening named. A copy may
    /// leave when its number is not above this.
    opened: Arc<AtomicU64>,
    /// Held while a copy is on its way out: who refuses the gate waits here,
    /// so that nothing leaves after the refusal is answered.
    leaving: Mutex<()>,
    /// How many threads serve this queue now: 1 from before its thread is
    /// made until that thread has ended, 0 otherwise.
    serving: std::sync::atomic::AtomicU32,
    /// For tests: called after each part of a frame is read.
    #[cfg(test)]
    after_a_part: Mutex<Option<Box<dyn FnMut() + Send>>>,
    /// For tests: called before the queue says that it waits for a word.
    #[cfg(test)]
    before_it_waits: Mutex<Option<Box<dyn FnMut() + Send>>>,
    refused: Arc<AtomicBool>,
    wake: EventFd,
}

/// A frame that the machine handed over and that has not left.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Copied {
    pub place: u64,
    /// The number of the instant whose state is the earliest that holds this
    /// frame as sent: it leaves on an opening for that number or a later one.
    pub instant: u64,
    /// Its bytes as the machine held them when it handed the frame over,
    /// read once and checked.
    pub frame: Vec<u8>,
}

/// One transmit queue at the gate, as a state of the machine holds it.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct Stood {
    /// Which of the net's transmit queues this is, counted from 0.
    pub queue: u16,
    /// The place up to which frames were taken off the ring when the state
    /// was taken: the state holds them as sent. Those of them that had not
    /// left are gone with their monitor, and no owner sends them again.
    pub next: u64,
    /// Frames below this place were made before the owner before.
    pub skip: u64,
    /// The place at which the owner of the state began.
    pub began: u64,
    /// The place up to which frames waited in the ring when the state was
    /// taken: those from `next` on are waiting entries of the state.
    pub end: u64,
}

/// The gate of one net, as a state of the machine holds it.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Kept {
    pub owner: u64,
    pub before: u64,
    /// The number of the gate's last instant when the state was taken: the
    /// gate that goes on from the state begins a life above it.
    pub instant: u64,
    pub queues: Vec<Stood>,
}

#[derive(Debug, PartialEq, Eq, thiserror::Error)]
pub enum NotTaken {
    #[error(
        "the state was saved under owner {saved}, above this gate's owner {gate}: a newer owner has the machine"
    )]
    NewerOwner { saved: u64, gate: u64 },
}

impl Kept {
    /// The state as `owner` goes on from it.
    ///
    /// The owner that saved it goes on as it was. Another one takes the
    /// machine over, and then the rule holds that keeps a frame without an
    /// identity of its own from leaving more than twice: a new owner sends
    /// again only what was made under the owner it took the machine from.
    /// What waits and is older than that was perhaps sent by that owner
    /// already, and no state says so: the new owner takes it from the ring
    /// and does not send it.
    ///
    /// An owner whose number is more than one above the state's did not take
    /// the machine from the owner that saved it: an owner in between may
    /// have had it, sent what waited, and ended before any state of its own
    /// was safe. Such an owner sends none of the waiting frames again.
    pub fn taken_by(self, owner: u64) -> Result<Self, NotTaken> {
        let direct = self.owner.checked_add(1) == Some(owner);
        match self.owner.cmp(&owner) {
            std::cmp::Ordering::Equal => Ok(self),
            std::cmp::Ordering::Greater => Err(NotTaken::NewerOwner {
                saved: self.owner,
                gate: owner,
            }),
            std::cmp::Ordering::Less => Ok(Self {
                owner,
                before: self.owner,
                instant: self.instant,
                queues: self
                    .queues
                    .into_iter()
                    .map(|queue| Stood {
                        queue: queue.queue,
                        next: queue.next,
                        skip: if direct { queue.began } else { queue.end },
                        began: queue.end,
                        end: queue.end,
                    })
                    .collect(),
            }),
        }
    }
}

/// Why a state taken now is not the machine of one instant, if a queue of
/// the gate is still served by a thread; none when every queue is quiet.
pub fn still_served(gate: &Gate) -> Option<String> {
    let served = gate.served();
    if served.is_empty() {
        return None;
    }
    let named: Vec<String> = served
        .iter()
        .map(|(net, queue)| format!("{net} queue {queue}"))
        .collect();
    Some(format!(
        "a transmit queue of a strict net is still served by its thread, and a state taken now would not be the machine of one instant: {}",
        named.join(", ")
    ))
}

/// A queue's thread, from before it is made until it has ended.
pub struct Served(Arc<Lane>);

impl Drop for Served {
    fn drop(&mut self) {
        self.0.serving.fetch_sub(1, Ordering::AcqRel);
    }
}

impl Lane {
    pub fn net(&self) -> &str {
        &self.net
    }

    /// A thread is about to serve this queue: until what this gives is let
    /// go of, the lane says so.
    pub fn serve(self: &Arc<Self>) -> Served {
        self.serving.fetch_add(1, Ordering::AcqRel);
        Served(Arc::clone(self))
    }

    /// Whether a thread serves this queue now: it may take a frame, mark it
    /// used and put its copy here at any moment.
    pub fn is_served(&self) -> bool {
        self.serving.load(Ordering::Acquire) != 0
    }

    /// A part of a frame was read from the machine's memory.
    pub fn read_a_part(&self) {
        #[cfg(test)]
        if let Some(hook) = self
            .after_a_part
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .as_mut()
        {
            hook();
        }
    }

    /// The queue has looked at its ring and is about to say that it waits
    /// for the machine's word.
    pub fn before_it_waits(&self) {
        #[cfg(test)]
        {
            // Taken out for the call: what a test does here may run the queue again.
            let hook = self
                .before_it_waits
                .lock()
                .unwrap_or_else(PoisonError::into_inner)
                .take();
            if let Some(mut hook) = hook {
                hook();
            }
        }
    }

    /// For tests: what is called once before the queue says that it waits.
    #[cfg(test)]
    pub fn once_before_it_waits(&self, hook: impl FnMut() + Send + 'static) {
        *self
            .before_it_waits
            .lock()
            .unwrap_or_else(PoisonError::into_inner) = Some(Box::new(hook));
    }

    /// For tests: what is called after each part of a frame is read.
    #[cfg(test)]
    pub fn after_a_part(&self, hook: impl FnMut() + Send + 'static) {
        *self
            .after_a_part
            .lock()
            .unwrap_or_else(PoisonError::into_inner) = Some(Box::new(hook));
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

    /// The place up to which frames were taken off the ring: the place of
    /// the next frame to be taken.
    pub fn taken_to(&self) -> u64 {
        self.taken_to.load(Ordering::Acquire)
    }

    /// The place up to which frames wait: those taken, and those that were
    /// in the ring at the last look.
    pub fn waiting_to(&self) -> u64 {
        self.waiting_to.load(Ordering::Acquire)
    }

    /// Frames below this place may leave: the first copy whose number no
    /// opening has named, or where the next frame is taken.
    pub fn open_to(&self) -> u64 {
        self.reached_by(self.opened.load(Ordering::Acquire))
    }

    /// The bytes of the frames that were taken and have not left.
    pub fn buffered_bytes(&self) -> u64 {
        self.buffered_bytes.load(Ordering::Acquire)
    }

    /// Copies that were thrown away because the gate was refused.
    pub fn thrown_away(&self) -> u64 {
        self.thrown_away.load(Ordering::Acquire)
    }

    /// The number a frame gets that is taken now: that of the next instant.
    /// To be read BEFORE the frame is taken from the ring (see the head of
    /// this file). None while no frame may be taken: the gate has no life,
    /// or the instants of its life are used up.
    pub fn number(&self) -> Option<u64> {
        let last = self.instants.load(Ordering::Acquire);
        (last != 0 && last & LAST_COUNT != LAST_COUNT).then(|| last + 1)
    }

    /// Whether the buffer takes one more frame, however large.
    pub fn has_room(&self) -> bool {
        let buffer = self.buffer.lock().unwrap_or_else(PoisonError::into_inner);
        buffer.len() < BUFFER_FRAMES && self.buffered_bytes() + LARGEST_FRAME <= BUFFER_BYTES
    }

    fn settle(&self, buffer: &VecDeque<Copied>) {
        let next = buffer
            .front()
            .map_or_else(|| self.taken_to(), |copy| copy.place);
        self.next.store(next, Ordering::Release);
        self.waiting_to.fetch_max(self.taken_to(), Ordering::AcqRel);
    }

    /// A frame was taken off the ring and marked used: its copy waits here
    /// under `number`, at the next place. A frame that is not sent again
    /// (made before the owner before, see [`Kept::taken_by`]) has its place
    /// and no copy.
    pub fn take(&self, number: u64, frame: Vec<u8>) {
        let mut buffer = self.buffer.lock().unwrap_or_else(PoisonError::into_inner);
        let place = self.taken_to.fetch_add(1, Ordering::AcqRel);
        if self.refused.load(Ordering::Acquire) {
            // Asked under the lock under which a refusal empties the buffer: a frame that was on its way
            // into it when the gate was refused is thrown away like those that waited, and counted.
            self.thrown_away.fetch_add(1, Ordering::AcqRel);
        } else if place >= self.skip.load(Ordering::Acquire) {
            self.buffered_bytes
                .fetch_add(frame.len() as u64, Ordering::AcqRel);
            buffer.push_back(Copied {
                place,
                instant: number,
                frame,
            });
        } else {
            self.skipped.fetch_add(1, Ordering::AcqRel);
        }
        self.settle(&buffer);
    }

    /// Lets the next copy leave by `send`, if an opening has named its
    /// number or a later one. Whether there was one. A copy is not changed
    /// after it was taken, and whether it may leave is one comparison of two
    /// numbers under the buffer's lock: no opening can so reach a copy of an
    /// instant that it did not name.
    pub fn leave(&self, send: impl FnOnce(&Copied) -> std::io::Result<()>) -> bool {
        let _leaving = self.leaving.lock().unwrap_or_else(PoisonError::into_inner);
        if self.refused.load(Ordering::Acquire) {
            return false;
        }
        let copy = {
            let mut buffer = self.buffer.lock().unwrap_or_else(PoisonError::into_inner);
            let opened = self.opened.load(Ordering::Acquire);
            let reached = buffer.front().is_some_and(|copy| copy.instant <= opened);
            let Some(copy) = (if reached { buffer.pop_front() } else { None }) else {
                return false;
            };
            self.buffered_bytes
                .fetch_sub(copy.frame.len() as u64, Ordering::AcqRel);
            self.settle(&buffer);
            copy
        };
        if send(&copy).is_err() {
            self.lost.fetch_add(1, Ordering::AcqRel);
        }
        true
    }

    /// The place up to which an opening that names `instant` reaches: the
    /// first copy with a later number, and no frame that is not taken yet.
    fn reached_by(&self, instant: u64) -> u64 {
        let buffer = self.buffer.lock().unwrap_or_else(PoisonError::into_inner);
        let later = buffer.iter().find(|copy| copy.instant > instant);
        later.map_or_else(|| self.taken_to(), |copy| copy.place)
    }

    /// Throws the copies away: the gate is refused, and nothing leaves. It
    /// comes back only when a copy that was on its way out has left.
    fn throw_away(&self) {
        let _leaving = self.leaving.lock().unwrap_or_else(PoisonError::into_inner);
        let mut buffer = self.buffer.lock().unwrap_or_else(PoisonError::into_inner);
        self.thrown_away
            .fetch_add(buffer.len() as u64, Ordering::AcqRel);
        buffer.clear();
        self.buffered_bytes.store(0, Ordering::Release);
        self.settle(&buffer);
    }

    /// The machine set the ring up again, or took it down: what waited in it
    /// is gone. The copies stay: they were handed over before, and leave
    /// when their instant is agreed.
    pub fn ring_gone(&self) {
        self.waiting_to.store(self.taken_to(), Ordering::Release);
    }

    pub fn lost(&self) -> u64 {
        self.lost.load(Ordering::Acquire)
    }

    /// Told by the queue's thread at each look at the ring: `waiting` frames
    /// wait there now, behind those that were taken.
    pub fn seen(&self, waiting: u16) {
        // No place is beyond the last one: frames that would get one are never taken, and a state that
        // said that they wait could not be gone on from.
        let end = (self.taken_to() + u64::from(waiting)).min(PLACES - 1);
        self.waiting_to.store(end, Ordering::Release);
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

    /// The frames before `place` were taken off the ring by a monitor before
    /// this one, which wrote that down and no more: this queue goes on at
    /// `place` if it stands before it. Only for a queue whose buffer is
    /// empty, as it is before its first frame.
    pub fn not_before(&self, place: u64) {
        let buffer = self.buffer.lock().unwrap_or_else(PoisonError::into_inner);
        self.taken_to.fetch_max(place, Ordering::AcqRel);
        self.settle(&buffer);
    }

    pub fn skipped(&self) -> u64 {
        self.skipped.load(Ordering::Acquire)
    }

    pub fn began(&self) -> u64 {
        self.began.load(Ordering::Acquire)
    }

    fn stood(&self) -> Stood {
        Stood {
            queue: self.queue,
            next: self.taken_to(),
            skip: self.skip.load(Ordering::Acquire),
            began: self.began(),
            end: self.waiting_to().max(self.taken_to()),
        }
    }

    /// Goes on from a state: with an empty buffer, at the place up to which
    /// the state's frames were taken. What waits in the ring of the state is
    /// taken when the queue starts, and leaves with this gate's own instants.
    fn go_on_from(&self, stood: Stood) {
        let mut buffer = self.buffer.lock().unwrap_or_else(PoisonError::into_inner);
        buffer.clear();
        self.buffered_bytes.store(0, Ordering::Release);
        self.skip.store(stood.skip, Ordering::Release);
        self.began.store(stood.began, Ordering::Release);
        self.taken_to.store(stood.next, Ordering::Release);
        self.next.store(stood.next, Ordering::Release);
        self.waiting_to.store(stood.end, Ordering::Release);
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
    #[error(
        "owner {seen} was seen, above this gate's owner {has}: the gate is refused from now on"
    )]
    NewerOwner { has: u64, seen: u64 },
    #[error("the gate is refused and stays so: {0}")]
    Refused(String),
    #[error("the gate has no life and opens for no word: {0}")]
    NoLife(NoLife),
    #[error(
        "the instant {instant} is none of this gate's life {life}: a word for an instant of another monitor, or for none, opens nothing"
    )]
    OtherLife { instant: u64, life: u32 },
    #[error("the instant {instant} has not begun: the gate's last one is {last}")]
    NotBegun { instant: u64, last: u64 },
    #[error(
        "the word is for the machine {asked:?}, and this gate is that of {has:?}: a word for another machine, or for none, changes nothing here"
    )]
    OtherMachine { has: String, asked: String },
}

/// The calls into a strict machine that stay open; every other one is
/// refused, because its answer would carry bytes of the machine's programs
/// out before a save holds them (a program run inside it, its console). These
/// two are answered by virtax's own first program in the machine, to the
/// worker of the same server, about the machine's start and its end.
pub const CALLS: [&str; 2] = ["/virtax.init.Init/Begin", "/virtax.init.Init/Stop"];

/// What an order without an owner number is told that would let a machine
/// run that stands still for a save.
pub const STANDS_STILL: &str = "the machine stands still for a save: only its owner lets it go on, with its owner number (Gate.GoOn)";

/// What an order is told that would set a machine going whose gate is
/// refused.
pub const GATE_REFUSED: &str = "the machine's gate is refused: the machine stays as it stood";

/// A block that the vmm serves from a file of the server, and writes the
/// moment the machine writes it.
pub const FILE_BLOCK: &str = "a block that is a file of the server";

/// What `Vmm.Save` is told for a strict machine: the state it answers is for
/// a move that is planned, and the frames that the monitor holds would not
/// leave before the machine is given away.
pub const PLANNED_MOVE_OF_A_STRICT_MACHINE: &str = "the machine is strict, and its monitor holds frames of which the machine was told that they are sent: a move that is planned would lose them, and is refused until they can be sent first. Its saver takes its states with Gate.Still";

/// Why a strict machine does not take a call, a console or a file.
pub fn not_for_a_strict_machine(what: &str) -> String {
    format!(
        "the machine is strict, and {what} is a way out of it that its gate does not hold: refused"
    )
}

/// The name of the setting by which a monitor is told, where its worker
/// cannot tell it yet, that each machine it gets is strict.
///
/// TO BE REMOVED when the worker passes a machine's recovery mode itself and
/// calls `Gate.Close`: `docs/LIMITS.md` names this setting until then.
pub const STRICT_OWNER: &str = "VIRTAX_STRICT_OWNER";

/// The owner number in the setting [`STRICT_OWNER`], and whether the setting
/// says that the number is new (`<number>:new`): never used for the machine
/// before. The setting says so again at every start, so its word is taken
/// only when the number is above the last one written down for the machine
/// ([`given`]). Anything else is refused by name: a setting written wrong
/// stops the monitor, it never leaves it running a machine without a gate.
pub fn owner_from(value: &std::ffi::OsStr) -> Result<(u64, bool), String> {
    let words = value
        .to_str()
        .map(|value| match value.strip_suffix(":new") {
            Some(number) => (number, true),
            None => (value, false),
        });
    match words.map(|(number, new)| (number.parse::<u64>(), new)) {
        Some((Ok(owner), new)) if owner > 0 => Ok((owner, new)),
        _ => Err(format!(
            "{STRICT_OWNER} is {value:?}: it has to be an owner number above 0, or such a number and \":new\""
        )),
    }
}

#[derive(Debug, thiserror::Error)]
pub enum GoOn {
    #[error(transparent)]
    NotTaken(#[from] NotTaken),
    #[error("the state names the transmit queue {queue}, and the net has {pairs}")]
    Beyond { queue: u16, pairs: u16 },
    #[error("the state names the transmit queue {0} twice")]
    Doubled(u16),
    #[error("the state says nothing of the transmit queue {0}")]
    Missing(u16),
    #[error(
        "the state gives the transmit queue {queue} the place {place}, and a place has 48 bits"
    )]
    TooFar { queue: u16, place: u64 },
    #[error("a transmit queue cannot be watched: {0}")]
    NoLane(std::io::Error),
}

/// The gate of one machine. Closed when it is made.
pub struct Gate {
    owner: u64,
    before: AtomicU64,
    lanes: Mutex<Vec<Arc<Lane>>>,
    /// How many nets were registered here: the last instance number given.
    registered: AtomicU64,
    /// The number of the last instant: the gate's life and a count. 0 while
    /// the gate has no life.
    instants: Arc<AtomicU64>,
    /// What was opened, with the key that it was opened under.
    opened: Opened,
    /// The machine that this monitor was given; empty before it has one.
    machine: Mutex<String>,
    /// What is written down of the gate's life in kept memory, if the
    /// machine is kept, and how the next life is written there.
    written: Mutex<Option<Written>>,
    /// The life of the state that the machine goes on from; 0 without one.
    from_state: std::sync::atomic::AtomicU32,
    /// The highest life that this gate has had.
    lived: std::sync::atomic::AtomicU32,
    /// Why the gate has no life, while it has none.
    lifeless: Mutex<Option<NoLife>>,
    /// Whether who gave out the owner number said that it was never used
    /// for this machine before.
    new_owner: AtomicBool,
    /// The last number that was written down as given out, when the owner
    /// number was said to be new and is not above it; 0 otherwise.
    not_above: AtomicU64,
    /// How many machines this gate was given.
    machines: AtomicU64,
    /// The instant for which the machine stands now, 0 while it does not.
    stands: AtomicU64,
    /// The highest owner number that a word to this gate came under, or that
    /// a refusal named: its own to begin with.
    seen: AtomicU64,
    refused: Arc<AtomicBool>,
    why: Mutex<Why>,
}

/// Why nothing leaves, in words. The two are kept apart: a gate that waits
/// leaves the machine running, and its full queue brakes it; a refused gate
/// never opens again, and its machine is paused at once and kept whole.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Why {
    /// Why no save is agreed yet, as the saver last said; empty when it said nothing.
    pub waiting: String,
    /// Why the gate is refused; none while it is not.
    pub refused: Option<String>,
}

impl Gate {
    /// A gate without a life: it has one from [`Gate::begin_life`] on.
    pub fn closed(owner: u64) -> Arc<Self> {
        Arc::new(Self {
            owner,
            before: AtomicU64::new(0),
            lanes: Mutex::default(),
            registered: AtomicU64::new(0),
            instants: Arc::default(),
            opened: Opened::default(),
            machine: Mutex::default(),
            written: Mutex::default(),
            from_state: std::sync::atomic::AtomicU32::new(0),
            lived: std::sync::atomic::AtomicU32::new(0),
            lifeless: Mutex::new(Some(NoLife::NothingWritten)),
            new_owner: AtomicBool::new(false),
            not_above: AtomicU64::new(0),
            machines: AtomicU64::new(0),
            stands: AtomicU64::new(0),
            seen: AtomicU64::new(owner),
            refused: Arc::default(),
            why: Mutex::default(),
        })
    }

    /// For tests: a gate in its first life, as that of a machine in whose
    /// kept memory no life was written yet.
    #[cfg(test)]
    pub fn alive(owner: u64) -> Arc<Self> {
        let gate = Self::closed(owner);
        gate.given_a_machine("m");
        gate.owner_is_new();
        gate.before_a_machine(Some(Written {
            life: 0,
            write: Box::new(|_| {}),
        }));
        gate.begin_life().expect("a first life");
        gate
    }

    /// For tests: a gate in the life `life`, whose last instant has the
    /// count `count`.
    #[cfg(test)]
    pub fn in_life(owner: u64, life: u32, count: u64) -> Arc<Self> {
        let gate = Self::alive(owner);
        gate.lived.store(life, Ordering::Release);
        gate.instants
            .store(u64::from(life) << COUNT_BITS | count, Ordering::Release);
        gate.opened.begin(gate.key());
        gate
    }

    /// Who gave out this gate's owner number says that the number is new: it
    /// was never used for this machine before, and it was written down
    /// before this is said ([`given`]). Only on that word can a gate of whose
    /// machine nothing is written down have a life.
    pub fn owner_is_new(&self) {
        self.new_owner.store(true, Ordering::Release);
        self.not_above.store(0, Ordering::Release);
        let mut lifeless = self.lifeless.lock().unwrap_or_else(PoisonError::into_inner);
        if lifeless.is_some() {
            *lifeless = Some(NoLife::NotYet);
        }
    }

    /// The owner number was said to be new and is not: `last` is written
    /// down as given out for the machine before, and is not below it.
    pub fn owner_is_not_new(&self, last: u64) {
        self.new_owner.store(false, Ordering::Release);
        self.not_above.store(last, Ordering::Release);
        let mut lifeless = self.lifeless.lock().unwrap_or_else(PoisonError::into_inner);
        if lifeless.is_some() {
            *lifeless = Some(self.nothing_known());
        }
    }

    /// The monitor is given a machine. What the gate knew of the machine
    /// before is not known of this one: the lives it had, and that its owner
    /// number was new. For a second machine the giver has to say so again.
    pub fn given_a_machine(&self, machine: &str) {
        if self.machines.fetch_add(1, Ordering::AcqRel) > 0 {
            self.new_owner.store(false, Ordering::Release);
        }
        machine.clone_into(&mut self.machine.lock().unwrap_or_else(PoisonError::into_inner));
        // The life that the gate has is that of the machine before, which is gone, and so is its key:
        // what was opened for that machine is opened for no other.
        self.instants.store(0, Ordering::Release);
        self.opened.begin(None);
        self.lived.store(0, Ordering::Release);
        self.not_above.store(0, Ordering::Release);
        *self.lifeless.lock().unwrap_or_else(PoisonError::into_inner) = Some(self.nothing_known());
    }

    /// The machine that this gate is the gate of; empty before the monitor
    /// has one.
    pub fn machine(&self) -> String {
        self.machine
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .clone()
    }

    /// The gate's key now: its machine, its owner number and its life. None
    /// while it has no machine or no life.
    pub fn key(&self) -> Option<Key> {
        let (machine, life) = (self.machine(), self.life());
        (!machine.is_empty() && life != 0).then_some(Key {
            machine,
            owner: self.owner,
            life,
        })
    }

    /// Whether a word that names `machine` is for this gate's machine. A word
    /// for another one, or one that names none, changes nothing here, whatever
    /// owner number it carries: it is asked before the owner number is.
    pub fn is_for(&self, machine: &str) -> Result<(), Unopened> {
        let has = self.machine();
        if machine.is_empty() || machine != has {
            return Err(Unopened::OtherMachine {
                has,
                asked: machine.to_owned(),
            });
        }
        Ok(())
    }

    /// Why a gate of which no life is known has none.
    fn nothing_known(&self) -> NoLife {
        match self.not_above.load(Ordering::Acquire) {
            0 if self.new_owner.load(Ordering::Acquire) => NoLife::NotYet,
            0 => NoLife::NothingWritten,
            last => NoLife::NotNew {
                owner: self.owner,
                last,
            },
        }
    }

    /// For tests: an opening under the gate's own machine.
    #[cfg(test)]
    pub fn open_own(&self, owner: u64, instant: u64) -> Result<(), Unopened> {
        self.open(&self.machine(), owner, instant)
    }

    /// The life of this gate: the upper bits of each of its instants. 0
    /// while it has none.
    pub fn life(&self) -> u32 {
        life_of(self.instant())
    }

    /// Why the gate has no life, in words; none while it has one.
    pub fn no_life(&self) -> Option<NoLife> {
        self.lifeless
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .clone()
    }

    /// A machine is about to be built behind this gate, anew or from a
    /// state. The gate has no life from here until [`Gate::begin_life`], so
    /// that no frame is taken before every word of an earlier life is known;
    /// the queues of the machine before, and their copies, end here. `written`
    /// is what the machine's kept memory says of the gate's life, if the
    /// machine is kept.
    pub fn before_a_machine(&self, written: Option<Written>) {
        self.lived.fetch_max(self.life(), Ordering::AcqRel);
        self.instants.store(0, Ordering::Release);
        self.opened.begin(None);
        self.from_state.store(0, Ordering::Release);
        *self.written.lock().unwrap_or_else(PoisonError::into_inner) = written;
        *self.lifeless.lock().unwrap_or_else(PoisonError::into_inner) = Some(self.nothing_known());
        let ended = std::mem::take(&mut *self.lanes.lock().unwrap_or_else(PoisonError::into_inner));
        for lane in ended {
            lane.throw_away();
        }
    }

    /// The machine goes on from a state that was taken at `instant`.
    fn came_from(&self, instant: u64) {
        self.from_state
            .fetch_max(life_of(instant), Ordering::AcqRel);
    }

    /// Begins the gate's life: one above the highest life that is written
    /// down, in the machine's kept memory and in the state it goes on from,
    /// and above every life that this gate had. The new life is written into
    /// kept memory before this returns, and so before a frame is taken: a
    /// gate without a life takes none. To be called when both are known,
    /// after the machine is built and its state restored.
    ///
    /// With nothing known, under an owner number that is not said to be new,
    /// and at the last life, the gate has no life.
    pub fn begin_life(&self) -> Result<u32, NoLife> {
        let mut written = self.written.lock().unwrap_or_else(PoisonError::into_inner);
        // The highest life that is known: what kept memory says, what the state says, and what this gate
        // had itself. 0 is no life: kept memory that is fresh says 0 also for a machine whose gate had
        // lives before, under the same owner number. Only a number that is said to be new begins at 1.
        let kept = written.as_ref().map_or(0, |kept| kept.life);
        let highest = kept
            .max(self.from_state.load(Ordering::Acquire))
            .max(self.lived.load(Ordering::Acquire));
        let began = if highest == 0 && !self.new_owner.load(Ordering::Acquire) {
            Err(self.nothing_known())
        } else {
            match highest.checked_add(1).filter(|life| *life < LIVES) {
                None => Err(NoLife::LastLife(highest)),
                Some(life) => Ok(life),
            }
        };
        let mut lifeless = self.lifeless.lock().unwrap_or_else(PoisonError::into_inner);
        match &began {
            Ok(life) => {
                if let Some(kept) = written.as_mut() {
                    (kept.write)(*life);
                    kept.life = *life;
                }
                self.lived.store(*life, Ordering::Release);
                self.instants
                    .store(u64::from(*life) << COUNT_BITS, Ordering::Release);
                *lifeless = None;
                // The key of this life: nothing is opened under it yet.
                self.opened.begin(self.key());
            }
            Err(why) => {
                self.instants.store(0, Ordering::Release);
                *lifeless = Some(why.clone());
            }
        }
        drop(lifeless);
        drop(written);
        // A queue's thread that found no life takes what waits now.
        for lane in self.lanes() {
            let _ = lane.wake.write(1);
        }
        began
    }

    /// The transmit queues of one net end: the net is unplugged, or its
    /// machine is over. Their copies go with them. The net is named by the
    /// number that it was registered under ([`Gate::register`]), not by its
    /// name: a net of the same name that was registered later has queues of
    /// its own, and the end of this one, however late it comes, ends none of
    /// them.
    pub fn retire(&self, instance: u64) {
        let mut lanes = self.lanes.lock().unwrap_or_else(PoisonError::into_inner);
        let (ended, stay): (Vec<_>, Vec<_>) =
            lanes.drain(..).partition(|lane| lane.instance == instance);
        *lanes = stay;
        drop(lanes);
        // Emptied, so that whoever still holds one of them sends nothing of it.
        for lane in ended {
            lane.throw_away();
        }
    }

    /// A net with `queues` transmit queues comes to the gate: it gets a
    /// number of its own and a lane for each queue, which it keeps for as
    /// long as it is there. The lanes of a net of the same name that came
    /// before are over with this, and so are their copies: a machine has one
    /// net of a name, so that one is unplugged or its machine is gone, also
    /// when its own end has not been said yet.
    pub fn register(&self, net: &str, queues: u16) -> std::io::Result<Registered> {
        let mut lanes = self.lanes.lock().unwrap_or_else(PoisonError::into_inner);
        let instance = self.registered.fetch_add(1, Ordering::AcqRel) + 1;
        let new = (0..queues)
            .map(|queue| self.a_lane(net, instance, queue))
            .collect::<std::io::Result<Vec<_>>>()?;
        let (before, stay): (Vec<_>, Vec<_>) = lanes.drain(..).partition(|lane| lane.net == net);
        *lanes = stay;
        lanes.extend(new.iter().cloned());
        drop(lanes);
        for lane in before {
            lane.throw_away();
        }
        Ok(Registered {
            instance,
            lanes: new,
        })
    }

    /// The queues that a thread serves now, each by its net and its number.
    /// A state is the machine of one instant only while this is empty: a
    /// thread that runs can take a frame, mark it used in the machine's
    /// memory and give it a number after the state was read.
    pub fn served(&self) -> Vec<(String, u16)> {
        let lanes = self.lanes();
        let served = lanes.iter().filter(|lane| lane.is_served());
        served
            .map(|lane| (lane.net().to_owned(), lane.queue()))
            .collect()
    }

    /// The machine stands from now on for a new instant: its number. The
    /// copies that its queues took before carry this number or a lower one.
    /// A gate without a life begins none, and neither does one at the last
    /// count of its life.
    pub fn begin_instant(&self) -> Result<u64, NoInstant> {
        let begun = self
            .instants
            .try_update(Ordering::AcqRel, Ordering::Acquire, |last| {
                (last != 0 && last & LAST_COUNT != LAST_COUNT).then(|| last + 1)
            });
        match begun {
            Ok(last) => {
                self.stands.store(last + 1, Ordering::Release);
                Ok(last + 1)
            }
            Err(0) => Err(self.no_life().unwrap_or(NoLife::NothingWritten).into()),
            Err(last) => Err(NoInstant::UsedUp {
                life: life_of(last),
            }),
        }
    }

    /// Whether an instant can begin now, or why not.
    pub fn can_begin_an_instant(&self) -> Result<(), NoInstant> {
        match self.instant() {
            0 => Err(self.no_life().unwrap_or(NoLife::NothingWritten).into()),
            last if last & LAST_COUNT == LAST_COUNT => Err(NoInstant::UsedUp {
                life: life_of(last),
            }),
            _ => Ok(()),
        }
    }

    /// Ends the instant `instant`. False when the machine does not stand
    /// for that one: a number ends its instant once, and no other.
    pub fn end_instant(&self, instant: u64) -> bool {
        instant != 0
            && self
                .stands
                .compare_exchange(instant, 0, Ordering::AcqRel, Ordering::Acquire)
                .is_ok()
    }

    /// Ends whatever instant the machine stands for: for whoever makes the
    /// machine run without an instant's number, as its start does.
    pub fn end_any_instant(&self) {
        self.stands.store(0, Ordering::Release);
    }

    /// The number of the instant for which the machine stands now.
    pub fn stands(&self) -> Option<u64> {
        Some(self.stands.load(Ordering::Acquire)).filter(|instant| *instant != 0)
    }

    /// The number of the last instant.
    pub fn instant(&self) -> u64 {
        self.instants.load(Ordering::Acquire)
    }

    pub fn why(&self) -> Why {
        self.why
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .clone()
    }

    /// The saver's word why nothing is agreed yet: only words, the gate
    /// stays as it is.
    pub fn wait(&self, owner: u64, why: &str) -> Result<(), Unopened> {
        // As every word: a refused gate takes none, and a higher number refuses it.
        self.word_of(owner)?;
        why.clone_into(
            &mut self
                .why
                .lock()
                .unwrap_or_else(PoisonError::into_inner)
                .waiting,
        );
        Ok(())
    }

    /// Refuses the gate for good: nothing leaves through it any more, and no
    /// order opens it. Asked by whoever saw owner `seen`, the gate's own
    /// number or a higher one; a lower number refuses nothing.
    pub fn refuse(&self, seen: u64, why: &str) -> Result<(), Unopened> {
        if seen < self.owner {
            return Err(Unopened::NotTheOwner {
                has: self.owner,
                asked: seen,
            });
        }
        self.seen.fetch_max(seen, Ordering::AcqRel);
        self.refused.store(true, Ordering::Release);
        // What waited to leave is thrown away: no save of it will be agreed by this owner.
        for lane in self.lanes() {
            lane.throw_away();
        }
        let mut said = self.why.lock().unwrap_or_else(PoisonError::into_inner);
        if said.refused.is_none() {
            // A refusal without a reason is a refusal: it must not read as none anywhere.
            let why = if why.is_empty() {
                "no reason was given"
            } else {
                why
            };
            said.refused = Some(why.to_owned());
        }
        Ok(())
    }

    pub fn refused(&self) -> bool {
        self.refused.load(Ordering::Acquire)
    }

    /// Whether a word that comes under the owner number `owner` is this
    /// gate's owner's. A refused gate takes no word. A word under a higher
    /// number says that a newer owner has the machine: it refuses the gate.
    /// A word under a lower number is an old one that arrives late.
    pub fn word_of(&self, owner: u64) -> Result<(), Unopened> {
        // Kept also of a word that a refused gate does not take: who closes a gate after this one has to
        // be above every number that was seen here.
        self.seen.fetch_max(owner, Ordering::AcqRel);
        if let Some(why) = self.why().refused {
            return Err(Unopened::Refused(why));
        }
        if owner > self.owner {
            let _ = self.refuse(owner, &format!("owner {owner} was seen"));
            return Err(Unopened::NewerOwner {
                has: self.owner,
                seen: owner,
            });
        }
        if owner != self.owner {
            return Err(Unopened::NotTheOwner {
                has: self.owner,
                asked: owner,
            });
        }
        Ok(())
    }

    pub fn owner(&self) -> u64 {
        self.owner
    }

    /// The highest owner number seen at this gate. A gate that is refused
    /// is followed only by one of an owner above it.
    pub fn highest_seen(&self) -> u64 {
        self.seen.load(Ordering::Acquire)
    }

    /// The owner this one took the machine from; 0 when there was none.
    pub fn before(&self) -> u64 {
        self.before.load(Ordering::Acquire)
    }

    /// How the transmit queues of `net` stand, for a state of the machine.
    /// Asked when the queues' threads have ended, as around a save: then the
    /// places are those of that instant.
    pub fn kept(&self, net: &str) -> Kept {
        let mut lanes: Vec<Arc<Lane>> = self
            .lanes()
            .into_iter()
            .filter(|lane| lane.net == net)
            .collect();
        lanes.sort_by_key(|lane| lane.queue);
        Kept {
            owner: self.owner,
            before: self.before(),
            instant: self.instant(),
            queues: lanes.iter().map(|lane| lane.stood()).collect(),
        }
    }

    /// Goes on from a state of the machine with the net `net`, which has
    /// `pairs` transmit queues: as its own owner, or as the one that takes
    /// the machine over ([`Kept::taken_by`]). A state of a newer owner is
    /// refused, and so is one that does not say how each of the queues
    /// stood, once: a queue the state is silent about would be opened or
    /// skipped by another queue's places.
    pub fn go_on_from(&self, net: &str, pairs: u16, kept: Kept) -> Result<(), GoOn> {
        let kept = kept.taken_by(self.owner)?;
        let mut named = vec![false; usize::from(pairs)];
        for stood in &kept.queues {
            match named.get_mut(usize::from(stood.queue)) {
                None => {
                    return Err(GoOn::Beyond {
                        queue: stood.queue,
                        pairs,
                    });
                }
                Some(true) => return Err(GoOn::Doubled(stood.queue)),
                Some(named) => *named = true,
            }
        }
        if let Some(missing) = named.iter().position(|named| !named) {
            return Err(GoOn::Missing(u16::try_from(missing).unwrap_or(u16::MAX)));
        }
        for stood in &kept.queues {
            let places = [stood.next, stood.skip, stood.began, stood.end];
            if let Some(place) = places.into_iter().find(|place| *place >= PLACES) {
                return Err(GoOn::TooFar {
                    queue: stood.queue,
                    place,
                });
            }
        }
        self.before.store(kept.before, Ordering::Release);
        // The life of this gate begins above that of the gate that the state came from
        // ([`Gate::begin_life`]): no word for an instant of that gate names one of this gate's.
        self.came_from(kept.instant);
        for stood in kept.queues {
            self.lane(net, stood.queue)
                .map_err(GoOn::NoLane)?
                .go_on_from(stood);
        }
        Ok(())
    }

    /// The lane of one transmit queue of the net that has the name `net`
    /// now. It is kept, so that its places go on when the queue is stopped
    /// and started again around a pause. A net keeps the lanes that it got
    /// when it was registered and does not ask by name; this is for a state
    /// that names a net, and for tests, and makes the lane when the name has
    /// none.
    pub fn lane(&self, net: &str, queue: u16) -> std::io::Result<Arc<Lane>> {
        let mut lanes = self.lanes.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some(lane) = lanes
            .iter()
            .find(|lane| lane.net == net && lane.queue == queue)
        {
            return Ok(lane.clone());
        }
        let instance = match lanes.iter().find(|lane| lane.net == net) {
            Some(lane) => lane.instance,
            None => self.registered.fetch_add(1, Ordering::AcqRel) + 1,
        };
        let lane = self.a_lane(net, instance, queue)?;
        lanes.push(lane.clone());
        Ok(lane)
    }

    fn a_lane(&self, net: &str, instance: u64, queue: u16) -> std::io::Result<Arc<Lane>> {
        Ok(Arc::new(Lane {
            net: net.to_owned(),
            instance,
            queue,
            owner: self.owner,
            next: AtomicU64::new(0),
            taken_to: AtomicU64::new(0),
            waiting_to: AtomicU64::new(0),
            lost: AtomicU64::new(0),
            looks: AtomicU64::new(0),
            skip: AtomicU64::new(0),
            began: AtomicU64::new(0),
            skipped: AtomicU64::new(0),
            buffer: Mutex::default(),
            buffered_bytes: AtomicU64::new(0),
            thrown_away: AtomicU64::new(0),
            instants: self.instants.clone(),
            opened: self.opened.upto.clone(),
            leaving: Mutex::default(),
            serving: std::sync::atomic::AtomicU32::new(0),
            #[cfg(test)]
            after_a_part: Mutex::default(),
            #[cfg(test)]
            before_it_waits: Mutex::default(),
            refused: self.refused.clone(),
            wake: EventFd::new(EFD_NONBLOCK)?,
        }))
    }

    pub fn lanes(&self) -> Vec<Arc<Lane>> {
        self.lanes
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .clone()
    }

    /// Lets the copies leave that carry the number `instant` or an older
    /// one, in every queue: the save of that instant is agreed. An opening
    /// is never taken back under its key. It reaches no copy with a later
    /// number, and no frame that is not taken off its ring.
    ///
    /// The word names the machine, the owner number and, in its instant, the
    /// life: the whole key. It is taken only under the key that the gate has
    /// now, and what it opens is kept with that key.
    pub fn open(&self, machine: &str, owner: u64, instant: u64) -> Result<(), Unopened> {
        self.is_for(machine)?;
        self.word_of(owner)?;
        let last = self.instant();
        if last == 0 {
            let why = self.no_life().unwrap_or(NoLife::NothingWritten);
            return Err(Unopened::NoLife(why));
        }
        // A word for an instant of another life is a word of the monitor before, or of none: 0 is of no
        // life, since a gate that has one has a life above 0. It is the owner's own word, so the gate is
        // not refused by it; it opens nothing.
        if life_of(instant) != life_of(last) {
            return Err(Unopened::OtherLife {
                instant,
                life: life_of(last),
            });
        }
        if instant > last {
            return Err(Unopened::NotBegun { instant, last });
        }
        let asked = Key {
            machine: machine.to_owned(),
            owner,
            life: life_of(instant),
        };
        if let Err(has) = self.opened.agree(&asked, instant) {
            // The gate's key changed between the questions above and this one: the machine was built
            // anew, or the monitor was given another.
            return Err(match has {
                Some(has) if has.machine != asked.machine => Unopened::OtherMachine {
                    has: has.machine,
                    asked: asked.machine,
                },
                Some(has) => Unopened::OtherLife {
                    instant,
                    life: has.life,
                },
                None => Unopened::NoLife(self.no_life().unwrap_or(NoLife::NotYet)),
            });
        }
        for lane in self.lanes() {
            let _ = lane.wake.write(1);
        }
        self.why
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .waiting
            .clear();
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The machine hands `frames` frames to its card, which are taken off the ring, and then stands for an
    /// instant, which ends. The instant's number.
    fn hands(gate: &Gate, lane: &Lane, frames: usize) -> u64 {
        for _ in 0..frames {
            lane.take(lane.number().expect("a number"), vec![0; 60]);
        }
        let instant = gate.begin_instant().expect("an instant");
        assert!(gate.end_instant(instant));
        instant
    }

    /// Lets every copy leave that an opening reaches: their places.
    fn leaves(lane: &Lane) -> Vec<u64> {
        let mut places = Vec::new();
        while lane.leave(|copy| {
            places.push(copy.place);
            Ok(())
        }) {}
        places
    }

    #[test]
    fn a_gate_is_closed_when_it_is_made_and_opens_only_to_the_instant_named_by_its_owner() {
        let gate = Gate::alive(7);
        let lane = gate.lane("eth0", 0).expect("a lane");
        let first = hands(&gate, &lane, 3);
        assert_eq!(
            (lane.next(), lane.taken_to(), lane.open_to()),
            (0, 3, 0),
            "three copies wait"
        );
        assert_eq!(leaves(&lane), [0u64; 0], "a new gate lets nothing leave");
        assert_eq!(
            gate.open_own(6, first),
            Err(Unopened::NotTheOwner { has: 7, asked: 6 })
        );
        assert_eq!(leaves(&lane), [0u64; 0], "an older owner opens nothing");
        // Two more frames are handed over after the instant: they carry the next number.
        lane.take(lane.number().expect("a number"), vec![0; 60]);
        lane.take(lane.number().expect("a number"), vec![0; 60]);
        gate.open_own(7, first).expect("its owner opens it");
        assert_eq!(leaves(&lane), [0, 1, 2], "it opens to the instant named");
        assert_eq!((lane.next(), lane.open_to()), (3, 3));
        gate.open_own(7, first - 1).expect("an older instant");
        assert_eq!(lane.open_to(), 3, "an opening is not taken back");
        // An instant that has not begun is no instant, 0 is no number, and a number of another life is
        // none of this gate's: each is refused by name and opens nothing.
        assert_eq!(
            gate.open_own(7, first + 1),
            Err(Unopened::NotBegun {
                instant: first + 1,
                last: first
            })
        );
        for instant in [0, u64::MAX, first + (1 << COUNT_BITS)] {
            assert_eq!(
                gate.open_own(7, instant),
                Err(Unopened::OtherLife { instant, life: 1 })
            );
        }
        assert_eq!(
            leaves(&lane),
            [0u64; 0],
            "a copy does not leave before its instant was taken"
        );
        let second = hands(&gate, &lane, 0);
        gate.open_own(7, second).expect("opened");
        assert_eq!(leaves(&lane), [3, 4]);
    }

    #[test]
    fn an_opening_reaches_its_own_number_and_every_older_one_and_no_later_one() {
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        // The save of the first instant is never agreed: its saver ends. The copies keep their number.
        let never_agreed = hands(&gate, &lane, 2);
        let second = hands(&gate, &lane, 3);
        lane.take(lane.number().expect("a number"), vec![0; 60]);
        assert!(second > never_agreed);
        gate.open_own(1, second).expect("opened");
        assert_eq!(
            leaves(&lane),
            [0, 1, 2, 3, 4],
            "the older copies leave with the newer instant, and nothing waits for ever"
        );
        assert_eq!((lane.next(), lane.taken_to()), (5, 6), "the last one waits");
    }

    #[test]
    fn a_buffer_takes_no_frame_when_it_has_no_room_for_the_largest_one() {
        let gate = Gate::alive(1);
        let large = gate.lane("eth0", 0).expect("a lane");
        let mut taken = 0u64;
        while large.has_room() {
            large.take(
                large.number().expect("a number"),
                vec![0; LARGEST_FRAME as usize],
            );
            taken += 1;
        }
        assert_eq!(taken, BUFFER_BYTES / LARGEST_FRAME);
        assert!(large.buffered_bytes() <= BUFFER_BYTES);
        let instant = hands(&gate, &large, 0);
        gate.open_own(1, instant).expect("opened");
        assert_eq!(leaves(&large).len() as u64, taken);
        assert!(large.has_room(), "a copy that left makes room");

        let small = gate.lane("eth0", 1).expect("a lane");
        let mut taken = 0;
        while small.has_room() {
            small.take(small.number().expect("a number"), vec![0; 60]);
            taken += 1;
        }
        assert_eq!(taken, BUFFER_FRAMES);
    }

    #[test]
    fn the_strict_setting_is_an_owner_number_above_0_or_it_is_refused_by_name() {
        use std::ffi::OsStr;
        assert_eq!(owner_from(OsStr::new("3")), Ok((3, false)));
        assert_eq!(owner_from(OsStr::new("3:new")), Ok((3, true)));
        for wrong in [
            "",
            "0",
            "-1",
            "one",
            " 3",
            "3 ",
            ":new",
            "0:new",
            "3:old",
            "3:new:new",
        ] {
            let refused = owner_from(OsStr::new(wrong)).expect_err("refused");
            assert!(refused.contains(STRICT_OWNER), "{refused}");
        }
    }

    #[test]
    fn a_new_owner_sends_again_only_what_was_made_under_the_owner_before() {
        // Owner 1 made six frames; the frame at place 5 waits when its state is taken.
        let first = Kept {
            owner: 1,
            before: 0,
            instant: 0,
            queues: vec![Stood {
                queue: 0,
                next: 5,
                skip: 0,
                began: 0,
                end: 6,
            }],
        };
        assert_eq!(
            first.clone().taken_by(1),
            Ok(first.clone()),
            "its own owner goes on as it was"
        );
        let second = first.clone().taken_by(2).expect("owner 2 takes it over");
        assert_eq!(
            second,
            Kept {
                owner: 2,
                before: 1,
                instant: 0,
                queues: vec![Stood {
                    queue: 0,
                    next: 5,
                    skip: 0,
                    began: 6,
                    end: 6
                }]
            },
            "what waited was made under owner 1: owner 2 may send it"
        );
        let third = second.clone().taken_by(3).expect("owner 3 takes it over");
        assert_eq!(
            third.queues,
            vec![Stood {
                queue: 0,
                next: 5,
                skip: 6,
                began: 6,
                end: 6
            }],
            "owner 2 has perhaps sent it: owner 3 does not send it a third time"
        );
        assert_eq!(
            third.taken_by(2),
            Err(NotTaken::NewerOwner { saved: 3, gate: 2 }),
            "an older owner does not go on from a newer owner's state"
        );
    }

    #[test]
    fn an_owner_that_skips_a_number_sends_nothing_of_the_state_again() {
        // Owner 2 took the machine from owner 1, sent the waiting frame, and ended before any state of its own
        // was safe. Owner 3 finds only owner 1's state.
        let first = Kept {
            owner: 1,
            before: 0,
            instant: 0,
            queues: vec![Stood {
                queue: 0,
                next: 5,
                skip: 0,
                began: 0,
                end: 6,
            }],
        };
        let third = first.taken_by(3).expect("owner 3 takes it over");
        assert_eq!(
            third.queues,
            vec![Stood {
                queue: 0,
                next: 5,
                skip: 6,
                began: 6,
                end: 6
            }],
            "an owner in between may have sent what waited: none of it is sent again"
        );
        assert_eq!(third.before, 1);
    }

    #[test]
    fn a_state_has_to_say_how_each_transmit_queue_stood_once() {
        let stood = |queue| Stood {
            queue,
            next: 10 * u64::from(queue),
            skip: 0,
            began: 0,
            end: 10 * u64::from(queue) + 2,
        };
        let state = |queues: Vec<Stood>| Kept {
            owner: 1,
            before: 0,
            instant: 0,
            queues,
        };
        let gate = Gate::alive(1);
        gate.go_on_from("eth0", 3, state(vec![stood(2), stood(0), stood(1)]))
            .expect("each queue once, in any order");
        for queue in 0..3 {
            let lane = gate.lane("eth0", queue).expect("the lane");
            assert_eq!(
                lane.next(),
                10 * u64::from(queue),
                "each queue gets its own places"
            );
        }
        assert!(matches!(
            Gate::alive(1).go_on_from("eth0", 3, state(vec![stood(0), stood(2)])),
            Err(GoOn::Missing(1))
        ));
        assert!(matches!(
            Gate::alive(1).go_on_from("eth0", 2, state(vec![stood(0), stood(1), stood(2)])),
            Err(GoOn::Beyond { queue: 2, pairs: 2 })
        ));
        assert!(matches!(
            Gate::alive(1).go_on_from("eth0", 2, state(vec![stood(0), stood(0)])),
            Err(GoOn::Doubled(0))
        ));
        let far = Stood {
            end: PLACES,
            ..stood(1)
        };
        assert!(matches!(
            Gate::alive(1).go_on_from("eth0", 2, state(vec![stood(0), far])),
            Err(GoOn::TooFar { queue: 1, place }) if place == PLACES
        ));
        let untouched = Gate::alive(1);
        let _ = untouched.go_on_from("eth0", 2, state(vec![stood(1)]));
        assert!(
            untouched.lanes().is_empty(),
            "a refused state changes nothing"
        );
    }

    #[test]
    fn a_gate_goes_on_from_a_state_closed_and_refuses_a_newer_owner_s() {
        let saved = Kept {
            owner: 4,
            before: 2,
            instant: 0,
            queues: vec![Stood {
                queue: 0,
                next: 9,
                skip: 3,
                began: 7,
                end: 12,
            }],
        };
        let own = Gate::alive(4);
        own.go_on_from("eth0", 1, saved.clone())
            .expect("its own state");
        let lane = own.lane("eth0", 0).expect("the lane");
        assert_eq!((lane.next(), lane.waiting_to(), lane.open_to()), (9, 12, 9));
        assert_eq!(lane.taken_to(), 9, "its buffer is empty");
        assert_eq!(
            leaves(&lane),
            [0u64; 0],
            "nothing leaves before the gate is opened"
        );
        assert_eq!(
            own.kept("eth0"),
            Kept {
                instant: own.instant(),
                ..saved.clone()
            },
            "what it keeps is what it went on from, with its own instants"
        );
        assert_eq!(own.before(), 2);

        let older = Gate::alive(3);
        assert!(matches!(
            older.go_on_from("eth0", 1, saved),
            Err(GoOn::NotTaken(NotTaken::NewerOwner { saved: 4, gate: 3 }))
        ));
    }

    #[test]
    fn an_opening_of_the_owner_before_that_arrives_late_is_refused_by_its_number() {
        // Owner 1 saved with three frames waiting in the ring, and a word of its own is still on its way.
        let saved = Kept {
            owner: 1,
            before: 0,
            instant: 0,
            queues: vec![Stood {
                queue: 0,
                next: 0,
                skip: 0,
                began: 0,
                end: 3,
            }],
        };
        // Owner 2 has the machine now. Its queue starts and takes the three frames off the ring.
        let gate = Gate::alive(2);
        gate.go_on_from("eth0", 1, saved).expect("taken over");
        let lane = gate.lane("eth0", 0).expect("the lane");
        for _ in 0..3 {
            lane.take(lane.number().expect("a number"), vec![0; 60]);
        }
        assert_eq!(
            gate.open_own(1, u64::MAX),
            Err(Unopened::NotTheOwner { has: 2, asked: 1 }),
            "refused by number, whatever instant it names"
        );
        assert_eq!(leaves(&lane), [0u64; 0], "and nothing leaves on it");
        // A word of owner 2 that names an instant of the monitor before: those numbers lie below this gate's.
        let before = gate.instant() - 1;
        assert!(matches!(
            gate.open_own(2, before),
            Err(Unopened::OtherLife { instant, .. }) if instant == before
        ));
        assert_eq!(
            leaves(&lane),
            [0u64; 0],
            "it names none of this gate's instants"
        );
        let own = hands(&gate, &lane, 0);
        gate.open_own(2, own)
            .expect("the owner's own word opens it");
        assert_eq!(leaves(&lane), [0, 1, 2]);
    }

    #[test]
    fn a_gate_that_waits_says_why_and_a_refused_gate_never_opens_again() {
        let gate = Gate::alive(2);
        let lane = gate.lane("eth0", 0).expect("a lane");
        let first = hands(&gate, &lane, 3);
        assert_eq!(
            gate.wait(1, "x"),
            Err(Unopened::NotTheOwner { has: 2, asked: 1 })
        );
        gate.wait(2, "the neighbour does not answer")
            .expect("the saver's word");
        assert_eq!(gate.why().waiting, "the neighbour does not answer");
        assert!(!gate.refused(), "a gate that waits is not refused");
        gate.open_own(2, first).expect("it still opens");
        assert_eq!(gate.why().waiting, "", "an opening ends the waiting");
        assert_eq!(leaves(&lane), [0, 1, 2]);
        // Two more frames are handed over, and their instant is taken and named.
        let second = hands(&gate, &lane, 2);
        gate.open_own(2, second).expect("opened");

        assert_eq!(
            gate.refuse(1, "an old owner's word"),
            Err(Unopened::NotTheOwner { has: 2, asked: 1 }),
            "a lower number refuses nothing"
        );
        gate.refuse(2, "the receiver said no").expect("refused");
        assert_eq!(
            leaves(&lane),
            [0u64; 0],
            "what was opened before leaves no more"
        );
        assert_eq!(
            (lane.thrown_away(), lane.buffered_bytes(), lane.next()),
            (2, 0, 5),
            "the copies that waited are thrown away"
        );
        assert_eq!(
            gate.open_own(2, first),
            Err(Unopened::Refused("the receiver said no".into())),
            "and no order opens it again"
        );
        gate.refuse(5, "later").expect("refused again");
        assert_eq!(
            gate.why().refused.as_deref(),
            Some("the receiver said no"),
            "the first reason stays"
        );
    }

    #[test]
    fn a_word_under_a_higher_owner_number_refuses_the_gate() {
        let gate = Gate::alive(2);
        let lane = gate.lane("eth0", 0).expect("a lane");
        let first = hands(&gate, &lane, 1);
        assert_eq!(
            gate.open_own(3, first),
            Err(Unopened::NewerOwner { has: 2, seen: 3 })
        );
        assert!(gate.refused());
        assert_eq!(leaves(&lane), [0u64; 0]);
        assert!(matches!(gate.open_own(2, first), Err(Unopened::Refused(_))));
    }

    #[test]
    fn only_the_start_and_the_end_of_a_strict_machine_are_called_into_it() {
        assert!(CALLS.contains(&"/virtax.init.Init/Begin"));
        assert!(CALLS.contains(&"/virtax.init.Init/Stop"));
        assert!(
            !CALLS.contains(&"/virtax.init.Init/Call"),
            "no program is run in it from outside"
        );
        assert!(not_for_a_strict_machine("its console").contains("its console"));
    }

    #[test]
    fn a_refused_gate_takes_no_word_of_waiting_and_a_refusal_without_a_reason_is_one() {
        let gate = Gate::alive(2);
        gate.wait(2, "the neighbour does not answer")
            .expect("the owner's word");
        gate.refuse(2, "").expect("refused");
        assert!(gate.refused());
        assert!(
            gate.why().refused.is_some_and(|why| !why.is_empty()),
            "a refusal without a reason does not read as none"
        );
        assert!(
            matches!(gate.wait(2, "it only waits"), Err(Unopened::Refused(_))),
            "a refused gate is not said to wait"
        );
        assert_eq!(gate.why().waiting, "the neighbour does not answer");

        // A word of waiting under a higher number refuses the gate, as every word does.
        let gate = Gate::alive(2);
        assert!(matches!(
            gate.wait(3, "it only waits"),
            Err(Unopened::NewerOwner { has: 2, seen: 3 })
        ));
        assert!(gate.refused());
    }

    #[test]
    fn a_gate_keeps_the_highest_owner_number_that_was_seen_at_it() {
        let gate = Gate::alive(5);
        assert_eq!(gate.highest_seen(), 5);
        gate.refuse(9, "the receiver said no").expect("refused");
        assert_eq!(gate.highest_seen(), 9);
        // A word that a refused gate does not take is still seen.
        assert!(matches!(gate.word_of(12), Err(Unopened::Refused(_))));
        assert_eq!(gate.highest_seen(), 12);
        let _ = gate.word_of(7);
        assert_eq!(gate.highest_seen(), 12, "it never goes back");
    }

    #[test]
    fn a_copy_carries_the_number_of_the_next_instant_and_never_a_lower_one() {
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        // (a) Read and taken before the instant: it is in that instant's state, and leaves with it.
        let read_before = lane.number().expect("a number");
        lane.take(read_before, vec![1; 60]);
        // (b) The number is read, then the instant begins, then the frame is taken, still before the queue's
        // thread has ended: it is in that instant's state too, and carries that instant's number.
        let read_just_before = lane.number().expect("a number");
        let instant = gate.begin_instant().expect("an instant");
        lane.take(read_just_before, vec![2; 60]);
        // (c) The thread reads the number after the instant has begun and takes one more frame before it is
        // ended: the state holds the frame as sent, and its copy carries the number after.
        let read_late = lane.number().expect("a number");
        lane.take(read_late, vec![3; 60]);
        assert!(gate.end_instant(instant));
        assert_eq!(
            (read_before, read_just_before, read_late),
            (instant, instant, instant + 1)
        );
        assert_eq!(
            gate.kept("eth0").queues[0].next,
            3,
            "the state of the instant holds all three as sent"
        );

        gate.open_own(1, instant)
            .expect("the save of the instant is agreed");
        assert_eq!(
            leaves(&lane),
            [0, 1],
            "(c) leaves one instant late, never early"
        );
        let next = hands(&gate, &lane, 0);
        gate.open_own(1, next).expect("opened");
        assert_eq!(leaves(&lane), [2]);
    }

    #[test]
    fn a_state_holds_what_was_taken_as_sent_and_no_owner_sends_a_lost_copy_again() {
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        // Four frames are taken; two more wait in the ring because the queue has not come to them.
        let first = hands(&gate, &lane, 2);
        gate.open_own(1, first).expect("opened");
        assert_eq!(leaves(&lane), [0, 1]);
        lane.take(lane.number().expect("a number"), vec![0; 60]);
        lane.take(lane.number().expect("a number"), vec![0; 60]);
        lane.seen(2);
        let state = gate.kept("eth0");
        assert_eq!(
            (state.queues[0].next, state.queues[0].end),
            (4, 6),
            "taken up to 4, two more wait in the ring"
        );
        // The monitor ends here. Its two copies had not left: they are gone with it.
        drop((lane, gate));

        // The same owner goes on from the state in another monitor.
        let after = Gate::alive(1);
        after.go_on_from("eth0", 1, state).expect("its own state");
        let lane = after.lane("eth0", 0).expect("the lane");
        assert_eq!((lane.next(), lane.taken_to(), lane.waiting_to()), (4, 4, 6));
        // Its queue takes the two frames that wait in the state's ring.
        lane.take(lane.number().expect("a number"), vec![0; 60]);
        lane.take(lane.number().expect("a number"), vec![0; 60]);
        let own = hands(&after, &lane, 0);
        after.open_own(1, own).expect("opened");
        assert_eq!(
            leaves(&lane),
            [4, 5],
            "the places 2 and 3 are never sent: for the world two packets lost on the way"
        );
    }

    #[test]
    fn a_frame_made_before_the_owner_before_has_its_place_and_no_copy() {
        let saved = Kept {
            owner: 3,
            before: 2,
            instant: 0,
            queues: vec![Stood {
                queue: 0,
                next: 5,
                skip: 6,
                began: 6,
                end: 7,
            }],
        };
        let gate = Gate::alive(3);
        gate.go_on_from("eth0", 1, saved).expect("its own state");
        let lane = gate.lane("eth0", 0).expect("the lane");
        // Two frames wait in the state's ring: the one at place 5 is older than the owner before.
        lane.take(lane.number().expect("a number"), vec![0; 60]);
        lane.take(lane.number().expect("a number"), vec![0; 60]);
        assert_eq!((lane.skipped(), lane.taken_to(), lane.next()), (1, 7, 6));
        let own = hands(&gate, &lane, 0);
        gate.open_own(3, own).expect("opened");
        assert_eq!(leaves(&lane), [6]);
    }

    #[test]
    fn an_instant_ends_by_its_number_once_and_by_no_other() {
        let gate = Gate::alive(1);
        assert_eq!(gate.stands(), None);
        let first = gate.begin_instant().expect("an instant");
        assert_eq!(gate.stands(), Some(first));
        assert!(gate.end_instant(first));
        assert_eq!(gate.stands(), None);
        // The owner makes the machine stand again. The word that ended the first instant arrives once more.
        let second = gate.begin_instant().expect("an instant");
        assert!(second > first, "the numbers rise");
        assert!(
            !gate.end_instant(first),
            "a late word for the first instant does not end the second"
        );
        assert!(!gate.end_instant(0));
        assert_eq!(gate.stands(), Some(second));
        assert!(gate.end_instant(second));
        assert!(
            !gate.end_instant(second),
            "and a number ends its instant once"
        );
    }

    /// What is written down of a gate's life in a machine's kept memory, as a test has it.
    fn kept_word(life: u32) -> (Arc<std::sync::atomic::AtomicU32>, Written) {
        let word = Arc::new(std::sync::atomic::AtomicU32::new(life));
        let written = word.clone();
        let write = Box::new(move |life| written.store(life, Ordering::Release));
        (word, Written { life, write })
    }

    #[test]
    fn a_gate_of_whose_machine_nothing_is_written_down_takes_no_frame_and_opens_for_no_word() {
        let gate = Gate::closed(7);
        gate.given_a_machine("m");
        let lane = gate.lane("eth0", 0).expect("a lane");
        assert_eq!(gate.begin_life(), Err(NoLife::NothingWritten));
        assert_eq!((gate.life(), gate.instant()), (0, 0));
        assert_eq!(gate.no_life(), Some(NoLife::NothingWritten));
        assert_eq!(
            lane.number(),
            None,
            "no frame is taken: none could be given a number"
        );
        assert_eq!(
            gate.begin_instant(),
            Err(NoInstant::NoLife(NoLife::NothingWritten))
        );
        assert_eq!(gate.stands(), None);
        for instant in [0, 1, 1 << COUNT_BITS, u64::MAX] {
            assert_eq!(
                gate.open_own(7, instant),
                Err(Unopened::NoLife(NoLife::NothingWritten)),
                "{instant}"
            );
        }
        assert!(!gate.refused(), "it is not refused: it has no life");
    }

    #[test]
    fn a_gate_s_life_is_one_above_what_is_written_down_and_is_written_before_a_frame_is_taken() {
        let gate = Gate::closed(1);
        gate.given_a_machine("m");
        let lane = gate.lane("eth0", 0).expect("a lane");
        let (word, written) = kept_word(500);
        gate.before_a_machine(Some(written));
        let lane_before = lane;
        let lane = gate.lane("eth0", 0).expect("a lane");
        assert_eq!(
            lane.number(),
            None,
            "before its life begins no frame is taken"
        );
        assert_eq!(word.load(Ordering::Acquire), 500, "and nothing is written");

        assert_eq!(gate.begin_life(), Ok(501));

        assert_eq!(word.load(Ordering::Acquire), 501, "written down");
        assert_eq!((gate.life(), gate.no_life()), (501, None));
        assert_eq!(lane.number(), Some((501 << COUNT_BITS) + 1));
        assert_eq!(lane_before.number(), Some((501 << COUNT_BITS) + 1));
        assert_eq!(
            gate.lanes().len(),
            1,
            "the queues of the machine before ended when this one was to be built"
        );
    }

    #[test]
    fn a_gate_s_life_is_above_the_kept_word_and_above_the_state_s_whichever_is_higher() {
        for (kept, state, life) in [
            (Some(500u32), 700u32, 701u32),
            (Some(500), 300, 501),
            (Some(500), 0, 501),
            (None, 700, 701),
        ] {
            let gate = Gate::closed(1);
            gate.given_a_machine("m");
            let (seen, written) = kept_word(kept.unwrap_or(0));
            gate.before_a_machine(kept.map(|_| written));
            if state != 0 {
                let from = Kept {
                    owner: 1,
                    before: 0,
                    instant: (u64::from(state) << COUNT_BITS) + 77,
                    queues: vec![Stood {
                        queue: 0,
                        next: 0,
                        skip: 0,
                        began: 0,
                        end: 0,
                    }],
                };
                gate.go_on_from("eth0", 1, from).expect("its own state");
            }
            assert_eq!(gate.life(), 0, "no life before both are known");
            assert_eq!(gate.begin_life(), Ok(life), "{kept:?} {state}");
            assert_eq!(gate.life(), life);
            if kept.is_some() {
                assert_eq!(seen.load(Ordering::Acquire), life, "{kept:?} {state}");
            }
        }
    }

    /// Kept memory is made anew at each fresh start, also for a machine that the same owner number had
    /// before: its word says 0 then, and an old word for an instant of the first life of that number would
    /// fit a gate that began at 1 again. So a fresh keep gives no life. Only whoever gives out the owner
    /// number knows that it was never used, and says so.
    #[test]
    fn kept_memory_that_is_fresh_gives_no_life_unless_the_owner_number_is_said_to_be_new() {
        // The monitor of a first start under owner 7, said to be new: its first life, written down.
        let (word, written) = kept_word(0);
        let first = Gate::closed(7);
        first.given_a_machine("m");
        first.owner_is_new();
        first.before_a_machine(Some(written));
        assert_eq!(first.begin_life(), Ok(1));
        assert_eq!(word.load(Ordering::Acquire), 1);
        let lane = first.lane("eth0", 0).expect("a lane");
        let late = hands(&first, &lane, 1);

        // The server is started again, what was kept is gone, and the machine starts afresh under the SAME
        // owner number: nothing says that 7 is new, because it is not.
        let (word, written) = kept_word(0);
        let again = Gate::closed(7);
        again.given_a_machine("m");
        again.before_a_machine(Some(written));
        assert_eq!(again.begin_life(), Err(NoLife::NothingWritten));
        assert_eq!(word.load(Ordering::Acquire), 0, "nothing is written");
        let lane = again.lane("eth0", 0).expect("a lane");
        assert_eq!(lane.number(), None, "it takes no frame");
        assert_eq!(
            again.open_own(7, late),
            Err(Unopened::NoLife(NoLife::NothingWritten)),
            "and the old word, which would fit a gate that began at 1 again, opens nothing"
        );
        // The same when the number was said to be new and is found written down as given out before.
        again.owner_is_not_new(7);
        let not_new = NoLife::NotNew { owner: 7, last: 7 };
        assert_eq!(again.no_life(), Some(not_new.clone()));
        assert_eq!(again.begin_life(), Err(not_new.clone()));
        assert_eq!(again.open_own(7, late), Err(Unopened::NoLife(not_new)));

        // Under a number that is said to be new the same fresh keep gives the first life: the old word
        // carries the old number and is refused by it.
        let (_, written) = kept_word(0);
        let new = Gate::closed(8);
        new.given_a_machine("m");
        new.owner_is_new();
        new.before_a_machine(Some(written));
        assert_eq!(new.begin_life(), Ok(1));
        assert_eq!(
            new.open_own(7, late),
            Err(Unopened::NotTheOwner { has: 8, asked: 7 })
        );
        // And without anything kept at all.
        let bare = Gate::closed(9);
        bare.owner_is_new();
        assert_eq!(
            bare.no_life(),
            Some(NoLife::NotYet),
            "until a machine is built"
        );
        bare.given_a_machine("m");
        bare.before_a_machine(None);
        assert_eq!(bare.begin_life(), Ok(1));
        // The word was for that machine. A second machine that the same monitor is given is another one:
        // neither the word nor the life that the gate had counts for it.
        bare.given_a_machine("n");
        bare.before_a_machine(kept_word(0).1.into());
        assert_eq!(bare.begin_life(), Err(NoLife::NothingWritten));
        assert_eq!(bare.life(), 0);
    }

    /// What was opened is opened under one key: this machine, this owner number, this life. A monitor
    /// that is given another machine has another key, also when the owner number is the same and is new
    /// for that machine too, and its numbers begin where those of the machine before began.
    #[test]
    fn what_was_opened_for_one_machine_is_opened_for_no_other() {
        let gate = Gate::closed(1);
        gate.given_a_machine("a");
        gate.owner_is_new();
        gate.before_a_machine(None);
        assert_eq!(gate.begin_life(), Ok(1));
        assert_eq!(
            gate.key(),
            Some(Key {
                machine: "a".into(),
                owner: 1,
                life: 1
            })
        );
        let lane = gate.lane("eth0", 0).expect("a lane");
        let agreed = hands(&gate, &lane, 1);
        gate.open("a", 1, agreed).expect("opened");
        assert_eq!(leaves(&lane), [0]);

        // The machine is over, and the monitor is given a fresh one. Owner 1 is new for that one as well.
        let key_of_a = gate.key().expect("a key");
        gate.given_a_machine("b");
        assert_eq!(gate.key(), None, "no key before its life begins");
        // A word for A that had passed every question when the machine was changed finds no key to be
        // kept under, and what was opened for A is not there any more.
        assert_eq!(gate.opened.agree(&key_of_a, agreed), Err(None));
        assert_eq!(gate.opened.upto.load(Ordering::Acquire), 0);
        gate.owner_is_new();
        gate.before_a_machine(None);
        assert_eq!(
            gate.begin_life(),
            Ok(1),
            "the same life number as the machine before had"
        );
        let lane = gate.lane("eth0", 0).expect("a lane");
        let number = lane.number().expect("a number");
        assert_eq!(
            number, agreed,
            "and the same number as the instant that was agreed for it"
        );
        lane.take(number, vec![0; 60]);

        assert_eq!(
            leaves(&lane),
            [0u64; 0],
            "nothing of the new machine is opened"
        );
        // The word for the machine before, once more and late: it names another machine.
        assert_eq!(
            gate.open("a", 1, agreed),
            Err(Unopened::OtherMachine {
                has: "b".into(),
                asked: "a".into()
            })
        );
        assert_eq!(
            gate.open("", 1, agreed).map_err(|_| ()),
            Err(()),
            "a word names its machine"
        );
        assert_eq!(leaves(&lane), [0u64; 0]);
        // A word for another machine changes nothing here, whatever owner number it carries.
        assert!(matches!(
            gate.open("a", 9, agreed),
            Err(Unopened::OtherMachine { .. })
        ));
        assert!(
            !gate.refused(),
            "the gate is not refused by a word that is not for its machine"
        );
        let own = hands(&gate, &lane, 0);
        gate.open("b", 1, own).expect("its own word");
        assert_eq!(leaves(&lane), [0]);

        // The same machine built anew behind the gate: the life that was is over, and so is its key.
        let key_of_b = gate.key().expect("a key");
        gate.before_a_machine(None);
        assert_eq!(gate.opened.agree(&key_of_b, own), Err(None));
        assert_eq!(gate.opened.upto.load(Ordering::Acquire), 0);
    }

    #[test]
    fn a_word_for_an_instant_of_the_monitor_before_reaches_nothing_whatever_the_clock_says() {
        // The monitor before: its machine's kept memory said 500. It took a frame and an instant, and its
        // saver's word for that instant is still on its way when it ends.
        let (word, written) = kept_word(500);
        let before = Gate::closed(7);
        before.given_a_machine("m");
        before.before_a_machine(Some(written));
        before.begin_life().expect("a life");
        let lane = before.lane("eth0", 0).expect("a lane");
        let late = hands(&before, &lane, 1);

        // The monitor after it, for the same owner, in the same minute or an earlier one: no clock is
        // asked. It takes another frame and its own first instant.
        let after = Gate::closed(7);
        after.given_a_machine("m");
        let (_, written) = kept_word(word.load(Ordering::Acquire));
        after.before_a_machine(Some(written));
        assert_eq!(after.begin_life(), Ok(502));
        let lane = after.lane("eth0", 0).expect("a lane");
        let own = hands(&after, &lane, 1);
        assert!(own > late);

        assert_eq!(
            after.open_own(7, late),
            Err(Unopened::OtherLife {
                instant: late,
                life: 502
            }),
            "the old word is refused by name"
        );
        assert_eq!(leaves(&lane), [0u64; 0], "and nothing leaves by it");
        assert!(
            !after.refused(),
            "it is the owner's own word: the gate is not refused"
        );
        // Nor a word for an instant of a life that is not there yet, nor for one that has not begun.
        let later = (503 << COUNT_BITS) + 1;
        assert!(matches!(
            after.open_own(7, later),
            Err(Unopened::OtherLife { .. })
        ));
        assert_eq!(
            after.open_own(7, own + 1),
            Err(Unopened::NotBegun {
                instant: own + 1,
                last: own
            })
        );
        assert_eq!(leaves(&lane), [0u64; 0]);
        after.open_own(7, own).expect("its own instant");
        assert_eq!(leaves(&lane), [0]);
    }

    #[test]
    fn at_the_last_count_of_a_life_the_next_frame_and_the_next_instant_are_refused() {
        let gate = Gate::in_life(1, 5, LAST_COUNT - 1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        assert_eq!(lane.number(), Some((5 << COUNT_BITS) | LAST_COUNT));
        let last = gate.begin_instant().expect("the last instant of the life");
        assert_eq!(last, (5 << COUNT_BITS) | LAST_COUNT);
        assert!(gate.end_instant(last));

        assert_eq!(
            lane.number(),
            None,
            "no frame is taken that would need the next number"
        );
        assert_eq!(gate.begin_instant(), Err(NoInstant::UsedUp { life: 5 }));
        assert_eq!(
            gate.instant(),
            last,
            "the number has not moved: nothing wraps into the life after"
        );
        assert_eq!((gate.life(), gate.stands()), (5, None));
        // What was taken before still leaves on the word for its instant.
        gate.open_own(1, last).expect("opened");
    }

    #[test]
    fn at_the_last_life_a_gate_has_none() {
        let gate = Gate::closed(1);
        gate.given_a_machine("m");
        let (word, written) = kept_word(LIVES - 1);
        gate.before_a_machine(Some(written));
        assert_eq!(gate.begin_life(), Err(NoLife::LastLife(LIVES - 1)));
        assert_eq!(gate.life(), 0);
        assert_eq!(
            word.load(Ordering::Acquire),
            LIVES - 1,
            "nothing is written"
        );
        let lane = gate.lane("eth0", 0).expect("a lane");
        assert_eq!(lane.number(), None);
        assert!(matches!(gate.begin_instant(), Err(NoInstant::NoLife(_))));
        // The one before the last is a life like any other.
        let gate = Gate::closed(1);
        gate.given_a_machine("m");
        gate.before_a_machine(Some(kept_word(LIVES - 2).1));
        assert_eq!(gate.begin_life(), Ok(LIVES - 1));
    }

    #[test]
    fn a_machine_that_is_built_anew_behind_a_gate_gets_a_life_above_the_one_the_gate_had() {
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        let first = hands(&gate, &lane, 2);
        assert_eq!(gate.life(), 1);

        // The machine is stopped and started afresh in the same monitor. Until the new one is there the
        // gate has no life.
        gate.before_a_machine(None);
        assert!(
            gate.lanes().is_empty(),
            "the queues of the machine before have ended"
        );
        let fresh = gate.lane("eth0", 0).expect("a lane");
        assert_eq!(fresh.number(), None);
        assert_eq!(
            gate.open_own(1, first),
            Err(Unopened::NoLife(NoLife::NotYet))
        );
        // Nothing is kept of the new one: the life that this gate had itself is what is known.
        assert_eq!(gate.begin_life(), Ok(2));

        // Once more, with kept memory that is fresh: its own life counts beside it.
        gate.before_a_machine(Some(kept_word(0).1));
        let fresh = gate.lane("eth0", 0).expect("a lane");
        assert_eq!(gate.begin_life(), Ok(3));
        let own = hands(&gate, &fresh, 1);
        assert!(matches!(
            gate.open_own(1, first),
            Err(Unopened::OtherLife { .. })
        ));
        gate.open_own(1, own).expect("opened");
        assert_eq!(
            leaves(&fresh),
            [0],
            "its own frame, and neither of the two before"
        );
        assert_eq!(
            leaves(&lane),
            [0u64; 0],
            "what the machine before handed over leaves no more"
        );
    }

    /// A machine is over and the monitor builds the next one, whose net has the same name. The net of
    /// the machine before ends late, on another thread, when the new one is registered already: it ends
    /// its own queues and none of the new net's.
    #[test]
    fn the_late_end_of_a_net_ends_nothing_of_the_net_that_has_its_name_now() {
        let gate = Gate::alive(1);
        let before = gate.register("eth0", 2).expect("registered");
        hands(&gate, &before.lanes[0], 1);

        let now = gate.register("eth0", 2).expect("registered");
        assert_ne!(before.instance, now.instance);
        assert_eq!(
            before.lanes[0].buffered_bytes(),
            0,
            "the net before is over for the gate when another has its name"
        );
        let lane = &now.lanes[1];
        let instant = hands(&gate, lane, 1);
        assert!(Arc::ptr_eq(
            lane,
            &gate.lane("eth0", 1).expect("by its name")
        ));

        // The end of the net before, late.
        gate.retire(before.instance);

        assert_eq!(
            gate.lanes().len(),
            2,
            "both queues of the net that is there stay"
        );
        assert_eq!(
            gate.kept("eth0").queues.len(),
            2,
            "and a state says how they stand"
        );
        gate.open_own(1, instant).expect("opened");
        assert_eq!(
            leaves(lane),
            [0],
            "and what waits in them leaves when it is agreed"
        );
        // Its own end ends them.
        gate.retire(now.instance);
        assert_eq!(gate.lanes().len(), 0);
    }

    #[test]
    fn a_net_that_is_unplugged_takes_its_queues_and_their_copies_with_it() {
        let gate = Gate::alive(1);
        let (old, other) = (
            gate.lane("eth0", 0).expect("a lane"),
            gate.lane("eth1", 0).expect("a lane"),
        );
        hands(&gate, &old, 1);
        other.take(other.number().expect("a number"), vec![0; 60]);

        gate.retire(old.instance);

        assert_eq!(gate.lanes().len(), 1, "the other net keeps its queue");
        assert_eq!(
            gate.kept("eth0").queues.len(),
            0,
            "a state says nothing of the net that is gone"
        );
        // A net of the same name that is plugged later has a queue of its own, without the copy.
        let new = gate.lane("eth0", 0).expect("a lane");
        assert_eq!(
            (new.next(), new.taken_to(), new.buffered_bytes()),
            (0, 0, 0)
        );
        let now = hands(&gate, &new, 0);
        gate.open_own(1, now).expect("opened");
        assert_eq!(
            leaves(&new),
            [0u64; 0],
            "the copy of the net before does not leave through it"
        );
        assert_eq!(leaves(&other), [0], "the other net's does");
    }

    #[test]
    fn a_frame_that_is_on_its_way_into_the_buffer_when_the_gate_is_refused_is_thrown_away_too() {
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        let number = lane.number().expect("a number");
        lane.take(number, vec![0; 60]);
        gate.refuse(1, "the receiver said no").expect("refused");
        assert_eq!((lane.thrown_away(), lane.buffered_bytes()), (1, 0));

        // The queue's thread had marked this one used before the refusal, and puts it now.
        lane.take(number, vec![1; 60]);

        assert_eq!(
            (
                lane.thrown_away(),
                lane.buffered_bytes(),
                lane.taken_to(),
                lane.next()
            ),
            (2, 0, 2, 2),
            "it has its place, and no copy is left behind"
        );
        assert_eq!(leaves(&lane), [0u64; 0]);
    }

    #[test]
    fn frames_that_would_get_a_place_beyond_the_last_are_not_said_to_wait() {
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        lane.not_before(PLACES - 2);
        // Two frames wait in the ring: the second would get the place after the last one.
        lane.seen(2);
        let state = gate.kept("eth0");
        assert_eq!(state.queues[0].end, PLACES - 1);
        // The state that says so can be gone on from.
        let after = Gate::alive(1);
        after.go_on_from("eth0", 1, state).expect("its own state");
    }

    #[test]
    fn an_opening_wakes_the_thread_of_each_queue() {
        let woken = |lane: &Lane| {
            let mut polled = libc::pollfd {
                fd: lane.wake(),
                events: libc::POLLIN,
                revents: 0,
            };
            // SAFETY: polled is one valid pollfd that outlives the call.
            unsafe { libc::poll(&mut polled, 1, 0) > 0 }
        };
        let gate = Gate::alive(1);
        let (zero, one) = (
            gate.lane("eth0", 0).expect("a lane"),
            gate.lane("eth0", 1).expect("a lane"),
        );
        let now = hands(&gate, &zero, 1);
        zero.woken();
        one.woken();
        assert!(!woken(&zero) && !woken(&one));

        gate.open_own(1, now).expect("opened");

        // The thread then lets the copies leave and takes what waited in the ring for room, without a word of
        // the machine.
        assert!(woken(&zero) && woken(&one));
    }

    #[test]
    fn two_queues_are_opened_by_the_number_each_copy_carries_and_not_by_their_order_among_each_other()
     {
        let gate = Gate::alive(1);
        let (zero, one) = (
            gate.lane("eth0", 0).expect("a lane"),
            gate.lane("eth0", 1).expect("a lane"),
        );
        // Queue 0 reads the number, 90; the instant 90 begins; queue 1 reads 91 and puts its copy first; then
        // queue 0 puts its copy, with 90. Both threads are ended before the state is read.
        let read_by_zero = zero.number().expect("a number");
        let ninety = gate.begin_instant().expect("an instant");
        one.take(one.number().expect("a number"), vec![1; 60]);
        zero.take(read_by_zero, vec![0; 60]);
        assert!(gate.end_instant(ninety));

        gate.open_own(1, ninety).expect("opened");
        assert_eq!(leaves(&zero), [0], "queue 0's copy leaves");
        assert_eq!(
            leaves(&one),
            [0u64; 0],
            "queue 1's waits for the next instant"
        );
    }

    #[test]
    fn a_copy_leaves_once_also_when_every_opening_comes_one_instant_late() {
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        let first = hands(&gate, &lane, 1);
        let mut left = Vec::new();
        let mut late = first;
        for _ in 0..5 {
            // The next instant is taken before the opening for the one before it arrives.
            let now = hands(&gate, &lane, 0);
            gate.open_own(1, late).expect("opened");
            left.extend(leaves(&lane));
            late = now;
        }
        assert_eq!(left, [0], "it does not wait for ever, and it leaves once");
    }

    #[test]
    fn two_openings_at_once_let_each_copy_leave_once() {
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        let first = hands(&gate, &lane, 200);
        let left = std::sync::Mutex::new(Vec::new());
        std::thread::scope(|scope| {
            for _ in 0..2 {
                scope.spawn(|| {
                    gate.open_own(1, first).expect("opened");
                    while lane.leave(|copy| {
                        left.lock().expect("unpoisoned").push(copy.place);
                        Ok(())
                    }) {}
                });
            }
        });
        let mut left = left.into_inner().expect("unpoisoned");
        left.sort_unstable();
        assert_eq!(left, (0..200).collect::<Vec<u64>>());
    }

    #[test]
    fn a_refusal_comes_back_only_when_the_copy_that_was_on_its_way_has_left() {
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        let first = hands(&gate, &lane, 2);
        gate.open_own(1, first).expect("opened");
        let (in_the_tap, reached) = std::sync::mpsc::channel();
        let (let_go, held_up) = std::sync::mpsc::channel::<()>();
        let events = std::sync::Mutex::new(Vec::new());
        let waited = std::thread::scope(|scope| {
            // The queue's thread: its write to the tap stands.
            let (lane, events) = (&lane, &events);
            scope.spawn(move || {
                lane.leave(|_| {
                    in_the_tap.send(()).expect("told");
                    held_up.recv().expect("let go");
                    events.lock().expect("unpoisoned").push("left");
                    Ok(())
                });
            });
            reached.recv().expect("the write has begun");
            let refusing = scope.spawn(|| {
                gate.refuse(1, "the receiver said no").expect("refused");
                events.lock().expect("unpoisoned").push("refused");
            });
            std::thread::sleep(std::time::Duration::from_millis(100));
            let waited = events.lock().expect("unpoisoned").is_empty();
            // The write is let go before anything is judged: a failure must not leave a thread waiting.
            let_go.send(()).expect("let go");
            refusing.join().expect("refused");
            waited
        });
        assert!(
            waited,
            "the refusal waits for the write that was allowed before it"
        );
        assert_eq!(*events.lock().expect("unpoisoned"), ["left", "refused"]);
        assert_eq!(leaves(&lane), [0u64; 0], "and after it nothing leaves");
        assert_eq!(lane.thrown_away(), 1);
        // A copy that comes to a refused gate afterwards does not leave either, whatever number it carries.
        lane.take(first, vec![7; 60]);
        assert_eq!(leaves(&lane), [0u64; 0]);
    }

    #[test]
    fn a_lane_goes_on_at_a_later_place_and_never_at_an_earlier_one() {
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        lane.not_before(7);
        assert_eq!((lane.next(), lane.taken_to(), lane.waiting_to()), (7, 7, 7));
        assert_eq!(
            leaves(&lane),
            [0u64; 0],
            "what is written down opens nothing"
        );
        lane.not_before(3);
        assert_eq!(lane.taken_to(), 7);
        lane.take(lane.number().expect("a number"), vec![0; 60]);
        assert_eq!(
            (lane.next(), lane.taken_to()),
            (7, 8),
            "the next frame has that place"
        );
    }

    #[test]
    fn a_lane_keeps_its_places_when_it_is_asked_for_again() {
        let gate = Gate::alive(1);
        let lane = gate.lane("eth0", 1).expect("a lane");
        let first = hands(&gate, &lane, 1);
        gate.open_own(1, first).expect("opened");
        assert_eq!(leaves(&lane), [0]);
        let again = gate.lane("eth0", 1).expect("the same lane");
        assert_eq!(again.next(), 1);
        assert_eq!(gate.lanes().len(), 1);
    }
}
