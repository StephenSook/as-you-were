use std::os::fd::AsRawFd;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError};
use std::thread::JoinHandle;

use virtio_queue::desc::split::Descriptor;
use virtio_queue::{Queue, QueueOwnedT as _, QueueT};
use vm_memory::{Bytes as _, GuestAddress, GuestMemoryMmap};
use vmm_sys_util::eventfd::{EFD_NONBLOCK, EventFd};

use super::Block;
use super::inflight::Tracked;
use super::mapped::Listens;
use super::request::{self, Asked, ID_BYTES, Order};
use super::room::{Gate, Waiting};
use super::workers::Workers;
use crate::tail::KeptFree;

pub type Call = Arc<Mutex<Option<EventFd>>>;

pub struct Serving<B> {
    pub disk: Arc<B>,
    pub id: [u8; ID_BYTES],
    pub memory: Arc<GuestMemoryMmap>,
    pub workers: Arc<Workers>,
    pub gate: Arc<Gate>,
    pub mapped: Arc<super::Mapped>,
}

/// A request out of the ring, with the room for what it writes.
struct Taken {
    head: u16,
    descriptors: Vec<Descriptor>,
    asked: Asked,
    room: KeptFree,
}

struct Shared<B> {
    index: usize,
    kick: Arc<EventFd>,
    serving: Serving<B>,
    queue: Mutex<Queue>,
    call: Call,
    in_flight: Mutex<usize>,
    settled: Condvar,
    /// The ring's part of the vmm's region of what is in flight, if the
    /// session has one, and the counter the next request taken is marked
    /// with.
    tracked: Option<Tracked>,
    counter: AtomicU64,
}

/// A ring's start with the vmm's region: its part of it, the heads it marks
/// in flight to take again, and the counter to go on from.
pub struct Tracking {
    pub tracked: Tracked,
    pub again: Vec<u16>,
    pub counter: u64,
}

/// The descriptors of the chain at `head` of a ring of `size` whose table is
/// at `table`, an indirect table followed as the ring's own: for a request
/// taken again from what the region marks, as the ring's iterator would
/// give them. None for a chain the ring could not have given.
fn chain_at(memory: &GuestMemoryMmap, table: u64, size: u16, head: u16) -> Option<Vec<Descriptor>> {
    let read = |table: u64, index: u16| -> Option<Descriptor> {
        memory
            .read_obj(GuestAddress(table.checked_add(u64::from(index) * 16)?))
            .ok()
    };
    let first = read(table, head).filter(|_| head < size)?;
    let (table, size, mut at) = match first.refers_to_indirect_table() {
        true => {
            let entries = u16::try_from(first.len() / 16).ok()?;
            (first.addr().0, entries, 0)
        }
        false => (table, size, head),
    };
    let mut chain = Vec::new();
    loop {
        let descriptor = read(table, at)?;
        if chain.len() >= usize::from(size) || descriptor.refers_to_indirect_table() {
            return None;
        }
        let next = descriptor.has_next().then(|| descriptor.next());
        chain.push(descriptor);
        match next {
            Some(next) if next < size => at = next,
            Some(_) => return None,
            None => return Some(chain),
        }
    }
}

pub(super) fn locked<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

/// Why a queue takes no more requests.
#[derive(Debug, thiserror::Error)]
pub enum Broken {
    #[error(
        "the guest says {waiting} requests wait in a ring of {size}: its available index {available} is not one this ring can reach from {next}"
    )]
    Index {
        available: u16,
        next: u16,
        waiting: u16,
        size: u16,
    },
    #[error(transparent)]
    Queue(#[from] virtio_queue::Error),
}

/// Whether the ring the guest wrote is one a queue can take from: no more
/// requests wait in it than it has room for.
pub fn reachable(queue: &Queue, memory: &GuestMemoryMmap) -> Result<(), Broken> {
    let available = queue.avail_idx(memory, Ordering::Acquire)?.0;
    let next = queue.next_avail();
    let waiting = available.wrapping_sub(next);
    let size = queue.size();
    if waiting > size {
        return Err(Broken::Index {
            available,
            next,
            waiting,
            size,
        });
    }
    Ok(())
}

impl<B: Block> Shared<B> {
    fn answer(&self, head: u16, written: u32) {
        let memory = self.serving.memory.as_ref();
        // Answered only while the machine's memory is mapped: once it is let
        // go, the answer would reach memory of the storage server's own, and
        // the request stays marked in flight for the next session to do.
        self.serving.mapped.while_mapped(|| {
            let mut queue = locked(&self.queue);
            if let Some(tracked) = &self.tracked {
                tracked.answering(head);
            }
            if let Err(error) = queue.add_used(memory, head, written) {
                tracing::warn!(queue = self.index, %error, "cannot answer a request");
                if self.serving.gate.keeps_order() {
                    self.serving.gate.abandon();
                    return;
                }
            }
            #[cfg(feature = "testing")]
            super::ending::reached(super::ending::Point::Answered);
            if let Some(tracked) = &self.tracked {
                tracked.answered(head, queue.next_used());
            }
            match queue.needs_notification(memory) {
                Ok(false) => {}
                Ok(true) | Err(_) => {
                    if let Some(call) = locked(&self.call).as_ref()
                        && let Err(error) = call.write(1)
                    {
                        tracing::warn!(queue = self.index, %error, "cannot call the frontend");
                    }
                }
            }
        });
        self.settle_one();
    }

    fn settle_one(&self) {
        let mut in_flight = locked(&self.in_flight);
        *in_flight -= 1;
        if *in_flight == 0 {
            self.settled.notify_all();
        }
    }

    fn carry_out(self: &Arc<Self>, taken: Taken, done: Option<Box<dyn FnOnce() + Send>>) {
        let shared = self.clone();
        let Taken {
            head,
            descriptors,
            asked,
            room,
        } = taken;
        self.serving.workers.run(move || {
            let serving = &shared.serving;
            let answer = request::handle(
                serving.memory.as_ref(),
                serving.mapped.as_ref(),
                serving.disk.as_ref(),
                &serving.id,
                &descriptors,
                asked,
            );
            #[cfg(feature = "testing")]
            super::ending::reached(super::ending::Point::Written);
            drop(room);
            shared.answer(head, answer.written);
            if let Some(done) = done {
                done();
            }
        });
    }

    /// Takes what waits in the ring, while its memory is the machine's: in
    /// what the storage server puts there once the vmm is gone, a ring that
    /// went on to the end of its indexes has a request that nobody made, and
    /// the region would keep it as one to do again.
    fn take(self: &Arc<Self>) -> Result<bool, Broken> {
        let taken = self.serving.mapped.while_mapped(|| self.take_mapped());
        taken.unwrap_or(Ok(false))
    }

    fn take_mapped(self: &Arc<Self>) -> Result<bool, Broken> {
        let memory = self.serving.memory.as_ref();
        let mut taken = Vec::new();
        let mut waits = false;
        let more = {
            let mut queue = locked(&self.queue);
            reachable(&queue, memory)?;
            queue.disable_notification(memory)?;
            while let Some(chain) = queue.pop_descriptor_chain(memory) {
                let head = chain.head_index();
                let descriptors: Vec<Descriptor> = chain.collect();
                let asked = request::asked(memory, &descriptors);
                let writes = asked.writes(&descriptors);
                let Some(room) = self.serving.disk.keep_room(writes, self.index, &self.kick) else {
                    queue.go_to_previous_position();
                    waits = true;
                    break;
                };
                taken.push(Taken {
                    head,
                    descriptors,
                    asked,
                    room,
                });
            }
            queue.enable_notification(memory)? && !waits
        };
        if let Some(tracked) = &self.tracked
            && !self.serving.gate.keeps_order()
        {
            for Taken { head, .. } in &taken {
                tracked.taken(*head, self.counter.fetch_add(1, Ordering::Relaxed));
            }
        }
        self.dispatch(taken, false);
        Ok(more)
    }

    /// Takes again what the vmm's region marks in flight, in the order it was
    /// first taken, before anything new: marked still, it is carried out as
    /// when it was taken. Where the disk keeps the order of its requests, the
    /// gate has those of all its rings in one order.
    fn take_again(self: &Arc<Self>, heads: &[u16]) {
        let memory = self.serving.memory.as_ref();
        let (table, size) = {
            let queue = locked(&self.queue);
            (queue.desc_table(), queue.size())
        };
        let mut again = Vec::with_capacity(heads.len());
        for head in heads {
            match chain_at(memory, table, size, *head) {
                Some(descriptors) => {
                    let asked = request::asked(memory, &descriptors);
                    let writes = asked.writes(&descriptors);
                    again.push(Taken {
                        head: *head,
                        descriptors,
                        asked,
                        room: self.serving.disk.keep_room_again(writes),
                    });
                }
                None => {
                    tracing::error!(
                        queue = self.index,
                        head,
                        "a request marked in flight is not a chain the ring could have given; it is not taken again"
                    );
                }
            }
        }
        self.dispatch(again, true);
    }

    fn dispatch(self: &Arc<Self>, taken: Vec<Taken>, again: bool) {
        *locked(&self.in_flight) += taken.len();
        for taken in taken {
            if taken.asked.order() == Order::Goes && !self.serving.gate.keeps_order() {
                self.carry_out(taken, None);
                continue;
            }
            let head = taken.head;
            let span = taken.asked.span(&taken.descriptors);
            let waiting = Box::new(Held {
                shared: self.clone(),
                taken,
                span,
            });
            if let Some(tracked) = &self.tracked
                && again
                && self.serving.gate.keeps_order()
            {
                self.serving.gate.admit_again(waiting, tracked.when(head));
                continue;
            }
            if let Some(now) = self.serving.gate.admit(waiting) {
                now.go(Box::new(|| {}));
            }
        }
    }

    fn settle(&self) {
        let mut in_flight = locked(&self.in_flight);
        while *in_flight > 0 {
            in_flight = self
                .settled
                .wait(in_flight)
                .unwrap_or_else(PoisonError::into_inner);
        }
    }
}

struct Held<B> {
    shared: Arc<Shared<B>>,
    taken: Taken,
    span: std::ops::Range<u64>,
}

impl<B: Block> Waiting for Held<B> {
    fn flush(&self) -> bool {
        matches!(self.taken.asked.order(), Order::Changes { flush: true })
    }

    fn span(&self) -> std::ops::Range<u64> {
        self.span.clone()
    }

    fn changes(&self) -> bool {
        self.taken.asked.order() != Order::Goes
    }

    fn taken(&self, turn: u64) {
        if let Some(tracked) = &self.shared.tracked {
            tracked.taken(self.taken.head, turn);
        }
    }

    fn go(self: Box<Self>, done: Box<dyn FnOnce() + Send>) {
        let Self { shared, taken, .. } = *self;
        shared.carry_out(taken, Some(done));
    }

    fn drop_unanswered(self: Box<Self>) {
        self.shared.settle_one();
    }
}

pub struct Running {
    stop: EventFd,
    thread: JoinHandle<u16>,
}

impl Running {
    pub fn start<B: Block>(
        index: usize,
        queue: Queue,
        kick: EventFd,
        call: Call,
        serving: Serving<B>,
        tracking: Option<Tracking>,
    ) -> std::io::Result<Self> {
        let stop = EventFd::new(EFD_NONBLOCK)?;
        let (tracked, again, counter) = match tracking {
            Some(Tracking {
                tracked,
                again,
                counter,
            }) => (Some(tracked), again, counter),
            None => (None, Vec::new(), 1),
        };
        let shared = Arc::new(Shared {
            index,
            kick: Arc::new(kick),
            serving,
            queue: Mutex::new(queue),
            call,
            in_flight: Mutex::new(0),
            settled: Condvar::new(),
            tracked,
            counter: AtomicU64::new(counter),
        });
        let stopping = stop.try_clone()?;
        let listens = shared.serving.mapped.listens();
        let thread = std::thread::Builder::new()
            .name(format!("virtax-blk-q{index}"))
            .spawn(move || {
                shared.take_again(&again);
                shared.serving.gate.taken_again(index);
                run(&shared, &stopping, listens)
            })?;
        Ok(Self { stop, thread })
    }

    /// Has it take nothing more, without waiting for what it has taken.
    pub fn leave(&self) {
        if let Err(error) = self.stop.write(1) {
            tracing::error!(%error, "cannot stop a queue");
        }
    }

    pub fn stop(self) -> u16 {
        self.leave();
        self.thread.join().unwrap_or_else(|_| {
            tracing::error!("a queue's thread panicked");
            0
        })
    }
}

/// Takes and carries out the queue's requests whenever the guest kicks,
/// until it is stopped. A queue found broken is said to be once and takes
/// nothing more: whatever the guest writes or kicks, it waits to be stopped
/// and set up again, as a device reset does.
fn run<B: Block>(shared: &Arc<Shared<B>>, stop: &EventFd, listens: Listens) -> u16 {
    let kick = shared.kick.as_ref();
    let mut ready = true;
    let mut broken = false;
    loop {
        while ready && !broken {
            match shared.serving.gate.takes_new(shared.index, kick) {
                Ok(true) => {}
                Ok(false) => break,
                Err(error) => {
                    tracing::error!(queue = shared.index, %error, "the ring cannot wait for another");
                    break;
                }
            }
            match shared.take() {
                Ok(more) => ready = more,
                Err(error) => {
                    tracing::error!(queue = shared.index, %error, "the queue is broken; it takes no more requests until the device is set up again");
                    broken = true;
                }
            }
        }
        let mut polled = [
            libc::pollfd {
                fd: kick.as_raw_fd(),
                events: libc::POLLIN,
                revents: 0,
            },
            libc::pollfd {
                fd: stop.as_raw_fd(),
                events: libc::POLLIN,
                revents: 0,
            },
        ];
        // SAFETY: polled is an array of two pollfd that outlives the call.
        let polling = unsafe { libc::poll(polled.as_mut_ptr(), 2, -1) };
        if polling < 0 {
            if std::io::Error::last_os_error().kind() == std::io::ErrorKind::Interrupted {
                continue;
            }
            tracing::error!(queue = shared.index, "cannot wait for the queue");
            break;
        }
        if polled[1].revents != 0 {
            break;
        }
        if polled[0].revents != 0 {
            let _ = kick.read();
            ready = true;
        }
    }
    drop(listens);
    // On a save, what was taken after the vmm's stop forced the gate, and
    // held there because the disk is short of room, is sent now that nothing
    // more is taken: settle waits for every request taken, and the stop is
    // answered only once each is, so none may wait for room. At a session's
    // end the gate is abandoned first, with the machine's memory no longer
    // mapped, and this sends nothing.
    shared.serving.gate.force();
    shared.settle();
    locked(&shared.queue).next_avail()
}
