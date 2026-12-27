use std::collections::{BTreeMap, BTreeSet, VecDeque};
use std::ffi::CString;
use std::os::unix::ffi::OsStrExt;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError, Weak};
use std::time::Duration;

use vmm_sys_util::eventfd::EventFd;

/// How much of a live layer's log may wait to be pushed to the pool before its
/// disk's writes wait.
pub const BUDGET: u64 = 2 << 30;
const LOOK: Duration = Duration::from_millis(100);
const LEAST_RESERVE: u64 = 20 << 30;

/// What the file system the local layers are on has free, of how much.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Free {
    pub free: u64,
    pub total: u64,
}

pub trait Room: Send + Sync + 'static {
    fn free(&self) -> std::io::Result<Free>;
}

/// The room on the file system at a path.
pub struct FileSystem(pub PathBuf);

impl Room for FileSystem {
    fn free(&self) -> std::io::Result<Free> {
        let path = CString::new(self.0.as_os_str().as_bytes()).map_err(std::io::Error::other)?;
        // SAFETY: an all-zero statvfs is a valid value for the kernel to fill in.
        let mut seen: libc::statvfs = unsafe { std::mem::zeroed() };
        // SAFETY: path is nul-terminated and seen outlives the call.
        if unsafe { libc::statvfs(path.as_ptr(), &raw mut seen) } != 0 {
            return Err(std::io::Error::last_os_error());
        }
        let unit = seen.f_frsize;
        Ok(Free {
            free: seen.f_bavail.saturating_mul(unit),
            total: seen.f_blocks.saturating_mul(unit),
        })
    }
}

/// What the local file system keeps free for the worker's own state: 20 GiB or
/// 2% of it, whichever is more.
pub fn reserve(total: u64) -> u64 {
    #[cfg(feature = "testing")]
    {
        let set = RESERVE_FOR_TESTS.load(std::sync::atomic::Ordering::Relaxed);
        if set > 0 {
            return set;
        }
    }
    LEAST_RESERVE.max(total / 50)
}

/// The reserve a test sets in place of the usual, for a test whose local
/// store is on a file system smaller than the usual reserve; 0 for none.
#[cfg(feature = "testing")]
static RESERVE_FOR_TESTS: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);

/// Sets the reserve every storage server of this process keeps, for tests.
#[cfg(feature = "testing")]
pub fn reserve_for_tests(bytes: u64) {
    RESERVE_FOR_TESTS.store(bytes, std::sync::atomic::Ordering::Relaxed);
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Short {
    Layer { unpushed: u64, budget: u64 },
    Local { free: u64, reserve: u64 },
}

impl std::fmt::Display for Short {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Layer { unpushed, budget } => write!(
                f,
                "its live layer has {} MiB not yet in the pool, past its {} MiB",
                unpushed >> 20,
                budget >> 20
            ),
            Self::Local { free, reserve } => write!(
                f,
                "the worker's disk has {} MiB free, under the {} MiB it keeps",
                free >> 20,
                reserve >> 20
            ),
        }
    }
}

/// A request of a disk, of any of its queues: it may wait for room, or for a
/// request before it.
pub trait Waiting: Send {
    fn flush(&self) -> bool;
    /// The bytes of the disk it touches.
    fn span(&self) -> std::ops::Range<u64> {
        0..u64::MAX
    }
    /// Whether it changes the disk: one that does may wait for room.
    fn changes(&self) -> bool {
        true
    }
    /// It is the `turn`th request the disk takes, where the order is kept.
    fn taken(&self, _turn: u64) {}
    /// Carries the request out and answers it, then calls `done`.
    fn go(self: Box<Self>, done: Box<dyn FnOnce() + Send>);
    /// Lets the request go without answering it or touching the machine's memory.
    fn drop_unanswered(self: Box<Self>);
}

#[derive(Default)]
struct Signal {
    woken: Mutex<bool>,
    wake: Condvar,
}

impl Signal {
    fn notify(&self) {
        *locked(&self.woken) = true;
        self.wake.notify_all();
    }

    fn wait(&self, at_most: Duration) {
        let woken = locked(&self.woken);
        let (mut woken, _) = self
            .wake
            .wait_timeout_while(woken, at_most, |woken| !*woken)
            .unwrap_or_else(PoisonError::into_inner);
        *woken = false;
    }
}

fn locked<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

/// What a request does, and its turn among the disk's requests.
struct Work {
    turn: u64,
    /// The turn it was first taken in, which is one of a former session if
    /// that left it open.
    first: u64,
    span: std::ops::Range<u64>,
    changes: bool,
    flush: bool,
}

impl Work {
    /// Whether `later`, still held, waits until the answer of this one, held
    /// before it or on its way, is in the used ring. A crash leaves this one
    /// open and it is done again: a later change of the same place that was
    /// answered by then would be undone. A flush waits for every change
    /// before it, and doing it again harms nothing.
    fn holds(&self, later: &Work) -> bool {
        if self.flush {
            return false;
        }
        if later.flush {
            return self.changes && (self.first, self.turn) < (later.first, later.turn);
        }
        (self.changes || later.changes)
            && self.span.start < later.span.end
            && later.span.start < self.span.end
    }
}

#[derive(Default)]
struct Holding {
    short: Option<Short>,
    held: VecDeque<(Work, Box<dyn Waiting>)>,
    going: Vec<Work>,
    turns: u64,
    forced: bool,
    /// Whether it was said that the disk's writes wait for room.
    said: bool,
    /// The session ended: the machine's memory is no longer mapped, so
    /// nothing held or held from now on is carried out.
    abandoned: bool,
    /// The rings with requests of a former session that are not all taken
    /// again yet, and what wakes the rings that wait for them.
    behind: BTreeSet<usize>,
    wakes: BTreeMap<usize, EventFd>,
}

impl Holding {
    fn waits_for_room(&self, work: &Work) -> bool {
        work.changes && self.short.is_some() && !self.forced
    }

    /// The next held request where only room is waited for: a flush goes once
    /// all that was sent before it is done.
    fn next(&self) -> Option<usize> {
        let (work, _) = self.held.front()?;
        (!self.waits_for_room(work) && (!work.flush || self.going.is_empty())).then_some(0)
    }

    /// The first held request that need not wait any more. What a former
    /// session left open goes once each ring's is here, unless a ring is
    /// stopped before that.
    fn ready(&self) -> Option<usize> {
        if !self.behind.is_empty() && !self.forced {
            return None;
        }
        (0..self.held.len()).find(|at| {
            let (work, _) = &self.held[*at];
            !self.waits_for_room(work)
                && !self.going.iter().any(|before| before.holds(work))
                && !self.held.range(..at).any(|(before, _)| before.holds(work))
        })
    }
}

/// One disk's writes: they go on while there is room, and wait in order, one
/// behind the other, while there is not.
pub struct Gate {
    name: String,
    unpushed: Box<dyn Fn() -> u64 + Send + Sync>,
    holding: Mutex<Holding>,
    /// A ring has taken again what was left open in it.
    again: Condvar,
    /// Whether a request waits for the answers of those before it, as one of
    /// a disk that goes on after a crash of the server's Linux has to.
    ordered: AtomicBool,
}

impl Gate {
    /// The disk's open requests are done again after a crash: from here on
    /// one waits for those it must not overtake.
    pub fn keep_order(&self) {
        self.ordered.store(true, Ordering::Relaxed);
    }

    pub fn keeps_order(&self) -> bool {
        self.ordered.load(Ordering::Relaxed)
    }

    /// Rings `rings` have requests a former session left open, the last of
    /// them taken in turn `last`.
    pub fn left_open(&self, rings: impl Iterator<Item = usize>, last: u64) {
        let mut holding = locked(&self.holding);
        holding.behind = rings.collect();
        holding.wakes.clear();
        holding.turns = holding.turns.max(last);
    }

    /// Ring `ring` has taken again all that was left open in it.
    pub fn taken_again(self: &Arc<Self>, ring: usize) {
        let wakes = {
            let mut holding = locked(&self.holding);
            holding.behind.remove(&ring);
            self.again.notify_all();
            match holding.behind.is_empty() {
                true => std::mem::take(&mut holding.wakes),
                false => return,
            }
        };
        self.release();
        for wake in wakes.into_values() {
            if let Err(error) = wake.write(1) {
                tracing::error!(volume = %self.name, %error, "a ring that waited for another cannot be woken");
            }
        }
    }

    /// Waits until each ring that `runs` has taken again what was left open in
    /// it, which it does before anything else: what a stop sends on would
    /// overtake it. One that does not run is not waited for, as the caller is
    /// who starts it.
    pub fn wait_taken_again(&self, runs: impl Fn(usize) -> bool) {
        let holding = locked(&self.holding);
        let (holding, _) = self
            .again
            .wait_timeout_while(holding, crate::blocks::SERVED, |holding| {
                holding.behind.iter().any(|ring| runs(*ring))
            })
            .unwrap_or_else(PoisonError::into_inner);
        if !holding.behind.is_empty() {
            tracing::warn!(volume = %self.name, behind = ?holding.behind, "a queue is stopped before those behind are there again: what they left open is done after what this one has");
        }
    }

    /// Whether ring `ring` may take new requests: once every ring has taken again
    /// what was left open. One of those can have reached the disk before, so
    /// a new request may see it, and a change after that would be undone.
    /// If not, `wake` is written to once it may.
    pub fn takes_new(&self, ring: usize, wake: &EventFd) -> std::io::Result<bool> {
        let mut holding = locked(&self.holding);
        if holding.behind.is_empty() {
            return Ok(true);
        }
        // Each time: a ring that was stopped since can have another one now.
        if holding.wakes.insert(ring, wake.try_clone()?).is_none() {
            tracing::info!(volume = %self.name, ring, behind = ?holding.behind, "the ring's new requests wait until those behind have taken again what a former session left open");
        }
        Ok(false)
    }

    /// Takes a request, and carries it out once no request before it holds it
    /// back and, if it changes the disk, there is room. Where the order is
    /// kept it is never given back, as the gate has to know when its answer is
    /// in the used ring; else it is, to be carried out at once, unless it waits
    /// for room.
    pub fn admit(self: &Arc<Self>, request: Box<dyn Waiting>) -> Option<Box<dyn Waiting>> {
        self.admit_as(request, None)
    }

    /// Takes a request again that a former session took in turn `first` and
    /// left open: all of those go in the order they had, whichever ring is
    /// there again before the others. For a disk whose order is kept.
    pub fn admit_again(self: &Arc<Self>, request: Box<dyn Waiting>, first: u64) {
        self.admit_as(request, Some(first));
    }

    fn admit_as(
        self: &Arc<Self>,
        request: Box<dyn Waiting>,
        first: Option<u64>,
    ) -> Option<Box<dyn Waiting>> {
        {
            let mut holding = locked(&self.holding);
            if holding.abandoned {
                drop(holding);
                request.drop_unanswered();
                return None;
            }
            if !self.keeps_order() && holding.short.is_none() && holding.held.is_empty() {
                return Some(request);
            }
            holding.turns += 1;
            let turn = holding.turns;
            if first.is_none() && self.keeps_order() {
                request.taken(turn);
            }
            let work = Work {
                turn,
                first: first.unwrap_or(turn),
                span: request.span(),
                changes: request.changes(),
                flush: request.flush(),
            };
            if holding.waits_for_room(&work) && !holding.said {
                holding.said = true;
                tracing::info!(volume = %self.name, why = %holding.short.map(|short| short.to_string()).unwrap_or_default(), "the disk's writes wait for room");
            }
            let at = match first {
                Some(first) => holding
                    .held
                    .partition_point(|(held, _)| held.first <= first),
                None => holding.held.len(),
            };
            holding.held.insert(at, (work, request));
        }
        self.release();
        None
    }

    /// Sends what need not wait any more.
    fn release(self: &Arc<Self>) {
        loop {
            let (turn, request) = {
                let mut holding = locked(&self.holding);
                let ready = match self.keeps_order() {
                    true => holding.ready(),
                    false => holding.next(),
                };
                let Some((work, request)) = ready.and_then(|at| holding.held.remove(at)) else {
                    if holding.forced && holding.held.is_empty() && holding.going.is_empty() {
                        holding.forced = false;
                    }
                    return;
                };
                let turn = work.turn;
                holding.going.push(work);
                if holding.said && !holding.held.iter().any(|(work, _)| work.changes) {
                    holding.said = false;
                    tracing::info!(volume = %self.name, "the disk's writes go on");
                }
                (turn, request)
            };
            let gate = Arc::downgrade(self);
            request.go(Box::new(move || {
                if let Some(gate) = gate.upgrade() {
                    locked(&gate.holding).going.retain(|work| work.turn != turn);
                    gate.release();
                }
            }));
        }
    }

    /// Sends everything that waits on, room or not: the machine's vmm stops the
    /// disk's queues and expects every request it handed over to be answered.
    pub fn force(self: &Arc<Self>) {
        {
            let mut holding = locked(&self.holding);
            if holding.abandoned {
                drop(holding);
                self.abandon();
                return;
            }
            if holding.held.is_empty() {
                return;
            }
            tracing::info!(volume = %self.name, held = holding.held.len(), "the vmm stops the disk's queues; what waits is written now");
            holding.forced = true;
        }
        self.release();
    }

    /// Lets go of everything that waits, unanswered, and of anything held
    /// from now on: the vmm is gone and the machine's memory is no longer
    /// mapped, so what a request would write is not the machine's. A force
    /// after it sends nothing.
    pub fn abandon(&self) {
        let held: Vec<Box<dyn Waiting>> = {
            let mut holding = locked(&self.holding);
            holding.abandoned = true;
            holding.held.drain(..).map(|(_, request)| request).collect()
        };
        if !held.is_empty() {
            tracing::info!(volume = %self.name, dropped = held.len(), "the vmm is gone; what waited is dropped unanswered");
        }
        for request in held {
            request.drop_unanswered();
        }
    }

    fn look(self: &Arc<Self>, local: Option<Short>, budget: u64) {
        let short = local.or_else(|| {
            let unpushed = (self.unpushed)();
            (unpushed > budget).then_some(Short::Layer { unpushed, budget })
        });
        locked(&self.holding).short = short;
        self.release();
    }
}

/// Looks at the room every 100 ms and lets each disk's writes go on when there
/// is room for them.
pub struct Watcher {
    room: Arc<dyn Room>,
    budget: u64,
    gates: Mutex<Vec<Weak<Gate>>>,
    signal: Arc<Signal>,
    seen: Mutex<Option<Seen>>,
    last_free: Mutex<Option<Free>>,
}

#[derive(Debug, Clone, Copy, Default)]
pub struct WatcherStats {
    pub writes_waiting: u64,
    pub volumes_waiting: u64,
    pub local_total: Option<u64>,
    pub local_free: Option<u64>,
}

type Seen = Box<dyn Fn(Free, u64) + Send + Sync>;

impl Watcher {
    pub fn start(room: Arc<dyn Room>, budget: u64) -> std::io::Result<Arc<Self>> {
        let watcher = Arc::new(Self {
            room,
            budget,
            gates: Mutex::new(Vec::new()),
            signal: Arc::new(Signal::default()),
            seen: Mutex::new(None),
            last_free: Mutex::new(None),
        });
        let watching = Arc::downgrade(&watcher);
        let signal = watcher.signal.clone();
        std::thread::Builder::new()
            .name("virtax-blk-room".into())
            .spawn(move || {
                while let Some(watcher) = watching.upgrade() {
                    watcher.look();
                    drop(watcher);
                    signal.wait(LOOK);
                }
            })?;
        Ok(watcher)
    }

    pub fn gate(
        &self,
        name: String,
        unpushed: impl Fn() -> u64 + Send + Sync + 'static,
    ) -> Arc<Gate> {
        let gate = Arc::new(Gate {
            name,
            unpushed: Box::new(unpushed),
            holding: Mutex::new(Holding::default()),
            again: Condvar::new(),
            ordered: AtomicBool::new(false),
        });
        locked(&self.gates).push(Arc::downgrade(&gate));
        self.signal.notify();
        gate
    }

    /// Has each disk served now keep the order of its requests.
    #[cfg(test)]
    pub fn keep_order(&self) {
        for gate in locked(&self.gates).iter().filter_map(Weak::upgrade) {
            gate.keep_order();
        }
    }

    /// Has `seen` told what the disk has free and the reserve, every time the
    /// watcher looks.
    pub fn tell_room(&self, seen: impl Fn(Free, u64) + Send + Sync + 'static) {
        *locked(&self.seen) = Some(Box::new(seen));
    }

    pub fn stats(&self) -> WatcherStats {
        let last = *locked(&self.last_free);
        let gates: Vec<Arc<Gate>> = locked(&self.gates)
            .iter()
            .filter_map(Weak::upgrade)
            .collect();
        let mut writes_waiting = 0u64;
        let mut volumes_waiting = 0u64;
        for gate in gates {
            let holding = locked(&gate.holding);
            let waits = |(work, _): &&(Work, _)| holding.waits_for_room(work);
            let held = holding.held.iter().filter(waits).count() as u64;
            writes_waiting = writes_waiting.saturating_add(held);
            if holding.short.is_some() || held > 0 {
                volumes_waiting += 1;
            }
        }
        WatcherStats {
            writes_waiting,
            volumes_waiting,
            local_total: last.map(|f| f.total),
            local_free: last.map(|f| f.free),
        }
    }

    fn look(&self) {
        let local = match self.room.free() {
            Ok(free) => {
                *locked(&self.last_free) = Some(free);
                let reserve = reserve(free.total);
                if let Some(seen) = locked(&self.seen).as_ref() {
                    seen(free, reserve);
                }
                (free.free < reserve).then_some(Short::Local {
                    free: free.free,
                    reserve,
                })
            }
            Err(error) => {
                tracing::warn!(%error, "cannot see the room on the worker's disk");
                None
            }
        };
        let gates: Vec<Arc<Gate>> = {
            let mut gates = locked(&self.gates);
            gates.retain(|gate| gate.strong_count() > 0);
            gates.iter().filter_map(Weak::upgrade).collect()
        };
        for gate in gates {
            gate.look(local, self.budget);
        }
    }
}

impl Drop for Watcher {
    fn drop(&mut self) {
        self.signal.notify();
    }
}
