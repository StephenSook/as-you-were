use std::fs::File;
use std::os::fd::AsRawFd;
use std::sync::{Arc, Condvar, Mutex};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

use virtio_queue::{Queue, QueueT};
use vm_memory::{Bytes, GuestAddress, GuestMemoryMmap};

use super::ring::{self, Stop};
use super::{
    Activated, Activation, Active, Backend, Ending, Position, Positions, RING_EVENT_IDX,
    RING_INDIRECT_DESC, VERSION_1,
};
use crate::keep::plugged::Kept;
use crate::proto::{kept, saved};
use crate::vm::bus::lock;

pub const BLOCK: u64 = 128 << 20;
const QUEUE_SIZE: u16 = 128;
const UNPLUGGED_INACCESSIBLE: u64 = 1 << 1;
const CONFIG: usize = 56;
const REQUEST: usize = 24;
const RESPONSE: u32 = 10;
const ANSWER: usize = RESPONSE as usize;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Request {
    Plug { at: u64, blocks: u64 },
    Unplug { at: u64, blocks: u64 },
    UnplugAll,
    State { at: u64, blocks: u64 },
}

impl Request {
    fn read(bytes: &[u8; REQUEST]) -> Option<Self> {
        let kind = u16::from_le_bytes([bytes[0], bytes[1]]);
        let at = u64::from_le_bytes(bytes[8..16].try_into().ok()?);
        let blocks = u64::from(u16::from_le_bytes([bytes[16], bytes[17]]));
        match kind {
            0 => Some(Self::Plug { at, blocks }),
            1 => Some(Self::Unplug { at, blocks }),
            2 => Some(Self::UnplugAll),
            3 => Some(Self::State { at, blocks }),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum State {
    Plugged,
    Unplugged,
    Mixed,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Response {
    Ack,
    Nack,
    Error,
    State(State),
}

impl Response {
    fn bytes(self) -> [u8; ANSWER] {
        let (kind, state) = match self {
            Self::Ack => (0u16, 0u16),
            Self::Nack => (1, 0),
            Self::Error => (3, 0),
            Self::State(State::Plugged) => (0, 0),
            Self::State(State::Unplugged) => (0, 1),
            Self::State(State::Mixed) => (0, 2),
        };
        let mut bytes = [0; ANSWER];
        bytes[0..2].copy_from_slice(&kind.to_le_bytes());
        bytes[8..10].copy_from_slice(&state.to_le_bytes());
        bytes
    }
}

pub struct Region {
    pub at: u64,
    pub size: u64,
    pub file: Arc<File>,
    pub offset: u64,
    pub giver: Arc<crate::vm::memory::Giver>,
}

struct Blocks {
    at: u64,
    plugged: Vec<bool>,
    requested: u64,
    giver: Arc<crate::vm::memory::Giver>,
    offset: u64,
}

impl Blocks {
    fn save(&self) -> saved::Plugged {
        let mut bits = vec![0u8; self.plugged.len().div_ceil(8)];
        for (index, plugged) in self.plugged.iter().enumerate() {
            if *plugged {
                bits[index / 8] |= 1 << (index % 8);
            }
        }
        saved::Plugged {
            requested: self.requested,
            blocks: bits,
        }
    }

    fn size(&self) -> u64 {
        self.plugged.len() as u64 * BLOCK
    }

    fn plugged_size(&self) -> u64 {
        self.plugged.iter().filter(|plugged| **plugged).count() as u64 * BLOCK
    }

    fn range(&self, at: u64, blocks: u64) -> Option<std::ops::Range<usize>> {
        let offset = at.checked_sub(self.at)?;
        if !offset.is_multiple_of(BLOCK) || blocks == 0 {
            return None;
        }
        let first = usize::try_from(offset / BLOCK).ok()?;
        let end = first.checked_add(usize::try_from(blocks).ok()?)?;
        (end <= self.plugged.len()).then_some(first..end)
    }

    fn give_back(&self, range: std::ops::Range<usize>) {
        let start = self.offset + range.start as u64 * BLOCK;
        let length = range.len() as u64 * BLOCK;
        self.giver.give_back(start, length);
    }

    fn answer(&mut self, request: Request) -> Response {
        match request {
            Request::Plug { at, blocks } => {
                let Some(range) = self.range(at, blocks) else {
                    return Response::Error;
                };
                if self.plugged[range.clone()].iter().any(|plugged| *plugged) {
                    return Response::Error;
                }
                if self.plugged_size() + blocks * BLOCK > self.requested {
                    return Response::Nack;
                }
                self.plugged[range].fill(true);
                Response::Ack
            }
            Request::Unplug { at, blocks } => {
                let Some(range) = self.range(at, blocks) else {
                    return Response::Error;
                };
                if self.plugged[range.clone()].iter().any(|plugged| !*plugged) {
                    return Response::Error;
                }
                self.give_back(range.clone());
                self.plugged[range].fill(false);
                Response::Ack
            }
            Request::UnplugAll => {
                self.give_back(0..self.plugged.len());
                self.plugged.fill(false);
                Response::Ack
            }
            Request::State { at, blocks } => {
                let Some(range) = self.range(at, blocks) else {
                    return Response::Error;
                };
                let blocks = &self.plugged[range];
                Response::State(if blocks.iter().all(|plugged| *plugged) {
                    State::Plugged
                } else if blocks.iter().all(|plugged| !*plugged) {
                    State::Unplugged
                } else {
                    State::Mixed
                })
            }
        }
    }

    fn config(&self) -> [u8; CONFIG] {
        let mut config = [0; CONFIG];
        let size = self.size();
        for (at, value) in [
            (0, BLOCK),
            (16, self.at),
            (24, size),
            (32, size),
            (40, self.plugged_size()),
            (48, self.requested),
        ] {
            config[at..at + 8].copy_from_slice(&value.to_le_bytes());
        }
        config
    }
}

pub struct Plugged {
    blocks: Mutex<Blocks>,
    /// Where the blocks are written: taken only with `blocks` held.
    kept: Mutex<Option<Kept>>,
    changed: Condvar,
    told: tokio::sync::watch::Sender<u64>,
    /// Whether the state restored asked for less than it had plugged, and
    /// was raised to it: the guest, which read the lower ask before, is to
    /// be told its configuration changed.
    raised: std::sync::atomic::AtomicBool,
}

impl Plugged {
    pub fn new(region: Region, told: tokio::sync::watch::Sender<u64>) -> Self {
        let count = usize::try_from(region.size / BLOCK).unwrap_or(0);
        Self {
            blocks: Mutex::new(Blocks {
                at: region.at,
                plugged: vec![false; count],
                requested: 0,
                giver: region.giver,
                offset: region.offset,
            }),
            kept: Mutex::new(None),
            changed: Condvar::new(),
            told,
            raised: std::sync::atomic::AtomicBool::new(false),
        }
    }

    /// Writes the blocks to `kept`, as they are unless they come back from
    /// it, and each change of them from now on before the machine sees it.
    pub fn keep(&self, kept: Kept, back: bool) {
        let blocks = lock(&self.blocks);
        *lock(&self.kept) = Some(kept);
        if !back {
            self.changed(&blocks);
        }
    }

    fn changed(&self, blocks: &Blocks) {
        if let Some(kept) = &mut *lock(&self.kept) {
            kept.changed(blocks.save());
        }
    }

    pub fn size(&self) -> u64 {
        lock(&self.blocks).size()
    }

    pub fn plugged(&self) -> u64 {
        lock(&self.blocks).plugged_size()
    }

    pub fn requested(&self) -> u64 {
        lock(&self.blocks).requested
    }

    pub fn request(&self, size: u64) {
        let mut blocks = lock(&self.blocks);
        blocks.requested = size;
        self.changed(&blocks);
    }

    /// Asks no longer for less than the machine has plugged: a shrink its
    /// guest did not follow within the wait is not pressed on the guest
    /// after the answer. Whether it was one.
    pub fn keep_what_is_plugged(&self) -> bool {
        let mut blocks = lock(&self.blocks);
        let plugged = blocks.plugged_size();
        let pressed = blocks.requested < plugged;
        if pressed {
            blocks.requested = plugged;
            self.changed(&blocks);
        }
        pressed
    }

    pub fn settle(&self, patience: Duration) -> u64 {
        let deadline = Instant::now() + patience;
        let mut blocks = lock(&self.blocks);
        while blocks.plugged_size() != blocks.requested {
            let left = deadline.saturating_duration_since(Instant::now());
            if left.is_zero() {
                break;
            }
            blocks = self
                .changed
                .wait_timeout(blocks, left)
                .unwrap_or_else(std::sync::PoisonError::into_inner)
                .0;
        }
        blocks.plugged_size()
    }

    /// Answers the request `bytes`, which stands at `position` of the
    /// available ring with the descriptor `head`. One that changes the blocks
    /// is written down with its answer: a machine that comes back asks it
    /// again when the answer did not reach it, and gets that answer.
    fn answer(&self, bytes: &[u8; REQUEST], position: u16, head: u16) -> [u8; ANSWER] {
        let (response, changed) = {
            let mut blocks = lock(&self.blocks);
            let mut kept = lock(&self.kept);
            if let Some(answer) = kept
                .as_mut()
                .and_then(|kept| kept.again(position, head, bytes))
                .and_then(|answer| answer.try_into().ok())
            {
                tracing::info!("a request for memory is given the answer it had");
                return answer;
            }
            let before = blocks.plugged_size();
            let response =
                Request::read(bytes).map_or(Response::Error, |request| blocks.answer(request));
            let changed = blocks.plugged_size() != before;
            if changed && let Some(kept) = &mut *kept {
                kept.answered(
                    blocks.save(),
                    kept::MemoryRequest {
                        position: u32::from(position),
                        head: u32::from(head),
                        request: bytes.to_vec(),
                        answer: response.bytes().to_vec(),
                    },
                );
            }
            (response.bytes(), changed)
        };
        if changed {
            self.changed.notify_all();
            self.told.send_modify(|count| *count += 1);
        }
        response
    }

    pub fn save(&self) -> saved::Plugged {
        lock(&self.blocks).save()
    }

    /// The machine reset the device.
    fn anew(&self) {
        if let Some(kept) = &mut *lock(&self.kept) {
            kept.anew();
        }
    }

    /// The machine comes back, and goes on with `queue`.
    fn comes_back(&self, queue: &Queue, memory: &GuestMemoryMmap) -> anyhow::Result<()> {
        let Some(kept) = &mut *lock(&self.kept) else {
            return Ok(());
        };
        let first = first(queue, memory);
        let first = first.as_ref().map(|(head, request)| (*head, &request[..]));
        kept.owes(queue.next_avail(), first)
    }

    pub fn restore(&self, saved: &saved::Plugged) -> anyhow::Result<()> {
        let mut blocks = lock(&self.blocks);
        anyhow::ensure!(
            saved.blocks.len() == blocks.plugged.len().div_ceil(8),
            "the state's memory to grow into has {} bytes of blocks where the machine has {}",
            saved.blocks.len(),
            blocks.plugged.len().div_ceil(8)
        );
        for (index, plugged) in blocks.plugged.iter_mut().enumerate() {
            *plugged = saved.blocks[index / 8] & (1 << (index % 8)) != 0;
        }
        // Never less than the state has plugged: a shrink its guest had not
        // followed when it was saved is not pressed on it again.
        let asked = saved.requested.min(blocks.size());
        blocks.requested = asked.max(blocks.plugged_size());
        self.raised.store(
            asked < blocks.requested,
            std::sync::atomic::Ordering::Release,
        );
        self.changed(&blocks);
        Ok(())
    }

    /// Whether the state restored was raised to what it has plugged, once.
    pub fn take_raised(&self) -> bool {
        self.raised.swap(false, std::sync::atomic::Ordering::AcqRel)
    }
}

struct Worker {
    stop: Stop,
    thread: JoinHandle<Queue>,
}

pub struct Mem {
    plugged: Arc<Plugged>,
    worker: Option<Worker>,
}

impl Mem {
    pub fn new(plugged: Arc<Plugged>) -> Self {
        Self {
            plugged,
            worker: None,
        }
    }

    fn stop(&mut self) -> Ending {
        let mut ending = Ending::default();
        if let Some(worker) = self.worker.take() {
            worker.stop.set();
            ending.join(worker.thread);
        }
        ending
    }
}

impl Backend for Mem {
    fn id(&self) -> u16 {
        24
    }

    fn class(&self) -> u32 {
        0x05_80_00
    }

    fn features(&self) -> u64 {
        VERSION_1 | RING_EVENT_IDX | RING_INDIRECT_DESC | UNPLUGGED_INACCESSIBLE
    }

    fn queues(&self) -> u16 {
        1
    }

    fn queue_size(&self) -> u16 {
        QUEUE_SIZE
    }

    fn read_config(&self, offset: u64, data: &mut [u8]) {
        let config = lock(&self.plugged.blocks).config();
        for (index, byte) in data.iter_mut().enumerate() {
            *byte = usize::try_from(offset)
                .ok()
                .and_then(|offset| config.get(offset + index))
                .copied()
                .unwrap_or(0);
        }
    }

    fn activate(&mut self, activation: Activation) -> anyhow::Result<()> {
        self.stop().end();
        // The vmm before may have ended after the reset and before this was
        // written.
        if activation.activated == Activated::ByDriver {
            self.plugged.anew();
        }
        let Some(active) = activation.queues.into_iter().next().flatten() else {
            return Ok(());
        };
        if activation.activated == Activated::FromState {
            self.plugged.comes_back(&active.queue, &activation.memory)?;
        }
        let stop = Stop::new()?;
        let serving = Serving {
            memory: activation.memory,
            plugged: self.plugged.clone(),
            stop: stop.clone(),
            active,
        };
        let thread = std::thread::Builder::new()
            .name("virtax-mem".into())
            .spawn(move || serving.run())?;
        self.worker = Some(Worker { stop, thread });
        Ok(())
    }

    fn quiesce(&mut self) -> anyhow::Result<Positions> {
        let Some(worker) = self.worker.take() else {
            return Ok(vec![None]);
        };
        worker.stop.set();
        let queue = worker
            .thread
            .join()
            .map_err(|_| anyhow::anyhow!("the memory device's queue thread panicked"))?;
        Ok(vec![Some(Position::of(&queue))])
    }

    fn reset(&mut self) -> Ending {
        // What its queue still had is answered first.
        let (mut ending, plugged) = (self.stop(), self.plugged.clone());
        ending.then(move || plugged.anew());
        ending
    }

    fn save_more(&self, device: &mut saved::Device) {
        device.plugged = Some(self.plugged.save());
    }

    fn restore_more(&mut self, device: &saved::Device) -> anyhow::Result<()> {
        match &device.plugged {
            Some(plugged) => self.plugged.restore(plugged)?,
            None => anyhow::bail!("the state of the memory device has no blocks"),
        }
        // The vmm before may have ended after a reset and before the last
        // answer went with it. The next queue begins at place 0 again, and
        // it has to be gone before a vmm finds that one started.
        if !super::started(device) {
            self.plugged.anew();
        }
        Ok(())
    }
}

impl Drop for Mem {
    fn drop(&mut self) {
        self.stop().end();
    }
}

struct Serving {
    memory: GuestMemoryMmap,
    plugged: Arc<Plugged>,
    stop: Stop,
    active: Active,
}

impl Serving {
    fn run(mut self) -> Queue {
        if let Err(error) = self.serve() {
            tracing::warn!(%error, "the memory device's queue failed");
        }
        loop {
            let mut polled = [
                libc::pollfd {
                    fd: self.active.kick.as_raw_fd(),
                    events: libc::POLLIN,
                    revents: 0,
                },
                libc::pollfd {
                    fd: self.stop.fd(),
                    events: libc::POLLIN,
                    revents: 0,
                },
            ];
            // SAFETY: polled is a valid array of two pollfd that outlives the call.
            let ready = unsafe { libc::poll(polled.as_mut_ptr(), 2, -1) };
            if ready < 0 {
                if std::io::Error::last_os_error().kind() == std::io::ErrorKind::Interrupted {
                    continue;
                }
                break;
            }
            if polled[1].revents != 0 {
                break;
            }
            if polled[0].revents != 0 {
                let _ = self.active.kick.read();
                if let Err(error) = self.serve() {
                    tracing::warn!(%error, "the memory device's queue failed");
                    break;
                }
            }
        }
        self.active.queue
    }

    fn serve(&mut self) -> Result<(), virtio_queue::Error> {
        let memory = &self.memory;
        let queue: &mut Queue = &mut self.active.queue;
        loop {
            queue.disable_notification(memory)?;
            if !ring::reachable(queue, memory) {
                return Ok(());
            }
            let mut pass = ring::Pass::new(&self.stop);
            while let Some(chain) = pass.next(queue, memory) {
                let head = chain.head_index();
                let position = queue.next_avail().wrapping_sub(1);
                let Some(descriptors) = ring::parts(chain, queue.size()) else {
                    ring::wrong(
                        queue,
                        "a request links more parts than the queue has places",
                    );
                    return Ok(());
                };
                let written = answer(memory, &self.plugged, &descriptors, position, head);
                queue.add_used(memory, head, written)?;
            }
            if self.stop.is_set() {
                break;
            }
            if !queue.enable_notification(memory)? {
                break;
            }
        }
        if queue.needs_notification(memory)? {
            self.active.interrupt.trigger();
        }
        Ok(())
    }
}

/// The request that is served next of `queue`, which is only looked at, with
/// its descriptor.
fn first(queue: &Queue, memory: &GuestMemoryMmap) -> Option<(u16, [u8; REQUEST])> {
    let mut queue = Queue::try_from(queue.state()).ok()?;
    if !ring::reachable(&mut queue, memory) {
        return None;
    }
    let chain = queue.pop_descriptor_chain(memory)?;
    let head = chain.head_index();
    let descriptors = ring::parts(chain, queue.size())?;
    let mut bytes = [0; REQUEST];
    let at = descriptors.first()?.addr();
    memory.read_slice(&mut bytes, at).ok()?;
    Some((head, bytes))
}

fn answer(
    memory: &GuestMemoryMmap,
    plugged: &Plugged,
    descriptors: &[virtio_queue::desc::split::Descriptor],
    position: u16,
    head: u16,
) -> u32 {
    let (Some(request), Some(response)) = (descriptors.first(), descriptors.last()) else {
        return 0;
    };
    if descriptors.len() < 2 || !response.is_write_only() || response.len() < RESPONSE {
        return 0;
    }
    let mut bytes = [0u8; REQUEST];
    let answered = match memory.read_slice(&mut bytes, request.addr()) {
        Ok(()) => plugged.answer(&bytes, position, head),
        Err(_) => Response::Error.bytes(),
    };
    match memory.write_slice(&answered, GuestAddress(response.addr().0)) {
        Ok(()) => RESPONSE,
        Err(_) => 0,
    }
}

#[cfg(test)]
mod tests {
    use super::super::Interrupt;
    use super::*;

    fn blocks(count: usize, requested: u64) -> Blocks {
        Blocks {
            at: 4 << 30,
            plugged: vec![false; count],
            requested,
            giver: Arc::new(crate::vm::memory::Giver::Punch(Arc::new(
                crate::vm::memory::plain(count as u64 * BLOCK).unwrap(),
            ))),
            offset: 0,
        }
    }

    fn grower(count: u64, requested: u64) -> Plugged {
        let plugged = Plugged::new(
            Region {
                at: 4 << 30,
                size: count * BLOCK,
                file: Arc::new(crate::vm::memory::plain(BLOCK).unwrap()),
                offset: 0,
                giver: blocks(count as usize, 0).giver,
            },
            tokio::sync::watch::channel(0).0,
        );
        plugged.request(requested);
        plugged
    }

    const PLUG: u16 = 0;
    const UNPLUG: u16 = 1;

    fn asks(kind: u16, at: u64, blocks: u16) -> [u8; REQUEST] {
        let mut bytes = [0; REQUEST];
        bytes[..2].copy_from_slice(&kind.to_le_bytes());
        bytes[8..16].copy_from_slice(&at.to_le_bytes());
        bytes[16..18].copy_from_slice(&blocks.to_le_bytes());
        bytes
    }

    /// The vmm ends after a request was carried out and before its answer
    /// reached the machine, which asks again: it gets the answer it had. The
    /// same request without the record is carried out twice, and answers
    /// with an error.
    #[test]
    fn a_request_asked_again_after_a_comeback_is_given_the_answer_it_had() {
        for (kind, before) in [(PLUG, vec![]), (UNPLUG, vec![asks(PLUG, 4 << 30, 2)])] {
            let directory = tempfile::tempdir().unwrap();
            let path = directory.path().join("plugged");
            let first = grower(4, 4 * BLOCK);
            let record = crate::keep::record::Record::create(&path, 4096).unwrap();
            first.keep(Kept::new(record, None), false);
            for (at, request) in before.iter().enumerate() {
                assert_eq!(first.answer(request, at as u16, 0), Response::Ack.bytes());
            }
            let (request, at) = (asks(kind, 4 << 30, 2), before.len() as u16);
            assert_eq!(first.answer(&request, at, 3), Response::Ack.bytes());
            let blocks = first.save();
            drop(first);

            let again = |recorded: bool, position, head, request: &[u8; REQUEST]| {
                let (record, body) = crate::keep::record::Record::open(&path).unwrap();
                let read = <kept::PluggedMemory as prost::Message>::decode(&body.unwrap()[..]);
                let read = read.unwrap();
                let second = grower(4, 4 * BLOCK);
                second.restore(read.plugged.as_ref().unwrap()).unwrap();
                assert_eq!(second.save(), blocks);
                let last = kept::PluggedMemory {
                    last: read.last.clone().filter(|_| recorded),
                    ..read
                };
                second.keep(Kept::new(record, Some(last)), true);
                let answer = second.answer(request, position, head);
                (answer, second.save())
            };
            assert_eq!(
                again(true, at, 3, &request),
                (Response::Ack.bytes(), blocks.clone())
            );
            // Without the record, and at another place of the ring, it is
            // a request of its own.
            for (recorded, position) in [(false, at), (true, at + 1)] {
                assert_eq!(
                    again(recorded, position, 3, &request),
                    (Response::Error.bytes(), blocks.clone())
                );
            }
        }
    }

    /// The queue of a device that was reset begins at place 0 again: the
    /// answer to a request that was there before is none for the next one.
    #[test]
    fn a_reset_takes_the_last_answer_with_it() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("plugged");
        let first = Arc::new(grower(4, 4 * BLOCK));
        let record = crate::keep::record::Record::create(&path, 4096).unwrap();
        first.keep(Kept::new(record, None), false);
        let request = asks(PLUG, 4 << 30, 2);
        assert_eq!(first.answer(&request, 0, 0), Response::Ack.bytes());
        let blocks = first.save();
        let read = || {
            let (record, body) = crate::keep::record::Record::open(&path).unwrap();
            let read = <kept::PluggedMemory as prost::Message>::decode(&body.unwrap()[..]);
            (record, read.unwrap())
        };
        assert!(read().1.last.is_some());
        let mut device = Mem::new(first);
        drop(device.stop());
        assert!(read().1.last.is_some(), "a stop is no reset");
        device.reset().end();
        let (record, kept) = read();
        assert_eq!(
            (kept.last.clone(), kept.plugged.as_ref()),
            (None, Some(&blocks))
        );
        let second = grower(4, 4 * BLOCK);
        second.restore(&blocks).unwrap();
        second.keep(Kept::new(record, Some(kept)), true);
        assert_eq!(second.answer(&request, 0, 0), Response::Error.bytes());
    }

    /// The vmm ends after the machine reset the device and before the last
    /// answer went with it. It goes as the next one finds the device not
    /// started: a third one would find a new queue there, and give the answer
    /// to its first request.
    #[test]
    fn an_answer_of_before_a_reset_is_gone_before_the_next_queue_is_there() {
        for status in [0, super::super::DRIVER_OK] {
            let directory = tempfile::tempdir().unwrap();
            let path = directory.path().join("plugged");
            let first = grower(4, 4 * BLOCK);
            let record = crate::keep::record::Record::create(&path, 4096).unwrap();
            first.keep(Kept::new(record, None), false);
            let request = asks(PLUG, 4 << 30, 2);
            assert_eq!(first.answer(&request, 0, 0), Response::Ack.bytes());
            let read = || {
                let (record, body) = crate::keep::record::Record::open(&path).unwrap();
                let read = <kept::PluggedMemory as prost::Message>::decode(&body.unwrap()[..]);
                (record, read.unwrap())
            };
            let (record, kept) = read();
            let second = Arc::new(grower(4, 4 * BLOCK));
            second.keep(Kept::new(record, Some(kept)), true);
            let state = saved::Device {
                plugged: Some(first.save()),
                transport: Some(saved::Transport {
                    status: status.into(),
                    ..Default::default()
                }),
                ..Default::default()
            };
            Mem::new(second).restore_more(&state).unwrap();
            let (_, left) = read();
            assert_eq!(left.last.is_some(), status != 0, "status {status}");
            assert_eq!(left.plugged, state.plugged);
        }
    }

    /// A machine comes back where its queue stands. At the place of the last
    /// request that was carried out it has to be that one that waits; past
    /// it, any other or none.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn a_machine_that_waits_for_another_request_than_the_one_carried_out_is_refused() {
        const RING: [u64; 3] = [0x1000, 0x2000, 0x3000];
        const REQUESTED: u64 = 0x4000;
        let vm = crate::vm::arch::machine_for_tests();
        let routes = crate::vm::interrupts::Routes::new(Arc::new(vm), Default::default());
        let routes = Arc::new(routes.unwrap());
        let msix = Arc::new(crate::vm::interrupts::Msix::new(routes, 2, 0).unwrap());
        let memory = GuestMemoryMmap::<()>::from_ranges(&[(GuestAddress(0), 0x10000)]).unwrap();
        let descriptor = |index: u64, at: u64, length: usize, flags: u16| {
            let place = RING[0] + index * 16;
            memory.write_obj(at, GuestAddress(place)).unwrap();
            memory
                .write_obj(length as u32, GuestAddress(place + 8))
                .unwrap();
            memory.write_obj(flags, GuestAddress(place + 12)).unwrap();
            memory
                .write_obj(index as u16 + 1, GuestAddress(place + 14))
                .unwrap();
        };
        // One request that waits at the place 4, with the descriptor 2.
        let request = asks(PLUG, 4 << 30, 2);
        memory
            .write_slice(&request, GuestAddress(REQUESTED))
            .unwrap();
        descriptor(2, REQUESTED, REQUEST, 1);
        descriptor(3, REQUESTED + 0x100, ANSWER, 2);
        memory.write_obj(5u16, GuestAddress(RING[1] + 2)).unwrap();
        memory
            .write_obj(2u16, GuestAddress(RING[1] + 4 + 4 * 2))
            .unwrap();

        let directory = tempfile::tempdir().unwrap();
        let come_back = |position: u32, head: u32, request: &[u8], at: u16| {
            let path = directory.path().join("plugged");
            let record = crate::keep::record::Record::create(&path, 4096).unwrap();
            let before = kept::PluggedMemory {
                plugged: None,
                last: Some(kept::MemoryRequest {
                    position,
                    head,
                    request: request.to_vec(),
                    answer: Response::Ack.bytes().to_vec(),
                }),
            };
            let plugged = grower(4, 4 * BLOCK);
            plugged.keep(Kept::new(record, Some(before)), true);
            let mut queue = Queue::new(QUEUE_SIZE).unwrap();
            queue.set_size(16);
            queue.set_desc_table_address(Some(RING[0] as u32), Some(0));
            queue.set_avail_ring_address(Some(RING[1] as u32), Some(0));
            queue.set_used_ring_address(Some(RING[2] as u32), Some(0));
            queue.set_next_avail(at);
            queue.set_next_used(at);
            queue.set_ready(true);
            Mem::new(Arc::new(plugged)).activate(Activation {
                activated: Activated::FromState,
                memory: memory.clone(),
                features: VERSION_1,
                queues: vec![Some(Active {
                    queue,
                    kick: vmm_sys_util::eventfd::EventFd::new(0).unwrap(),
                    interrupt: Interrupt {
                        msix: msix.clone(),
                        vector: 0,
                    },
                })],
            })
        };
        let refused = |result: anyhow::Result<()>| {
            let why = result.unwrap_err().to_string();
            assert!(why.contains("carried out last is not the one"), "{why}");
        };
        come_back(4, 2, &request, 4).unwrap();
        refused(come_back(4, 3, &request, 4));
        refused(come_back(4, 2, &asks(PLUG, 4 << 30, 1), 4));
        // Nothing waits at the place the machine is at.
        refused(come_back(5, 2, &request, 5));
        come_back(3, 9, &asks(UNPLUG, 4 << 30, 1), 4).unwrap();
        come_back(4, 2, &request, 5).unwrap();
    }

    #[test]
    fn blocks_are_plugged_up_to_the_requested_size_and_no_further() {
        let mut blocks = blocks(4, 2 * BLOCK);
        let at = 4 << 30;
        assert_eq!(
            blocks.answer(Request::Plug { at, blocks: 2 }),
            Response::Ack
        );
        assert_eq!(blocks.plugged_size(), 2 * BLOCK);
        assert_eq!(
            blocks.answer(Request::Plug {
                at: at + 2 * BLOCK,
                blocks: 1
            }),
            Response::Nack
        );
        assert_eq!(
            blocks.answer(Request::Plug { at, blocks: 1 }),
            Response::Error
        );
        assert_eq!(
            blocks.answer(Request::State { at, blocks: 3 }),
            Response::State(State::Mixed)
        );
    }

    #[test]
    fn unplugging_frees_blocks_and_refuses_what_is_not_plugged() {
        let mut blocks = blocks(4, 4 * BLOCK);
        let at = 4 << 30;
        assert_eq!(
            blocks.answer(Request::Plug { at, blocks: 4 }),
            Response::Ack
        );
        assert_eq!(
            blocks.answer(Request::Unplug {
                at: at + BLOCK,
                blocks: 2
            }),
            Response::Ack
        );
        assert_eq!(blocks.plugged_size(), 2 * BLOCK);
        assert_eq!(
            blocks.answer(Request::Unplug {
                at: at + BLOCK,
                blocks: 1
            }),
            Response::Error
        );
        assert_eq!(
            blocks.answer(Request::State {
                at: at + BLOCK,
                blocks: 2
            }),
            Response::State(State::Unplugged)
        );
        assert_eq!(blocks.answer(Request::UnplugAll), Response::Ack);
        assert_eq!(blocks.plugged_size(), 0);
    }

    #[test]
    fn a_request_outside_the_region_or_off_a_block_is_an_error() {
        let mut blocks = blocks(2, 2 * BLOCK);
        let at = 4 << 30;
        for request in [
            Request::Plug {
                at: at - BLOCK,
                blocks: 1,
            },
            Request::Plug {
                at: at + 1,
                blocks: 1,
            },
            Request::Plug { at, blocks: 3 },
            Request::Plug { at, blocks: 0 },
        ] {
            assert_eq!(blocks.answer(request), Response::Error, "{request:?}");
        }
    }

    #[test]
    fn the_configuration_says_where_the_region_is_and_how_much_is_plugged() {
        let mut blocks = blocks(3, 3 * BLOCK);
        blocks.answer(Request::Plug {
            at: 4 << 30,
            blocks: 1,
        });
        let config = blocks.config();
        let field = |at: usize| u64::from_le_bytes(config[at..at + 8].try_into().unwrap());
        assert_eq!(field(0), BLOCK);
        assert_eq!(field(16), 4 << 30);
        assert_eq!(field(24), 3 * BLOCK);
        assert_eq!(field(40), BLOCK);
        assert_eq!(field(48), 3 * BLOCK);
    }

    fn plugged(count: usize) -> Plugged {
        let file = Arc::new(crate::vm::memory::plain(count as u64 * BLOCK).unwrap());
        let (told, _) = tokio::sync::watch::channel(0);
        Plugged::new(
            Region {
                at: 4 << 30,
                size: count as u64 * BLOCK,
                file: file.clone(),
                offset: 0,
                giver: Arc::new(crate::vm::memory::Giver::Punch(file)),
            },
            told,
        )
    }

    fn requested(plugged: &Plugged) -> u64 {
        lock(&plugged.blocks).requested
    }

    /// The corrected size is kept with the last answer, whether the vmm
    /// ended before the shrink's wait was over or after it.
    #[test]
    fn the_size_kept_after_a_shrink_and_the_answer_owed_come_back_together() {
        use crate::keep::record::Record;

        for waited in [true, false] {
            let directory = tempfile::tempdir().unwrap();
            let path = directory.path().join("plugged");
            let read = || {
                let (record, body) = Record::open(&path).unwrap();
                let state = <kept::PluggedMemory as prost::Message>::decode(&body.unwrap()[..]);
                (record, state.unwrap())
            };
            let first = grower(2, 2 * BLOCK);
            let record = Record::create(&path, 4096).unwrap();
            first.keep(Kept::new(record, None), false);
            let request = asks(PLUG, 4 << 30, 2);
            assert_eq!(first.answer(&request, 0, 0), Response::Ack.bytes());
            first.request(BLOCK);
            if waited {
                assert!(first.keep_what_is_plugged());
            }
            drop(first);

            let (record, state) = read();
            let before = state.plugged.clone().unwrap();
            assert_eq!(before.requested, if waited { 2 * BLOCK } else { BLOCK });
            let next = grower(2, 0);
            next.keep(Kept::new(record, Some(state)), true);
            next.restore(&before).unwrap();
            assert_eq!(next.take_raised(), !waited);
            assert_eq!(next.requested(), 2 * BLOCK);
            assert_eq!(read().1.plugged, Some(next.save()));
            assert_eq!(next.answer(&request, 0, 0), Response::Ack.bytes());
        }
    }

    #[test]
    fn a_shrink_the_guest_follows_only_in_part_asks_for_what_is_plugged_after_the_wait() {
        let at = 4 << 30;
        let plugged = plugged(4);
        plugged.request(4 * BLOCK);
        assert_eq!(
            plugged.answer(&asks(PLUG, at, 4), 0, 0),
            Response::Ack.bytes()
        );
        plugged.request(BLOCK);
        assert_eq!(
            plugged.answer(&asks(UNPLUG, at, 1), 1, 0),
            Response::Ack.bytes(),
            "the guest gives up one block of the three asked"
        );
        assert_eq!(plugged.settle(Duration::ZERO), 3 * BLOCK);
        assert!(plugged.keep_what_is_plugged(), "a shrink not followed");
        assert_eq!(
            requested(&plugged),
            3 * BLOCK,
            "the guest is not pressed for the rest"
        );
        assert_eq!(
            plugged.answer(&asks(PLUG, at, 1), 2, 0),
            Response::Nack.bytes(),
            "and is given no more than it has"
        );
    }

    #[test]
    fn a_shrink_the_guest_follows_whole_is_left_as_asked() {
        let at = 4 << 30;
        let plugged = plugged(4);
        plugged.request(4 * BLOCK);
        plugged.answer(&asks(PLUG, at, 4), 0, 0);
        plugged.request(2 * BLOCK);
        plugged.answer(&asks(UNPLUG, at, 2), 1, 0);
        assert_eq!(plugged.settle(Duration::ZERO), 2 * BLOCK);
        assert!(!plugged.keep_what_is_plugged());
        assert_eq!(requested(&plugged), 2 * BLOCK);
    }

    #[test]
    fn a_state_is_never_carried_on_asking_for_less_than_it_has_plugged() {
        let at = 4 << 30;
        let saved_while = |requested_then: u64, plugged_then: u64| {
            let before = plugged(4);
            before.request(plugged_then);
            before.answer(&asks(PLUG, at, (plugged_then / BLOCK) as u16), 0, 0);
            before.request(requested_then);
            let mut saved = before.save();
            saved.requested = requested_then;
            let after = plugged(4);
            after.restore(&saved).unwrap();
            (after.plugged(), requested(&after), after.take_raised())
        };
        assert_eq!(
            saved_while(0, 3 * BLOCK),
            (3 * BLOCK, 3 * BLOCK, true),
            "saved while a shrink its guest had not followed was asked, as a build before saved it"
        );
        assert_eq!(
            saved_while(4 * BLOCK, 2 * BLOCK),
            (2 * BLOCK, 4 * BLOCK, false),
            "saved while growing: it goes on growing"
        );
    }
}
