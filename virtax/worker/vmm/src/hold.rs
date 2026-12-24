//! The gate of a strict machine: nothing it sends leaves before the save that
//! holds the sending is agreed.
//!
//! A frame that waits stays what the machine made it, a waiting entry of its
//! own transmit ring, so every save of the machine carries its unsent frames
//! by itself, and a full ring brakes the machine instead of losing a frame.
//! The monitor serves such a ring itself (`vm/virtio/held.rs`); the kernel's
//! vhost never sees it.
//!
//! THE RULE. An instant is one moment at which the machine stands with its
//! devices quiet; `Still` gives it a number, and `GoOn` ends it by that
//! number, once. The frames that wait at an instant are copied under its
//! number, and only an opening that names that number or a later one lets
//! them leave: as that copy, never as the machine holds them afterwards. A
//! ring that the machine sets up again loses its copies and what was opened
//! of it.
//!
//! Why a copy: the machine runs on between the instant of a save and the
//! opening, and it may write into a frame that waits (a page of a file that
//! it sends). Bytes read at the opening could be bytes that no save holds.
//!
//! A place counts the frames of one transmit queue since the machine was made
//! and never goes back: the ring's own index is 16 bits and wraps.
//!
//! The gate never opens by itself. Whoever opens it names a place.

use std::collections::VecDeque;
use std::io::Write;
use std::os::fd::{AsRawFd, RawFd};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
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

/// More frames than a queue sends: a place has 48 bits, because that is what
/// is written down of it before each frame leaves (`crate::keep::sent`).
pub const PLACES: u64 = 1 << 48;

/// The first number of a gate's instants is the time at which it was made,
/// in milliseconds, with room for 65,536 instants in each: a gate made later
/// on the same server begins above every number that one before it gave.
fn first_instant() -> u64 {
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH);
    now.map_or(1, |now| u64::try_from(now.as_millis()).unwrap_or(1) << 16)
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
    skip: AtomicU64,
    began: AtomicU64,
    skipped: AtomicU64,
    /// The frames from `next` on as they stood at an instant, in order.
    copies: Mutex<VecDeque<Copied>>,
    copied_to: AtomicU64,
    /// The gate's: the number of the instant for which the machine stands
    /// now, 0 while it does not.
    stands: Arc<AtomicU64>,
    refused: Arc<AtomicBool>,
    wake: EventFd,
}

/// A frame that waits, as it stood in the machine's memory at an instant.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Copied {
    pub place: u64,
    /// The number of the instant at which it was copied.
    pub instant: u64,
    /// The head of its chain in the ring, by which it is found again.
    pub head: u16,
    /// Its bytes, or why the ring cannot be followed at this frame.
    pub frame: Result<Vec<u8>, &'static str>,
}

/// One transmit queue at the gate, as a state of the machine holds it.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct Stood {
    /// Which of the net's transmit queues this is, counted from 0.
    pub queue: u16,
    /// The place of the next frame to leave.
    pub next: u64,
    /// Frames below this place were made before the owner before.
    pub skip: u64,
    /// The place at which the owner of the state began.
    pub began: u64,
    /// The place up to which frames waited when the state was taken.
    pub end: u64,
}

/// The gate of one net, as a state of the machine holds it.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Kept {
    pub owner: u64,
    pub before: u64,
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

    /// The place up to which frames were copied at an instant: no opening
    /// reaches further.
    pub fn copied_to(&self) -> u64 {
        self.copied_to.load(Ordering::Acquire)
    }

    /// The number of the instant for which the machine stands now, if it
    /// stands for one: only then is what waits copied.
    pub fn stands(&self) -> Option<u64> {
        Some(self.stands.load(Ordering::Acquire)).filter(|instant| *instant != 0)
    }

    /// The frames that wait from the next place on, copied now, while the
    /// machine stands for the instant whose number they carry. A frame that
    /// an opening already reaches keeps the copy it has: that is the one
    /// whose save was agreed.
    pub fn copied(&self, frames: Vec<Copied>) {
        let mut copies = self.copies.lock().unwrap_or_else(PoisonError::into_inner);
        let (next, open_to) = (self.next(), self.open_to());
        copies.retain(|copy| copy.place >= next && copy.place < open_to);
        let from = copies.back().map_or(next, |last| last.place + 1);
        copies.extend(frames.into_iter().filter(|frame| frame.place >= from));
        let end = copies.back().map_or(next, |last| last.place + 1);
        self.copied_to.store(end, Ordering::Release);
    }

    /// The place up to which an opening that names `instant` reaches: the
    /// first frame whose copy is of a later instant, and no frame without a
    /// copy.
    fn copied_by(&self, instant: u64) -> u64 {
        let copies = self.copies.lock().unwrap_or_else(PoisonError::into_inner);
        let later = copies.iter().find(|copy| copy.instant > instant);
        later.map_or_else(|| self.copied_to(), |copy| copy.place)
    }

    /// The machine set the ring up again, or took it down: what waited in it
    /// is gone. Its copies go, and nothing that was opened of it reaches the
    /// frames of the ring that comes after.
    pub fn ring_gone(&self) {
        let mut copies = self.copies.lock().unwrap_or_else(PoisonError::into_inner);
        copies.clear();
        let next = self.next();
        self.copied_to.store(next, Ordering::Release);
        self.open_to.store(next, Ordering::Release);
        self.waiting_to.store(next, Ordering::Release);
    }

    /// The head of the chain of the frame at `place`, if that frame was
    /// copied at an instant.
    pub fn copy_at(&self, place: u64) -> Option<u16> {
        let copies = self.copies.lock().unwrap_or_else(PoisonError::into_inner);
        copies
            .front()
            .filter(|copy| copy.place == place)
            .map(|copy| copy.head)
    }

    /// Takes the copy of the frame at `place` to send it.
    pub fn take_copy(&self, place: u64) -> Option<Copied> {
        let mut copies = self.copies.lock().unwrap_or_else(PoisonError::into_inner);
        match copies.front() {
            Some(copy) if copy.place == place => copies.pop_front(),
            _ => None,
        }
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
        (next < self.open_to() && !self.refused.load(Ordering::Acquire)).then_some(next)
    }

    /// The frame at the next place was taken from the ring.
    pub fn taken(&self) {
        self.next.fetch_add(1, Ordering::AcqRel);
    }

    /// The frames before `place` were taken from the ring by a monitor
    /// before this one, which wrote that down and no more: this queue goes on
    /// at `place` if it stands before it.
    pub fn not_before(&self, place: u64) {
        self.next.fetch_max(place, Ordering::AcqRel);
        self.waiting_to.fetch_max(place, Ordering::AcqRel);
    }

    /// The way did not take a frame.
    pub fn lose(&self) {
        self.lost.fetch_add(1, Ordering::AcqRel);
    }

    /// Whether the frame at `place` is sent when it is taken from the ring:
    /// not one that was made before the owner before (see [`Kept::taken_by`]).
    pub fn sends(&self, place: u64) -> bool {
        place >= self.skip.load(Ordering::Acquire)
    }

    /// A frame was taken from the ring and not sent again.
    pub fn skip(&self) {
        self.skipped.fetch_add(1, Ordering::AcqRel);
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
            next: self.next(),
            skip: self.skip.load(Ordering::Acquire),
            began: self.began(),
            end: self.waiting_to(),
        }
    }

    /// Goes on from a state: nothing of it may leave until the gate is opened.
    fn go_on_from(&self, stood: Stood) {
        self.next.store(stood.next, Ordering::Release);
        self.skip.store(stood.skip, Ordering::Release);
        self.began.store(stood.began, Ordering::Release);
        self.waiting_to.store(stood.end, Ordering::Release);
        self.open_to.store(stood.next, Ordering::Release);
        // The frames of the state are copied when the queue starts, with the machine still standing.
        self.copies
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .clear();
        self.copied_to.store(stood.next, Ordering::Release);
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
    /// The number of the last instant. The numbers of one gate rise, and
    /// begin above those of any gate that this server made before it, so a
    /// word that names an instant of a monitor before this one names none of
    /// this one's.
    instants: AtomicU64,
    /// The instant for which the machine stands now, 0 while it does not.
    stands: Arc<AtomicU64>,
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
    pub fn closed(owner: u64) -> Arc<Self> {
        Arc::new(Self {
            owner,
            before: AtomicU64::new(0),
            lanes: Mutex::default(),
            instants: AtomicU64::new(first_instant()),
            stands: Arc::default(),
            seen: AtomicU64::new(owner),
            refused: Arc::default(),
            why: Mutex::default(),
        })
    }

    /// The machine stands from now on for a new instant: its number. What
    /// waits in its queues is copied under it as they stop.
    pub fn begin_instant(&self) -> u64 {
        let instant = self.instants.fetch_add(1, Ordering::AcqRel) + 1;
        self.stands.store(instant, Ordering::Release);
        instant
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

    /// The number of the last instant, or the one under which the frames of
    /// the state were copied that this gate went on from.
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
        for stood in kept.queues {
            self.lane(net, stood.queue)
                .map_err(GoOn::NoLane)?
                .go_on_from(stood);
        }
        Ok(())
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
            skip: AtomicU64::new(0),
            began: AtomicU64::new(0),
            skipped: AtomicU64::new(0),
            copies: Mutex::default(),
            copied_to: AtomicU64::new(0),
            stands: self.stands.clone(),
            refused: self.refused.clone(),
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

    /// Lets the frames of one queue below `place` leave that were copied at
    /// the instant `instant` or before it. An opening is never taken back.
    /// It reaches no frame without a copy, and none whose copy is of a later
    /// instant: that one's save is another, and this word does not speak of
    /// it.
    pub fn open(
        &self,
        owner: u64,
        instant: u64,
        net: &str,
        queue: u16,
        place: u64,
    ) -> Result<(), Unopened> {
        self.word_of(owner)?;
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
        lane.open_to
            .fetch_max(place.min(lane.copied_by(instant)), Ordering::AcqRel);
        let _ = lane.wake.write(1);
        drop(lanes);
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

    /// The machine stands with `waiting` frames in the queue: seen, and copied.
    fn stood(lane: &Lane, waiting: u16) {
        lane.seen(waiting);
        let frames = (0..u64::from(waiting)).map(|at| Copied {
            place: lane.next() + at,
            instant: 1,
            head: 0,
            frame: Ok(Vec::new()),
        });
        lane.copied(frames.collect());
    }

    #[test]
    fn a_gate_is_closed_when_it_is_made_and_opens_only_to_the_place_named_by_its_owner() {
        let gate = Gate::closed(7);
        let lane = gate.lane("eth0", 0).expect("a lane");
        stood(&lane, 5);
        assert_eq!(lane.may_send(), None, "a new gate lets nothing leave");
        assert_eq!(
            gate.open(6, u64::MAX, "eth0", 0, 5),
            Err(Unopened::NotTheOwner { has: 7, asked: 6 })
        );
        assert_eq!(lane.may_send(), None, "an older owner opens nothing");
        assert_eq!(
            gate.open(7, u64::MAX, "eth1", 0, 5),
            Err(Unopened::NoSuchLane {
                net: "eth1".into(),
                queue: 0
            })
        );
        gate.open(7, u64::MAX, "eth0", 0, 3)
            .expect("its owner opens it");
        for place in 0..3 {
            assert_eq!(lane.may_send(), Some(place));
            lane.taken();
        }
        assert_eq!(lane.may_send(), None, "it opens to the place named");
        gate.open(7, u64::MAX, "eth0", 0, 2).expect("a lower place");
        assert_eq!(lane.open_to(), 3, "an opening is not taken back");
    }

    #[test]
    fn an_opening_does_not_reach_a_frame_that_came_to_wait_after_the_ring_was_looked_at() {
        let gate = Gate::closed(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        stood(&lane, 2);
        gate.open(1, u64::MAX, "eth0", 0, 100)
            .expect("an opening past what waits");
        stood(&lane, 2);
        assert_eq!(lane.open_to(), 2, "the gate closes behind what waits");
        lane.taken();
        lane.taken();
        stood(&lane, 4);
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
    fn a_new_owner_sends_again_only_what_was_made_under_the_owner_before() {
        // Owner 1 made six frames; the frame at place 5 waits when its state is taken.
        let first = Kept {
            owner: 1,
            before: 0,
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
            queues,
        };
        let gate = Gate::closed(1);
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
            Gate::closed(1).go_on_from("eth0", 3, state(vec![stood(0), stood(2)])),
            Err(GoOn::Missing(1))
        ));
        assert!(matches!(
            Gate::closed(1).go_on_from("eth0", 2, state(vec![stood(0), stood(1), stood(2)])),
            Err(GoOn::Beyond { queue: 2, pairs: 2 })
        ));
        assert!(matches!(
            Gate::closed(1).go_on_from("eth0", 2, state(vec![stood(0), stood(0)])),
            Err(GoOn::Doubled(0))
        ));
        let far = Stood {
            end: PLACES,
            ..stood(1)
        };
        assert!(matches!(
            Gate::closed(1).go_on_from("eth0", 2, state(vec![stood(0), far])),
            Err(GoOn::TooFar { queue: 1, place }) if place == PLACES
        ));
        let untouched = Gate::closed(1);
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
            queues: vec![Stood {
                queue: 0,
                next: 9,
                skip: 3,
                began: 7,
                end: 12,
            }],
        };
        let own = Gate::closed(4);
        own.go_on_from("eth0", 1, saved.clone())
            .expect("its own state");
        let lane = own.lane("eth0", 0).expect("the lane");
        assert_eq!((lane.next(), lane.waiting_to(), lane.open_to()), (9, 12, 9));
        assert_eq!(
            lane.may_send(),
            None,
            "nothing leaves before the gate is opened"
        );
        assert_eq!(
            own.kept("eth0"),
            saved,
            "what it keeps is what it went on from"
        );
        assert_eq!(own.before(), 2);

        let older = Gate::closed(3);
        assert!(matches!(
            older.go_on_from("eth0", 1, saved),
            Err(GoOn::NotTaken(NotTaken::NewerOwner { saved: 4, gate: 3 }))
        ));
    }

    #[test]
    fn an_opening_of_the_owner_before_that_arrives_late_is_refused_by_its_number() {
        // Owner 1 saved with three frames waiting, and its word "open to place 3" is still on its way.
        let saved = Kept {
            owner: 1,
            before: 0,
            queues: vec![Stood {
                queue: 0,
                next: 0,
                skip: 0,
                began: 0,
                end: 3,
            }],
        };
        // Owner 2 has the machine now. The late word of owner 1 reaches its gate.
        let gate = Gate::closed(2);
        gate.go_on_from("eth0", 1, saved).expect("taken over");
        let lane = gate.lane("eth0", 0).expect("the lane");
        assert_eq!(
            gate.open(1, u64::MAX, "eth0", 0, 3),
            Err(Unopened::NotTheOwner { has: 2, asked: 1 }),
            "refused by number, whatever place it names"
        );
        assert_eq!(lane.may_send(), None, "and nothing leaves on it");
        assert_eq!(
            gate.open(1, u64::MAX, "eth0", 0, 1),
            Err(Unopened::NotTheOwner { has: 2, asked: 1 }),
            "also for a place the new owner has passed"
        );
        gate.open(2, u64::MAX, "eth0", 0, 3)
            .expect("the owner's own word is taken");
        assert_eq!(
            lane.may_send(),
            None,
            "but the frames of the state are not copied yet: the queue has not started"
        );
        // The queue starts with the machine still standing, and copies the three frames of the state.
        stood(&lane, 3);
        gate.open(2, u64::MAX, "eth0", 0, 3)
            .expect("the owner's own word opens it");
        assert_eq!(lane.may_send(), Some(0));
    }

    #[test]
    fn a_gate_that_waits_says_why_and_a_refused_gate_never_opens_again() {
        let gate = Gate::closed(2);
        let lane = gate.lane("eth0", 0).expect("a lane");
        stood(&lane, 3);
        assert_eq!(
            gate.wait(1, "x"),
            Err(Unopened::NotTheOwner { has: 2, asked: 1 })
        );
        gate.wait(2, "the neighbour does not answer")
            .expect("the saver's word");
        assert_eq!(gate.why().waiting, "the neighbour does not answer");
        assert!(!gate.refused(), "a gate that waits is not refused");
        gate.open(2, u64::MAX, "eth0", 0, 1)
            .expect("it still opens");
        assert_eq!(gate.why().waiting, "", "an opening ends the waiting");
        assert_eq!(lane.may_send(), Some(0));

        assert_eq!(
            gate.refuse(1, "an old owner's word"),
            Err(Unopened::NotTheOwner { has: 2, asked: 1 }),
            "a lower number refuses nothing"
        );
        gate.refuse(2, "the receiver said no").expect("refused");
        assert_eq!(
            lane.may_send(),
            None,
            "what was opened before leaves no more"
        );
        assert_eq!(
            gate.open(2, u64::MAX, "eth0", 0, 3),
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
        let gate = Gate::closed(2);
        let lane = gate.lane("eth0", 0).expect("a lane");
        stood(&lane, 1);
        assert_eq!(
            gate.open(3, u64::MAX, "eth0", 0, 1),
            Err(Unopened::NewerOwner { has: 2, seen: 3 })
        );
        assert!(gate.refused());
        assert_eq!(lane.may_send(), None);
        assert!(matches!(
            gate.open(2, u64::MAX, "eth0", 0, 1),
            Err(Unopened::Refused(_))
        ));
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
        let gate = Gate::closed(2);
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
        let gate = Gate::closed(2);
        assert!(matches!(
            gate.wait(3, "it only waits"),
            Err(Unopened::NewerOwner { has: 2, seen: 3 })
        ));
        assert!(gate.refused());
    }

    #[test]
    fn a_gate_keeps_the_highest_owner_number_that_was_seen_at_it() {
        let gate = Gate::closed(5);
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
    fn an_instant_ends_by_its_number_once_and_by_no_other() {
        let gate = Gate::closed(1);
        assert_eq!(gate.stands(), None);
        let first = gate.begin_instant();
        assert_eq!(gate.stands(), Some(first));
        assert!(gate.end_instant(first));
        assert_eq!(gate.stands(), None);
        // The owner makes the machine stand again. The word that ended the first instant arrives once more.
        let second = gate.begin_instant();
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

    #[test]
    fn a_gate_s_instants_lie_above_those_of_a_gate_made_before_it() {
        let before = Gate::closed(1);
        let mut last = 0;
        for _ in 0..1000 {
            last = before.begin_instant();
        }
        std::thread::sleep(std::time::Duration::from_millis(2));
        let after = Gate::closed(1);
        assert!(after.instant() > last);
    }

    #[test]
    fn a_lane_goes_on_at_a_later_place_and_never_at_an_earlier_one() {
        let gate = Gate::closed(1);
        let lane = gate.lane("eth0", 0).expect("a lane");
        lane.not_before(7);
        assert_eq!((lane.next(), lane.waiting_to()), (7, 7));
        assert_eq!(lane.may_send(), None, "what is written down opens nothing");
        lane.not_before(3);
        assert_eq!(lane.next(), 7);
    }

    #[test]
    fn a_lane_keeps_its_places_when_it_is_asked_for_again() {
        let gate = Gate::closed(1);
        let lane = gate.lane("eth0", 1).expect("a lane");
        stood(&lane, 1);
        gate.open(1, u64::MAX, "eth0", 1, 1).expect("opened");
        lane.taken();
        let again = gate.lane("eth0", 1).expect("the same lane");
        assert_eq!(again.next(), 1);
        assert_eq!(gate.lanes().len(), 1);
    }
}
