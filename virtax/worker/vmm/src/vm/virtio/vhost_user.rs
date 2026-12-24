use std::net::Shutdown;
use std::os::fd::{AsRawFd, BorrowedFd};
use std::os::unix::fs::{FileExt, MetadataExt};
use std::os::unix::net::UnixStream;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, PoisonError, mpsc};
use std::time::{Duration, Instant};

use anyhow::Context;
use vhost::vhost_user::message::{VhostUserConfigFlags, VhostUserHeaderFlag, VhostUserInflight};
use vhost::vhost_user::{
    Error as Broken, Frontend, FrontendReqHandler, HandlerResult, VhostUserFrontend,
    VhostUserFrontendReqHandler, VhostUserProtocolFeatures, VhostUserVirtioFeatures,
};
use vhost::{VhostBackend, VringConfigData};
use virtax_machine::VolumeName;
use virtio_queue::{Queue, QueueT};
use vm_memory::{Bytes, GuestAddress, GuestMemoryBackend, GuestMemoryMmap};

use super::{
    Activated, Activation, Backend, Changes, Position, Positions, RING_EVENT_IDX,
    RING_INDIRECT_DESC, VERSION_1, started,
};
use crate::proto::{kept, saved};
use crate::storage::{Lease, Refused};
use crate::vm::memory;

const QUEUE_SIZE: u16 = 256;
const CONFIG_SIZE: usize = 60;
const NUM_QUEUES: usize = 34;
const PATIENCE: Duration = Duration::from_secs(5);
const RETRY: Duration = Duration::from_millis(50);
/// How long the storage server may take over a new table of a kept disk.
const TABLE_MOST: Duration = Duration::from_secs(if cfg!(test) { 1 } else { 5 });
/// Where the entries of one queue begin in a table, and the size of each: its
/// first byte is set while the storage server has that request.
const REGION_HEAD: usize = 16;
const REGION_ENTRY: usize = 16;
const PROTOCOL_FEATURES: u64 = VhostUserVirtioFeatures::PROTOCOL_FEATURES.bits();

const SECTOR: u64 = 512;

const BLOCK_FEATURES: u64 = (1 << 1)
    | (1 << 2)
    | (1 << 4)
    | (1 << 5)
    | (1 << 6)
    | (1 << 9)
    | (1 << 10)
    | (1 << 11)
    | (1 << 12)
    | (1 << 13)
    | (1 << 14);

const LATE: &str = "the storage server did not answer in the time it has";

/// What is left until `until`.
fn left(until: Instant) -> Duration {
    until.saturating_duration_since(Instant::now())
}

/// Has `ask` ask the storage server at the far end of `watched` and wait for
/// its answers, until `until` if there is such a time: the socket is shut
/// down then, as one that is stuck answers nothing. What cannot be ended so
/// is not begun.
fn within<T>(
    watched: &UnixStream,
    until: Option<Instant>,
    ask: impl FnOnce() -> anyhow::Result<T>,
) -> anyhow::Result<T> {
    let Some(until) = until else {
        return ask();
    };
    anyhow::ensure!(!left(until).is_zero(), LATE);
    let watched = watched.try_clone()?;
    let (answered, answer) = mpsc::channel::<()>();
    std::thread::scope(|scope| {
        let ends = std::thread::Builder::new().spawn_scoped(scope, move || {
            let waited = answer.recv_timeout(left(until));
            let ends = waited == Err(mpsc::RecvTimeoutError::Timeout);
            if ends {
                let _ = watched.shutdown(Shutdown::Both);
            }
            ends
        })?;
        let given = ask();
        drop(answered);
        // An answer that came as it ended is of no use on this socket.
        match (ends.join(), given) {
            (Ok(false), given) => given,
            (_, Ok(_)) => Err(anyhow::anyhow!(LATE)),
            (_, Err(error)) => Err(error.context(LATE)),
        }
    })
}

/// Connects to `socket`, waiting for the storage server to listen there, and
/// at `storage` until `until` if there is such a time.
fn connect(
    socket: &Path,
    until: Option<(&crate::storage::Storage, Instant)>,
) -> anyhow::Result<UnixStream> {
    use std::io::ErrorKind::{ConnectionRefused, NotFound, WouldBlock};

    let started = Instant::now();
    loop {
        let (connected, waits) = match until {
            Some((storage, until)) => (storage.connect_now(socket), Instant::now() < until),
            None => (UnixStream::connect(socket), true),
        };
        match connected {
            Ok(stream) => return Ok(stream),
            Err(error)
                if matches!(error.kind(), NotFound | ConnectionRefused | WouldBlock)
                    && waits
                    && started.elapsed() < PATIENCE =>
            {
                std::thread::sleep(RETRY);
            }
            Err(error) => {
                return Err(error)
                    .with_context(|| format!("cannot connect to {}", socket.display()));
            }
        }
    }
}

fn host_address(memory: &GuestMemoryMmap, address: u64) -> anyhow::Result<u64> {
    let pointer = memory
        .get_host_address(GuestAddress(address))
        .with_context(|| format!("a queue at {address:#x} lies outside the machine's memory"))?;
    Ok(pointer.addr() as u64)
}

fn ring(memory: &GuestMemoryMmap, queue: &Queue) -> anyhow::Result<VringConfigData> {
    anyhow::ensure!(
        super::parts_each_in_one_region(queue, memory),
        "a queue's ring runs from one region of the machine's memory into the next"
    );
    Ok(VringConfigData {
        queue_max_size: queue.max_size(),
        queue_size: queue.size(),
        flags: 0,
        desc_table_addr: host_address(memory, queue.desc_table())?,
        used_ring_addr: host_address(memory, queue.used_ring())?,
        avail_ring_addr: host_address(memory, queue.avail_ring())?,
        log_addr: None,
    })
}

struct Shown {
    bytes: Mutex<[u8; CONFIG_SIZE]>,
    queues: u16,
}

impl Shown {
    fn new(payload: &[u8], queues: u16) -> Self {
        let shown = Self {
            bytes: Mutex::new([0; CONFIG_SIZE]),
            queues,
        };
        shown.take(payload);
        shown
    }

    fn bytes(&self) -> std::sync::MutexGuard<'_, [u8; CONFIG_SIZE]> {
        self.bytes.lock().unwrap_or_else(PoisonError::into_inner)
    }

    fn take(&self, payload: &[u8]) -> u64 {
        let mut config = [0; CONFIG_SIZE];
        let length = payload.len().min(CONFIG_SIZE);
        config[..length].copy_from_slice(&payload[..length]);
        config[NUM_QUEUES..NUM_QUEUES + 2].copy_from_slice(&self.queues.to_le_bytes());
        let mut bytes = self.bytes();
        let before = capacity(&bytes);
        *bytes = config;
        before
    }

    fn capacity(&self) -> u64 {
        capacity(&self.bytes())
    }

    fn read(&self, offset: u64, data: &mut [u8]) {
        let bytes = self.bytes();
        for (index, byte) in data.iter_mut().enumerate() {
            *byte = usize::try_from(offset)
                .ok()
                .and_then(|offset| bytes.get(offset + index))
                .copied()
                .unwrap_or(0);
        }
    }
}

fn capacity(config: &[u8; CONFIG_SIZE]) -> u64 {
    config
        .first_chunk::<8>()
        .map_or(0, |sectors| u64::from_le_bytes(*sectors))
}

fn config(frontend: &mut Frontend) -> anyhow::Result<Vec<u8>> {
    let (_, payload) = frontend.get_config(
        0,
        CONFIG_SIZE as u32,
        VhostUserConfigFlags::empty(),
        &[0; CONFIG_SIZE],
    )?;
    Ok(payload)
}

#[derive(Default)]
struct Told(AtomicBool);

impl VhostUserFrontendReqHandler for Told {
    fn handle_config_change(&self) -> HandlerResult<u64> {
        self.0.store(true, Ordering::Release);
        Ok(0)
    }
}

type Requests = FrontendReqHandler<Told>;

enum Channel {
    Refused,
    Given(Requests),
    Heard(UnixStream),
}

struct Listening {
    volume: VolumeName,
    frontend: Frontend,
    shown: Arc<Shown>,
    told: Arc<Told>,
    requests: Requests,
    changes: Changes,
    closing: Arc<AtomicBool>,
}

impl Listening {
    fn run(mut self) {
        loop {
            match self.requests.handle_request() {
                Ok(_) => {}
                Err(Broken::InvalidMessage | Broken::ReqHandlerError(_)) => {
                    tracing::debug!(volume = %self.volume, "the storage server sent a request the vmm does not take");
                }
                Err(error) => {
                    if self.closing.load(Ordering::Acquire) {
                        tracing::debug!(volume = %self.volume, %error, "the storage server's channel is closed");
                    } else {
                        tracing::warn!(volume = %self.volume, %error, "the storage server closed the block's link while the machine ran");
                        self.changes.broken();
                    }
                    return;
                }
            }
            if self.told.0.swap(false, Ordering::AcqRel) {
                self.changed();
            }
        }
    }

    fn changed(&mut self) {
        match config(&mut self.frontend) {
            Ok(payload) => {
                let before = self.shown.take(&payload);
                let after = self.shown.capacity();
                tracing::info!(volume = %self.volume, from = before * SECTOR, to = after * SECTOR, "the block's configuration changed");
                self.changes.raise();
            }
            Err(error) => {
                tracing::warn!(volume = %self.volume, error = format!("{error:#}"), "cannot read the block's new configuration");
            }
        }
    }
}

struct Link {
    volume: VolumeName,
    frontend: Frontend,
    features: u64,
    queues: u16,
    shown: Arc<Shown>,
    told: Arc<Told>,
    channel: Channel,
    closing: Arc<AtomicBool>,
    /// The link's own socket, watched for the storage server hanging up.
    watched: UnixStream,
    watching: bool,
    /// Whether the storage server keeps what it has in flight in a region
    /// the vmm holds for it (vhost-user's INFLIGHT_SHMFD).
    inflight: bool,
    /// Whether the storage server says when it refuses what it is told.
    answers: bool,
    /// Whether it said on this link that it takes the table that counts.
    taken: bool,
}

/// The region a storage server keeps a block's requests in flight in,
/// given by the server and held by the vmm, never read or written by it,
/// so that it outlives the server: each later session of the device is
/// given it again, and does again exactly what it marks.
struct Region {
    description: VhostUserInflight,
    file: std::fs::File,
    /// Where a vmm after this one finds it, or why it would not.
    place: Result<kept::Table, String>,
}

impl Region {
    /// The region the storage server gave, of a machine kept on the file
    /// system `beside`.
    fn given(description: VhostUserInflight, file: std::fs::File, beside: Option<u64>) -> Self {
        let place = place(&description, &file, beside);
        Self {
            description,
            file,
            place,
        }
    }

    /// The region a vmm before this one was given. `Any` file in its place
    /// will do where nothing can be open in it: one made anew has its shape,
    /// and may not have been written down yet.
    fn found(table: &kept::Table, any: bool) -> anyhow::Result<Self> {
        let file = std::fs::File::options()
            .read(true)
            .write(true)
            .open(&table.file)
            .with_context(|| format!("cannot open its table of requests {}", table.file))?;
        let is = file.metadata()?;
        anyhow::ensure!(
            is.is_file() && (any || is.ino() == table.inode) && is.len() == table.bytes,
            "{} is not the table of requests it had: it is the inode {} of {} bytes, not {} of {}",
            table.file,
            is.ino(),
            is.len(),
            table.inode,
            table.bytes
        );
        Ok(Self {
            description: VhostUserInflight::new(
                table.bytes,
                0,
                table.queues.try_into()?,
                table.size.try_into()?,
            ),
            file,
            place: Ok(kept::Table {
                inode: is.ino(),
                ..table.clone()
            }),
        })
    }

    /// Marks no request as in flight any more, as vhost-user has the vmm do
    /// for a device that the machine reset. No ring may run with the region.
    fn clear(&self) -> std::io::Result<()> {
        let mut bytes = vec![0; self.description.mmap_size.try_into().unwrap_or(0)];
        self.file.read_exact_at(&mut bytes, 0)?;
        let queues = usize::from(self.description.num_queues).max(1);
        let each = bytes.len() / queues;
        for queue in 0..queues {
            for request in 0..usize::from(self.description.queue_size) {
                let at = queue * each + REGION_HEAD + request * REGION_ENTRY;
                if bytes.get(at).is_some_and(|marked| *marked != 0) {
                    self.file.write_all_at(&[0], at as u64)?;
                }
            }
        }
        Ok(())
    }
}

fn place(
    description: &VhostUserInflight,
    file: &std::fs::File,
    beside: Option<u64>,
) -> Result<kept::Table, String> {
    let read = |error: std::io::Error| {
        format!("its table of requests in flight cannot be looked at: {error}")
    };
    let is = file.metadata().map_err(read)?;
    let path = std::fs::read_link(format!("/proc/self/fd/{}", file.as_raw_fd())).map_err(read)?;
    if beside != Some(is.dev())
        || std::fs::metadata(&path).map_or(true, |named| {
            (named.dev(), named.ino()) != (is.dev(), is.ino())
        })
    {
        return Err(
            "its storage server keeps no table of its requests in flight beside what is kept of the machine"
                .to_owned(),
        );
    }
    Ok(kept::Table {
        file: path.display().to_string(),
        inode: is.ino(),
        bytes: is.len(),
        queues: description.num_queues.into(),
        size: description.queue_size.into(),
    })
}

/// A disk as the machine knows it, while it has no link.
#[derive(Clone)]
struct Was {
    features: u64,
    shown: Arc<Shown>,
}

impl Was {
    /// Whether `link` serves the disk the machine knows: it may have grown,
    /// and offer more.
    fn is(&self, link: &Link) -> anyhow::Result<()> {
        let (volume, was, now) = (&link.volume, *self.shown.bytes(), *link.shown.bytes());
        anyhow::ensure!(
            capacity(&now) >= capacity(&was),
            "the storage server serves {volume} with {} bytes, and the machine knows it with {}",
            capacity(&now) * SECTOR,
            capacity(&was) * SECTOR
        );
        anyhow::ensure!(
            now[8..] == was[8..],
            "the storage server serves {volume} in another shape than the machine knows"
        );
        anyhow::ensure!(
            self.features & !link.features == 0,
            "the storage server no longer offers the features {:#x} of {volume}",
            self.features & !link.features
        );
        Ok(())
    }
}

/// Whether nothing came back on a link, so that it cannot be used any more.
fn unanswered(error: &vhost::Error) -> bool {
    use vhost::vhost_user::Error::{Disconnected, PartialMessage, SocketBroken, SocketError};
    matches!(
        error,
        vhost::Error::VhostUserProtocol(
            SocketBroken(_) | SocketError(_) | Disconnected | PartialMessage
        )
    )
}

impl Link {
    /// Whether the storage server takes a table of the block's requests in
    /// flight and, for a `kept` machine, says when it does not.
    fn takes_table(&self, kept: bool) -> bool {
        self.inflight && (self.answers || !kept)
    }

    fn give(&mut self, region: &Region) -> vhost::Result<()> {
        self.frontend
            .set_inflight_fd(&region.description, region.file.as_raw_fd())
    }

    /// Has the storage server take the table of a kept machine's disk, once.
    fn hand(&mut self, region: &Region) -> anyhow::Result<()> {
        if self.taken {
            return Ok(());
        }
        let volume = self.volume.clone();
        anyhow::ensure!(
            self.takes_table(true),
            "the storage server does not take the table of what {volume} has in flight"
        );
        self.frontend.set_hdr_flags(VhostUserHeaderFlag::NEED_REPLY);
        self.give(region).with_context(|| {
            format!("the storage server refuses the table of requests in flight of {volume}")
        })?;
        self.taken = true;
        Ok(())
    }

    /// [`within`] of this link, which is broken off when the time is over.
    fn within<T>(
        &mut self,
        until: Option<Instant>,
        ask: impl FnOnce(&mut Self) -> anyhow::Result<T>,
    ) -> anyhow::Result<T> {
        let watched = self.watched.try_clone()?;
        within(&watched, until, || ask(self))
    }

    /// Connects to what `lease` is of and opens the link, until `until` if
    /// there is such a time.
    fn reach(lease: &Lease, cpus: u16, until: Option<Instant>) -> anyhow::Result<Self> {
        let ends = until.map(|until| (lease.storage(), until));
        let stream = connect(lease.socket(), ends)?;
        let watched = stream.try_clone()?;
        within(&watched, until, || {
            Self::open(stream, lease.volume().clone(), cpus)
        })
    }

    fn open(stream: UnixStream, volume: VolumeName, cpus: u16) -> anyhow::Result<Self> {
        let watched = stream.try_clone()?;
        let mut frontend = Frontend::from_stream(stream, 1);
        frontend.set_owner()?;
        let offered = frontend.get_features()?;
        anyhow::ensure!(
            offered & PROTOCOL_FEATURES != 0,
            "the storage server's backend for {volume} offers no protocol features"
        );
        let protocol = frontend.get_protocol_features()?;
        anyhow::ensure!(
            protocol.contains(VhostUserProtocolFeatures::CONFIG),
            "the storage server's backend for {volume} does not give its configuration"
        );
        let wanted = protocol
            & (VhostUserProtocolFeatures::MQ
                | VhostUserProtocolFeatures::CONFIG
                | VhostUserProtocolFeatures::REPLY_ACK
                | VhostUserProtocolFeatures::BACKEND_REQ
                | VhostUserProtocolFeatures::INFLIGHT_SHMFD);
        frontend.set_protocol_features(wanted)?;
        let inflight = wanted.contains(VhostUserProtocolFeatures::INFLIGHT_SHMFD);
        let most = if wanted.contains(VhostUserProtocolFeatures::MQ) {
            frontend.get_queue_num()?
        } else {
            1
        };
        let queues = u16::try_from(most.min(u64::from(cpus)).max(1))?;
        let told = Arc::new(Told::default());
        let channel = if wanted.contains(VhostUserProtocolFeatures::BACKEND_REQ) {
            let mut requests = FrontendReqHandler::new(told.clone())?;
            requests.set_reply_ack_flag(true);
            frontend.set_backend_request_fd(&requests.get_tx_raw_fd())?;
            Channel::Given(requests)
        } else {
            tracing::debug!(%volume, "the storage server cannot tell when the block changes");
            Channel::Refused
        };
        let shown = Arc::new(Shown::new(&config(&mut frontend)?, queues));
        let features = offered & (VERSION_1 | RING_EVENT_IDX | RING_INDIRECT_DESC | BLOCK_FEATURES);
        tracing::debug!(%volume, queues, features = format_args!("{features:#x}"), "the storage server serves a block");
        Ok(Self {
            volume,
            frontend,
            features,
            queues,
            shown,
            told,
            channel,
            closing: Arc::new(AtomicBool::new(false)),
            watched,
            watching: false,
            inflight,
            answers: wanted.contains(VhostUserProtocolFeatures::REPLY_ACK),
            taken: false,
        })
    }

    fn watch(&mut self, changes: Changes) -> anyhow::Result<()> {
        if !self.watching {
            self.watching = true;
            let (watched, closing, volume, broken) = (
                self.watched.try_clone()?,
                self.closing.clone(),
                self.volume.clone(),
                changes.clone(),
            );
            std::thread::Builder::new()
                .name(format!("link-{volume}"))
                .spawn(move || hung_up(&watched, &closing, &volume, &broken))?;
        }
        let requests = match std::mem::replace(&mut self.channel, Channel::Refused) {
            Channel::Given(requests) => requests,
            kept @ (Channel::Refused | Channel::Heard(_)) => {
                self.channel = kept;
                return Ok(());
            }
        };
        // SAFETY: the descriptor is the requests' own socket, open while `requests` lives here.
        let stop = unsafe { BorrowedFd::borrow_raw(requests.as_raw_fd()) }.try_clone_to_owned()?;
        let listening = Listening {
            volume: self.volume.clone(),
            frontend: self.frontend.clone(),
            shown: self.shown.clone(),
            told: self.told.clone(),
            requests,
            changes,
            closing: self.closing.clone(),
        };
        std::thread::Builder::new()
            .name(format!("changes-{}", self.volume))
            .spawn(move || listening.run())?;
        self.channel = Channel::Heard(UnixStream::from(stop));
        Ok(())
    }
}

/// Waits until the storage server hangs up `watched`, and tells the machine
/// unless the link is being closed on purpose.
fn hung_up(watched: &UnixStream, closing: &AtomicBool, volume: &VolumeName, changes: &Changes) {
    let mut polled = [libc::pollfd {
        fd: watched.as_raw_fd(),
        events: libc::POLLRDHUP,
        revents: 0,
    }];
    loop {
        // SAFETY: `polled` is a valid array of one pollfd whose descriptor stays open while `watched` lives.
        let ready = unsafe { libc::poll(polled.as_mut_ptr(), 1, -1) };
        if ready < 0 {
            if std::io::Error::last_os_error().kind() == std::io::ErrorKind::Interrupted {
                continue;
            }
            return;
        }
        if polled[0].revents & (libc::POLLRDHUP | libc::POLLHUP | libc::POLLERR) != 0 {
            break;
        }
    }
    if !closing.load(Ordering::Acquire) {
        tracing::warn!(volume = %volume, "the storage server hung up the block's link");
        changes.broken();
    }
}

impl Drop for Link {
    fn drop(&mut self) {
        self.closing.store(true, Ordering::Release);
        let _ = self.watched.shutdown(Shutdown::Both);
        if let Channel::Heard(stop) = &self.channel {
            let _ = stop.shutdown(Shutdown::Both);
        }
    }
}

/// What a block is joined to the storage server as, and as how many queues
/// it was made: kept for as long as the block lives, so that it can be
/// joined again whenever its link goes down.
#[derive(Clone)]
pub struct Join {
    storage: crate::storage::Storage,
    volume: VolumeName,
    block: virtax_machine::BlockName,
    cpus: u16,
    queues: u16,
    /// Whether the machine is kept: it does not wait without end for a storage
    /// server that is stuck. This is so from the first link on, and in each
    /// copy.
    kept: bool,
    /// The disk of a kept machine while it has no link.
    was: Arc<Mutex<Option<Was>>>,
    /// Why the storage server, asked last, does not serve it here any more.
    refused: Arc<Mutex<Option<String>>>,
}

/// A block served with a different count of queues than the machine was
/// built with: its state cannot be set into this machine.
#[derive(Debug, thiserror::Error)]
#[error(
    "the storage server serves {volume} with {served} queues, and the machine was built with {built}"
)]
pub struct OtherQueues {
    pub volume: VolumeName,
    pub served: u16,
    pub built: u16,
}

impl Join {
    /// Asks the storage server for the volume and opens a new link to it,
    /// served with the queues the block was made with. A kept machine's is
    /// open by `until`, or not at all.
    fn open(&self, until: Instant) -> anyhow::Result<(Link, Lease)> {
        let until = self.limit(until);
        let lease = attach(&self.storage, &self.volume, &self.block, until);
        *self.refused.lock().unwrap_or_else(PoisonError::into_inner) = match &lease {
            Err(refused @ Refused::NotServed { .. }) => Some(refused.to_string()),
            _ => None,
        };
        let lease = lease?;
        match self.link(&lease, until) {
            Ok(link) => Ok((link, lease)),
            Err(error) => {
                let_go(lease, until);
                Err(error)
            }
        }
    }

    /// `until`, if it counts for this machine.
    fn limit(&self, until: Instant) -> Option<Instant> {
        self.kept.then_some(until)
    }

    fn link(&self, lease: &Lease, until: Option<Instant>) -> anyhow::Result<Link> {
        let link = Link::reach(lease, self.cpus, until)?;
        if link.queues != self.queues {
            return Err(OtherQueues {
                volume: self.volume.clone(),
                served: link.queues,
                built: self.queues,
            }
            .into());
        }
        if let Some(was) = self.was() {
            was.is(&link)?;
        }
        Ok(link)
    }

    fn was(&self) -> Option<Was> {
        self.was
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .clone()
    }

    fn set_was(&self, was: Option<Was>) {
        *self.was.lock().unwrap_or_else(PoisonError::into_inner) = was;
    }
}

/// Asks the storage server for `volume`, until `until` if there is such a time.
pub fn attach(
    storage: &crate::storage::Storage,
    volume: &VolumeName,
    block: &virtax_machine::BlockName,
    until: Option<Instant>,
) -> Result<Lease, Refused> {
    match until {
        Some(until) => storage.attach_within(volume, block, left(until)),
        None => storage.attach(volume, block),
    }
}

/// Lets the volume go, and waits for the answer until `until` if there is such
/// a time.
fn let_go(lease: Lease, until: Option<Instant>) {
    match until {
        Some(until) => lease.let_go_within(left(until)),
        None => drop(lease),
    }
}

/// A link opened off the PCI root's lock for a block whose link broke,
/// waiting for the block to start on it.
type Ready = Arc<Mutex<Option<(Link, Lease)>>>;

/// How long a stopped ring's requests still in flight are waited for, and how
/// long the start of a kept disk may take, with each time it is joined again,
/// and its first link.
pub const IN_FLIGHT: Duration = if cfg!(test) {
    Duration::from_secs(1)
} else {
    Duration::from_secs(30)
};

/// A storage server that answered a ring's stop and did not answer, in
/// [`IN_FLIGHT`], the requests it had taken: the link to it is dropped, and
/// no state of the machine is taken until the block is joined again on a
/// new session (a state taken so would lose those writes, or have the old
/// session answer them late after the disk passed on). One that did not even
/// answer the stop of a kept machine's block is the same, but for the count.
#[derive(Debug, Clone, thiserror::Error)]
#[error(
    "the storage server {}: the block is joined again before the machine's state can be taken",
    self.done()
)]
pub struct InFlight {
    ring: usize,
    volume: VolumeName,
    count: u16,
    /// Whether the stop was answered: nothing says the count otherwise.
    answered: bool,
}

impl InFlight {
    fn done(&self) -> String {
        let (ring, volume, count) = (self.ring, &self.volume, self.count);
        match self.answered {
            true => format!(
                "answered the stop of ring {ring} of {volume} with {count} requests still in flight, and did not answer them in {IN_FLIGHT:?}"
            ),
            false => format!("did not answer the stop of ring {ring} of {volume} in {IN_FLIGHT:?}"),
        }
    }
}

#[cfg(test)]
impl InFlight {
    pub fn for_tests() -> Self {
        Self {
            ring: 0,
            volume: VolumeName::from("root"),
            count: 1,
            answered: true,
        }
    }
}

/// Whether the far end of `stream` has hung up.
fn gone(stream: &UnixStream) -> bool {
    let mut polled = [libc::pollfd {
        fd: std::os::fd::AsRawFd::as_raw_fd(stream),
        events: libc::POLLRDHUP,
        revents: 0,
    }];
    // SAFETY: one pollfd of a socket this block owns, polled without waiting.
    let ready = unsafe { libc::poll(polled.as_mut_ptr(), 1, 0) };
    ready > 0 && polled[0].revents & (libc::POLLRDHUP | libc::POLLHUP | libc::POLLERR) != 0
}

/// A ring started on the block's link: where its used ring is, so that the
/// index the storage server answers a stop with can be held to it.
struct Started {
    index: usize,
    used: GuestAddress,
    memory: GuestMemoryMmap,
}

pub struct VhostUserBlock {
    link: Option<Link>,
    /// Kept from the device's first start in this vmm until it resets; that
    /// of a kept machine from the moment it is kept.
    region: Option<Region>,
    /// Whether the machine reset the block since a queue ran with `region`:
    /// nothing in it counts, and the next start has a new one. It is still
    /// held, as after a crash the storage server makes no new one before it
    /// is given back.
    spent: bool,
    /// Whether what [`Backend::disk`] says of the region changed since it was
    /// written down: no queue of a kept machine runs before it is.
    unwritten: bool,
    /// What was written down last, if anything was: a crash before that leaves
    /// no machine that could go on.
    recorded: Option<kept::Disk>,
    /// The queues that ran in a start that was put off. The next one is told
    /// to begin them anew, and has them go on behind what was answered.
    ran: Vec<usize>,
    /// Set when a stop was given up on: refused again until a new session.
    in_flight: Option<InFlight>,
    /// A stop given up on after a reset, off the PCI root's lock: taken up
    /// at the block's next start or quiet.
    given_up: Arc<Mutex<Option<InFlight>>>,
    started: Vec<Started>,
    lease: Option<Lease>,
    join: Join,
    volume: VolumeName,
    changes: Option<Changes>,
    ready: Ready,
    /// The file system the machine is kept on, if it is kept.
    beside: Option<u64>,
    /// Whether the storage server has said that it gives the region, or that
    /// it has none. Until the machine resets the block or the block is joined
    /// again, that is what counts.
    asked: bool,
    /// Whether the block came back and has had no link since.
    away: bool,
    /// Until when the start of a kept block that is under way may take: its
    /// machine waits for it.
    until: Option<Instant>,
}

impl VhostUserBlock {
    /// The block that `lease` is of. That of a kept machine has its link by
    /// `until`, or not at all.
    pub fn new(
        lease: Lease,
        block: virtax_machine::BlockName,
        cpus: u16,
        until: Option<Instant>,
    ) -> anyhow::Result<Self> {
        let link = match Link::reach(&lease, cpus, until) {
            Ok(link) => link,
            Err(error) => {
                let_go(lease, until);
                return Err(error);
            }
        };
        Ok(Self {
            join: Join {
                storage: lease.storage().clone(),
                volume: lease.volume().clone(),
                block,
                cpus,
                queues: link.queues,
                kept: until.is_some(),
                was: Arc::default(),
                refused: Arc::default(),
            },
            link: Some(link),
            region: None,
            spent: false,
            unwritten: false,
            recorded: None,
            ran: Vec::new(),
            in_flight: None,
            given_up: Arc::default(),
            started: Vec::new(),
            volume: lease.volume().clone(),
            lease: Some(lease),
            changes: None,
            ready: Ready::default(),
            beside: None,
            asked: false,
            away: false,
            until: None,
        })
    }

    /// The same block, of a machine that is `kept` or not.
    pub fn of_kept(mut self, kept: bool) -> Self {
        self.join.kept = kept;
        self
    }

    /// The block as the machine has it now. If it is one that the machine had
    /// before, as `disk`, what was in flight then is void.
    pub fn had(mut self, disk: Option<&kept::Disk>) -> Self {
        let table = disk.and_then(|disk| disk.table.as_ref());
        self.region = table.and_then(|table| Region::found(table, true).ok());
        self.spent = self.region.is_some();
        self
    }

    /// A block made as the machine will see it, with `queues` queues, and
    /// joined to the storage server only by [`Backend::join`].
    pub fn pending(
        storage: crate::storage::Storage,
        volume: VolumeName,
        block: virtax_machine::BlockName,
        cpus: u16,
        queues: u16,
    ) -> Self {
        Self {
            link: None,
            region: None,
            spent: false,
            unwritten: false,
            recorded: None,
            ran: Vec::new(),
            in_flight: None,
            given_up: Arc::default(),
            started: Vec::new(),
            lease: None,
            volume: volume.clone(),
            join: Join {
                storage,
                volume,
                block,
                cpus,
                queues,
                kept: false,
                was: Arc::default(),
                refused: Arc::default(),
            },
            changes: None,
            ready: Ready::default(),
            beside: None,
            asked: false,
            away: false,
            until: None,
        }
    }

    /// Joins the block to the storage server, again if it was joined before:
    /// the storage server is asked for the volume, a new link is opened, and
    /// the block keeps the count of queues it was made with.
    /// A link opened off the lock since the last broke is taken as it is.
    /// A lease of a storage server of the build before is numbered 0, and a
    /// detach of the earlier one would let it go: it is not taken.
    fn connect(&mut self) -> anyhow::Result<()> {
        let until = self.by(IN_FLIGHT);
        self.started.clear();
        let ready = self
            .ready
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .take();
        self.unlink();
        let started = Instant::now();
        let (mut link, lease) = match ready {
            Some((link, lease)) if lease.attachment() != 0 => {
                // It was opened while the machine still had the link before.
                if let Some(was) = self.join.was()
                    && let Err(error) = was.is(&link)
                {
                    drop(link);
                    let_go(lease, self.join.limit(until));
                    return Err(error);
                }
                (link, lease)
            }
            ready => {
                if let Some((link, lease)) = ready {
                    drop(link);
                    let_go(lease, self.join.limit(until));
                }
                self.join.open(until)?
            }
        };
        if let Some(changes) = &self.changes
            && let Err(error) = link.watch(changes.clone())
        {
            tracing::warn!(volume = %self.volume, error = format!("{error:#}"), "cannot listen for the block's changes");
        }
        if let Some(was) = self.join.was()
            && was.shown.capacity() != link.shown.capacity()
            && let Some(changes) = self.changes.clone()
        {
            // The PCI root is locked here, and what is raised locks it.
            std::thread::Builder::new()
                .name(format!("grown-{}", self.volume))
                .spawn(move || changes.raise())?;
        }
        self.join.set_was(None);
        self.away = false;
        self.asked = self.region.is_some();
        tracing::info!(volume = %self.join.volume, took_us = started.elapsed().as_micros(), "a block is joined to the storage server");
        self.link = Some(link);
        self.lease = Some(lease);
        self.in_flight = None;
        Ok(())
    }

    /// Lets the block's link go. The disk of a kept machine stays what it
    /// was meanwhile: that is what is written of it.
    fn unlink(&mut self) {
        if let Some(link) = self.link.take()
            && self.beside.is_some()
        {
            self.join.set_was(Some(Was {
                features: link.features,
                shown: link.shown.clone(),
            }));
        }
        if let Some(lease) = self.lease.take() {
            let_go(lease, self.join.limit(self.by(IN_FLIGHT)));
        }
    }

    /// The time by which something that may take `most` is to be done: no
    /// later than the start that is under way.
    fn by(&self, most: Duration) -> Instant {
        let latest = Instant::now() + most;
        self.until.map_or(latest, |until| until.min(latest))
    }

    /// Asks the storage server for the table of the block's requests in
    /// flight, for queues of up to `size` places, unless the block has one
    /// that counts. Answers false when the link gives no answer.
    fn ask_for_table(&mut self, size: u16) -> bool {
        if self.beside.is_none() {
            return self.have_table(size);
        }
        let answered = self.have_table(size);
        if answered {
            // A new link that gives the answer of the last one says nothing new.
            self.unwritten = self.recorded.is_some() && self.recorded != self.disk();
        }
        answered
    }

    fn have_table(&mut self, size: u16) -> bool {
        let until = self.beside.map(|_| self.by(TABLE_MOST));
        let Some(link) = &mut self.link else {
            return false;
        };
        let kept = self.beside.is_some();
        let has = self.region.is_some() || kept && self.asked;
        if has && !self.spent {
            return true;
        }
        if !link.takes_table(kept) {
            (self.region, self.spent, self.asked) = (None, false, true);
            return true;
        }
        if let Some(spent) = &self.region {
            if link.answers {
                link.frontend.set_hdr_flags(VhostUserHeaderFlag::NEED_REPLY);
            }
            let back = spent
                .clear()
                .map_err(anyhow::Error::from)
                .and_then(|()| link.within(until, |link| Ok(link.give(spent)?)));
            if let Err(error) = back {
                tracing::warn!(volume = %self.volume, error = format!("{error:#}"), "the storage server does not take back the table of requests the block had before its reset");
            }
        }
        // Of one shape for a kept machine, whatever its driver sets.
        let size = if kept { QUEUE_SIZE } else { size };
        let wanted = VhostUserInflight::new(0, 0, link.queues, size);
        let given = link.within(until, |link| Ok(link.frontend.get_inflight_fd(&wanted)));
        let region = match given {
            Ok(Ok((description, file))) => Some(Region::given(description, file, self.beside)),
            Err(error) => {
                tracing::error!(volume = %self.volume, error = format!("{error:#}"), "the storage server does not answer with a table for the block's requests in flight");
                return false;
            }
            Ok(Err(error)) if kept && unanswered(&error) => {
                tracing::error!(volume = %self.volume, %error, "the storage server does not answer with a table for the block's requests in flight");
                return false;
            }
            Ok(Err(error)) => {
                tracing::error!(volume = %self.volume, %error, "the storage server gives no region for the block's requests in flight; the block goes on without one, and a session that ends without a save takes up its rings from the used index alone");
                None
            }
        };
        self.region = region;
        (self.spent, self.asked) = (false, true);
        link.taken = false;
        true
    }

    /// Asks for the table that the next start goes on with, on a new link when
    /// this one gives no answer.
    fn prepare(&mut self, largest: u16) {
        self.taken_up();
        if (self.in_flight.is_some() || !self.ask_for_table(largest)) && self.connect().is_ok() {
            self.ask_for_table(largest);
        }
    }

    /// Asks for the table that the disk of a kept machine goes on with, and
    /// has the storage server take it, if that one keeps one.
    fn hand_table(&mut self) -> anyhow::Result<()> {
        let answered = self.ask_for_table(QUEUE_SIZE);
        let (until, volume) = (self.by(TABLE_MOST), &self.volume);
        anyhow::ensure!(
            answered,
            "the storage server gives no table for what {volume} has in flight"
        );
        match (&mut self.link, &self.region) {
            (Some(link), Some(region)) => link.within(Some(until), |link| link.hand(region)),
            _ => Ok(()),
        }
    }

    /// Starts the queues of `activation` on the block's link.
    fn start(&mut self, activation: &Activation) -> anyhow::Result<()> {
        self.stop()?;
        let kept = self.beside.is_some();
        let until = kept.then(|| self.by(IN_FLIGHT));
        let queues = activation.queues.iter().flatten();
        let largest = queues.map(|active| active.queue.size()).max();
        let answered = self.ask_for_table(largest.unwrap_or(0));
        let volume = self.volume.clone();
        anyhow::ensure!(
            answered || !kept || self.link.is_none(),
            "the storage server gives no table for what {volume} has in flight"
        );
        anyhow::ensure!(
            !self.unwritten,
            "where {volume} has its requests in flight is not written down yet"
        );
        let link = self
            .link
            .as_mut()
            .with_context(|| format!("the block {volume} is not joined to the storage server"))?;
        let (region, started) = (self.region.as_ref(), &mut self.started);
        link.within(until, |link| {
            Self::set_up(link, region, activation, kept, started)
        })
    }

    /// Gives the storage server `region` and the queues, and says in `started`
    /// which may run.
    fn set_up(
        link: &mut Link,
        region: Option<&Region>,
        activation: &Activation,
        kept: bool,
        started: &mut Vec<Started>,
    ) -> anyhow::Result<()> {
        let (memory, volume) = (&activation.memory, link.volume.clone());
        if kept {
            if link.inflight && link.answers {
                link.frontend.set_hdr_flags(VhostUserHeaderFlag::NEED_REPLY);
            }
            // A kept machine's disk has the table, or it has nothing: without
            // it a request could be carried out twice after a comeback.
            region.map_or(Ok(()), |region| link.hand(region))?;
        } else if link.inflight
            && let Some(region) = region
            && let Err(error) = link.give(region)
        {
            tracing::error!(%volume, %error, "the storage server refuses the block's region of requests in flight; this session goes on without it, and a session that ends without a save takes up its rings from the used index alone");
        }
        link.frontend
            .set_features(activation.features | PROTOCOL_FEATURES)?;
        link.frontend.set_mem_table(&memory::shared(memory))?;
        for (index, active) in activation.queues.iter().enumerate() {
            let Some(active) = active else {
                continue;
            };
            let queue = &active.queue;
            link.frontend.set_vring_num(index, queue.size())?;
            link.frontend.set_vring_addr(index, &ring(memory, queue)?)?;
            link.frontend.set_vring_base(index, queue.next_avail())?;
            if let Some(event) = active.interrupt.event() {
                link.frontend.set_vring_call(index, event)?;
            }
            link.frontend.set_vring_kick(index, &active.kick)?;
            // Before it runs: on a link that breaks now it may run or not.
            started.push(Started {
                index,
                used: GuestAddress(queue.used_ring()),
                memory: memory.clone(),
            });
            link.frontend.set_vring_enable(index, true)?;
            active.kick.write(1)?;
        }
        Ok(())
    }

    /// Stops every started ring and says where each stands. A storage
    /// server must answer every request it took before it answers the stop
    /// (vhost-user's GET_VRING_BASE). One that answers first and finishes
    /// after is waited for, its session still open, until the used index in
    /// the machine's memory reaches what it answered. A session that breaks
    /// meanwhile ends the wait at once: nothing is left to answer late, and
    /// the block goes on from the used index as after any broken link. One
    /// that does not finish in [`IN_FLIGHT`] has its link dropped, so that
    /// nothing it took can be answered into the machine, and the stop fails
    /// with [`InFlight`]. The block of a kept machine waits no longer than
    /// that for the answer to the stop either.
    fn stop(&mut self) -> anyhow::Result<Positions> {
        let Some(stopping) = self.asking()?.map(Asking::ask) else {
            return Ok(Vec::new());
        };
        match stopping.and_then(Stopping::wait) {
            Ok(positions) => Ok(positions),
            Err(Waited::InFlight(in_flight)) => {
                self.give_up(in_flight.clone());
                Err(in_flight.into())
            }
            Err(Waited::Failed(error)) => Err(error),
        }
    }

    /// What asking the storage server to stop every started ring needs,
    /// taken out of the block with nothing asked yet: the asking can then
    /// be done where no lock is held.
    fn asking(&mut self) -> anyhow::Result<Option<Asking>> {
        let Some(link) = self.link.as_ref() else {
            return Ok(None);
        };
        Ok(Some(Asking {
            frontend: link.frontend.clone(),
            volume: self.volume.clone(),
            queues: link.queues,
            watched: link.watched.try_clone()?,
            started: std::mem::take(&mut self.started),
            until: self.join.limit(Instant::now() + IN_FLIGHT),
        }))
    }

    /// The link of a stop given up on is dropped, so that nothing it took
    /// can be answered into the machine, and the block refuses a stop again
    /// until a new session.
    fn give_up(&mut self, in_flight: InFlight) {
        tracing::error!(volume = %self.volume, error = %in_flight, "the block's link is dropped");
        self.unlink();
        self.in_flight = Some(in_flight);
    }

    /// Takes up a stop given up on after a reset, off the PCI root's lock.
    fn taken_up(&mut self) {
        let given_up = self
            .given_up
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .take();
        if let Some(in_flight) = given_up {
            self.give_up(in_flight);
        }
    }
}

/// Has each queue that may have run on a link that is gone, as those at `ran`
/// may, go on from the last request that the machine was answered there.
fn go_on_behind_answers(activation: &mut Activation, ran: &[usize]) -> anyhow::Result<()> {
    let begun = activation.activated != Activated::ByDriver;
    for (index, active) in activation.queues.iter_mut().enumerate() {
        if let Some(active) = active
            && (begun || ran.contains(&index))
        {
            let queue = &mut active.queue;
            let answered = queue.used_idx(&activation.memory, Ordering::Acquire)?.0;
            queue.set_next_avail(answered);
            queue.set_next_used(answered);
        }
    }
    Ok(())
}

/// A block's started rings, to be asked to stop, and the time by which a kept
/// machine's have to be.
struct Asking {
    frontend: Frontend,
    volume: VolumeName,
    queues: u16,
    watched: UnixStream,
    started: Vec<Started>,
    until: Option<Instant>,
}

impl Asking {
    /// Asks the storage server to stop each ring (vhost-user's
    /// GET_VRING_BASE), which ours answers once every request it took is
    /// answered: what is left is to wait for those a server answered after
    /// ([`Stopping::wait`]), which needs nothing of the block.
    fn ask(self) -> Result<Stopping, Waited> {
        let asked = std::cell::Cell::new(0);
        let stopped = within(&self.watched, self.until, || {
            let each = self.started.into_iter().map(|started| {
                asked.set(started.index);
                let next = self.frontend.get_vring_base(started.index)?;
                Ok((started, u16::try_from(next)?))
            });
            each.collect()
        });
        match (stopped, self.until) {
            (Ok(stopped), until) => Ok(Stopping {
                volume: self.volume,
                queues: self.queues,
                watched: self.watched,
                stopped,
                asked: Instant::now(),
                until: until.unwrap_or_else(|| Instant::now() + IN_FLIGHT),
            }),
            (Err(_), Some(until)) if left(until).is_zero() => Err(Waited::InFlight(InFlight {
                ring: asked.get(),
                volume: self.volume,
                count: 0,
                answered: false,
            })),
            (Err(error), _) => Err(Waited::Failed(error)),
        }
    }
}

/// Why a wait for a stopped block's requests ended without them.
enum Waited {
    InFlight(InFlight),
    Failed(anyhow::Error),
}

/// A block's rings, asked to stop: the requests the storage server took are
/// waited for.
struct Stopping {
    volume: VolumeName,
    queues: u16,
    watched: UnixStream,
    stopped: Vec<(Started, u16)>,
    asked: Instant,
    until: Instant,
}

impl Stopping {
    fn wait(self) -> Result<Positions, Waited> {
        let Self {
            volume,
            queues,
            watched,
            stopped,
            asked,
            until,
        } = self;
        let mut positions = vec![None; usize::from(queues)];
        let mut behind = 0_u16;
        for (started, next) in stopped {
            let mut first = true;
            loop {
                let used: u16 = started
                    .memory
                    .read_obj(GuestAddress(started.used.0 + 2))
                    .context("cannot read a ring's used index")
                    .map_err(Waited::Failed)?;
                if used == next {
                    break;
                }
                if first {
                    behind = behind.saturating_add(next.wrapping_sub(used));
                    first = false;
                }
                if gone(&watched) {
                    return Err(Waited::Failed(anyhow::anyhow!(
                        "the storage server of {volume} hung up with {} requests of ring {} still in flight",
                        next.wrapping_sub(used),
                        started.index
                    )));
                }
                if left(until).is_zero() {
                    return Err(Waited::InFlight(InFlight {
                        ring: started.index,
                        volume: volume.clone(),
                        count: next.wrapping_sub(used),
                        answered: true,
                    }));
                }
                std::thread::sleep(Duration::from_millis(1));
            }
            if let Some(position) = positions.get_mut(started.index) {
                *position = Some(Position::settled(next));
            }
        }
        if behind > 0 {
            tracing::warn!(volume = %volume, behind, waited_us = asked.elapsed().as_micros(), "the storage server answered a stop before the requests it took: they were waited for");
        }
        Ok(positions)
    }
}

impl Backend for VhostUserBlock {
    fn id(&self) -> u16 {
        2
    }

    fn adopt(&mut self, saved: &[u8]) -> bool {
        let (Some(sectors), Some(link)) = (saved.first_chunk::<8>(), self.link.as_ref()) else {
            return false;
        };
        let was = u64::from_le_bytes(*sectors);
        let now = link.shown.capacity();
        if was != now {
            tracing::info!(volume = %link.volume, was, now, "the block's size changed while its machine was saved");
        }
        was != now
    }

    fn class(&self) -> u32 {
        0x01_80_00
    }

    fn features(&self) -> u64 {
        match &self.link {
            Some(link) => link.features,
            None => self.join.was().map_or(0, |was| was.features),
        }
    }

    fn queues(&self) -> u16 {
        self.link
            .as_ref()
            .map_or(self.join.queues, |link| link.queues)
    }

    fn queue_size(&self) -> u16 {
        QUEUE_SIZE
    }

    fn read_config(&self, offset: u64, data: &mut [u8]) {
        match &self.link {
            Some(link) => link.shown.read(offset, data),
            None => match self.join.was() {
                Some(was) => was.shown.read(offset, data),
                None => data.fill(0),
            },
        }
    }

    fn keep(&mut self, beside: u64) {
        self.beside = Some(beside);
        // Queues that run already would have nothing to do with a new one.
        if self.link.is_some() && self.started.is_empty() {
            self.ask_for_table(QUEUE_SIZE);
        }
    }

    fn disk(&self) -> Option<kept::Disk> {
        let place = match &self.region {
            Some(region) => region.place.clone().map(Some),
            None if self.asked => {
                Err("its storage server keeps no table of its requests in flight".to_owned())
            }
            None => Ok(None),
        };
        let (table, lack) = match place {
            Ok(table) => (table, String::new()),
            Err(why) => (None, format!("block {}: {why}", self.join.block)),
        };
        Some(kept::Disk {
            slot: 0,
            features: self.features(),
            table,
            lack,
            spent: self.spent,
        })
    }

    fn recall(&mut self, was: &saved::Device, disk: &kept::Disk) -> anyhow::Result<()> {
        anyhow::ensure!(
            disk.table.is_some() || disk.spent || !started(was),
            "no table says what {} has in flight",
            self.volume
        );
        let found = |table| Region::found(table, disk.spent);
        self.region = match disk.table.as_ref().map(found).transpose() {
            Err(error) if disk.spent => {
                tracing::warn!(volume = %self.volume, error = format!("{error:#}"), "the table of requests a disk had before its reset is gone");
                None
            }
            region => region?,
        };
        self.spent = disk.spent;
        self.asked = self.region.is_some();
        self.beside = Some(match &self.region {
            Some(region) => region.file.metadata()?.dev(),
            None => 0,
        });
        self.join.set_was(Some(Was {
            features: disk.features,
            shown: Arc::new(Shown::new(&was.device_config, self.join.queues)),
        }));
        self.away = true;
        Ok(())
    }

    fn refused(&self) -> Option<String> {
        let refused = self.join.refused.lock();
        refused.unwrap_or_else(PoisonError::into_inner).clone()
    }

    fn before_start(&mut self, largest: u16) {
        if self.away {
            return;
        }
        self.until = Some(Instant::now() + IN_FLIGHT);
        self.prepare(largest);
    }

    fn before_repair(&mut self) -> bool {
        let due = self.beside.is_some() && (self.spent || !self.asked);
        self.until = due.then(|| Instant::now() + IN_FLIGHT);
        if due && (self.link.is_some() || self.connect().is_ok()) {
            self.prepare(QUEUE_SIZE);
        }
        due
    }

    fn hand_over(&mut self) -> anyhow::Result<()> {
        if self.beside.is_none() || self.away {
            return Ok(());
        }
        self.until = Some(Instant::now() + IN_FLIGHT);
        let mut handed = self.hand_table();
        if let Err(first) = handed {
            tracing::warn!(volume = %self.volume, error = format!("{first:#}"), "the block is joined to the storage server again for its table of requests");
            let again = self.connect().and_then(|()| self.hand_table());
            handed = again.with_context(|| {
                let volume = &self.volume;
                format!("the block of {volume} cannot go on ({first:#})")
            });
        }
        self.until = None;
        handed
    }

    fn written(&mut self) {
        (self.unwritten, self.recorded) = (false, self.disk());
    }

    fn unwritten(&self) -> bool {
        self.unwritten
    }

    fn away(&self) -> bool {
        self.away
    }

    fn activate(&mut self, mut activation: Activation) -> anyhow::Result<()> {
        let until = self.by(IN_FLIGHT);
        // The other half is to join the block again and start it there.
        self.until = Some(Instant::now() + left(until) / 2);
        self.taken_up();
        let mut ran = std::mem::take(&mut self.ran);
        if !ran.is_empty() {
            go_on_behind_answers(&mut activation, &ran)?;
        }
        let first = self.start(&activation);
        self.until = Some(until);
        let Err(first) = first else {
            self.until = None;
            return Ok(());
        };
        if self.unwritten {
            self.ran = ran;
            return Err(first);
        }
        tracing::warn!(volume = %self.volume, error = format!("{first:#}"), "the block's link is down; the block is joined to the storage server again");
        ran.extend(self.started.iter().map(|started| started.index));
        let again = self
            .connect()
            .and_then(|()| go_on_behind_answers(&mut activation, &ran))
            .and_then(|()| self.start(&activation));
        if self.unwritten {
            self.ran = ran;
        } else {
            self.until = None;
        }
        again.with_context(|| {
            format!(
                "the block {} on {} cannot be joined again ({first:#})",
                self.join.block, self.volume
            )
        })
    }

    fn quiesce(&mut self) -> anyhow::Result<Positions> {
        self.taken_up();
        if let Some(in_flight) = &self.in_flight {
            return Err(in_flight.clone().into());
        }
        self.stop()
    }

    fn watch(&mut self, changes: Changes) {
        self.changes = Some(changes.clone());
        let Some(link) = self.link.as_mut() else {
            return;
        };
        if let Err(error) = link.watch(changes) {
            tracing::warn!(volume = %self.volume, error = format!("{error:#}"), "cannot listen for the block's changes");
        }
    }

    /// Stops the queues; the machine reset the device, so what the storage
    /// server kept in flight for it is let go: its next start asks for a
    /// new region, and only a kept machine holds the old one until then. The
    /// storage server is asked to stop, and what it still
    /// had is waited for, once the PCI root's lock is let go.
    fn reset(&mut self) -> super::Ending {
        self.until = None;
        self.ran.clear();
        self.taken_up();
        let mut ending = super::Ending::default();
        match self.asking() {
            Ok(Some(asking)) => {
                let given_up = self.given_up.clone();
                ending.then(move || match asking.ask().and_then(Stopping::wait) {
                    Ok(_) => {}
                    Err(Waited::InFlight(in_flight)) => {
                        *given_up.lock().unwrap_or_else(PoisonError::into_inner) = Some(in_flight);
                    }
                    Err(Waited::Failed(error)) => {
                        tracing::warn!(
                            error = format!("{error:#}"),
                            "cannot stop a block's queues"
                        );
                    }
                });
            }
            Ok(None) => {}
            Err(error) => {
                tracing::warn!(volume = %self.volume, error = format!("{error:#}"), "cannot stop a block's queues");
            }
        }
        self.spent = self.beside.is_some();
        if !self.spent {
            self.region = None;
        }
        ending
    }

    fn join(&mut self) -> anyhow::Result<()> {
        match self.link {
            Some(_) => Ok(()),
            None => self.connect(),
        }
    }

    /// Opens a new link to the storage server, waiting for it as long as it
    /// takes to come back, unless one is ready already.
    fn rejoiner(&self) -> Option<super::Rejoin> {
        let (join, ready) = (self.join.clone(), Arc::downgrade(&self.ready));
        Some(Arc::new(move |keep: &super::Keep<'_>| {
            let ready = ready.upgrade().ok_or(super::Unjoined::Gone)?;
            if ready
                .lock()
                .unwrap_or_else(PoisonError::into_inner)
                .is_some()
            {
                return Ok(());
            }
            let until = Instant::now() + IN_FLIGHT;
            let mut opened = Some(join.open(until).map_err(super::Unjoined::Failed)?);
            if keep(&mut || {
                *ready.lock().unwrap_or_else(PoisonError::into_inner) = opened.take();
            }) {
                return Ok(());
            }
            tracing::info!(volume = %join.volume, "the block was joined again as its machine came to be held: what was opened is let go, and the block is joined at the resume");
            if let Some((link, lease)) = opened {
                drop(link);
                let_go(lease, join.limit(until));
            }
            Err(super::Unjoined::Held)
        }))
    }
}

#[cfg(test)]
mod tests {
    use std::io::{Read, Write};
    use std::sync::atomic::AtomicU64;

    use vmm_sys_util::eventfd::EventFd;
    use vmm_sys_util::sock_ctrl_msg::ScmSocket;

    use crate::vm::virtio::{Activated, Active, Interrupt};

    use super::*;

    mod served;

    const GET_FEATURES: u32 = 1;
    const GET_PROTOCOL_FEATURES: u32 = 15;
    const SET_BACKEND_REQ_FD: u32 = 21;
    const GET_CONFIG: u32 = 24;
    const GET_VRING_BASE: u32 = 11;
    const CONFIG_CHANGE: u32 = 2;
    const VERSION: u32 = 0x1;
    const REPLY: u32 = 0x4;
    const NEED_REPLY: u32 = 0x8;
    const PATIENT: Duration = Duration::from_secs(10);

    fn header(request: u32, flags: u32, size: usize) -> Vec<u8> {
        [request, flags, u32::try_from(size).unwrap()]
            .iter()
            .flat_map(|word| word.to_le_bytes())
            .collect()
    }

    fn word(bytes: &[u8], at: usize) -> u32 {
        u32::from_le_bytes(bytes[at..at + 4].try_into().unwrap())
    }

    fn reply(stream: &mut UnixStream, request: u32, body: &[u8]) {
        let mut message = header(request, VERSION | REPLY, body.len());
        message.extend_from_slice(body);
        stream.write_all(&message).unwrap();
    }

    fn serve(stream: UnixStream, sectors: Arc<AtomicU64>, channel: mpsc::Sender<UnixStream>) {
        serve_stopping(stream, sectors, channel, |_| (0, false));
    }

    /// A storage server's backend that answers each stop of a ring with what
    /// `stop` gives for it, hanging up right after when it also says so.
    fn serve_stopping(
        mut stream: UnixStream,
        sectors: Arc<AtomicU64>,
        channel: mpsc::Sender<UnixStream>,
        stop: impl Fn(u32) -> (u32, bool),
    ) {
        let offered = PROTOCOL_FEATURES | VERSION_1;
        let protocol = (VhostUserProtocolFeatures::CONFIG
            | VhostUserProtocolFeatures::REPLY_ACK
            | VhostUserProtocolFeatures::BACKEND_REQ)
            .bits();
        loop {
            let mut head = [0u8; 12];
            let Ok((12, file)) = stream.recv_with_fd(&mut head) else {
                return;
            };
            let (request, flags) = (word(&head, 0), word(&head, 4));
            let mut body = vec![0u8; usize::try_from(word(&head, 8)).unwrap()];
            stream.read_exact(&mut body).unwrap();
            match request {
                GET_FEATURES => reply(&mut stream, request, &offered.to_le_bytes()),
                GET_PROTOCOL_FEATURES => reply(&mut stream, request, &protocol.to_le_bytes()),
                GET_CONFIG => {
                    let mut config = body[..12].to_vec();
                    let mut space = [0u8; CONFIG_SIZE];
                    space[..8].copy_from_slice(&sectors.load(Ordering::Acquire).to_le_bytes());
                    config.extend_from_slice(&space[..usize::try_from(word(&body, 4)).unwrap()]);
                    reply(&mut stream, request, &config);
                }
                GET_VRING_BASE => {
                    let index = word(&body, 0);
                    let (base, hang_up) = stop(index);
                    let mut state = index.to_le_bytes().to_vec();
                    state.extend_from_slice(&base.to_le_bytes());
                    reply(&mut stream, request, &state);
                    if hang_up {
                        return;
                    }
                }
                SET_BACKEND_REQ_FD => {
                    let file = file.expect("the frontend gives its end of the channel");
                    channel
                        .send(UnixStream::from(std::os::fd::OwnedFd::from(file)))
                        .unwrap();
                }
                _ => {}
            }
            if flags & NEED_REPLY != 0 && request != GET_CONFIG {
                reply(&mut stream, request, &0u64.to_le_bytes());
            }
        }
    }

    #[test]
    fn a_block_the_storage_server_says_has_changed_reads_its_new_size_and_raises_the_change() {
        let sectors = Arc::new(AtomicU64::new(2048));
        let (ours, theirs) = UnixStream::pair().unwrap();
        let (giving, given) = mpsc::channel();
        let serving = std::thread::spawn({
            let sectors = sectors.clone();
            move || serve(theirs, sectors, giving)
        });
        let mut link = Link::open(ours, VolumeName::from("growing"), 4).unwrap();
        assert_eq!(link.shown.capacity(), 2048);
        let (raising, raised) = mpsc::channel();
        link.watch(Changes::new(move || raising.send(()).unwrap()))
            .unwrap();
        let mut channel = given.recv_timeout(PATIENT).unwrap();

        sectors.store(8192, Ordering::Release);
        channel
            .write_all(&header(CONFIG_CHANGE, VERSION | NEED_REPLY, 0))
            .unwrap();

        let mut answer = [0u8; 20];
        channel.read_exact(&mut answer).unwrap();
        assert_eq!(word(&answer, 0), CONFIG_CHANGE);
        assert_ne!(word(&answer, 4) & REPLY, 0);
        assert_eq!(&answer[12..], &0u64.to_le_bytes());
        raised.recv_timeout(PATIENT).unwrap();
        let mut read = [0u8; 8];
        link.shown.read(0, &mut read);
        assert_eq!(u64::from_le_bytes(read), 8192);
        let mut queues = [0u8; 2];
        link.shown.read(NUM_QUEUES as u64, &mut queues);
        assert_eq!(u16::from_le_bytes(queues), 1);

        drop(link);
        serving.join().unwrap();
    }

    #[test]
    fn a_block_shows_the_storage_server_s_configuration_with_its_own_count_of_queues() {
        let mut payload = [0u8; CONFIG_SIZE];
        payload[..8].copy_from_slice(&4096u64.to_le_bytes());
        payload[NUM_QUEUES..NUM_QUEUES + 2].copy_from_slice(&8u16.to_le_bytes());
        let shown = Shown::new(&payload, 2);
        assert_eq!(shown.capacity(), 4096);
        payload[..8].copy_from_slice(&6144u64.to_le_bytes());
        assert_eq!(shown.take(&payload), 4096);
        let mut read = [0u8; 10];
        shown.read(NUM_QUEUES as u64 - 8, &mut read);
        assert_eq!(&read[8..], &2u16.to_le_bytes());
        assert_eq!(shown.capacity(), 6144);
    }

    const USED: u64 = 0x3000;

    /// A block on a stub storage server whose ring 0 runs on `memory`, its
    /// used ring at USED, the server answering a stop with `base` and calling
    /// `answered` as it does.
    fn stopping(
        memory: &GuestMemoryMmap,
        base: u16,
        answered: impl Fn() + Send + 'static,
    ) -> (VhostUserBlock, std::thread::JoinHandle<()>) {
        stopping_then(memory, base, false, answered)
    }

    fn stopping_then(
        memory: &GuestMemoryMmap,
        base: u16,
        hang_up: bool,
        answered: impl Fn() + Send + 'static,
    ) -> (VhostUserBlock, std::thread::JoinHandle<()>) {
        let (ours, theirs) = UnixStream::pair().unwrap();
        let (giving, _given) = mpsc::channel();
        let serving = std::thread::spawn(move || {
            serve_stopping(theirs, Arc::new(AtomicU64::new(2048)), giving, |_| {
                answered();
                (u32::from(base), hang_up)
            });
        });
        let runtime = tokio::runtime::Builder::new_current_thread()
            .build()
            .unwrap();
        let mut block = VhostUserBlock::pending(
            crate::storage::Storage::new(
                std::path::Path::new("/nowhere/blocks.sock"),
                runtime.handle().clone(),
            ),
            VolumeName::from("stopped"),
            virtax_machine::BlockName::from("root"),
            1,
            1,
        );
        block.link = Some(Link::open(ours, VolumeName::from("stopped"), 1).unwrap());
        block.started = vec![Started {
            index: 0,
            used: GuestAddress(USED),
            memory: memory.clone(),
        }];
        (block, serving)
    }

    fn memory_answered(answered: u16) -> GuestMemoryMmap {
        let memory = GuestMemoryMmap::from_ranges(&[(GuestAddress(0), 0x10000)]).unwrap();
        memory.write_obj(answered, GuestAddress(USED + 2)).unwrap();
        memory
    }

    #[test]
    fn a_ring_whose_requests_are_all_answered_when_it_stops_is_saved_where_it_stopped() {
        let memory = memory_answered(5);
        let (mut block, serving) = stopping(&memory, 5, || {});
        let asked = Instant::now();
        let positions = block.stop().expect("the ring stops");
        assert_eq!(positions, vec![Some(Position::settled(5))]);
        assert!(
            asked.elapsed() < Duration::from_millis(500),
            "nothing is waited for"
        );
        drop(block);
        serving.join().unwrap();
    }

    /// A storage server that answers the stop first and the request it took
    /// after (as qemu-storage-daemon does) is waited for, so that the state
    /// saved never claims answered a request whose answer then goes nowhere.
    #[test]
    fn a_storage_server_that_answers_a_stop_before_the_request_it_took_is_waited_for() {
        let memory = memory_answered(4);
        let late = memory.clone();
        let (mut block, serving) = stopping(&memory, 5, move || {
            let late = late.clone();
            std::thread::spawn(move || {
                std::thread::sleep(Duration::from_millis(200));
                late.write_obj(5u16, GuestAddress(USED + 2)).unwrap();
            });
        });
        let asked = Instant::now();
        let positions = block
            .stop()
            .expect("the ring stops once the request is answered");
        assert!(
            asked.elapsed() >= Duration::from_millis(200),
            "the late answer is waited for"
        );
        assert_eq!(positions, vec![Some(Position::settled(5))]);
        drop(block);
        serving.join().unwrap();
    }

    /// One that never answers what it took has its link dropped, so that it
    /// cannot answer into the machine late, and every save is refused until
    /// the block is joined again on a new session.
    #[test]
    fn a_storage_server_that_never_answers_a_request_it_took_has_its_link_dropped_and_the_save_refused()
     {
        let memory = memory_answered(3);
        let (mut block, serving) = stopping(&memory, 5, || {});
        let refused = block.quiesce().expect_err("no state that loses a write");
        let in_flight = refused
            .downcast_ref::<InFlight>()
            .expect("a refusal of its own kind");
        assert_eq!(in_flight.count, 2);
        assert_eq!(
            refused.to_string(),
            format!(
                "the storage server answered the stop of ring 0 of stopped with 2 requests still in flight, and did not answer them in {IN_FLIGHT:?}: the block is joined again before the machine's state can be taken"
            )
        );
        assert!(block.link.is_none(), "the link is dropped");
        serving
            .join()
            .expect("the storage server's session ends: it holds nothing it can answer");
        assert!(
            block
                .quiesce()
                .expect_err("refused again")
                .downcast_ref::<InFlight>()
                .is_some(),
            "and again, until a new session"
        );
    }

    /// One that says nothing at all to the stop holds a kept machine up no
    /// longer than one that keeps its requests, also where the machine resets
    /// the block.
    #[test]
    fn a_stop_that_is_not_answered_is_given_up_for_a_kept_machine() {
        for reset in [false, true] {
            let (mut block, ended) = stopping(&memory_answered(3), 5, || {});
            let (ours, theirs) = UnixStream::pair().unwrap();
            let (done, waits) = mpsc::channel::<()>();
            let serving = std::thread::spawn(move || {
                let watch = |request| request != GET_VRING_BASE || waits.recv().is_ok();
                let gives = (|| None, watch);
                let asked = Asked::default();
                serve_offering(offered(), theirs, asked, false, Duration::ZERO, gives);
            });
            block = block.of_kept(true);
            block.link = Some(Link::open(ours, VolumeName::from("stopped"), 1).unwrap());
            ended.join().unwrap();
            let (given, stopped) = mpsc::channel();
            std::thread::scope(|scope| {
                scope.spawn(move || {
                    if reset {
                        drop(block.reset());
                    }
                    let refused = block.quiesce().expect_err("it did not stop");
                    let _ = given.send((refused, block.link.is_none()));
                });
                let stopped = stopped.recv_timeout(2 * IN_FLIGHT);
                drop(done);
                let (refused, let_go) = stopped.expect("it waits for ever");
                assert!(refused.downcast_ref::<InFlight>().is_some(), "{refused:#}");
                let why = "did not answer the stop of ring 0 of stopped";
                assert!(refused.to_string().contains(why), "{refused}");
                assert!(let_go, "the link is dropped");
            });
            serving.join().unwrap();
        }
    }

    /// A machine that is not kept waits for the answer, as long as it takes.
    #[test]
    fn a_stop_that_is_answered_late_is_waited_for_where_a_machine_is_not_kept() {
        let late = || std::thread::sleep(IN_FLIGHT * 3 / 2);
        let (mut block, serving) = stopping(&memory_answered(5), 5, late);
        let positions = block.stop().expect("the ring stops");
        assert_eq!(positions, vec![Some(Position::settled(5))]);
        drop(block);
        serving.join().unwrap();
    }

    /// A block the machine resets while the storage server still has a
    /// request it took asks for the stop and returns at once: the request
    /// is waited for in what the reset leaves to end, once the PCI root's
    /// lock is let go.
    #[test]
    fn a_reset_with_a_request_in_flight_waits_for_it_only_once_it_ends() {
        let memory = memory_answered(4);
        let late = memory.clone();
        let (mut block, serving) = stopping(&memory, 5, move || {
            let late = late.clone();
            std::thread::spawn(move || {
                std::thread::sleep(Duration::from_millis(200));
                late.write_obj(5u16, GuestAddress(USED + 2)).unwrap();
            });
        });
        let asked = Instant::now();
        let ending = block.reset();
        assert!(
            asked.elapsed() < Duration::from_millis(100),
            "the reset waits for nothing in flight itself: {:?}",
            asked.elapsed()
        );
        ending.end();
        assert!(
            asked.elapsed() >= Duration::from_millis(200),
            "what the reset left to end waits for the late answer"
        );
        drop(block);
        serving.join().unwrap();
    }

    /// A storage server that answers the stop only once every request it
    /// took is answered (as ours does: it settles first), here after 300 ms:
    /// the block's reset asks nothing itself, and what it leaves to end,
    /// done once the PCI root's lock is let go, asks and waits.
    #[test]
    fn a_reset_asks_the_storage_server_to_stop_only_once_it_ends() {
        let memory = memory_answered(5);
        let (mut block, serving) = stopping(&memory, 5, || {
            std::thread::sleep(Duration::from_millis(300));
        });
        let asked = Instant::now();
        let ending = block.reset();
        assert!(
            asked.elapsed() < Duration::from_millis(100),
            "the reset asks nothing of the storage server itself: {:?}",
            asked.elapsed()
        );
        ending.end();
        assert!(
            asked.elapsed() >= Duration::from_millis(300),
            "what the reset left to end asks for the stop and waits for its answer"
        );
        assert!(block.link.is_some(), "the link stays");
        drop(block);
        serving.join().unwrap();
    }

    /// One that never answers what it took after a reset has the wait given
    /// up on off the lock, and the block takes it up as a stop given up on:
    /// its link dropped, its saves refused until a new session.
    #[test]
    fn a_reset_whose_request_is_never_answered_drops_the_link_once_it_is_taken_up() {
        let memory = memory_answered(3);
        let (mut block, serving) = stopping(&memory, 5, || {});
        let asked = Instant::now();
        let ending = block.reset();
        assert!(asked.elapsed() < Duration::from_millis(100));
        ending.end();
        let refused = block.quiesce().expect_err("no state that loses a write");
        assert!(refused.downcast_ref::<InFlight>().is_some());
        assert!(block.link.is_none(), "the link is dropped");
        serving.join().unwrap();
    }

    /// One that hangs up while its requests are waited for ends the wait at
    /// once: the block is a broken link's, going on from the used index.
    #[test]
    fn a_storage_server_that_hangs_up_while_its_requests_are_waited_for_ends_the_wait_at_once() {
        let memory = memory_answered(3);
        let (mut block, serving) = stopping_then(&memory, 5, true, || {});
        let asked = Instant::now();
        let broken = block.stop().expect_err("its session broke");
        assert!(
            asked.elapsed() < Duration::from_millis(500),
            "not waited out"
        );
        assert!(
            broken.downcast_ref::<InFlight>().is_none(),
            "a broken link's, not a refusal"
        );
        assert!(block.in_flight.is_none());
        serving.join().unwrap();
    }

    const SET_FEATURES: u32 = 2;
    const SET_MEM_TABLE: u32 = 5;
    const SET_VRING_NUM: u32 = 8;
    const SET_VRING_BASE: u32 = 10;
    const GET_QUEUE_NUM: u32 = 17;
    const GET_INFLIGHT_FD: u32 = 31;
    const SET_INFLIGHT_FD: u32 = 32;

    /// What a stub storage server was asked in one session, in order: each
    /// request, for SET_INFLIGHT_FD the inode of the region it was given, and
    /// for SET_VRING_BASE the place.
    type Asked = Arc<Mutex<Vec<(u32, Option<u64>)>>>;

    /// A storage server's backend that keeps its requests in flight in a
    /// region it gives (a new memfd for each GET_INFLIGHT_FD), and refuses
    /// every SET_INFLIGHT_FD when `refusing`.
    fn serve_inflight_refusing(stream: UnixStream, asked: Asked, refusing: bool) {
        serve_inflight_settling(stream, asked, refusing, Duration::ZERO);
    }

    /// As [`serve_inflight_refusing`], answering a ring's stop only once
    /// `settle` has passed, as ours answers it once every request it took
    /// is answered.
    fn serve_inflight_settling(stream: UnixStream, asked: Asked, refusing: bool, settle: Duration) {
        let region = || {
            let region = vmm_sys_util::tempfile::TempFile::new().unwrap();
            Some(region.as_file().try_clone().unwrap())
        };
        serve_inflight_from(stream, asked, refusing, settle, region, |_| {});
    }

    /// As [`serve_inflight_settling`], with each region from `region`, which
    /// may give none, and `watch` told of each request before it is taken.
    fn serve_inflight_from(
        stream: UnixStream,
        asked: Asked,
        refusing: bool,
        settle: Duration,
        region: impl Fn() -> Option<std::fs::File>,
        watch: impl Fn(u32),
    ) {
        let watch = |request| {
            watch(request);
            true
        };
        serve_offering(offered(), stream, asked, refusing, settle, (region, watch));
    }

    fn offered() -> VhostUserProtocolFeatures {
        VhostUserProtocolFeatures::CONFIG
            | VhostUserProtocolFeatures::REPLY_ACK
            | VhostUserProtocolFeatures::INFLIGHT_SHMFD
    }

    /// As [`serve_inflight_from`], by a storage server that offers `protocol`
    /// and ends once `watch` says no.
    fn serve_offering(
        protocol: VhostUserProtocolFeatures,
        mut stream: UnixStream,
        asked: Asked,
        refusing: bool,
        settle: Duration,
        (region, watch): (impl Fn() -> Option<std::fs::File>, impl Fn(u32) -> bool),
    ) {
        let offered = PROTOCOL_FEATURES | VERSION_1;
        let protocol = protocol.bits();
        loop {
            let mut head = [0u8; 12];
            let Ok((12, file)) = stream.recv_with_fd(&mut head) else {
                return;
            };
            let (request, flags) = (word(&head, 0), word(&head, 4));
            let mut body = vec![0u8; usize::try_from(word(&head, 8)).unwrap()];
            stream.read_exact(&mut body).unwrap();
            let inode = file
                .as_ref()
                .map(|file| std::os::unix::fs::MetadataExt::ino(&file.metadata().unwrap()));
            if !watch(request) {
                return;
            }
            let base = (request == SET_VRING_BASE).then(|| u64::from(word(&body, 4)));
            asked.lock().unwrap().push((request, inode.or(base)));
            match request {
                GET_FEATURES => reply(&mut stream, request, &offered.to_le_bytes()),
                GET_PROTOCOL_FEATURES => reply(&mut stream, request, &protocol.to_le_bytes()),
                GET_QUEUE_NUM => reply(&mut stream, request, &2u64.to_le_bytes()),
                GET_CONFIG => {
                    let mut config = body[..12].to_vec();
                    let mut space = [0u8; CONFIG_SIZE];
                    space[..8].copy_from_slice(&2048u64.to_le_bytes());
                    config.extend_from_slice(&space[..usize::try_from(word(&body, 4)).unwrap()]);
                    reply(&mut stream, request, &config);
                }
                GET_VRING_BASE => {
                    std::thread::sleep(settle);
                    let mut state = body[..4].to_vec();
                    state.extend_from_slice(&0u32.to_le_bytes());
                    reply(&mut stream, request, &state);
                }
                GET_INFLIGHT_FD => {
                    let Some(region) = region() else {
                        reply(&mut stream, request, &[0; 24]);
                        continue;
                    };
                    region.set_len(4096).unwrap();
                    let mut answer = header(request, VERSION | REPLY, body.len());
                    answer.extend_from_slice(&4096u64.to_le_bytes());
                    answer.extend_from_slice(&0u64.to_le_bytes());
                    answer.extend_from_slice(&body[16..]);
                    stream
                        .send_with_fd(&answer[..], region.as_raw_fd())
                        .unwrap();
                }
                _ => {}
            }
            if flags & NEED_REPLY != 0
                && ![GET_CONFIG, GET_VRING_BASE, GET_INFLIGHT_FD].contains(&request)
            {
                let refused = u64::from(refusing && request == SET_INFLIGHT_FD);
                reply(&mut stream, request, &refused.to_le_bytes());
            }
        }
    }

    /// The block joined to a new stub session, as after its storage server
    /// was started again: what that session is asked is in the answer.
    fn joined(block: &mut VhostUserBlock) -> (Asked, std::thread::JoinHandle<()>) {
        joined_refusing(block, false)
    }

    fn joined_refusing(
        block: &mut VhostUserBlock,
        refusing: bool,
    ) -> (Asked, std::thread::JoinHandle<()>) {
        let (ours, theirs) = UnixStream::pair().unwrap();
        let asked = Asked::default();
        let serving = std::thread::spawn({
            let asked = asked.clone();
            move || serve_inflight_refusing(theirs, asked, refusing)
        });
        block.started.clear();
        block.link = Some(Link::open(ours, VolumeName::from("kept"), 1).unwrap());
        (asked, serving)
    }

    /// What a session was asked, read once the block has let it go and the
    /// server has taken everything sent.
    fn closed(
        block: &mut VhostUserBlock,
        asked: &Asked,
        serving: std::thread::JoinHandle<()>,
    ) -> Vec<(u32, Option<u64>)> {
        block.link = None;
        serving.join().unwrap();
        asked.lock().unwrap().clone()
    }

    /// Where in what a session was asked `request` first comes.
    fn at(asked: &[(u32, Option<u64>)], request: u32) -> Option<usize> {
        asked.iter().position(|(asked, _)| *asked == request)
    }

    /// The region given to each session's SET_INFLIGHT_FD.
    fn set_region(asked: &[(u32, Option<u64>)]) -> u64 {
        asked
            .iter()
            .find(|(asked, _)| *asked == SET_INFLIGHT_FD)
            .and_then(|(_, inode)| *inode)
            .expect("the region is set, with its fd")
    }

    /// A block's storage server that keeps its requests in flight in a
    /// region is asked for it once, at the device's first start, and given
    /// that same region on every later session before any ring is set; the
    /// device reset by the machine has a new one.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn a_block_s_requests_in_flight_are_kept_across_its_storage_server_s_sessions_until_it_resets()
    {
        let vm = crate::vm::arch::machine_for_tests();
        let routes = Arc::new(
            crate::vm::interrupts::Routes::new(Arc::new(vm), Default::default()).expect("routes"),
        );
        let msix = Arc::new(crate::vm::interrupts::Msix::new(routes, 2, 0).expect("MSI-X"));
        let backing = vmm_sys_util::tempfile::TempFile::new().unwrap().into_file();
        backing.set_len(0x10000).unwrap();
        let memory = GuestMemoryMmap::from_ranges_with_files([(
            GuestAddress(0),
            0x10000,
            Some(vm_memory::FileOffset::new(backing, 0)),
        )])
        .unwrap();
        let activation = || {
            let mut queue = Queue::new(256).unwrap();
            queue.set_size(16);
            queue.set_desc_table_address(Some(0x1000), Some(0));
            queue.set_avail_ring_address(Some(0x2000), Some(0));
            queue.set_used_ring_address(Some(0x3000), Some(0));
            queue.set_ready(true);
            Activation {
                activated: Activated::AfterPause,
                memory: memory.clone(),
                features: VERSION_1,
                queues: vec![Some(Active {
                    queue,
                    kick: EventFd::new(0).unwrap(),
                    interrupt: Interrupt {
                        msix: msix.clone(),
                        vector: 0,
                    },
                })],
            }
        };
        let runtime = tokio::runtime::Builder::new_current_thread()
            .build()
            .unwrap();
        let mut block = VhostUserBlock::pending(
            crate::storage::Storage::new(
                std::path::Path::new("/nowhere/blocks.sock"),
                runtime.handle().clone(),
            ),
            VolumeName::from("kept"),
            virtax_machine::BlockName::from("root"),
            1,
            1,
        );

        let (first, serving) = joined(&mut block);
        block.start(&activation()).expect("the first start");
        let first = closed(&mut block, &first, serving);
        let (get, set) = (at(&first, GET_INFLIGHT_FD), at(&first, SET_INFLIGHT_FD));
        assert!(get.is_some(), "the region is asked for: {first:?}");
        assert!(
            get < set && set < at(&first, SET_FEATURES),
            "got, set, then the device: {first:?}"
        );
        let region = set_region(&first);

        let (again, serving) = joined(&mut block);
        block
            .start(&activation())
            .expect("a start on the server started again");
        block.reset().end();
        let again = closed(&mut block, &again, serving);
        assert_eq!(
            at(&again, GET_INFLIGHT_FD),
            None,
            "the kept region, not a new one: {again:?}"
        );
        let set = at(&again, SET_INFLIGHT_FD);
        assert!(
            set.is_some()
                && set < at(&again, SET_FEATURES)
                && set < at(&again, SET_MEM_TABLE)
                && set < at(&again, SET_VRING_NUM),
            "the region before anything of the device: {again:?}"
        );
        assert_eq!(set_region(&again), region, "the very same region");

        let (reset, serving) = joined(&mut block);
        block
            .start(&activation())
            .expect("a start after the machine reset the device");
        let reset = closed(&mut block, &reset, serving);
        assert!(
            at(&reset, GET_INFLIGHT_FD).is_some(),
            "a new region: {reset:?}"
        );
        assert_ne!(set_region(&reset), region, "not the one before the reset");

        let (refusing, serving) = joined_refusing(&mut block, true);
        block
            .start(&activation())
            .expect("a server that refuses the region still has the block's rings");
        let refusing = closed(&mut block, &refusing, serving);
        assert!(
            at(&refusing, SET_INFLIGHT_FD) < at(&refusing, SET_VRING_NUM),
            "the rings are set after the refused region: {refusing:?}"
        );
    }

    const SET_VRING_KICK: u32 = 12;

    /// Waits until a session was asked `request` `times` times, as a
    /// request answered nothing may be read after its write returned.
    fn asked_times(asked: &Asked, request: u32, times: usize) -> bool {
        let since = Instant::now();
        while count(asked, request) < times {
            if since.elapsed() > Duration::from_secs(5) {
                return false;
            }
            std::thread::sleep(Duration::from_millis(1));
        }
        true
    }

    /// How many times a session was asked `request`.
    fn count(asked: &Asked, request: u32) -> usize {
        asked
            .lock()
            .unwrap()
            .iter()
            .filter(|(asked, _)| *asked == request)
            .count()
    }

    /// A driver that sets DRIVER_OK again without a reset (0x0B, then 0x0F)
    /// starts nothing: the device says it needs a reset, and its storage
    /// server, which answers a ring's stop only once it settled (300 ms
    /// here), is asked to stop it once the PCI root's lock is let go, the
    /// root free meanwhile. The device then goes quiet for a pause, and a
    /// reset and a start serve its ring again.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn a_driver_s_start_without_a_reset_starts_nothing_and_the_device_needs_one() {
        use crate::vm::bus::Device as _;
        use crate::vm::pci::Function as _;
        let vm = crate::vm::arch::machine_for_tests();
        let routes = Arc::new(
            crate::vm::interrupts::Routes::new(Arc::new(vm), Default::default()).expect("routes"),
        );
        let backing = vmm_sys_util::tempfile::TempFile::new().unwrap().into_file();
        backing.set_len(0x10000).unwrap();
        let memory = GuestMemoryMmap::from_ranges_with_files([(
            GuestAddress(0),
            0x10000,
            Some(vm_memory::FileOffset::new(backing, 0)),
        )])
        .unwrap();
        let runtime = tokio::runtime::Builder::new_current_thread()
            .build()
            .unwrap();
        let mut block = VhostUserBlock::pending(
            crate::storage::Storage::new(
                std::path::Path::new("/nowhere/blocks.sock"),
                runtime.handle().clone(),
            ),
            VolumeName::from("kept"),
            virtax_machine::BlockName::from("root"),
            1,
            1,
        );
        let (ours, theirs) = UnixStream::pair().unwrap();
        let asked = Asked::default();
        let serving = std::thread::spawn({
            let asked = asked.clone();
            move || serve_inflight_settling(theirs, asked, false, Duration::from_millis(300))
        });
        block.link = Some(Link::open(ours, VolumeName::from("kept"), 1).unwrap());
        let base = 0xe000_0000;
        let mut device = super::super::Transport::new(
            super::super::Label {
                kind: crate::proto::saved::Kind::Block,
                name: String::from("root"),
            },
            Box::new(block),
            routes,
            Arc::new(super::super::Windows(vec![(base, 0x1000_0000)])),
            memory,
            base,
            0,
        )
        .expect("a transport");
        device.config_write(
            crate::vm::pci::COMMAND,
            &crate::vm::pci::COMMAND_MEMORY.to_le_bytes(),
        );
        let root = Arc::new(Mutex::new(crate::vm::pci::Root::new()));
        assert!(crate::vm::bus::lock(&root).place(1, Box::new(device)));
        let mut window = crate::vm::pci::Window {
            root: root.clone(),
            base: 0,
        };
        let status = |window: &mut crate::vm::pci::Window| {
            let mut status = [0u8];
            window.read(base + 0x14, &mut status);
            status[0]
        };
        let start = |window: &mut crate::vm::pci::Window| {
            window.write(base + 0x14, &[1 | 2]);
            window.write(base + 0x14, &[1 | 2 | 8]);
            window.write(base + 0x16, &0u16.to_le_bytes());
            window.write(base + 0x18, &16u16.to_le_bytes());
            window.write(base + 0x20, &0x1000u32.to_le_bytes());
            window.write(base + 0x24, &0u32.to_le_bytes());
            window.write(base + 0x28, &0x2000u32.to_le_bytes());
            window.write(base + 0x2c, &0u32.to_le_bytes());
            window.write(base + 0x30, &0x3000u32.to_le_bytes());
            window.write(base + 0x34, &0u32.to_le_bytes());
            window.write(base + 0x1c, &1u16.to_le_bytes());
            window.write(base + 0x14, &[1 | 2 | 8 | 4]);
        };
        start(&mut window);
        assert!(
            asked_times(&asked, SET_VRING_KICK, 1),
            "the driver's start starts the ring"
        );

        let writing = std::thread::spawn({
            let root = root.clone();
            move || {
                let mut window = crate::vm::pci::Window { root, base: 0 };
                window.write(base + 0x14, &[1 | 2 | 8]);
                window.write(base + 0x14, &[1 | 2 | 8 | 4]);
            }
        });
        let since = Instant::now();
        while count(&asked, GET_VRING_BASE) == 0 {
            assert!(
                since.elapsed() < Duration::from_secs(5),
                "the ring is asked to stop"
            );
            std::thread::sleep(Duration::from_millis(1));
        }
        let free = (0..1000).any(|_| {
            let free = root.try_lock().is_ok();
            if !free {
                std::thread::sleep(Duration::from_millis(1));
            }
            free
        });
        let written_meanwhile = writing.is_finished();
        writing.join().unwrap();
        assert!(free, "the root is free while the storage server settles");
        assert!(
            !written_meanwhile,
            "the write returns once the ring has stopped"
        );
        assert_ne!(
            status(&mut window) & 0x40,
            0,
            "the device says it needs a reset"
        );
        std::thread::sleep(Duration::from_millis(20));
        assert_eq!(count(&asked, SET_VRING_KICK), 1, "nothing is started");
        assert_eq!(count(&asked, GET_VRING_BASE), 1, "the ring is stopped once");
        crate::vm::bus::lock(&root)
            .quiesce()
            .expect("the device goes quiet for a pause");
        crate::vm::bus::lock(&root).thaw();

        window.write(base + 0x14, &[0]);
        start(&mut window);
        assert_eq!(status(&mut window) & 0x40, 0, "reset, it needs nothing");
        assert!(
            asked_times(&asked, SET_VRING_KICK, 2),
            "a reset and a start serve the ring again: {:?}",
            asked.lock().unwrap()
        );
        drop(window);
        drop(root);
        serving.join().unwrap();
    }

    /// Storage servers one after another for one kept disk, each asked in a
    /// session of its own.
    struct Sessions {
        directory: tempfile::TempDir,
        keep: Arc<crate::keep::Keep>,
        /// Whether they give tables.
        gives: bool,
        /// Whether they refuse those they are given.
        refuses: bool,
        runtime: tokio::runtime::Runtime,
        /// What was written down as a queue was set up.
        said: mpsc::Receiver<kept::Devices>,
        saying: mpsc::Sender<kept::Devices>,
        serving: Vec<std::thread::JoinHandle<()>>,
    }

    /// Where the disk's registers are.
    const BASE: u64 = 0xe000_0000;

    impl Sessions {
        fn of(gives: bool) -> Self {
            let directory = tempfile::tempdir().unwrap();
            let kept = directory.path().join("kept");
            let owned = crate::keep::own(&kept).unwrap();
            let keep = crate::keep::Keep::begin(&kept, owned, Default::default(), None);
            let (saying, said) = mpsc::channel();
            Self {
                directory,
                keep: Arc::new(keep.unwrap()),
                gives,
                refuses: false,
                runtime: tokio::runtime::Builder::new_multi_thread()
                    .worker_threads(1)
                    .enable_all()
                    .build()
                    .unwrap(),
                said,
                saying,
                serving: Vec::new(),
            }
        }

        fn storage(&self) -> crate::storage::Storage {
            let nowhere = Path::new("/nowhere/blocks.sock");
            crate::storage::Storage::new(nowhere, self.runtime.handle().clone())
        }

        /// The link of a new one. One that is to end as it is asked for its
        /// table `ends` has `next` ready for `block` then.
        fn link(&mut self, block: &VhostUserBlock, ends: Option<u32>, next: Option<Link>) -> Link {
            let (ours, theirs) = UnixStream::pair().unwrap();
            let (keep, saying) = (self.keep.clone(), self.saying.clone());
            let (ready, next) = (block.ready.clone(), std::cell::Cell::new(next));
            let (storage, gives, refuses) = (self.storage(), self.gives, self.refuses);
            let table = self.directory.path().join("table");
            self.serving.push(std::thread::spawn(move || {
                let tables = std::cell::Cell::new(0);
                let watch = |request| {
                    if request == SET_VRING_NUM
                        && let Ok(devices) = keep.devices()
                    {
                        saying.send(devices).unwrap();
                    }
                    tables.set(tables.get() + u32::from(request == GET_INFLIGHT_FD));
                    let goes_on = request != GET_INFLIGHT_FD || ends != Some(tables.get());
                    if !goes_on && let Some(next) = next.take() {
                        let lease = Lease::for_tests(storage.clone(), "kept".into());
                        *ready.lock().unwrap() = Some((next, lease));
                    }
                    goes_on
                };
                let gives = (|| gives.then(|| anew(&table)), watch);
                let asked = Asked::default();
                serve_offering(offered(), theirs, asked, refuses, Duration::ZERO, gives);
            }));
            Link::open(ours, VolumeName::from("kept"), 1).unwrap()
        }

        /// The bus of a kept machine with `block` alone on it.
        fn root(&self, block: VhostUserBlock) -> Arc<Mutex<crate::vm::pci::Root>> {
            self.root_with(Box::new(block), &machine().0)
        }

        fn root_with(
            &self,
            device: Box<dyn Backend>,
            memory: &GuestMemoryMmap,
        ) -> Arc<Mutex<crate::vm::pci::Root>> {
            let mut root = Self::bus_with(device, memory);
            self.keeps(&mut root);
            Arc::new(Mutex::new(root))
        }

        fn keeps(&self, root: &mut crate::vm::pci::Root) {
            use crate::keep::{Part, access::Word};
            let untold = root.keep(
                self.keep.answers(Part::Devices).unwrap(),
                self.keep.word(Word::PciAddress),
                self.keep.file_system().unwrap(),
            );
            assert_eq!(untold, [""; 0]);
        }

        /// The bus of a machine that is not kept yet.
        fn bus(block: VhostUserBlock) -> crate::vm::pci::Root {
            Self::bus_with(Box::new(block), &machine().0)
        }

        fn bus_with(device: Box<dyn Backend>, memory: &GuestMemoryMmap) -> crate::vm::pci::Root {
            use crate::vm::pci::Function as _;
            let vm = crate::vm::arch::machine_for_tests();
            let routes = Arc::new(
                crate::vm::interrupts::Routes::new(Arc::new(vm), Default::default())
                    .expect("routes"),
            );
            let mut device = super::super::Transport::new(
                super::super::Label {
                    kind: crate::proto::saved::Kind::Block,
                    name: String::from("root"),
                },
                device,
                routes,
                Arc::new(super::super::Windows(vec![(BASE, 0x1000_0000)])),
                memory.clone(),
                BASE,
                0,
            )
            .expect("a transport");
            device.config_write(
                crate::vm::pci::COMMAND,
                &crate::vm::pci::COMMAND_MEMORY.to_le_bytes(),
            );
            let mut root = crate::vm::pci::Root::new();
            assert!(root.place(1, Box::new(device)));
            root
        }

        /// What was written down as the disk's queue was set up: that was all
        /// there is to write.
        fn started(&self) -> kept::Disk {
            let before = self.said.recv_timeout(PATIENT).expect("the disk starts");
            let transport = before.devices[0].transport.as_ref().unwrap();
            assert_eq!(transport.status, 1 | 2 | 8 | 4);
            let after = self.keep.devices().unwrap();
            assert_eq!(after, before, "nothing is new after it");
            before.disks[0].clone()
        }

        fn end(self) {
            for serving in self.serving {
                serving.join().unwrap();
            }
        }
    }

    /// The driver sets the disk's one queue up and starts it.
    fn driver_starts(window: &mut crate::vm::pci::Window) {
        driver_starts_with(window, 1);
    }

    /// The same with `queues` queues, whose rings are where [`activation`] has
    /// them.
    fn driver_starts_with(window: &mut crate::vm::pci::Window, queues: u16) {
        use crate::vm::bus::Device as _;
        window.write(BASE + 0x14, &[1 | 2]);
        window.write(BASE + 0x14, &[1 | 2 | 8]);
        for queue in 0..queues {
            window.write(BASE + 0x16, &queue.to_le_bytes());
            window.write(BASE + 0x18, &16u16.to_le_bytes());
            let rings = u32::from(queue) * 0x4000;
            for (register, address) in [(0x20, 0x1000), (0x28, 0x2000), (0x30, 0x3000)] {
                window.write(BASE + register, &u32::to_le_bytes(rings + address));
            }
            window.write(BASE + 0x1c, &1u16.to_le_bytes());
        }
        window.write(BASE + 0x14, &[1 | 2 | 8 | 4]);
    }

    fn needs_reset(window: &mut crate::vm::pci::Window) -> bool {
        use crate::vm::bus::Device as _;
        let mut status = [0];
        window.read(BASE + 0x14, &mut status);
        status[0] & super::super::NEEDS_RESET != 0
    }

    /// Before the storage server is given a queue of a kept disk, it is
    /// written down where the disk's requests in flight stand, or that the
    /// server gives no place for them and the machine is not protected.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn a_kept_disk_s_table_is_written_down_before_a_queue_starts() {
        use crate::vm::bus::Device as _;
        // In the last ones the storage server ends as it is asked for the
        // second table, and so does the one after it, up to one that gives it.
        for (gives, ends) in [(true, 0), (false, 0), (true, 1), (true, 2)] {
            let mut sessions = Sessions::of(gives);
            let mut block = disk();
            let mut link = sessions.link(&block, None, None);
            for left in 1..=ends {
                // The first one has given a table before.
                let at = 1 + u32::from(left == ends);
                link = sessions.link(&block, Some(at), Some(link));
            }
            block.link = Some(link);
            let root = sessions.root(block);
            let kept = || sessions.keep.devices().unwrap().disks[0].clone();
            let first = kept();
            assert_eq!(first.table.is_some(), gives, "before the machine runs");
            assert_eq!(first.lack.is_empty(), gives, "{first:?}");
            let mut window = crate::vm::pci::Window { root, base: 0 };
            let mut start = || {
                driver_starts(&mut window);
                let disk = sessions.started();
                window.write(BASE + 0x14, &[0]);
                let reset = kept();
                assert!(reset.spent && !disk.spent);
                assert_eq!((&reset.table, &reset.lack), (&disk.table, &disk.lack));
                disk
            };
            assert_eq!(start(), first);
            let second = start();
            assert_eq!(second.table != first.table, gives, "a new one: {second:?}");
            assert_eq!(second.lack, first.lack);
            drop(window);
            sessions.end();
        }
    }

    /// The same for a disk that its driver reset and started again while its
    /// storage server was not there: the new table comes with the repair.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn a_repaired_disk_s_new_table_is_written_down_before_a_queue_starts() {
        // The last ones had no table yet as all ended.
        for (had, ends) in [(true, 0), (true, 1), (true, 2), (false, 0), (false, 1)] {
            let mut sessions = Sessions::of(true);
            let written = match had {
                true => let_go(sessions.directory.path()).0,
                false => kept::Disk {
                    features: VERSION_1,
                    ..Default::default()
                },
            };
            let mut block = disk();
            block.recall(&known(), &written).unwrap();
            let mut link = sessions.link(&block, None, None);
            for _ in 0..ends {
                link = sessions.link(&block, Some(1), Some(link));
            }
            let ready = block.ready.clone();
            let lease = Lease::for_tests(sessions.storage(), "kept".into());
            let root = sessions.root(block);
            let mut window = crate::vm::pci::Window {
                root: root.clone(),
                base: 0,
            };
            driver_starts(&mut window);
            assert!(sessions.said.try_recv().is_err(), "nothing serves it yet");
            *ready.lock().unwrap() = Some((link, lease));
            assert!(!crate::vm::bus::lock(&root).repair(1), "it is had back");
            let disk = sessions.started();
            assert!(!disk.spent && disk.table != written.table, "{disk:?}");
            drop((window, root));
            sessions.end();
        }
    }

    /// A new file in the place of the one at `at`.
    fn anew(at: &Path) -> std::fs::File {
        let next = at.with_extension("next");
        let file = std::fs::File::create_new(&next).unwrap();
        std::fs::rename(next, at).unwrap();
        file
    }

    /// A disk of a kept machine, of one queue, whose link is yet to come.
    fn disk() -> VhostUserBlock {
        let runtime = tokio::runtime::Builder::new_current_thread()
            .build()
            .unwrap();
        VhostUserBlock::pending(
            crate::storage::Storage::new(
                std::path::Path::new("/nowhere/blocks.sock"),
                runtime.handle().clone(),
            ),
            VolumeName::from("kept"),
            virtax_machine::BlockName::from("root"),
            1,
            1,
        )
        .of_kept(true)
    }

    /// A table of requests as a storage server that keeps it by name gives
    /// it, and the file system it is on.
    fn table(directory: &Path) -> (VhostUserInflight, std::fs::File, u64) {
        let file = std::fs::File::options()
            .read(true)
            .write(true)
            .create_new(true)
            .open(directory.join("inflight"))
            .unwrap();
        file.set_len(4096).unwrap();
        let beside = file.metadata().unwrap().dev();
        (VhostUserInflight::new(4096, 0, 1, 16), file, beside)
    }

    fn known() -> saved::Device {
        let mut config = vec![0; CONFIG_SIZE];
        config[..8].copy_from_slice(&2048u64.to_le_bytes());
        saved::Device {
            device_config: config,
            ..Default::default()
        }
    }

    #[test]
    fn a_disk_that_comes_back_is_what_the_machine_knows_while_it_has_no_link() {
        let directory = tempfile::tempdir().unwrap();
        let (description, file, beside) = table(directory.path());
        let mut first = disk();
        first.keep(beside);
        first.asked = true;
        first.region = Some(Region::given(description, file, Some(beside)));
        first.join.set_was(Some(Was {
            features: VERSION_1,
            shown: Arc::new(Shown::new(&known().device_config, 1)),
        }));
        let written = first.disk().unwrap();
        assert_eq!(written.lack, "");
        drop(first);

        let mut second = disk();
        second.recall(&known(), &written).unwrap();
        assert!(second.away());
        assert_eq!(second.features(), VERSION_1);
        let mut size = [0; 8];
        second.read_config(0, &mut size);
        assert_eq!(u64::from_le_bytes(size), 2048);
        // Kept again before its storage server is there, it is the same.
        second.keep(beside);
        assert_eq!(second.disk().unwrap(), written);

        // A table made anew in the place of that one is another.
        let path = directory.path().join("inflight");
        let bytes = std::fs::read(&path).unwrap();
        std::fs::write(directory.path().join("new"), bytes).unwrap();
        std::fs::rename(directory.path().join("new"), &path).unwrap();
        assert!(disk().recall(&known(), &written).is_err());
        std::fs::remove_file(&path).unwrap();
        assert!(disk().recall(&known(), &written).is_err());
    }

    /// A disk that its driver let go before the crash.
    fn let_go(directory: &Path) -> (kept::Disk, std::fs::File, u64) {
        let (description, file, beside) = table(directory);
        let mut block = disk();
        block.keep(beside);
        let again = file.try_clone().unwrap();
        block.region = Some(Region::given(description, again, Some(beside)));
        block.join.set_was(Some(Was {
            features: VERSION_1,
            shown: Arc::new(Shown::new(&known().device_config, 1)),
        }));
        block.reset().end();
        (block.disk().unwrap(), file, beside)
    }

    /// The storage server may have made the next table before the crash, and
    /// that was not written down any more: nothing can be open in it.
    #[test]
    fn a_disk_that_was_let_go_comes_back_with_the_table_in_its_place() {
        let directory = tempfile::tempdir().unwrap();
        let (written, _, beside) = let_go(directory.path());
        assert!(written.spent && written.table.is_some(), "{written:?}");
        let back = || {
            let mut block = disk();
            block.recall(&known(), &written).unwrap();
            block.keep(beside);
            block.disk().unwrap()
        };
        assert_eq!(back(), written);
        let at = directory.path().join("inflight");
        let next = anew(&at);
        next.set_len(4096).unwrap();
        let table = back().table.unwrap();
        assert_eq!(table.inode, next.metadata().unwrap().ino());
        std::fs::remove_file(&at).unwrap();
        let gone = back();
        assert_eq!((gone.table, gone.lack.as_str()), (None, ""));
    }

    /// After a crash the storage server makes no new table for a disk before
    /// it has the old one back, with nothing open in it.
    #[test]
    fn a_disk_that_was_let_go_gives_its_table_back_for_a_new_one() {
        let directory = tempfile::tempdir().unwrap();
        let (written, file, beside) = let_go(directory.path());
        let marked = REGION_HEAD + 3 * REGION_ENTRY;
        file.write_all_at(&[1, 7], marked as u64).unwrap();
        let mut block = disk();
        block.recall(&known(), &written).unwrap();
        block.keep(beside);
        let (asked, serving) = joined(&mut block);
        block.away = false;
        assert!(block.before_repair());
        let now = block.disk().unwrap();
        assert!(!now.spent && now.table != written.table, "{now:?}");
        assert!(!block.before_repair(), "it has a table that counts");
        let asked = closed(&mut block, &asked, serving);
        assert_eq!(set_region(&asked), file.metadata().unwrap().ino());
        assert!(
            at(&asked, SET_INFLIGHT_FD) < at(&asked, GET_INFLIGHT_FD),
            "{asked:?}"
        );
        assert_eq!(at(&asked, SET_VRING_NUM), None, "{asked:?}");
        let mut bytes = [0; 2];
        file.read_exact_at(&mut bytes, marked as u64).unwrap();
        assert_eq!(bytes, [0, 7], "only the mark goes");
    }

    /// So does the disk of a machine that restarted itself while it ran, in
    /// the same vmm: what was in flight for the life before is void.
    #[test]
    fn a_disk_the_machine_had_before_it_restarted_gives_its_table_back_too() {
        let directory = tempfile::tempdir().unwrap();
        let (written, file, beside) = let_go(directory.path());
        let running = kept::Disk {
            spent: false,
            ..written
        };
        file.write_all_at(&[1], REGION_HEAD as u64).unwrap();
        let mut block = disk();
        let (asked, serving) = joined(&mut block);
        let mut block = block.had(Some(&running));
        block.keep(beside);
        let now = block.disk().unwrap();
        assert!(!now.spent && now.table != running.table, "{now:?}");
        let asked = closed(&mut block, &asked, serving);
        assert_eq!(set_region(&asked), file.metadata().unwrap().ino());
        let first = |request| at(&asked, request).unwrap();
        assert!(first(SET_INFLIGHT_FD) < first(GET_INFLIGHT_FD), "{asked:?}");
        let mut mark = [1];
        file.read_exact_at(&mut mark, REGION_HEAD as u64).unwrap();
        assert_eq!(mark, [0]);
        std::fs::remove_file(directory.path().join("inflight")).unwrap();
        let gone = disk().had(Some(&running));
        assert!(
            gone.region.is_none() && !gone.spent,
            "it asks for one alone"
        );
    }

    /// A machine is not held for ever by a storage server that refuses a new
    /// table: it says so with no answer at all.
    #[test]
    fn a_table_that_does_not_come_is_not_waited_for() {
        let directory = tempfile::tempdir().unwrap();
        let (written, _, beside) = let_go(directory.path());
        let mut block = disk();
        block.recall(&known(), &written).unwrap();
        block.keep(beside);
        let (ours, theirs) = UnixStream::pair().unwrap();
        let silent = || {
            std::thread::sleep(2 * TABLE_MOST);
            None
        };
        let serving = std::thread::spawn(move || {
            serve_inflight_from(
                theirs,
                Asked::default(),
                false,
                Duration::ZERO,
                silent,
                |_| {},
            );
        });
        block.link = Some(Link::open(ours, VolumeName::from("kept"), 1).unwrap());
        let began = Instant::now();
        let answered = block.ask_for_table(16);
        assert!(!answered, "{:?} after {:?}", block.disk(), began.elapsed());
        assert!(began.elapsed() < TABLE_MOST * 3 / 2);
        assert_eq!(block.disk().unwrap().table, written.table);
        block.link = None;
        let _ = serving.join();
    }

    #[test]
    fn nothing_is_asked_when_the_time_for_it_is_over() {
        let (ours, _theirs) = UnixStream::pair().unwrap();
        let over = Some(Instant::now());
        let refused = within(&ours, over, || -> anyhow::Result<()> { panic!("asked") });
        assert_eq!(refused.unwrap_err().to_string(), LATE);
    }

    /// Nor by one that is stuck while it is given the queues.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn a_storage_server_that_is_stuck_as_a_disk_starts_is_not_waited_for() {
        let machine = machine();
        let (ours, theirs) = UnixStream::pair().unwrap();
        let (ends, stuck) = mpsc::channel::<()>();
        let serving = std::thread::spawn(move || {
            let ends = || stuck.recv_timeout(3 * IN_FLIGHT).is_ok();
            let watch = |request| request != SET_MEM_TABLE || ends();
            let region = || Some(vmm_sys_util::tempfile::TempFile::new().unwrap().into_file());
            let gives = (region, watch);
            serve_offering(
                offered(),
                theirs,
                Asked::default(),
                false,
                Duration::ZERO,
                gives,
            );
        });
        let mut block = disk();
        block.link = Some(Link::open(ours, VolumeName::from("kept"), 1).unwrap());
        block.keep(0);
        block.written();
        let began = Instant::now();
        let started = block.start(&activation(&machine, Activated::ByDriver, 1));
        let why = format!("{:#}", started.unwrap_err());
        assert!(why.contains(LATE), "{why}");
        assert!(began.elapsed() < IN_FLIGHT * 3 / 2);
        drop(ends);
        serving.join().unwrap();
    }

    #[test]
    fn a_kept_disk_says_what_it_lacks() {
        let directory = tempfile::tempdir().unwrap();
        let (description, file, beside) = table(directory.path());
        let lack = |region: Option<Region>, asked| {
            let mut block = disk();
            block.keep(beside);
            block.asked = asked;
            block.region = region;
            block.disk().unwrap().lack
        };
        // The machine has not started the disk: nothing can be open.
        assert_eq!(lack(None, false), "");
        assert_ne!(lack(None, true), "");
        let elsewhere = Region::given(
            description,
            file.try_clone().unwrap(),
            Some(beside.wrapping_add(1)),
        );
        assert_ne!(lack(Some(elsewhere), true), "");
        // A file without a name is gone with the storage server.
        std::fs::remove_file(directory.path().join("inflight")).unwrap();
        let nameless = Region::given(description, file, Some(beside));
        assert_ne!(lack(Some(nameless), true), "");
    }

    /// A machine that goes on from a point, that was moved here or that was
    /// hibernated has its disk's queues running before anything of it is
    /// written down. A storage server that refuses the table then is not taken
    /// for one that has it, and one that has none makes the machine one that
    /// is not protected.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn a_disk_from_a_state_is_kept_from_before_its_queues_run() {
        let mut sessions = Sessions::of(true);
        let mut block = disk();
        block.link = Some(sessions.link(&block, None, None));
        let root = sessions.root(block);
        let mut window = crate::vm::pci::Window {
            root: root.clone(),
            base: 0,
        };
        driver_starts(&mut window);
        sessions.started();
        let saved = crate::vm::bus::lock(&root).save().unwrap();
        drop((window, root));
        sessions.end();
        for (gives, refuses) in [(true, false), (false, false), (true, true)] {
            let mut sessions = Sessions::of(gives);
            sessions.refuses = refuses;
            let mut block = disk();
            let next = sessions.link(&block, None, None);
            let lease = Lease::for_tests(sessions.storage(), "kept".into());
            let ready = block.ready.clone();
            *ready.lock().unwrap() = Some((next, lease));
            block.link = Some(sessions.link(&block, None, None));
            let mut root = Sessions::bus(block);
            root.will_keep(sessions.keep.file_system().unwrap());
            let set = root.restore_owing(&saved, &[]);
            assert_eq!(set.is_err(), refuses, "{set:?}");
            if !refuses {
                sessions.keeps(&mut root);
                let disk = sessions.keep.devices().unwrap().disks[0].clone();
                assert_eq!(disk.table.is_some(), gives, "{disk:?}");
                assert_eq!(disk.lack.is_empty(), gives, "{disk:?}");
                // What the storage server marks in its table from now on is
                // what a vmm after this one finds by that note.
                if let Some(table) = &disk.table {
                    let at = sessions.directory.path().join("table");
                    let theirs = std::fs::File::options().write(true).open(at).unwrap();
                    theirs.write_all_at(&[1], REGION_HEAD as u64).unwrap();
                    let found = Region::found(table, false).expect("the table");
                    let mut marked = [0];
                    let file = &found.file;
                    file.read_exact_at(&mut marked, REGION_HEAD as u64).unwrap();
                    assert_eq!(marked, [1]);
                }
            }
            drop((root, ready.lock().unwrap().take()));
            sessions.end();
        }
    }

    #[test]
    fn only_the_disk_the_machine_knows_is_joined_and_it_may_have_grown() {
        let link = |sectors: u64| {
            let (ours, theirs) = UnixStream::pair().unwrap();
            let (giving, _given) = mpsc::channel();
            std::thread::spawn(move || serve(theirs, Arc::new(AtomicU64::new(sectors)), giving));
            Link::open(ours, VolumeName::from("kept"), 1).unwrap()
        };
        let was = |change: &dyn Fn(&mut Vec<u8>), features| {
            let mut config = known().device_config;
            change(&mut config);
            Was {
                features,
                shown: Arc::new(Shown::new(&config, 1)),
            }
        };
        let same = was(&|_| {}, VERSION_1);
        same.is(&link(2048)).unwrap();
        same.is(&link(4096)).unwrap();
        assert!(same.is(&link(2047)).is_err(), "a smaller disk");
        assert!(
            was(&|config| config[20] = 9, VERSION_1)
                .is(&link(2048))
                .is_err(),
            "a disk of another shape"
        );
        assert!(
            was(&|_| {}, VERSION_1 | RING_EVENT_IDX)
                .is(&link(2048))
                .is_err(),
            "a disk without a feature it had"
        );
        // Also on a link that was opened while the machine had the last one.
        let sessions = Sessions::of(true);
        for (sectors, fits) in [(4096, true), (2047, false)] {
            let mut block = disk();
            block.keep(0);
            block.link = Some(link(2048));
            let lease = Lease::for_tests(sessions.storage(), "kept".into());
            *block.ready.lock().unwrap() = Some((link(sectors), lease));
            assert_eq!(block.connect().is_ok(), fits, "{sectors}");
        }
    }

    const SET_VRING_ENABLE: u32 = 18;
    /// The kind of a request that writes (VIRTIO_BLK_T_OUT).
    const WRITE: u32 = 1;

    /// Where a queue of 16 places has its descriptors, and what the machine
    /// and the storage server write in it.
    #[derive(Clone, Copy)]
    struct Rings {
        descriptors: u64,
        asked: u64,
        answered: u64,
    }

    impl Rings {
        /// The machine writes each of `sectors`, and waits for no answer.
        fn write(&self, memory: &GuestMemoryMmap, sectors: &[u64]) {
            for (at, sector) in (0u64..).zip(sectors) {
                let request = self.descriptors + 0x800 + 16 * at;
                let put = |value: u64, at| memory.write_obj(value, GuestAddress(at)).unwrap();
                put(u64::from(WRITE), request);
                put(*sector, request + 8);
                put(request, self.descriptors + 16 * at);
                let place = GuestAddress(self.asked + 4 + 2 * at);
                memory.write_obj(at as u16, place).unwrap();
            }
            let all = GuestAddress(self.asked + 2);
            memory.write_obj(sectors.len() as u16, all).unwrap();
        }

        /// Carries out and answers what the machine asked from the place
        /// `from` on, as a storage server does once the queue runs: the
        /// sectors that were written.
        fn carry_out(&self, memory: &GuestMemoryMmap, from: u16) -> Vec<u64> {
            let half = |at| memory.read_obj::<u16>(GuestAddress(at)).unwrap();
            let long = |at| memory.read_obj::<u64>(GuestAddress(at)).unwrap();
            let to = half(self.asked + 2);
            let places = (0..to.wrapping_sub(from)).map(|next| from.wrapping_add(next));
            let written = places.map(|place| {
                let head = half(self.asked + 4 + 2 * u64::from(place % 16));
                let request = long(self.descriptors + 16 * u64::from(head));
                assert_eq!(long(request), u64::from(WRITE));
                long(request + 8)
            });
            let written = written.collect();
            let answered = GuestAddress(self.answered + 2);
            memory.write_obj(to, answered).unwrap();
            written
        }
    }

    /// The place that a session was told last to go on from.
    fn base(asked: &Asked) -> u16 {
        let asked = asked.lock().unwrap();
        let mut bases = asked.iter().rev().filter(|(it, _)| *it == SET_VRING_BASE);
        bases.next().and_then(|(_, base)| *base).unwrap() as u16
    }

    /// The memory of a machine, and what interrupts it for its disk.
    fn machine() -> (GuestMemoryMmap, Arc<crate::vm::interrupts::Msix>) {
        let vm = crate::vm::arch::machine_for_tests();
        let routes = Arc::new(
            crate::vm::interrupts::Routes::new(Arc::new(vm), Default::default()).expect("routes"),
        );
        let msix = Arc::new(crate::vm::interrupts::Msix::new(routes, 2, 0).expect("MSI-X"));
        let backing = vmm_sys_util::tempfile::TempFile::new().unwrap().into_file();
        backing.set_len(0x10000).unwrap();
        let memory = GuestMemoryMmap::from_ranges_with_files([(
            GuestAddress(0),
            0x10000,
            Some(vm_memory::FileOffset::new(backing, 0)),
        )])
        .unwrap();
        (memory, msix)
    }

    /// The disk's first `count` queues, each with its rings in 16 KiB.
    fn activation(
        (memory, msix): &(GuestMemoryMmap, Arc<crate::vm::interrupts::Msix>),
        activated: Activated,
        count: u32,
    ) -> Activation {
        let queue = |at: u32| {
            let mut queue = Queue::new(256).unwrap();
            queue.set_size(16);
            queue.set_desc_table_address(Some(at + 0x1000), Some(0));
            queue.set_avail_ring_address(Some(at + 0x2000), Some(0));
            queue.set_used_ring_address(Some(at + USED as u32), Some(0));
            queue.set_ready(true);
            let interrupt = Interrupt {
                msix: msix.clone(),
                vector: 0,
            };
            let kick = EventFd::new(0).unwrap();
            Active {
                queue,
                kick,
                interrupt,
            }
        };
        Activation {
            activated,
            memory: memory.clone(),
            features: VERSION_1,
            queues: (0..count).map(|at| Some(queue(at * 0x4000))).collect(),
        }
    }

    /// The rings of a disk's queue 0, where [`activation`] has them.
    const FIRST: Rings = Rings {
        descriptors: 0x1000,
        asked: 0x2000,
        answered: USED,
    };

    /// A link of two queues to a storage server that carries out what is asked
    /// in the first as soon as that runs, and says what it has `written`. One
    /// that `ends` does so as it is given the second queue.
    fn of_two_queues(
        memory: &GuestMemoryMmap,
        written: &Arc<Mutex<Vec<u64>>>,
        ends: bool,
        table: Option<std::path::PathBuf>,
    ) -> (Link, Asked, std::thread::JoinHandle<()>) {
        let (ours, theirs) = UnixStream::pair().unwrap();
        let (asked, queues) = (Asked::default(), std::cell::Cell::new(0));
        let serving = std::thread::spawn({
            let (asked, memory) = (asked.clone(), memory.clone());
            let (sessions, written) = (asked.clone(), written.clone());
            move || {
                let watch = |request| {
                    queues.set(queues.get() + u32::from(request == SET_VRING_NUM));
                    if request == SET_VRING_ENABLE && queues.get() == 1 {
                        let now = FIRST.carry_out(&memory, base(&sessions));
                        written.lock().unwrap().extend(now);
                    }
                    !ends || queues.get() < 2
                };
                let gives = (|| table.as_deref().map(anew), watch);
                let offers = offered() | VhostUserProtocolFeatures::MQ;
                serve_offering(offers, theirs, asked, false, Duration::ZERO, gives);
            }
        });
        let link = Link::open(ours, VolumeName::from("kept"), 2).unwrap();
        (link, asked, serving)
    }

    /// The places that queues were begun from, in order.
    fn bases(asked: &[(u32, Option<u64>)]) -> Vec<u64> {
        let bases = asked.iter().filter(|(asked, _)| *asked == SET_VRING_BASE);
        bases.map(|(_, base)| base.unwrap()).collect()
    }

    /// A storage server can answer requests of one queue and end before it has
    /// the next one. On the next link the queue goes on behind them, and
    /// nothing is written twice. The disk is a kept one: its vmm hears at once
    /// that a link broke. The same table again is nothing new to it, nor is
    /// the same word that there is none.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn a_queue_that_ran_on_a_link_that_broke_goes_on_behind_its_answers() {
        let (sessions, machine) = (Sessions::of(true), machine());
        let ways =
            [Activated::ByDriver, Activated::AfterPause].map(|way| [(way, true), (way, false)]);
        for (activated, gives) in ways.into_iter().flatten() {
            let used = GuestAddress(USED + 2);
            machine.0.write_obj(0u16, used).unwrap();
            FIRST.write(&machine.0, &[70, 80, 90]);
            let written = Arc::default();
            let table = sessions.directory.path().join("table");
            let table = gives.then_some(table);
            let link = |ends| of_two_queues(&machine.0, &written, ends, table.clone());
            let mut block = disk();
            let (first, _, ended) = link(true);
            let (second, asked, serving) = link(false);
            block.link = Some(first);
            block.keep(0);
            assert!(block.ask_for_table(16));
            block.written();
            let lease = Lease::for_tests(sessions.storage(), "kept".into());
            *block.ready.lock().unwrap() = Some((second, lease));
            block.activate(activation(&machine, activated, 2)).unwrap();
            ended.join().unwrap();
            let asked = closed(&mut block, &asked, serving);
            assert_eq!(bases(&asked), [3, 0], "{activated:?} {gives}");
            let written = written.lock().unwrap();
            assert_eq!(*written, [70, 80, 90], "{activated:?} {gives}");
        }
    }

    /// The same by a storage server that has no table to give. The one after it
    /// may have none either, which is nothing new, or give one: that is
    /// written down before the queues go on.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn a_disk_without_a_table_goes_on_behind_its_answers_too() {
        for gives in [false, true] {
            let (sessions, machine) = (Sessions::of(gives), machine());
            FIRST.write(&machine.0, &[70, 80, 90]);
            let written = Arc::default();
            let table = sessions.directory.path().join("table");
            let mut block = disk();
            let (first, _, ended) = of_two_queues(&machine.0, &written, true, None);
            let next = gives.then_some(table);
            let (second, asked, serving) = of_two_queues(&machine.0, &written, false, next);
            block.link = Some(first);
            let lease = Lease::for_tests(sessions.storage(), "kept".into());
            *block.ready.lock().unwrap() = Some((second, lease));
            let root = sessions.root_with(Box::new(block), &machine.0);
            let disk = || sessions.keep.devices().unwrap().disks[0].clone();
            assert!(!disk().lack.is_empty(), "{:?}", disk());
            let mut window = crate::vm::pci::Window { root, base: 0 };
            driver_starts_with(&mut window, 2);
            assert!(!needs_reset(&mut window));
            let now = disk();
            assert_eq!(now.table.is_some(), gives, "{now:?}");
            assert_eq!(now.lack.is_empty(), gives, "{now:?}");
            ended.join().unwrap();
            drop(window);
            serving.join().unwrap();
            assert_eq!(bases(&asked.lock().unwrap()), [3, 0], "{gives}");
            assert_eq!(*written.lock().unwrap(), [70, 80, 90], "{gives}");
            sessions.end();
        }
    }

    /// What it goes on from is new each time it is to start.
    struct EachTimeNew(Arc<std::sync::atomic::AtomicUsize>);

    impl Backend for EachTimeNew {
        fn id(&self) -> u16 {
            2
        }
        fn class(&self) -> u32 {
            0x01_8000
        }
        fn features(&self) -> u64 {
            VERSION_1
        }
        fn queues(&self) -> u16 {
            1
        }
        fn queue_size(&self) -> u16 {
            QUEUE_SIZE
        }
        fn read_config(&self, _offset: u64, data: &mut [u8]) {
            data.fill(0);
        }
        fn activate(&mut self, _activation: Activation) -> anyhow::Result<()> {
            self.0.fetch_add(1, Ordering::SeqCst);
            anyhow::bail!("it is not written down yet")
        }
        fn unwritten(&self) -> bool {
            true
        }
        fn quiesce(&mut self) -> anyhow::Result<Positions> {
            Ok(Vec::new())
        }
        fn reset(&mut self) -> super::super::Ending {
            super::super::Ending::default()
        }
    }

    /// A start that is put off is tried again a few times, and then it has
    /// failed: nothing starts the device behind its driver's back later.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn a_device_whose_start_is_put_off_each_time_needs_a_reset() {
        use crate::vm::bus::Device as _;
        let (sessions, tries) = (Sessions::of(true), Arc::default());
        let device = Box::new(EachTimeNew(Arc::clone(&tries)));
        let root = sessions.root_with(device, &machine().0);
        let mut window = crate::vm::pci::Window { root, base: 0 };
        driver_starts(&mut window);
        assert_eq!(tries.load(Ordering::SeqCst), 3);
        assert!(needs_reset(&mut window));
        let kept = sessions.keep.devices().unwrap();
        let status = kept.devices[0].transport.as_ref().unwrap().status;
        assert_eq!(status, 1 | 2 | 8 | 4 | 0x40, "as it is written down");
        window.write(BASE + 0x16, &0u16.to_le_bytes());
        assert_eq!(tries.load(Ordering::SeqCst), 3);
    }

    /// A kept disk's queue is started with the table it had, once the storage
    /// server has said that it takes it, and with nothing else.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn a_kept_disk_s_queue_starts_with_its_table_or_not_at_all() {
        let machine = machine();
        let activation = |activated| activation(&machine, activated, 1);
        let directory = tempfile::tempdir().unwrap();
        let (description, file, beside) = table(directory.path());
        let inode = file.metadata().unwrap().ino();
        let written = kept::Disk {
            features: VERSION_1,
            table: Some(
                Region::given(description, file, Some(beside))
                    .place
                    .unwrap(),
            ),
            ..Default::default()
        };
        let back = |with: &kept::Disk| {
            let mut block = disk();
            block.recall(&known(), with).unwrap();
            block.keep(beside);
            block.written();
            block
        };

        let mut block = back(&written);
        let (asked, serving) = joined(&mut block);
        block.start(&activation(Activated::AfterPause)).unwrap();
        let asked = closed(&mut block, &asked, serving);
        assert_eq!(at(&asked, GET_INFLIGHT_FD), None, "{asked:?}");
        assert_eq!(set_region(&asked), inode);
        assert!(at(&asked, SET_INFLIGHT_FD) < at(&asked, SET_VRING_NUM));

        let mut block = back(&written);
        let (asked, serving) = joined_refusing(&mut block, true);
        let refused = block.start(&activation(Activated::AfterPause));
        assert!(refused.is_err(), "a refused table starts nothing");
        let asked = closed(&mut block, &asked, serving);
        assert!(at(&asked, SET_INFLIGHT_FD).is_some(), "{asked:?}");
        assert_eq!(at(&asked, SET_VRING_NUM), None, "{asked:?}");

        // A disk that ran, and no table says which of its requests the storage
        // server had taken.
        let tableless = kept::Disk {
            table: None,
            ..written.clone()
        };
        let mut ran = known();
        ran.transport = Some(saved::Transport {
            status: 15,
            ..Default::default()
        });
        let refused = disk().recall(&ran, &tableless).unwrap_err().to_string();
        assert!(refused.contains("no table says"), "{refused}");
        // One that did not run comes back. Its storage server has no table, and
        // the vmm says that the machine is not protected: the disk goes on
        // with the next one as it does in a machine that is not kept.
        let mut block = back(&tableless);
        for from in [Activated::ByDriver, Activated::AfterPause] {
            let (ours, theirs) = UnixStream::pair().unwrap();
            let asked = Asked::default();
            let serving = std::thread::spawn({
                let asked = asked.clone();
                move || {
                    serve_inflight_from(theirs, asked, false, Duration::ZERO, || None, |_| {});
                }
            });
            block.started.clear();
            block.link = Some(Link::open(ours, VolumeName::from("kept"), 1).unwrap());
            block.ask_for_table(16);
            assert_ne!(block.disk().unwrap().lack, "");
            block.written();
            block.start(&activation(from)).unwrap();
            let asked = closed(&mut block, &asked, serving);
            assert!(at(&asked, SET_VRING_NUM).is_some(), "{asked:?}");
        }
        // A driver that starts the disk itself had nothing in flight. The new
        // table is asked for alone, and used once it is written down.
        let mut block = back(&tableless);
        let (asked, serving) = joined(&mut block);
        let unwritten = block.activate(activation(Activated::ByDriver));
        assert!(unwritten.is_err() && block.unwritten());
        assert_eq!(at(&asked.lock().unwrap(), SET_VRING_NUM), None);
        block.written();
        block.activate(activation(Activated::ByDriver)).unwrap();
        let asked = closed(&mut block, &asked, serving);
        assert!(at(&asked, GET_INFLIGHT_FD) < at(&asked, SET_VRING_NUM));
        let tables = asked.iter().filter(|(asked, _)| *asked == GET_INFLIGHT_FD);
        assert_eq!(tables.count(), 1, "in one session");

        // A storage server that keeps no table, or does not say that it
        // refuses one, gets no queue of a disk that has one.
        for lacks in [
            VhostUserProtocolFeatures::INFLIGHT_SHMFD,
            VhostUserProtocolFeatures::REPLY_ACK,
        ] {
            let mut block = back(&written);
            let (ours, theirs) = UnixStream::pair().unwrap();
            let asked = Asked::default();
            let serving = std::thread::spawn({
                let (asked, offers) = (asked.clone(), offered() - lacks);
                move || {
                    let gives = (|| None, |_| true);
                    serve_offering(offers, theirs, asked, false, Duration::ZERO, gives);
                }
            });
            block.link = Some(Link::open(ours, VolumeName::from("kept"), 1).unwrap());
            let refused = block.start(&activation(Activated::AfterPause)).unwrap_err();
            let why = refused.to_string();
            assert!(why.contains("does not take the table"), "{lacks:?}: {why}");
            let asked = closed(&mut block, &asked, serving);
            assert_eq!(at(&asked, SET_VRING_NUM), None, "{asked:?}");
        }
    }
}
