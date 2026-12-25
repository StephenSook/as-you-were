//! A machine with a Linux of its own, at work on its memory, its disk, its
//! connection, its serial port and vsock, goes on in a new vmm and on a new
//! storage server although both ended without a word, at any moment. It is
//! looked at from outside, and what it says of itself is worked out again.
//! `tests/rounds/monitor.sh` runs these with all they need.
#![cfg(target_arch = "x86_64")]
#![allow(clippy::unwrap_used)]

#[path = "kept/crash.rs"]
mod crash;
#[path = "kept/far.rs"]
mod far;
#[path = "kept/storage.rs"]
mod storage;
#[path = "kept/tap.rs"]
mod tap;
#[path = "kept/vmm.rs"]
mod vmm;

use std::os::unix::fs::FileExt;
use std::path::{Path, PathBuf};
use std::sync::atomic::Ordering;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use prost::Message;
use virtax_machine::proto as machine;
use virtax_vmm::hold::STRICT_OWNER;
use virtax_vmm::keep::access::Numbers;
use virtax_vmm::keep::record::{Record, counts, newest};
use virtax_vmm::keep::{After, load};
use virtax_vmm::proto::{kept, saved};
use virtax_vmm::*;

use far::{Says, Seen};
use storage::{Cluster, Refusing, Storage};
use tap::{Edge, Sending};
use vmm::Vmm;

const MEMORY: u64 = 512 << 20;
/// The number of a strict machine's owner.
const OWNER: u64 = 1;
const DRIVER_OK: u32 = 4;
const FEATURES_OK: u32 = 8;
/// What is typed counts up to this and begins again, as the guest knows.
const TYPED: u64 = 251;
/// Typed, the machine restarts at once, as after a panic: none of its devices
/// is told.
const BREAKS: u8 = 254;
/// Typed, the machine restarts itself in order.
const RESTARTS: u8 = 255;
/// What a machine's kernel says first.
const BOOTS: &str = "Linux version";
/// How long a machine that goes on may take to say so, and a disk that is
/// there to answer.
const PATIENCE: Duration = Duration::from_secs(8);
/// A call that stands for less than this is not given up yet: virtax pings
/// every five seconds.
const GIVES_UP: Duration = Duration::from_secs(5);

fn wanted(name: &str) -> String {
    std::env::var(name).unwrap_or_else(|_| panic!("{name} is not set"))
}

/// How many of something are asked for: none would show nothing.
fn number(name: &str, otherwise: u64) -> u64 {
    let asked = std::env::var(name).map_or(otherwise, |value| value.parse().expect("a number"));
    assert!(asked > 0, "{name} is 0");
    asked
}

fn random() -> u64 {
    use std::hash::{BuildHasher, Hasher};
    std::hash::RandomState::new().build_hasher().finish()
}

/// Says a line of what came out, also in the file that is counted from.
fn result(line: &str) {
    use std::io::Write;
    println!("round: {line}");
    if let Ok(file) = std::env::var("VIRTAX_TRY_RESULTS") {
        let file = std::fs::File::options()
            .create(true)
            .append(true)
            .open(file);
        writeln!(file.unwrap(), "{line}").unwrap();
    }
}

async fn until(limit: Duration, mut what: impl FnMut() -> bool) -> bool {
    let since = Instant::now();
    while !what() {
        if since.elapsed() > limit {
            return false;
        }
        tokio::time::sleep(Duration::from_millis(1)).await;
    }
    true
}

/// What a control gives the new vmm instead of what was kept.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Control {
    None,
    /// The storage server's table marks no request: what is open is what the
    /// used ring's index says.
    IndexAlone,
    /// The disk as it was before its driver took its features.
    BeforeFeatures,
    /// The disk as it was before its driver started it.
    BeforeStart,
}

const STANDS: &str = "the disk answers no more, and for its vmm no driver started it";

impl Control {
    /// Whether a machine that goes on from this fails as `why` says, and not
    /// for some other reason.
    fn explains(self, why: &str) -> bool {
        match self {
            Self::None => false,
            Self::BeforeFeatures | Self::BeforeStart => why == STANDS,
            Self::IndexAlone => ["guest: DISK", "disk_errors is", "bad_blocks is", "dev vda"]
                .iter()
                .any(|said| why.contains(said)),
        }
    }
}

/// Every record of the devices that could be seen from the start on.
#[derive(Default)]
struct Before {
    each: Arc<Mutex<Vec<kept::Devices>>>,
}

impl Before {
    fn watch(record: PathBuf) -> Self {
        let each: Arc<Mutex<Vec<kept::Devices>>> = Arc::default();
        let seen = Arc::downgrade(&each);
        std::thread::spawn(move || {
            let mut last = 0;
            while let Some(each) = seen.upgrade() {
                if let Ok(Some((number, body))) = newest(&record)
                    && number != last
                {
                    last = number;
                    each.lock()
                        .unwrap()
                        .push(kept::Devices::decode(&body[..]).unwrap());
                }
            }
        });
        Self { each }
    }

    /// The disk in the last of them in which it was not yet as far as
    /// `status`.
    fn last_without(&self, status: u32) -> saved::Device {
        let each = self.each.lock().unwrap();
        let without = |disk: &&saved::Device| {
            let transport = disk.transport.as_ref();
            transport
                .is_some_and(|transport| transport.status & status == 0 && transport.status != 0)
        };
        let mut disks = each.iter().rev().filter_map(|all| disk(&all.devices));
        disks.find(without).expect("it was seen on its way").clone()
    }
}

fn disk(devices: &[saved::Device]) -> Option<&saved::Device> {
    devices
        .iter()
        .find(|device| device.kind() == saved::Kind::Block)
}

/// The requests of the disk that were open when all ended.
struct Open {
    /// As the storage server marked them, and what it had not taken yet.
    marked: usize,
    waiting: u16,
    /// Whether the used ring's index names other ones.
    differs: bool,
    /// Whether no driver had the disk.
    let_go: bool,
}

/// Reads the disk's rings in the machine's memory and the storage server's
/// table (the layout of both is virtio's and vhost-user's).
fn open(keep: &Path) -> Open {
    let (_, body) = newest(&keep.join("devices")).unwrap().unwrap();
    let devices = kept::Devices::decode(&body[..]).unwrap();
    let mut open = Open {
        marked: 0,
        waiting: 0,
        differs: false,
        let_go: devices.disks[0].spent,
    };
    // Its driver let the disk go.
    let Some(table) = devices.disks[0].table.as_ref().filter(|_| !open.let_go) else {
        return open;
    };
    let marks = std::fs::read(&table.file).unwrap();
    let memory = std::fs::File::open(keep.join("memory")).unwrap();
    let read = |at: u64, length: usize| {
        let mut bytes = vec![0; length];
        memory.read_exact_at(&mut bytes, at).unwrap();
        bytes
    };
    let half = |bytes: &[u8], at: usize| u16::from_le_bytes([bytes[at], bytes[at + 1]]);
    let row = (16 + 16 * table.size as usize).next_multiple_of(64);
    let transport = disk(&devices.devices).unwrap().transport.as_ref().unwrap();
    for (index, queue) in transport.queues.iter().enumerate() {
        if !queue.enabled {
            continue;
        }
        let size = u16::try_from(queue.size).unwrap();
        let avail = read(queue.avail, 4 + 2 * usize::from(size));
        let used = half(&read(queue.used, 4), 2);
        let head = |at: u16| half(&avail, 4 + 2 * usize::from(at % size));
        // As the table counts fewer answers than the used ring, the last one
        // was given and its mark was still to go.
        let table = &marks[index * row..];
        let given = (half(table, 14) != used).then(|| half(table, 12));
        let is_marked = |head: u16| table[16 + 16 * usize::from(head)] == 1;
        if given.is_some_and(is_marked) {
            println!("a request was answered and still marked as all ended");
        }
        let mut marked: Vec<u16> = (0..size)
            .filter(|head| is_marked(*head) && Some(*head) != given)
            .collect();
        let taken = used.wrapping_add(u16::try_from(marked.len()).unwrap());
        let mut by_index: Vec<u16> = (0..taken.wrapping_sub(used))
            .map(|at| head(used.wrapping_add(at)))
            .collect();
        marked.sort_unstable();
        by_index.sort_unstable();
        open.marked += marked.len();
        open.waiting += half(&avail, 2).wrapping_sub(taken);
        open.differs |= marked != by_index;
    }
    open
}

/// Takes the marks out of the storage server's table.
fn unmark(keep: &Path) {
    let (_, body) = newest(&keep.join("devices")).unwrap().unwrap();
    let devices = kept::Devices::decode(&body[..]).unwrap();
    let table = devices.disks[0].table.as_ref().unwrap();
    let row = (16 + 16 * u64::from(table.size)).next_multiple_of(64);
    let file = std::fs::File::options()
        .write(true)
        .open(&table.file)
        .unwrap();
    for queue in 0..u64::from(table.queues) {
        for head in 0..u64::from(table.size) {
            file.write_all_at(&[0], queue * row + 16 + 16 * head)
                .unwrap();
        }
    }
}

/// One machine through as many vmms and storage servers as end under it.
struct Round {
    directory: tempfile::TempDir,
    keep: PathBuf,
    cluster: Arc<Mutex<Cluster>>,
    storage: Option<Storage>,
    vmm: Option<Vmm>,
    msrs: Vec<u32>,
    seen: Arc<Seen>,
    before: Option<Before>,
    /// What the machine said of itself when it was up.
    first: Says,
    typed: u64,
    ends: u64,
    /// How often the machine started again in its vmm.
    restarts: u64,
    /// Since when its last call stands.
    called: Instant,
    /// Whether the storage server ends first every time, with a request in
    /// its hands.
    storage_first: bool,
    /// Whether the used ring's index named other requests than were open at
    /// the last end.
    differs: bool,
    /// Whether no driver had its disk then.
    let_go: bool,
    /// How large it was then.
    size: Size,
    /// The setting of a strict machine's vmm. Such a machine has no console
    /// and takes no calls.
    strict: &'static [(&'static str, &'static str)],
    /// Where the vmm ends that sends a frame, instead of anywhere, and the
    /// frame that it sent at its last end.
    edge: Option<Edge>,
    frame: Vec<u8>,
    console: Vec<Arc<Mutex<Vec<u8>>>>,
}

/// The size of a machine, as it is kept.
#[derive(Debug, Default)]
struct Size {
    processors: usize,
    /// The blocks of memory more that its Linux has, and those it is to have.
    blocks: u32,
    wanted: u32,
}

impl Size {
    fn of(keep: &Path) -> Self {
        let Ok(kept) = load(keep, After::Vmm) else {
            return Self::default();
        };
        let mut devices = kept.state.devices.into_iter();
        let plugged = devices.find_map(|device| device.plugged);
        let plugged = plugged.unwrap_or_default();
        Self {
            processors: kept.state.present.len(),
            blocks: plugged.blocks.iter().map(|byte| byte.count_ones()).sum(),
            wanted: u32::try_from(plugged.requested >> 27).unwrap(),
        }
    }
}

/// What came of an end.
struct Went {
    /// From the end to the machine's next word, and to its disk's next answer.
    word: Duration,
    answer: Duration,
}

/// A machine whose vmm and storage server ended.
struct Ended {
    at: Instant,
    left: crash::Left,
    /// What it had said of itself until then.
    before: Says,
    /// How many of the bytes typed the serial port had taken.
    taken: u64,
}

impl Round {
    fn tables(directory: &Path) -> PathBuf {
        directory.join("keep/storage")
    }

    async fn start(cpus: u32) -> Self {
        Self::start_with(cpus, 0, &[]).await
    }

    /// A machine whose disk is reset every `resets` milliseconds.
    async fn start_with(
        cpus: u32,
        resets: u64,
        strict: &'static [(&'static str, &'static str)],
    ) -> Self {
        let directory = tempfile::tempdir().unwrap();
        let at = directory.path();
        let keep = at.join("keep/machines/worker");
        let cluster = Arc::default();
        let storage = Storage::start(at, &Self::tables(at), &cluster, false).await;
        let init = at.join("from/init");
        std::fs::create_dir_all(&init).unwrap();
        std::fs::create_dir_all(at.join("from/services")).unwrap();
        std::fs::create_dir_all(at.join("from/sys")).unwrap();
        std::fs::copy(wanted("VIRTAX_TRY_GUEST"), init.join("root")).unwrap();
        let address = wanted("VIRTAX_TRY_ADDRESS");
        let (port, seen) = far::listen(&address);
        let machines = wanted("VIRTAX_TRY_MACHINES");
        let mut vmm = Vmm::of(&vmm::program(), &at.join("keep"), &storage.blocks, strict).await;
        if !strict.is_empty() {
            tap::open(vmm.gate.clone(), OWNER);
        }
        vmm.keep(&keep, None).await.unwrap();
        let before = Before::watch(keep.join("devices"));
        let command_line = format!(
            "console=ttyS0 panic=-1 root=/dev/pmem0 rootfstype=erofs rootflags=dax ro init=/init/root ip={machines}::{address}:255.255.255.0::eth0:off -- {address} {port} {} {} {resets}",
            number("VIRTAX_TRY_DISK_THREADS", 24),
            number("VIRTAX_TRY_PAUSE_US", 400),
        );
        let taken = vmm
            .orders
            .take(TakeRequest {
                machine: Some(machine::Machine {
                    id: "worker".into(),
                    cpus,
                    memory: MEMORY,
                    most: Some(machine::Most {
                        cpus: cpus + 2,
                        memory: MEMORY * 2,
                    }),
                    blocks: vec![machine::Block {
                        name: storage::VOLUME.into(),
                        volume: storage::VOLUME.into(),
                    }],
                    boot: Some(machine::Boot {
                        by: machine::boot::By::Kernel.into(),
                        block: storage::VOLUME.into(),
                    }),
                    nets: vec![machine::Net {
                        name: "eth0".into(),
                        address: machines.clone(),
                    }],
                }),
                fittings: Some(Fittings {
                    boot: Some(fittings::Boot::Kernel(KernelBoot {
                        kernel: wanted("VIRTAX_TRY_KERNEL"),
                        command_line,
                        initramfs: None,
                    })),
                    taps: vec![Tap {
                        net: "eth0".into(),
                        tap: wanted("VIRTAX_TRY_TAP"),
                        largest: None,
                    }],
                    assets: Some(Assets {
                        from: vec![at.join("from").display().to_string()],
                    }),
                    ..Default::default()
                }),
            })
            .await;
        taken.expect("the vmm takes the machine");
        let started = vmm.orders.start(StartRequest::default()).await;
        started.expect("the machine starts");
        let up = until(Duration::from_secs(60), || {
            seen.says().number("writes") > 100
        })
        .await;
        let msrs = vmm.msrs().await;
        let mut round = Self {
            keep,
            cluster,
            storage: Some(storage),
            console: vec![vmm.written.clone()],
            vmm: Some(vmm),
            msrs,
            first: seen.says(),
            seen,
            before: Some(before),
            typed: 0,
            ends: 0,
            restarts: 0,
            called: Instant::now(),
            storage_first: false,
            differs: false,
            let_go: false,
            size: Size::default(),
            strict,
            edge: None,
            frame: Vec::new(),
            directory,
        };
        assert!(up, "the machine comes up:\n{}", round.said());
        round.call().await.unwrap();
        round
    }

    fn vmm(&self) -> &Vmm {
        self.vmm.as_ref().expect("a vmm runs")
    }

    fn said(&self) -> String {
        let said = self.console.iter().map(|said| said.lock().unwrap().clone());
        String::from_utf8_lossy(&said.collect::<Vec<_>>().concat()).into_owned()
    }

    /// Calls the machine through vsock, waits until that has come there, and
    /// holds on. Without the wait one run on a busy server ended with "calls is
    /// 12 and not 13". A caller made slow on purpose gives such words too, and
    /// with the wait no call was missing any more. What it was in that one run
    /// was not found: it was only made again in this way.
    async fn call(&mut self) -> Result<(), String> {
        if !self.strict.is_empty() {
            return Ok(());
        }
        let mut orders = self.vmm().orders.clone();
        self.called = Instant::now();
        tokio::spawn(async move {
            let request = CallRequest {
                method: "/virtax.init.Init/Which".into(),
                said: Some(Characters::default()),
            };
            let _ = orders.call(tokio_stream::iter([request])).await;
        });
        let calls = self.ends + 1;
        match until(PATIENCE, || self.seen.says().number("calls") >= calls).await {
            true => Ok(()),
            false => Err(format!("call {calls} does not come to the machine")),
        }
    }

    /// Lets the machine work for `time`, and types meanwhile.
    async fn work(&mut self, time: Duration) {
        let since = Instant::now();
        while since.elapsed() < time {
            if self.strict.is_empty() && self.typed < self.seen.says().number("typed") + 40 {
                let bytes = (self.typed..self.typed + 8).map(|at| (at % TYPED) as u8);
                self.vmm().type_in(bytes.collect()).await;
                self.typed += 8;
            }
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
    }

    /// How many of the bytes typed the serial port had taken, as far as it
    /// still knows: the last that waits in it, or whose reader was cut off.
    fn taken(&self, exits: &[kept::Exit]) -> u64 {
        let (_, body) = newest(&self.keep.join("serial")).unwrap().unwrap();
        let port = kept::SerialPort::decode(&body[..]).unwrap();
        let owed = port.answered.iter().find(|access| {
            let exit = &exits[access.processor as usize];
            access.port && !access.write && access.place == 0x3f8 && exit.open
        });
        let waiting = port.serial.unwrap().in_buffer;
        let last = waiting
            .last()
            .or_else(|| owed.and_then(|access| access.value.last()));
        last.map_or(0, |last| {
            let from = self.typed.saturating_sub(TYPED);
            (from..=self.typed)
                .rev()
                .find(|taken| *taken > 0 && (taken - 1) % TYPED == u64::from(*last))
                .expect("what waits was typed")
        })
    }

    /// Ends the vmm and the storage server where they are.
    async fn stop(&mut self, control: Control) -> Ended {
        self.ends += 1;
        let storage = self.storage.take();
        let vmm = self.vmm.take().expect("a vmm runs");
        // Requests are open only when the storage server ends no later.
        let order = match control {
            _ if storage.is_none() => "vmm alone",
            Control::IndexAlone => "storage first",
            _ if self.storage_first => "storage first",
            _ => ["storage first", "vmm first", "both at once"][random() as usize % 3],
        };
        let freeze = || storage.iter().for_each(Storage::freeze);
        let ended = Instant::now();
        if order == "storage first" {
            freeze();
            while self.storage_first && open(&self.keep).marked == 0 {
                assert!(ended.elapsed() < PATIENCE, "the disk has nothing to do");
                storage.iter().for_each(Storage::thaw);
                std::thread::sleep(Duration::from_micros(random() % 2000));
                freeze();
            }
        }
        let frozen = std::thread::scope(|both| {
            if order == "both at once" {
                both.spawn(freeze);
            }
            match self.edge {
                Some(edge) => {
                    let sending = Sending::at(vmm.id(), edge);
                    self.frame.clone_from(&sending.frame);
                    sending.freeze()
                }
                None => vmm.freeze(),
            }
        });
        if order == "vmm first" {
            freeze();
        }
        let left = frozen.end(&self.msrs);
        drop(storage);
        drop(vmm);
        // What it had sent is here by now.
        tokio::time::sleep(Duration::from_millis(20)).await;
        let before = self.seen.says();
        let open = open(&self.keep);
        self.differs = open.differs;
        self.let_go = open.let_go;
        self.size = Size::of(&self.keep);
        let taken = self.taken(&left.exits);
        let owed = left
            .exits
            .iter()
            .filter(|exit| matches!(exit.reason & 0xffff, 2 | 6))
            .count();
        result(&format!(
            "end {} {order}, {} marked, {} waiting, differs {}, {owed} processors in an access, {} typed and {taken} known",
            self.ends, open.marked, open.waiting, open.differs, self.typed,
        ));
        let old = self.before.take();
        let instead = |status| old.as_ref().map(|old| old.last_without(status));
        let earlier = match control {
            Control::BeforeFeatures => instead(FEATURES_OK),
            Control::BeforeStart => instead(DRIVER_OK),
            Control::IndexAlone => {
                unmark(&self.keep);
                None
            }
            Control::None => None,
        };
        if let Some(earlier) = earlier {
            let (mut record, body) = Record::open(&self.keep.join("devices")).unwrap();
            let mut devices = kept::Devices::decode(&body.unwrap()[..]).unwrap();
            let disk = devices
                .devices
                .iter_mut()
                .find(|now| now.kind() == earlier.kind());
            *disk.unwrap() = earlier;
            assert!(record.put(&devices.encode_to_vec()));
        }
        Ended {
            at: ended,
            left,
            before,
            taken,
        }
    }

    fn blocks(&self) -> PathBuf {
        self.directory.path().join("blocks.sock")
    }

    /// Ends the vmm and the storage server where they are, and has new ones
    /// go on, the storage server's `held` later.
    async fn end(&mut self, control: Control, held: Duration) -> Result<Went, String> {
        let Ended {
            at: ended,
            left,
            before,
            taken,
        } = self.stop(control).await;
        let at = self.directory.path().to_owned();
        let (tables, cluster) = (Self::tables(&at), self.cluster.clone());
        let next = tokio::spawn(async move {
            tokio::time::sleep(held).await;
            Storage::start(&at, &tables, &cluster, true).await
        });
        self.go_on(left).await?;
        let seen = self.seen.clone();
        let before = before.number("at_us");
        if !until(PATIENCE, || seen.says().number("at_us") > before).await {
            return Err("the machine says no more".to_owned());
        }
        let word = ended.elapsed();
        // Words from before the end can come late, more than one of them. One
        // that tells of a frame given now does not.
        let given = seen.given();
        if !until(PATIENCE, || seen.says().number("received") > given).await {
            return Err("the machine hears no more".to_owned());
        }
        // What the disk had answered until then lets each thread go on once.
        let done = |says: &Says| says.number("writes") + says.number("reads");
        let enough = done(&seen.says()) + number("VIRTAX_TRY_DISK_THREADS", 24);
        if !until(held + PATIENCE, || done(&seen.says()) > enough).await {
            let (_, body) = newest(&self.keep.join("devices")).unwrap().unwrap();
            let devices = kept::Devices::decode(&body[..]).unwrap().devices;
            let transport = disk(&devices).unwrap().transport.as_ref().unwrap();
            return Err(match transport.status & DRIVER_OK {
                0 => STANDS.to_owned(),
                _ => "the disk answers no more".to_owned(),
            });
        }
        let answer = ended.elapsed();
        self.storage = Some(next.await.unwrap());
        // What is typed next is what the machine lacks: bytes that the vmm
        // had not put into the port yet are gone, and none of the others.
        tokio::time::sleep(Duration::from_millis(100)).await;
        let given = self.seen.says().number("typed");
        if given < taken || given > self.typed {
            return Err(format!("the machine was given {given} of {taken} bytes"));
        }
        self.typed = given;
        self.call().await?;
        Ok(Went { word, answer })
    }

    /// Has a new vmm go on with the machine from its saved state, as after a
    /// move, and keep it in another directory. It says what the machine lacks.
    async fn arrive(&mut self) -> Vec<String> {
        let read = load(&self.keep, After::Vmm).expect("the machine is kept");
        let mut old = self.vmm.take().expect("a vmm runs");
        old.orders.pause(PauseRequest {}).await.unwrap();
        let saved = old.orders.save(SaveRequest {}).await.unwrap().into_inner();
        drop(old);
        let mut memory = std::fs::File::open(self.keep.join("memory")).unwrap();
        self.keep = self.directory.path().join("keep/machines/arrived");
        let at = self.directory.path().join("keep");
        let mut vmm = Vmm::of(&vmm::program(), &at, &self.blocks(), self.strict).await;
        vmm.keep(&self.keep, None).await.unwrap();
        vmm.orders.prepare(read.prepare).await.unwrap();
        let arrived = std::fs::OpenOptions::new()
            .write(true)
            .open(self.keep.join("memory"));
        std::io::copy(&mut memory, &mut arrived.unwrap()).unwrap();
        let restore = RestoreRequest {
            state: saved.bytes,
            paused: Some(false),
        };
        vmm.orders.restore(restore).await.unwrap();
        let said = vmm.keeping.protection(kept::ProtectionRequest {}).await;
        self.console.push(vmm.written.clone());
        self.vmm = Some(vmm);
        // Its caller's connection ended with the old vmm.
        self.ends += 1;
        self.call().await.unwrap();
        let lacks = said.unwrap().into_inner().lacks;
        // Its disk goes on too, and not only once the next vmm comes.
        let done = |says: &Says| says.number("writes") + says.number("reads");
        let enough = done(&self.seen.says()) + number("VIRTAX_TRY_DISK_THREADS", 24);
        let on = until(PATIENCE, || done(&self.seen.says()) > enough).await;
        assert!(
            on,
            "its disk stands still, and the vmm says it lacks {lacks:?}"
        );
        lacks
    }

    /// Has a new vmm go on with the machine.
    async fn go_on(&mut self, left: crash::Left) -> Result<(), String> {
        self.go_on_with(left, |_| {}).await
    }

    /// The same, with `change` made to what was kept.
    async fn go_on_with(
        &mut self,
        left: crash::Left,
        change: impl FnOnce(&mut virtax_vmm::keep::Kept),
    ) -> Result<(), String> {
        let mut read = load(&self.keep, After::Vmm).map_err(|why| format!("refused: {why}"))?;
        let present = read.state.present.clone();
        read.state.processors = left
            .processors
            .into_iter()
            .zip(0u32..)
            .filter(|(_, id)| present.contains(id))
            .map(|(processor, _)| processor)
            .collect();
        read.state.chips = Some(left.chips);
        change(&mut read);
        let mut vmm = Vmm::of(
            &vmm::program(),
            &self.directory.path().join("keep"),
            &self.blocks(),
            self.strict,
        )
        .await;
        if !self.strict.is_empty() {
            tap::open(vmm.gate.clone(), OWNER);
        }
        self.console.push(vmm.written.clone());
        let back = kept::ComeBack {
            exits: left.exits,
            run: read.run,
        };
        vmm.keep(&self.keep, Some(back)).await?;
        let refused = |status: tonic::Status| format!("refused: {}", status.message());
        vmm.orders.prepare(read.prepare).await.map_err(refused)?;
        let restore = RestoreRequest {
            state: virtax_vmm::saved::encode(&read.state),
            paused: Some(read.paused),
        };
        vmm.orders.restore(restore).await.map_err(refused)?;
        self.vmm = Some(vmm);
        Ok(())
    }

    /// What a machine that is silent wrote last to its console.
    fn silent(&self, what: &str) -> String {
        let said = self.said();
        let last: Vec<_> = said.lines().rev().take(40).collect();
        let last: Vec<_> = last.into_iter().rev().collect();
        println!("{what}; its console ends with: {last:#?}");
        let fault = ["BUG:", "Oops", "Kernel panic", "dev vda", "guest: DISK"];
        let first = said
            .lines()
            .find(|line| fault.iter().any(|word| line.contains(word)));
        match first {
            Some(line) => format!("{what}; it says: {line}"),
            None => what.to_owned(),
        }
    }

    /// Has the machine read all it has again, and works out what it says.
    async fn check(&self) -> Result<(), String> {
        self.seen.ask();
        let checked = || self.seen.checked.lock().unwrap().clone();
        if !until(Duration::from_secs(30), || checked().is_some()).await {
            let said = self.said();
            let disk = said.lines().find(|line| line.contains("dev vda"));
            let disk = disk.unwrap_or("nothing of its disk");
            return Err(format!(
                "the machine does not answer the check, it says: {disk}"
            ));
        }
        let says = checked().unwrap();
        let slots = number("VIRTAX_TRY_DISK_THREADS", 24) * 64;
        let chain = std::process::Command::new(wanted("VIRTAX_TRY_GUEST"))
            .args(["chain", says.text("steps")])
            .output()
            .unwrap();
        let chain = String::from_utf8(chain.stdout).unwrap();
        let is = |name: &str| (name.to_owned(), says.text(name).to_owned());
        let mut wrong = Vec::new();
        let strict = !self.strict.is_empty();
        let mut calls_ended = if strict { 0 } else { self.ends };
        // virtax pings a machine that it calls, which here does not answer,
        // and gives the call up after some ten seconds.
        if self.called.elapsed() > GIVES_UP && says.number("calls_ended") == self.ends + 1 {
            calls_ended = self.ends + 1;
        }
        for (name, right) in [
            ("me", self.first.text("me").to_owned()),
            ("checked", slots.to_string()),
            ("chain", chain.trim().to_owned()),
            ("calls", if strict { 0 } else { self.ends + 1 }.to_string()),
            ("calls_ended", calls_ended.to_string()),
        ]
        .into_iter()
        .chain(
            [
                "still",
                "bad_blocks",
                "disk_errors",
                "bad_memory",
                "bad_frames",
                "bad_typed",
            ]
            .map(|name| (name, "0".to_owned())),
        ) {
            let (name, is) = is(name);
            if is != right {
                wrong.push(format!("{name} is {is} and not {right}"));
            }
        }
        for (name, count, right) in [
            ("connections", &self.seen.connections, self.restarts + 1),
            ("frames of the machine that are wrong", &self.seen.wrong, 0),
        ] {
            let count = count.load(Ordering::Relaxed);
            if count != right {
                wrong.push(format!("{name}: {count}"));
            }
        }
        let said = self.said();
        let said = said.rsplit(BOOTS).next().unwrap();
        let bad = [
            "guest: DISK",
            "guest: NET",
            "guest: SERIAL",
            "guest: NO",
            "guest: VSOCK",
        ];
        let kernel = [
            "I/O error",
            "is not a head",
            "BUG:",
            "WARNING:",
            "Oops",
            "Kernel panic",
            "rcu: INFO",
        ];
        for word in bad.iter().chain(&kernel) {
            if let Some(line) = said.lines().find(|line| line.contains(word)) {
                wrong.push(format!("it says: {}", line.trim()));
            }
        }
        match wrong.is_empty() {
            true => Ok(()),
            false => Err(wrong.join("; ")),
        }
    }
}

/// A machine that is started, ended and gone on with `ends` times, and then
/// checked.
async fn round(ends: u64, control: Control, held: Duration) -> Result<Vec<Went>, String> {
    let mut round = Round::start(2).await;
    go(&mut round, ends, control, held).await
}

async fn go(
    round: &mut Round,
    ends: u64,
    control: Control,
    held: Duration,
) -> Result<Vec<Went>, String> {
    let mut went = Vec::new();
    for _ in 0..ends {
        round
            .work(Duration::from_millis(200 + random() % 1500))
            .await;
        went.push(round.end(control, held).await?);
    }
    round.work(Duration::from_millis(300)).await;
    let checked = round.check().await;
    if checked.is_err() && control == Control::None {
        println!("{}", round.said());
    }
    checked.map(|()| went)
}

/// Whatever moment both end at, the machine has lost nothing and made
/// nothing twice.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn a_machine_goes_on_wherever_its_vmm_and_its_storage_server_end() {
    let (rounds, ends) = (number("VIRTAX_TRY_ROUNDS", 5), number("VIRTAX_TRY_ENDS", 3));
    let mut wrong = 0;
    for at in 0..rounds {
        let went = round(ends, Control::None, Duration::ZERO).await;
        match went {
            Ok(went) => {
                for Went { word, answer } in went {
                    result(&format!(
                        "went on after {} ms, its disk after {} ms",
                        word.as_millis(),
                        answer.as_millis()
                    ));
                }
                result(&format!("round {at} right"));
            }
            Err(why) => {
                wrong += 1;
                result(&format!("round {at} WRONG: {why}"));
            }
        }
    }
    assert_eq!(wrong, 0, "of {rounds} rounds");
}

/// A machine that goes on from a saved state is kept as one that was started,
/// also what its disk has open: the disk's queues run before the vmm keeps
/// the first of it.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn a_machine_from_a_state_goes_on_wherever_all_ends() {
    let ends = number("VIRTAX_TRY_ENDS", 3);
    for at in 0..number("VIRTAX_TRY_STATES", 3) {
        let mut round = Round::start(2).await;
        tokio::time::sleep(Duration::from_millis(200 + random() % 500)).await;
        let lacks = round.arrive().await;
        assert!(
            !lacks.iter().any(|why| why.contains("block")),
            "its disk is not kept: {lacks:?}"
        );
        let went = go(&mut round, ends, Control::None, Duration::ZERO).await;
        let went = went.unwrap_or_else(|why| panic!("{why}"));
        result(&format!("arrived {at}: went on after {} ends", went.len()));
    }
}

/// The same checks find each machine that goes on from less than is kept.
/// The index alone names the right requests when they were answered in the
/// order they came: such an end says nothing, and is made again.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn the_checks_find_a_machine_that_goes_on_from_less() {
    let rounds = number("VIRTAX_TRY_CONTROLS", 3);
    for control in [
        Control::BeforeFeatures,
        Control::BeforeStart,
        Control::IndexAlone,
    ] {
        let (mut said, mut tries) = (0, 0);
        while said < rounds {
            tries += 1;
            assert!(tries < 20 + 10 * rounds, "{control:?}: the index was right");
            let mut round = Round::start(2).await;
            let went = go(&mut round, 1, control, Duration::ZERO).await;
            let went = went.map_err(|why| match control.explains(&why) {
                true => why,
                false => round.silent(&why),
            });
            let less = control != Control::IndexAlone || round.differs;
            match went {
                Ok(_) if !less => continue,
                Ok(_) => result(&format!("control {control:?} {said} RIGHT")),
                Err(why) if less && control.explains(&why) => {
                    result(&format!("control {control:?} {said} wrong: {why}"));
                }
                Err(why) => result(&format!("control {control:?} {said} OTHERWISE: {why}")),
            }
            said += 1;
        }
    }
    let lines = std::fs::read_to_string(wanted("VIRTAX_TRY_RESULTS")).unwrap();
    let mut controls = lines.lines().filter(|line| line.starts_with("control "));
    let other = controls.find(|line| line.split(' ').nth(3) != Some("wrong:"));
    assert_eq!(
        other, None,
        "a control went on, or failed for another reason"
    );
}

/// The machine runs on while its storage server is not there, and its disk
/// answers when it is.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn a_machine_does_not_wait_for_its_storage_server() {
    let held = Duration::from_secs(5);
    let mut round = Round::start(2).await;
    let went = go(&mut round, 1, Control::None, held).await.unwrap();
    let longest = round.seen.says().number("longest_us") / 1000;
    let (word, answer) = (went[0].word, went[0].answer);
    result(&format!(
        "held back 5000 ms: went on after {} ms, its disk after {} ms, one of its requests took {longest} ms",
        word.as_millis(),
        answer.as_millis()
    ));
    assert!(word < held / 2 && answer > held && longest > 4900);
}

/// A disk that no driver has when both end is taken again by its driver under
/// the new ones, and is as safe as before: also when the driver takes it
/// before its storage server is there.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn a_disk_that_its_driver_let_go_is_taken_again() {
    let mut round = Round::start_with(2, 200, &[]).await;
    let ends = number("VIRTAX_TRY_RESETS", 5);
    let mut let_go = 0;
    for at in 0..ends {
        let seen = round.seen.clone();
        round.work(Duration::from_millis(200)).await;
        let off = || seen.says().number("off") == 1;
        assert!(until(PATIENCE, off).await, "{}", round.said());
        let held = Duration::from_millis(800 * (at % 2));
        let went = round.end(Control::None, held).await;
        let_go += u64::from(round.let_go);
        let resets = seen.says().number("resets");
        let again = || seen.says().number("resets") > resets;
        assert!(until(PATIENCE, again).await, "{}", round.said());
        let vmm = round.vmm.as_mut().unwrap();
        let said = vmm.keeping.protection(kept::ProtectionRequest {}).await;
        let lacks = said.unwrap().into_inner().lacks;
        let went = went.unwrap_or_else(|why| panic!("{why}:\n{}", round.said()));
        result(&format!(
            "reset {at}: ended with the disk let go {}, its storage server held back {} ms, went on after {} ms, its disk after {} ms, lacks {lacks:?}",
            round.let_go,
            held.as_millis(),
            went.word.as_millis(),
            went.answer.as_millis()
        ));
        assert!(!lacks.iter().any(|lack| lack.contains("block")));
    }
    assert!(2 * let_go > ends, "{let_go} of {ends} ends say something");
    round.check().await.unwrap();
}

/// An interrupt can be lost between an answer in a queue and its delivery, so
/// each queue's is raised at a comeback, and so is each device's for a new
/// configuration. Its vectors are masked here: then a raised one stays to be
/// seen.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn each_queue_is_called_when_its_machine_comes_back() {
    let mut round = Round::start(2).await;
    round.work(Duration::from_millis(500)).await;
    let Ended { left, .. } = round.stop(Control::None).await;
    let generations = |devices: &[saved::Device]| -> Vec<u32> {
        let transports = devices.iter().filter_map(|it| it.transport.as_ref());
        transports.map(|it| it.generation).collect()
    };
    let mut before = Vec::new();
    let mask = |kept: &mut virtax_vmm::keep::Kept| {
        before = generations(&kept.state.devices);
        kept.paused = true;
        for msix in kept
            .state
            .devices
            .iter_mut()
            .filter_map(|device| device.msix.as_mut())
        {
            msix.masked = true;
            for vector in &mut msix.vectors {
                vector.pending = false;
            }
        }
    };
    round.go_on_with(left, mask).await.unwrap();
    let (_, body) = newest(&round.keep.join("devices")).unwrap().unwrap();
    let devices = kept::Devices::decode(&body[..]).unwrap().devices;
    let (mut raised, mut silent) = (0, Vec::new());
    let after: Vec<u32> = before.iter().map(|it| (it + 1) % 256).collect();
    assert_eq!(generations(&devices), after);
    for device in &devices {
        let transport = device.transport.as_ref().unwrap();
        let vectors = &device.msix.as_ref().unwrap().vectors;
        let configuration = vectors.get(transport.config_vector as usize);
        if configuration.is_some_and(|vector| !vector.pending) {
            silent.push(format!("{} configuration", device.name));
        }
        for (number, queue) in transport.queues.iter().enumerate() {
            match vectors.get(queue.vector as usize) {
                Some(vector) if queue.enabled && vector.pending => raised += 1,
                Some(_) if queue.enabled => silent.push(format!("{} {number}", device.name)),
                _ => {}
            }
        }
    }
    result(&format!(
        "called: {raised} queues of {} devices, not called: {silent:?}",
        devices.len()
    ));
    assert!(silent.is_empty() && raised > devices.len());
}

/// Where two states of a machine differ, by device.
fn differences(kept: &saved::State, saved: &saved::State) -> Vec<String> {
    let mut found = Vec::new();
    for (kept, saved) in kept.devices.iter().zip(&saved.devices) {
        if kept != saved {
            found.push(format!("{}: {kept:?} and {saved:?}", saved.name));
        }
    }
    let rest = |state: &saved::State| saved::State {
        devices: Vec::new(),
        ..state.clone()
    };
    if rest(kept) != rest(saved) || kept.devices.len() != saved.devices.len() {
        found.push(format!("{:?} and {:?}", rest(kept), rest(saved)));
    }
    found
}

/// What is kept of a machine at every moment is what its vmm says of it when
/// it is stopped and asked, without what only KVM and the rings know.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn what_is_kept_is_what_a_save_gives() {
    let mut round = Round::start(2).await;
    let more = round.directory.path().join("more");
    std::fs::File::create(&more)
        .and_then(|file| file.set_len(64 << 20))
        .unwrap();
    let mut different = Vec::new();
    for step in [
        "at work",
        "with a disk more",
        "without it",
        "with more memory",
        "with a processor more",
        "with less memory",
        "at work again",
    ] {
        let mut orders = round.vmm().orders.clone();
        let resize = |cpus, memory| ResizeRequest { cpus, memory };
        match step {
            "with a disk more" => {
                let block = Some(machine::Block {
                    name: "more".into(),
                    volume: "more".into(),
                });
                let file = Some(more.display().to_string());
                let plug = Some(plug_request::Plug::Block(PlugBlock { block, file }));
                orders.plug(PlugRequest { plug }).await.map(drop)
            }
            "without it" => {
                let unplug = Some(unplug_request::Unplug::Block("more".into()));
                orders.unplug(UnplugRequest { unplug }).await.map(drop)
            }
            "with more memory" => {
                let more = orders.resize(resize(None, Some(MEMORY + (256 << 20))));
                more.await.map(drop)
            }
            "with a processor more" => orders.resize(resize(Some(3), None)).await.map(drop),
            "with less memory" => orders.resize(resize(None, Some(MEMORY))).await.map(drop),
            _ => Ok(()),
        }
        .unwrap_or_else(|status| panic!("{step}: {}", status.message()));
        let mut keeping = round.vmm().keeping.clone();
        let said = keeping.protection(kept::ProtectionRequest {}).await;
        let lacks = said.unwrap().into_inner().lacks;
        let file = "its block more is a file its vmm writes by itself";
        let said = lacks.iter().any(|why| why == file);
        assert_eq!(said, step == "with a disk more", "{step}: {lacks:?}");
        round.work(Duration::from_millis(700)).await;
        orders.pause(PauseRequest {}).await.unwrap();
        let kept = load(&round.keep, After::Vmm).expect("the machine could go on");
        let saved = orders.save(SaveRequest {}).await.unwrap().into_inner();
        let mut saved = virtax_vmm::saved::decode(&saved.bytes).unwrap();
        orders.resume(ResumeRequest {}).await.unwrap();
        saved.processors.clear();
        saved.chips = None;
        let queues = |device: &mut saved::Device| {
            let transport = device.transport.as_mut();
            transport.map_or(Vec::new(), |transport| {
                std::mem::take(&mut transport.queues)
            })
        };
        let mut started = 0;
        let mut kept = kept.state;
        for (kept, saved) in kept.devices.iter_mut().zip(&mut saved.devices) {
            let (of_kept, mut of_saved) = (queues(kept), queues(saved));
            for queue in &mut of_saved {
                started += usize::from(queue.position.take().is_some());
            }
            assert_eq!(of_kept, of_saved, "{step}: the queues of {}", saved.name);
        }
        let differs = differences(&kept, &saved);
        result(&format!(
            "kept is what is saved {step}: {} of {} devices, {started} queues at work",
            saved.devices.len() - differs.len().min(saved.devices.len()),
            saved.devices.len(),
        ));
        different.extend(
            differs
                .into_iter()
                .map(|differs| format!("{step}: {differs}")),
        );
    }
    round.work(Duration::from_millis(300)).await;
    round.check().await.unwrap();
    assert!(different.is_empty(), "{}", different.join("\n"));
}

/// A machine that came back can start again before its storage server is
/// there. What was open is then of a life that is over: the next one has its
/// disk as soon as the storage server is there, and nothing of the old one
/// is written to it. That stays so when all ends once more in between.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn a_machine_that_restarts_itself_before_its_disk_is_there_has_it() {
    let mut round = Round::start(2).await;
    let tries = [
        (Some(BREAKS), Some(1000), false),
        (Some(BREAKS), Some(1000), true),
        (Some(RESTARTS), Some(1000), false),
        (Some(RESTARTS), Some(200), true),
        (Some(BREAKS), None, false),
        (Some(RESTARTS), None, false),
        // It is stopped and started.
        (None, None, false),
    ];
    round.storage_first = true;
    for (typed, after, ends) in tries {
        let time = Duration::from_millis(400 + random() % 400);
        round.work(time).await;
        let Ended { left, before, .. } = round.stop(Control::None).await;
        let marked = open(&round.keep).marked;
        assert!(marked > 0);
        round.go_on(left).await.unwrap();
        let seen = round.seen.clone();
        let more = || seen.says().number("at_us") > before.number("at_us") + 50_000;
        assert!(until(PATIENCE, more).await, "{}", round.said());
        let boots = |round: &Round| round.said().matches(BOOTS).count();
        let booted = boots(&round);
        round.restarts += 1;
        seen.cut_off.store(round.restarts, Ordering::Relaxed);
        match typed {
            Some(typed) => round.vmm().type_in(vec![typed]).await,
            None => {
                let orders = &mut round.vmm.as_mut().unwrap().orders;
                orders.stop(StopRequest::default()).await.unwrap();
            }
        }
        if let Some(after) = after {
            let again = until(PATIENCE, || boots(&round) > booted).await;
            assert!(again, "it does not start again:\n{}", round.said());
            tokio::time::sleep(Duration::from_millis(after)).await;
        }
        if ends {
            round.typed = 0;
            let Ended { left, .. } = round.stop(Control::None).await;
            round.go_on(left).await.unwrap();
        }
        let there = Instant::now();
        let at = round.directory.path().to_owned();
        // Until a worker is there, only the vmm can say that nothing of the
        // life before is waited for.
        let storage = Storage::alone(&at, &Round::tables(&at), true).await;
        if typed.is_none() {
            let orders = &mut round.vmm.as_mut().unwrap().orders;
            orders.start(StartRequest::default()).await.unwrap();
        }
        let old = before.text("me").to_owned();
        let up = until(Duration::from_secs(30), || {
            let says = seen.says();
            says.text("me") != old && says.number("writes") > 100
        })
        .await;
        assert!(up, "it has no disk:\n{}", round.said());
        let took = there.elapsed().as_millis();
        storage.talk(&round.cluster).await;
        round.storage = Some(storage);
        (round.typed, round.ends, round.first) = (0, 0, seen.says());
        round.call().await.unwrap();
        round.work(Duration::from_millis(500)).await;
        let checked = round.check().await;
        let vmm = round.vmm.as_mut().unwrap();
        let said = vmm.keeping.protection(kept::ProtectionRequest {}).await;
        let lacks = said.unwrap().into_inner().lacks;
        let by = match typed {
            Some(BREAKS) => "a reset",
            Some(_) => "its order",
            None => "a stop and a start",
        };
        let mut comes = after.map_or("at once".into(), |after| format!("{after} ms after it"));
        if ends {
            comes += " and after one more end";
        }
        result(&format!(
            "restart by {by}, {marked} requests open, its storage server there {comes}: at work after {took} ms, lacks {lacks:?}, {checked:?}"
        ));
        checked.unwrap_or_else(|why| panic!("{why}:\n{}", round.said()));
        assert!(!lacks.iter().any(|lack| lack.contains("block")));
    }
}

/// A machine whose processors and memory change as all ends goes on in the
/// middle of that, and has in the end what was asked for, once it is asked
/// for again.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn a_machine_whose_size_changes_as_all_ends_gets_that_size() {
    let mut round = Round::start(2).await;
    let first = round.seen.says();
    let has = |says: &Says| (says.number("processors"), says.number("memory"));
    let (few, small) = has(&first);
    // What the kernel needs for itself to know of the memory more is not told.
    let large = small + MEMORY - (MEMORY >> 5);
    let mut halfway = 0;
    for at in 0..number("VIRTAX_TRY_ENDS", 3) * 4 {
        let more = at % 2 == 0;
        let size = match more {
            true => (4, MEMORY * 2),
            false => (2, MEMORY),
        };
        let is = move |says: &Says| {
            let (processors, memory) = has(says);
            match more {
                true => processors == few + 2 && memory >= large,
                false => processors == few && memory <= small,
            }
        };
        let resize = ResizeRequest {
            cpus: Some(size.0),
            memory: Some(size.1),
        };
        let mut orders = round.vmm().orders.clone();
        let asked = tokio::spawn(async move { orders.resize(resize).await });
        let after = Duration::from_micros(random() % 60_000);
        round.work(after).await;
        let went = round.end(Control::None, Duration::ZERO).await;
        let _ = asked.await;
        let went = went.unwrap_or_else(|why| panic!("{why}:\n{}", round.said()));
        let Size {
            processors,
            blocks,
            wanted,
        } = round.size;
        halfway += u64::from(blocks != wanted);
        let orders = &mut round.vmm.as_mut().unwrap().orders;
        orders.resize(resize).await.unwrap();
        let seen = round.seen.clone();
        let there = until(Duration::from_secs(20), || is(&seen.says())).await;
        result(&format!(
            "size {} {} us after it was asked for: ended with {processors} processors and {blocks} of {wanted} blocks more, went on after {} ms, there {there}: {:?}",
            if more { "more" } else { "less" },
            after.as_micros(),
            went.word.as_millis(),
            has(&seen.says()),
        ));
        assert!(there, "{}", round.said());
        round.work(Duration::from_millis(300)).await;
    }
    let checked = round.check().await;
    checked.unwrap_or_else(|why| panic!("{why}:\n{}", round.said()));
    assert!(halfway > 0, "it never ended half way");
}

/// What was written for a machine until now.
#[derive(Clone, Copy, Default)]
struct Cost {
    /// How often each of [`RECORDS`] was written, the nanoseconds that took
    /// together, and the longest.
    records: [[u64; 3]; RECORDS.len()],
    /// The accesses to devices, each with two numbers written for it.
    accesses: u64,
    /// The disk's requests that were answered.
    requests: u64,
}

const RECORDS: [&str; 6] = [
    "devices",
    "serial",
    "hotplug",
    "processors",
    "plugged",
    "order",
];

impl Cost {
    fn of(round: &Round, processors: usize) -> Self {
        let numbers = Numbers::open(&round.keep.join("access")).unwrap();
        let says = round.seen.says();
        Self {
            records: RECORDS.map(|record| counts(&round.keep.join(record)).unwrap()),
            accesses: (0..processors).map(|id| numbers.read(id).unwrap()[0]).sum(),
            requests: says.number("writes") + says.number("reads") + says.number("flushes"),
        }
    }

    /// Says what came since `before`.
    fn report(&self, before: &Self, what: &str) {
        let mut said = format!(
            "cost {what}: {} accesses, {} disk requests",
            self.accesses - before.accesses,
            self.requests - before.requests,
        );
        let mut all = [0, 0];
        for ((name, now), then) in RECORDS.iter().zip(self.records).zip(before.records) {
            let [writes, took] = [now[0] - then[0], now[1] - then[1]];
            (all[0], all[1]) = (all[0] + writes, all[1] + took);
            said += &format!(", {name} {writes}");
        }
        let longest = self.records.iter().map(|record| record[2]).max().unwrap();
        result(&format!(
            "{said}, records {} in {} ns, the longest until then {longest} ns",
            all[0], all[1],
        ));
    }
}

/// How often a machine's records are written while it starts, in ten seconds
/// of its disk and its connection, and in ten more while someone types.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn what_keeping_costs() {
    const PROCESSORS: u32 = 4;
    let busy = Duration::from_secs(number("VIRTAX_TRY_BUSY_S", 10));
    for _ in 0..number("VIRTAX_TRY_COSTS", 3) {
        let mut round = Round::start(PROCESSORS).await;
        // What reads each record as it is written is in the way here.
        round.before = None;
        let cost = |round: &Round| Cost::of(round, PROCESSORS as usize);
        let started = cost(&round);
        started.report(&Cost::default(), "of a start");
        tokio::time::sleep(busy).await;
        let worked = cost(&round);
        worked.report(&started, "of disk and net");
        round.work(busy).await;
        cost(&round).report(&worked, "of typing too");
        let checked = round.check().await;
        checked.unwrap_or_else(|why| panic!("{why}:\n{}", round.said()));
    }
}

/// How the word that a disk is another server's now reaches the vmm.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Heard {
    /// When it asks for the disk for the first time.
    AtTheAttach,
    /// While the machine writes to it.
    InTheMiddle,
    /// While the machine is held by an order.
    WhileHeld,
    /// As the machine restarts itself.
    AtTheRestart,
}

/// A machine that came back is another server's: it ends at once, nothing
/// more of it leaves, its disk is not asked for again, and its vmm says why.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn a_machine_whose_disk_is_another_server_s_ends_at_once() {
    const WHY: &str = "server two has it open";
    let rounds = number("VIRTAX_TRY_ELSEWHERE", 3);
    let ways = [
        Heard::AtTheAttach,
        Heard::InTheMiddle,
        Heard::WhileHeld,
        Heard::AtTheRestart,
    ];
    for (way, at) in ways
        .into_iter()
        .flat_map(|way| (0..rounds).map(move |at| (way, at)))
    {
        let mut round = Round::start(2).await;
        round
            .work(Duration::from_millis(300 + random() % 500))
            .await;
        let Ended { left, before, .. } = round.stop(Control::None).await;
        let refusing = Refusing::default();
        let cluster = round.cluster.clone();
        if way == Heard::AtTheAttach {
            refusing.serve(round.blocks());
            round.go_on(left).await.unwrap();
        } else if way == Heard::AtTheRestart {
            round.go_on(left).await.unwrap();
            round.vmm().type_in(vec![BREAKS]).await;
            tokio::time::sleep(Duration::from_millis(100)).await;
            refusing.serve(round.blocks());
        } else {
            let directory = round.directory.path();
            let storage = Storage::alone(directory, &Round::tables(directory), true).await;
            round.go_on(left).await.unwrap();
            let done = |says: &Says| says.number("writes") + says.number("reads");
            let enough = done(&before) + 1000;
            let seen = round.seen.clone();
            assert!(until(PATIENCE, || done(&seen.says()) > enough).await);
            let mut orders = round.vmm().orders.clone();
            if way == Heard::WhileHeld {
                orders.pause(PauseRequest {}).await.unwrap();
            }
            cluster.lock().unwrap().elsewhere = true;
            storage.talk(&cluster).await;
            round.storage = Some(storage);
            let said = || cluster.lock().unwrap().said.is_some();
            assert!(until(PATIENCE, said).await, "the worker is not asked");
            if way == Heard::WhileHeld {
                tokio::time::sleep(Duration::from_millis(500)).await;
                let refused = orders.resume(ResumeRequest {}).await.unwrap_err();
                assert!(refused.message().contains(WHY), "{}", refused.message());
            }
        }
        let vmm = round.vmm.as_mut().unwrap();
        let since = Instant::now();
        while vmm.busy().await.phase() != machine::Phase::Stopped {
            assert!(since.elapsed() < PATIENCE, "{way:?}: the machine runs on");
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
        let stopped = Instant::now();
        let asked = refusing.0.lock().unwrap().clone();
        let word = asked.first().copied().or(cluster.lock().unwrap().said);
        let word = word.expect("the word was given");
        tokio::time::sleep(Duration::from_secs(1)).await;
        let last = round.seen.last.lock().unwrap().unwrap();
        let after = last.saturating_duration_since(word);
        let asked = refusing.0.lock().unwrap().len();
        result(&format!(
            "elsewhere {way:?} {at}: its last frame {} us after the word, stopped after {} us, asked {asked} times",
            after.as_micros(),
            stopped.duration_since(word).as_micros(),
        ));
        assert!(after < Duration::from_millis(250));
        let right = match way {
            Heard::AtTheAttach => asked == 1,
            // What opens the disk's broken link asks as the restart does.
            Heard::AtTheRestart => (1..=2).contains(&asked),
            Heard::InTheMiddle | Heard::WhileHeld => asked == 0,
        };
        assert!(right, "{way:?}: asked {asked} times");
        let said = vmm.keeping.protection(kept::ProtectionRequest {}).await;
        let ended = said.unwrap().into_inner().ended;
        assert!(ended.contains(WHY), "{ended}");
        assert!(load(&round.keep, After::Vmm).is_err());
    }
}

/// What a crash left wrong of what is kept about a machine's disk.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Spoiled {
    AnswerGone,
    AnswerTorn,
    /// More was answered than the disk's log has. By how much is not known: the
    /// log can have writes that were not answered yet as the machine stopped.
    LogShort,
}

/// A machine that came back and whose disk is refused, as what is kept of it
/// does not fit: it ends, and its vmm says why.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn a_machine_whose_disk_is_refused_after_the_crash_ends_and_says_why() {
    for (spoiled, why) in [
        (
            Spoiled::AnswerGone,
            "no answer of the worker about it was kept",
        ),
        (Spoiled::AnswerTorn, "the kept answer about it is damaged"),
        (Spoiled::LogShort, " were answered: "),
    ] {
        let mut round = Round::start(2).await;
        round.work(Duration::from_millis(500)).await;
        let Ended { left, .. } = round.stop(Control::None).await;
        let directory = round.directory.path().to_owned();
        let tables = Round::tables(&directory);
        let answer = virtax_storage::kept_disk(&tables, storage::VOLUME).join("answer");
        match spoiled {
            Spoiled::AnswerGone => std::fs::remove_file(&answer).unwrap(),
            Spoiled::AnswerTorn => std::fs::write(&answer, "torn").unwrap(),
            Spoiled::LogShort => {
                let marks = std::fs::read_dir(tables.join("marks")).unwrap();
                let marks: Vec<_> = marks.map(|mark| mark.unwrap().path()).collect();
                let [mark] = marks.as_slice() else {
                    panic!("one log has a mark: {marks:?}");
                };
                let mut page = std::fs::read(mark).unwrap();
                let answered = u64::from_ne_bytes(page[8..16].try_into().unwrap());
                page[8..16].copy_from_slice(&(answered + 1000).to_ne_bytes());
                std::fs::write(mark, page).unwrap();
            }
        }
        let storage = Storage::alone(&directory, &tables, true).await;
        let since = Instant::now();
        round.go_on(left).await.unwrap();
        let vmm = round.vmm.as_mut().unwrap();
        while vmm.busy().await.phase() != machine::Phase::Stopped {
            assert!(
                since.elapsed() < PATIENCE,
                "{spoiled:?}: the machine runs on"
            );
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        result(&format!(
            "refused {spoiled:?}: stopped {} ms after it went on",
            since.elapsed().as_millis()
        ));
        let said = vmm.keeping.protection(kept::ProtectionRequest {}).await;
        let ended = said.unwrap().into_inner().ended;
        assert!(ended.contains(why), "{spoiled:?}: {ended}");
        let short = ended.contains(" are missing");
        assert_eq!(short, spoiled == Spoiled::LogShort, "{ended}");
        assert!(load(&round.keep, After::Vmm).is_err());
        drop(storage);
    }
}

/// A strict machine's vmm ends in the middle of the write that sends a frame,
/// before the frame left and after it. The next one sends no frame again,
/// and what the machine sends is all there. Without the word that is written
/// before each frame, the frame that had left is sent again, and is seen.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn a_frame_of_a_strict_machine_leaves_once_wherever_its_vmm_ends() {
    let ends = number("VIRTAX_TRY_ENDS", 3).max(2);
    let mut wrong = 0;
    for (edge, forgets) in [
        (Edge::Before, false),
        (Edge::After, false),
        (Edge::After, true),
    ] {
        let tap = tap::Tap::watch(&wanted("VIRTAX_TRY_TAP"));
        let mut round = Round::start_with(2, 0, &[(STRICT_OWNER, "1")]).await;
        round.edge = Some(edge);
        let (mut skipped, mut again) = (0, 0);
        for _ in 0..ends {
            round
                .work(Duration::from_millis(200 + random() % 500))
                .await;
            let stopped = round.stop(Control::None).await;
            tap.catch_up();
            let left = tap.took(&round.frame);
            if forgets {
                // The words of every queue of every net.
                let words = std::fs::File::options()
                    .write(true)
                    .open(round.keep.join("sent"))
                    .unwrap();
                words.write_all_at(&[0; 8 * 64 * 8], 4096).unwrap();
            }
            let at = round.directory.path().to_owned();
            let storage = Storage::start(&at, &Round::tables(&at), &round.cluster, true).await;
            round.go_on(stopped.left).await.unwrap();
            round.storage = Some(storage);
            let says = round.seen.says().number("at_us");
            let on = until(PATIENCE, || round.seen.says().number("at_us") > says).await;
            tap.catch_up();
            let took = tap.took(&round.frame);
            let standing = tap::standing(&mut round.vmm.as_mut().unwrap().gate).await;
            let lane = standing.lanes.iter().map(|lane| lane.skipped).sum::<u64>();
            skipped += lane;
            again += took.saturating_sub(1);
            let right = match (edge, forgets) {
                (Edge::Before, _) => (left, took, lane) == (0, 0, 1),
                (Edge::After, false) => (left, took, lane) == (1, 1, 1),
                (Edge::After, true) => (left, took, lane) == (1, 2, 0),
            };
            wrong += u64::from(!right || !on);
            result(&format!(
                "sent {edge:?}, word {}: a frame of {} bytes, taken {left} times at the end and {took} times since, {lane} not sent again, the machine goes on: {on}",
                if forgets { "gone" } else { "there" },
                round.frame.len(),
            ));
        }
        round.work(Duration::from_millis(300)).await;
        let checked = round.check().await;
        let gate = &mut round.vmm.as_mut().unwrap().gate;
        // The machine still sends: its count is taken around the tap's.
        let places = |standing: &virtax_vmm::proto::gate::Standing| {
            let each = standing.lanes.iter();
            each.map(|lane| lane.next).sum::<u64>()
        };
        let before = places(&tap::standing(gate).await);
        tokio::time::sleep(Duration::from_millis(20)).await;
        tap.catch_up();
        let all = tap.all();
        let after = places(&tap::standing(gate).await);
        let left_too = if edge == Edge::After { skipped } else { 0 };
        let sent = before - skipped + left_too..=after - skipped + left_too;
        let ((again_there, unnumbered), missed) = (tap.twice(), tap.missed());
        let twice = again_there.len();
        // Without the words, what another queue sent last leaves twice too.
        let as_seen = match forgets {
            true => twice as u64 >= again,
            false => twice as u64 == again && sent.contains(&all),
        };
        wrong += u64::from(checked.is_err() || missed != 0 || !as_seen);
        // Without its words the vmm counts from 0 again.
        let sent = match forgets {
            true => String::new(),
            false => format!(" of {sent:?} sent"),
        };
        result(&format!(
            "sent {edge:?}, word {}: {all} frames on the tap{sent}, {twice} of them twice, {unnumbered} more alike that have no number, {missed} not seen, {checked:?}",
            if forgets { "gone" } else { "there" },
        ));
        if !as_seen {
            println!("the frames that came more than once: {again_there:#?}");
        }
    }
    assert_eq!(wrong, 0);
}
