//! One life of a server whose Linux is about to crash, for disk.sh: the real
//! storage server and a machine's rings, step by step as ROUND_LIFE says. The
//! worker here only assigns places.
use std::fs::{self, File};
use std::io::Read as _;
use std::os::fd::AsRawFd;
use std::os::unix::net::UnixStream;
use std::sync::atomic::Ordering;
use std::time::Instant;

use vhost::vhost_user::message::{
    VhostUserConfigFlags, VhostUserInflight, VhostUserProtocolFeatures as Protocol,
};
use vhost::vhost_user::{Frontend, VhostUserFrontend, VhostUserVirtioFeatures};
use vhost::{VhostBackend, VhostUserMemoryRegionInfo, VringConfigData};
use vm_memory::{
    Bytes as _, FileOffset, GuestAddress as At, GuestMemoryBackend as _, GuestMemoryMmap,
};
use vmm_sys_util::eventfd::EventFd;

use super::*;

pub(super) const NAME: &str = "round";
const BLOCK: u64 = 4096;
const GIB: u64 = 1 << 30;
pub(super) const READ: u32 = 0;
pub(super) const WRITE: u32 = 1;
const FLUSH: u32 = 4;

/// A machine's memory: for each ring its descriptors, its two sides, and for
/// each request a header, a status and a block; then what the machine itself
/// remembers, so that it goes on from the memory alone after a crash.
const RINGS: u64 = 2;
const SIZE: u16 = 64;
const OPEN: u16 = 16;
const RING: u64 = 0x80000;
const AVAIL: u64 = 0x1000;
const USED: u64 = 0x2000;
const HEADER: u64 = 0x3000;
const STATUS: u64 = 0x3800;
const DATA: u64 = 0x10000;
/// Of each ring: the requests it has handed over and those it saw answered,
/// and of each request its kind and one (none open: 0), block and turn.
const HANDED: u64 = 0x4000;
const SEEN: u64 = 0x4008;
const ASKED: u64 = 0x4100;
/// The last turn of each block that was answered.
const CONFIRMED: u64 = RINGS * RING;
const BLOCKS: u64 = 1024;
const MEMORY: u64 = CONFIRMED + BLOCKS * 8;

pub(super) struct Machine {
    memory: GuestMemoryMmap,
    file: File,
    front: Frontend,
    kicks: Vec<EventFd>,
}

pub(super) fn front(socket: &Path) -> Frontend {
    let mut front = Frontend::from_stream(UnixStream::connect(socket).unwrap(), RINGS);
    front.set_owner().unwrap();
    let want = (1 << 32) | (1 << 9) | VhostUserVirtioFeatures::PROTOCOL_FEATURES.bits();
    assert_eq!(front.get_features().unwrap() & want, want);
    front.set_features(want).unwrap();
    front.get_protocol_features().unwrap();
    front
        .set_protocol_features(
            Protocol::MQ | Protocol::CONFIG | Protocol::INFLIGHT_SHMFD | Protocol::REPLY_ACK,
        )
        .unwrap();
    front
}

/// The table of open requests: the one kept, for a disk a crash left open, or
/// a new one.
pub(super) fn table(front: &mut Frontend, kept: Option<&Path>) {
    let (given, file) = match kept {
        Some(path) => {
            let file = File::options().read(true).write(true).open(path).unwrap();
            let bytes = file.metadata().unwrap().len();
            (VhostUserInflight::new(bytes, 0, RINGS as u16, SIZE), file)
        }
        None => front
            .get_inflight_fd(&VhostUserInflight::new(0, 0, RINGS as u16, SIZE))
            .unwrap(),
    };
    front.set_inflight_fd(&given, file.as_raw_fd()).unwrap();
}

impl Machine {
    pub(super) const BYTES: u64 = MEMORY;

    /// A machine with its memory in `file`, as it is there.
    pub(super) fn of(file: File, mut front: Frontend) -> Self {
        let memory = GuestMemoryMmap::<()>::from_ranges_with_files([(
            At(0),
            MEMORY as usize,
            Some(FileOffset::new(file.try_clone().unwrap(), 0)),
        )])
        .unwrap();
        let user = memory.get_host_address(At(0)).unwrap() as u64;
        front
            .set_mem_table(&[VhostUserMemoryRegionInfo {
                guest_phys_addr: 0,
                memory_size: MEMORY,
                userspace_addr: user,
                mmap_offset: 0,
                mmap_handle: file.as_raw_fd(),
            }])
            .unwrap();
        let mut kicks = Vec::new();
        for ring in 0..RINGS {
            let (index, base) = (ring as usize, ring * RING);
            let used: u16 = memory.load(At(base + USED + 2), Ordering::Acquire).unwrap();
            front.set_vring_num(index, SIZE).unwrap();
            front
                .set_vring_addr(
                    index,
                    &VringConfigData {
                        queue_max_size: SIZE,
                        queue_size: SIZE,
                        flags: 0,
                        desc_table_addr: user + base,
                        avail_ring_addr: user + base + AVAIL,
                        used_ring_addr: user + base + USED,
                        log_addr: None,
                    },
                )
                .unwrap();
            front.set_vring_base(index, used).unwrap();
            let kick = EventFd::new(0).unwrap();
            front
                .set_vring_call(index, &EventFd::new(0).unwrap())
                .unwrap();
            front.set_vring_kick(index, &kick).unwrap();
            front.set_vring_enable(index, true).unwrap();
            kick.write(1).unwrap();
            kicks.push(kick);
        }
        Self {
            memory,
            file,
            front,
            kicks,
        }
    }

    fn get(&self, at: u64) -> u64 {
        self.memory.load(At(at), Ordering::Acquire).unwrap()
    }

    fn put(&self, at: u64, value: u64) {
        self.memory.store(value, At(at), Ordering::Release).unwrap();
    }

    fn asked(ring: u64, slot: u16) -> u64 {
        ring * RING + ASKED + u64::from(slot) * 32
    }

    fn data(ring: u64, slot: u16) -> At {
        At(ring * RING + DATA + u64::from(slot) * BLOCK)
    }

    /// Hands a request over in `slot` of `ring`, which has none open.
    fn hand(&self, ring: u64, slot: u16, kind: u32, block: u64, turn: u64) {
        let (m, base) = (&self.memory, ring * RING);
        let header = base + HEADER + u64::from(slot) * 32;
        let status = base + STATUS + u64::from(slot);
        m.write_obj(kind, At(header)).unwrap();
        m.write_obj(block * 8, At(header + 8)).unwrap();
        m.write_obj(0xffu8, At(status)).unwrap();
        let bytes = match kind {
            WRITE => pattern(block, turn),
            _ => [0x55; BLOCK as usize],
        };
        m.write_slice(&bytes, Self::data(ring, slot)).unwrap();
        let first = slot * 3;
        let next = [
            if kind == FLUSH { first + 2 } else { first + 1 },
            first + 2,
            0,
        ];
        let data = (
            Self::data(ring, slot).0,
            BLOCK as u32,
            if kind == READ { 3 } else { 1 },
        );
        for (index, (at, len, flags)) in [(header, 16, 1u16), data, (status, 1, 2)]
            .into_iter()
            .enumerate()
        {
            let descriptor = base + 16 * (u64::from(first) + index as u64);
            m.write_obj(at, At(descriptor)).unwrap();
            m.write_obj(len, At(descriptor + 8)).unwrap();
            m.write_obj(flags, At(descriptor + 12)).unwrap();
            m.write_obj(next[index], At(descriptor + 14)).unwrap();
        }
        let asked = Self::asked(ring, slot);
        self.put(asked + 8, block);
        self.put(asked + 16, turn);
        let handed = self.get(base + HANDED);
        self.put(asked + 24, handed);
        self.put(asked, u64::from(kind) + 1);
        let place = handed % u64::from(SIZE);
        m.write_obj(first, At(base + AVAIL + 4 + 2 * place))
            .unwrap();
        self.put(base + HANDED, handed + 1);
        self.offer(ring);
    }

    /// Says what was handed over to the disk: again after a crash, which can
    /// have come between the two.
    fn offer(&self, ring: u64) {
        let handed = self.get(ring * RING + HANDED) as u16;
        self.memory
            .store(handed, At(ring * RING + AVAIL + 2), Ordering::Release)
            .unwrap();
        self.kicks[ring as usize].write(1).unwrap();
    }

    /// Takes the answers of `ring` not seen yet; a read is held against what
    /// was confirmed. Answers the blocks written and those read wrong.
    fn answers(&self, ring: u64) -> (u64, u64) {
        let base = ring * RING;
        let used: u16 = self
            .memory
            .load(At(base + USED + 2), Ordering::Acquire)
            .unwrap();
        let (mut written, mut wrong) = (0, 0);
        while self.get(base + SEEN) as u16 != used {
            let seen = self.get(base + SEEN);
            let place = seen % u64::from(SIZE);
            let head: u32 = self
                .memory
                .read_obj(At(base + USED + 4 + 8 * place))
                .unwrap();
            let slot = (head / 3) as u16;
            let status: u8 = self
                .memory
                .read_obj(At(base + STATUS + u64::from(slot)))
                .unwrap();
            assert_eq!(status, 0, "ring {ring}, request {slot}");
            let asked = Self::asked(ring, slot);
            let (block, turn) = (self.get(asked + 8), self.get(asked + 16));
            match self.get(asked) as u32 {
                kind if kind == READ + 1 => {
                    let mut got = [0; BLOCK as usize];
                    self.memory
                        .read_slice(&mut got, Self::data(ring, slot))
                        .unwrap();
                    wrong += u64::from(got != pattern(block, turn));
                }
                kind if kind == WRITE + 1 => {
                    if block < BLOCKS {
                        self.put(CONFIRMED + block * 8, turn);
                    }
                    written += 1;
                }
                _ => {}
            }
            self.put(asked, 0);
            self.put(base + SEEN, seen + 1);
        }
        (written, wrong)
    }

    /// Hands a write over in every slot, each to a block of its own from
    /// `from` on; answers the block after the last.
    pub(super) fn write_in_every_slot(&self, from: u64) -> u64 {
        let slots = (0..OPEN).flat_map(|slot| (0..RINGS).map(move |ring| (ring, slot)));
        let mut block = from;
        for (ring, slot) in slots {
            self.hand(ring, slot, WRITE, block, 1);
            block += 1;
        }
        block
    }

    /// What the machine was told and has not seen yet, whatever it is: of each
    /// request its block and its status.
    pub(super) fn told(&self) -> Vec<(u64, u8)> {
        let mut told = Vec::new();
        for ring in 0..RINGS {
            let base = ring * RING;
            let used = At(base + USED + 2);
            let used: u16 = self.memory.load(used, Ordering::Acquire).unwrap();
            while self.get(base + SEEN) as u16 != used {
                let seen = self.get(base + SEEN);
                let place = At(base + USED + 4 + 8 * (seen % u64::from(SIZE)));
                let slot = (self.memory.read_obj::<u32>(place).unwrap() / 3) as u16;
                let status = At(base + STATUS + u64::from(slot));
                let asked = Self::asked(ring, slot);
                let block = self.get(asked + 8);
                told.push((block, self.memory.read_obj(status).unwrap()));
                self.put(asked, 0);
                self.put(base + SEEN, seen + 1);
            }
        }
        told
    }

    /// One request, answered: how long it took, and whether what a read
    /// brought is not `turn`'s.
    pub(super) fn one(&self, kind: u32, block: u64, turn: u64) -> (Duration, bool) {
        let start = Instant::now();
        self.hand(0, 0, kind, block, turn);
        let seen = self.get(SEEN);
        let mut wrong = 0;
        while self.get(SEEN) == seen {
            assert!(
                start.elapsed() < PATIENCE,
                "request {kind} at {block} has no answer"
            );
            std::hint::spin_loop();
            wrong += self.answers(0).1;
        }
        (start.elapsed(), wrong > 0)
    }

    fn open(&self, ring: u64) -> impl Iterator<Item = (u16, u64)> {
        (0..OPEN)
            .map(move |slot| (slot, Self::asked(ring, slot)))
            .filter(|(_, asked)| self.get(*asked) != 0)
            .map(|(slot, asked)| (slot, self.get(asked + 8)))
    }

    /// Writes and reads single blocks at random. Some time after `count`
    /// writes are confirmed this Linux crashes, wherever the server is then.
    fn storm(&self, count: u64) -> ! {
        let mut bytes = [0; 8];
        File::open("/dev/urandom")
            .and_then(|mut file| file.read_exact(&mut bytes))
            .unwrap();
        let mut seed = u64::from_le_bytes(bytes) | 1;
        let mut confirmed = 0;
        loop {
            let written = self.turn(&mut seed);
            if confirmed < count && confirmed + written >= count {
                let within = Duration::from_micros(seed % 3000);
                std::thread::spawn(move || {
                    std::thread::sleep(within);
                    crash();
                });
            }
            confirmed += written;
        }
    }

    /// Takes the answers that are there and hands one more request over on
    /// each ring, a write or a read of a block at random: as many at once as
    /// the rings take, but never two of one block. Answers the writes confirmed.
    pub(super) fn turn(&self, seed: &mut u64) -> u64 {
        let mut confirmed = 0;
        for ring in 0..RINGS {
            let (written, wrong) = self.answers(ring);
            assert_eq!(wrong, 0, "a read brought what was never confirmed");
            confirmed += written;
            let Some(slot) = (0..OPEN).find(|slot| self.get(Self::asked(ring, *slot)) == 0) else {
                continue;
            };
            *seed ^= *seed << 13;
            *seed ^= *seed >> 7;
            *seed ^= *seed << 17;
            let block = *seed % BLOCKS;
            if (0..RINGS).any(|ring| self.open(ring).any(|(_, open)| open == block)) {
                continue;
            }
            let last = self.get(CONFIRMED + block * 8);
            match *seed >> 63 {
                0 if last > 0 => self.hand(ring, slot, READ, block, last),
                _ => self.hand(ring, slot, WRITE, block, last + 1),
            }
        }
        confirmed
    }

    pub(super) fn all_open(&self) -> usize {
        (0..RINGS).map(|ring| self.open(ring).count()).sum()
    }

    /// Whether the server has let go of the disk's connection.
    pub(super) fn is_cut_off(&self) -> bool {
        let mut fd = libc::pollfd {
            fd: self.front.as_raw_fd(),
            events: libc::POLLRDHUP,
            revents: 0,
        };
        // SAFETY: it is given one descriptor's record and does not wait.
        unsafe { libc::poll(&raw mut fd, 1, 0) == 1 }
    }

    /// The machine on another connection, with the memory it has.
    pub(super) fn on(self, front: Frontend) -> Self {
        Self::of(self.file, front)
    }

    /// Goes on after a crash until every open request is answered, and reads
    /// every confirmed block. Answers how many requests have no answer or one
    /// too many, and the blocks lost.
    pub(super) fn settle(&self) -> (usize, i64, u64) {
        for ring in 0..RINGS {
            let handed = self.get(ring * RING + HANDED);
            for (slot, _) in self.open(ring).collect::<Vec<_>>() {
                // The crash came before this one was handed over.
                if self.get(Self::asked(ring, slot) + 24) >= handed {
                    self.put(Self::asked(ring, slot), 0);
                }
            }
        }
        let before = self.all_open();
        let start = Instant::now();
        let mut wrong = 0;
        for ring in 0..RINGS {
            self.offer(ring);
        }
        while self.all_open() > 0 && start.elapsed() < PATIENCE {
            wrong += (0..RINGS).map(|ring| self.answers(ring).1).sum::<u64>();
        }
        // One more answer than was asked for is a request done twice.
        std::thread::sleep(Duration::from_millis(200));
        wrong += (0..RINGS).map(|ring| self.answers(ring).1).sum::<u64>();
        let more: i64 = (0..RINGS)
            .map(|ring| self.get(ring * RING + SEEN) as i64 - self.get(ring * RING + HANDED) as i64)
            .sum();
        let left = self.all_open();
        let twice = more + left as i64;
        println!("SETTLE open={before} unanswered={left} twice={twice}");
        if left > 0 || twice > 0 {
            return (left, twice, wrong);
        }
        let (mut blocks, mut lost) = (0, wrong);
        for block in 0..BLOCKS {
            let turn = self.get(CONFIRMED + block * 8);
            if turn > 0 {
                blocks += 1;
                lost += u64::from(self.one(READ, block, turn).1);
            }
        }
        println!("CHECK blocks={blocks} lost={lost}");
        (left, twice, lost)
    }
}

fn pattern(block: u64, turn: u64) -> [u8; BLOCK as usize] {
    let mut bytes = [0xa5; BLOCK as usize];
    bytes[..8].copy_from_slice(&block.to_le_bytes());
    bytes[4088..].copy_from_slice(&turn.to_le_bytes());
    bytes
}

/// The Linux before this one, when it left what this one goes on with.
fn crashed(root: &Path) -> Option<String> {
    let now = fs::read_to_string("/proc/sys/kernel/random/boot_id").unwrap();
    let path = root.join("boot");
    let before = fs::read_to_string(&path)
        .ok()
        .filter(|before| *before != now);
    fs::write(&path, now).unwrap();
    File::open(&path).unwrap().sync_all().unwrap();
    File::open(root).unwrap().sync_all().unwrap();
    before
}

/// The storage server on `root`, with leave to use what the crash of the
/// Linux before this one left if there was one.
async fn serve(root: &Path, crashed: Option<&str>) -> Result<Server, virtax_storage::Error> {
    let local = root.join("local");
    if !local.exists() {
        fs::create_dir(&local).unwrap();
        fs::write(
            local.join("store"),
            "id = \"round-store\"\nfresh = false\n[behind]\n",
        )
        .unwrap();
        for path in [&local.join("store"), &local, root] {
            File::open(path).unwrap().sync_all().unwrap();
        }
    }
    let directory = tempfile::tempdir().unwrap();
    let config = directory.path().join("storage.toml");
    let text = format!(
        "node = \"worker-test\"\nlocal = {local:?}\nqueues = {RINGS}\npush_before_stop_seconds = 1\n[pools.scratch]\nfile = {:?}\nsize = {POOL}\n",
        root.join("pool")
    );
    fs::write(&config, text).unwrap();
    let sockets = Sockets {
        blocks: directory.path().join("blocks.sock"),
        link: directory.path().join("link.sock"),
    };
    if let Some(crashed) = crashed {
        fs::write(virtax_storage::raised_file(&sockets.link), crashed).unwrap();
    }
    if std::env::var_os("ROUND_UNPROTECTED").is_some() {
        let now = fs::read("/proc/sys/kernel/random/boot_id").unwrap();
        fs::write(virtax_storage::unprotected_file(&sockets.link), now).unwrap();
    }
    let config = Config::load(&config).unwrap();
    let (stop, module) = (CancellationToken::new(), FakeModule::default());
    let served = tokio::spawn({
        let (stop, module) = (stop.clone(), Arc::new(module.clone()));
        async move { virtax_storage::serve(config, module, &sockets, stop).await }
    });
    let mut server = Server {
        directory,
        stop,
        served,
        module,
    };
    let start = Instant::now();
    // The file of a socket is there a moment before anything listens at it.
    let listens = |socket: PathBuf| UnixStream::connect(socket).is_ok();
    while !listens(server.blocks()) || !listens(server.link()) {
        if server.served.is_finished() {
            let ended = (&mut server.served).await.unwrap();
            return Err(ended.expect_err("it ended by itself"));
        }
        assert!(start.elapsed() < PATIENCE);
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
    Ok(server)
}

/// The cluster the worker stands for: the disk's size, its layers from the
/// oldest to the live one, and the layer each place of the pool went to. All is
/// written down before it is answered.
pub(super) struct Cluster {
    path: PathBuf,
    size: u64,
    chain: Vec<String>,
    /// With whether the layer is whole there.
    places: Vec<(String, bool)>,
    /// The server that has the disk.
    pub(super) open: String,
    pub(super) heard: Vec<told::Told>,
}

impl Cluster {
    fn of(root: &Path) -> Self {
        let path = root.join("cluster");
        let mut cluster = Self {
            path,
            size: GIB,
            chain: vec![format!("{NAME}-live")],
            places: Vec::new(),
            open: "worker-test".to_owned(),
            heard: Vec::new(),
        };
        let kept = fs::read_to_string(&cluster.path).unwrap_or_default();
        for line in kept.lines() {
            let words: Vec<&str> = line.split(' ').collect();
            match words[0] {
                "size" => cluster.size = words[1].parse().unwrap(),
                "open" => cluster.open = words[1].to_owned(),
                "chain" => cluster.chain = words[1..].iter().map(ToString::to_string).collect(),
                _ => cluster
                    .places
                    .push((words[1].to_owned(), words[0] == "whole")),
            }
        }
        cluster
    }

    fn keep(&self) {
        let mut kept = format!(
            "size {}\nopen {}\nchain {}\n",
            self.size,
            self.open,
            self.chain.join(" ")
        );
        for (layer, whole) in &self.places {
            kept += &format!("{} {layer}\n", if *whole { "whole" } else { "held" });
        }
        let aside = self.path.with_extension("next");
        fs::write(&aside, kept).unwrap();
        File::open(&aside).unwrap().sync_all().unwrap();
        fs::rename(&aside, &self.path).unwrap();
        let folder = File::open(self.path.parent().unwrap()).unwrap();
        folder.sync_all().unwrap();
    }

    fn segment(&self, index: usize) -> Segment {
        let (name, whole) = &self.places[index];
        let layer = Some(disk(name));
        Segment {
            on: "scratch".to_owned(),
            at: index as u64 * virtax_storage::engine::SEGMENT,
            r#use: Some(match whole {
                true => segment::Use::Sealed(virtax_storage::Sealed { layer }),
                false => segment::Use::Held(virtax_storage::Held {
                    by: "worker-test".to_owned(),
                    layer,
                }),
            }),
        }
    }

    fn answer(&mut self, ask: asked::Ask) -> answered::To {
        match ask {
            asked::Ask::Volume(AskVolume { volume }) => {
                assert_eq!(volume, NAME);
                let last = self.chain.len() - 1;
                let chain = self.chain.iter().enumerate().map(|(at, layer)| Layer {
                    layer: layer.clone(),
                    is: match at == last {
                        true => layer::Is::Live.into(),
                        false => layer::Is::Frozen.into(),
                    },
                });
                answered::To::Volume(VolumeAnswer {
                    volume: Some(Volume {
                        name: volume,
                        size: self.size,
                        chain: chain.collect(),
                        open: Some(self.open.clone()),
                        left: None,
                    }),
                    segments: (0..self.places.len()).map(|at| self.segment(at)).collect(),
                })
            }
            asked::Ask::Segment(virtax_storage::AskSegment {
                layer: Some(layer), ..
            }) => {
                let Some(any_layer::Kind::Disk(name)) = layer.kind else {
                    panic!("only disks are written here");
                };
                self.places.push((name, false));
                self.keep();
                answered::To::Segment(SegmentAnswer {
                    segment: Some(self.segment(self.places.len() - 1)),
                })
            }
            other => FakeCluster::default().answer(other, 0),
        }
    }

    fn heard(&mut self, told: told::Told) {
        self.heard.push(told.clone());
        match told {
            told::Told::Frozen(virtax_storage::TellFrozen { live, .. }) => {
                if !self.chain.contains(&live) {
                    self.chain.push(live);
                }
            }
            told::Told::Whole(virtax_storage::TellWhole {
                layer:
                    Some(AnyLayer {
                        kind: Some(any_layer::Kind::Disk(name)),
                    }),
                ..
            }) => {
                for (layer, whole) in &mut self.places {
                    *whole |= *layer == name;
                }
            }
            _ => return,
        }
        self.keep();
    }
}

/// A worker, as long as it has the link.
pub(super) struct AtWork {
    pub(super) cluster: Arc<Mutex<Cluster>>,
    orders: UnboundedSender<TalkRequest>,
}

impl AtWork {
    pub(super) async fn at(server: &Server, root: &Path) -> Self {
        let mut worker = server.talk().await;
        let orders = worker.send.clone();
        let cluster = Arc::new(Mutex::new(Cluster::of(root)));
        let at_work = Self {
            cluster: cluster.clone(),
            orders,
        };
        tokio::spawn(async move {
            while let Ok(Some(message)) = worker.said.message().await {
                match message.said {
                    Some(talk_answer::Said::Asked(Asked {
                        question,
                        ask: Some(ask),
                    })) => {
                        let answer = cluster.lock().unwrap().answer(ask);
                        worker.answer(question, answer);
                    }
                    Some(talk_answer::Said::Told(virtax_storage::Told { told: Some(told) })) => {
                        cluster.lock().unwrap().heard(told);
                    }
                    _ => {}
                }
            }
        });
        at_work
    }

    pub(super) fn order(&self, order: ordered::Order) {
        self.orders
            .send(TalkRequest {
                from_worker: Some(talk_request::FromWorker::Ordered(Ordered {
                    trace: None,
                    order: Some(order),
                })),
            })
            .unwrap();
    }

    pub(super) async fn until(&self, what: impl Fn(&Cluster) -> bool) {
        let start = Instant::now();
        while !what(&self.cluster.lock().unwrap()) {
            assert!(start.elapsed() < PATIENCE, "the worker heard nothing");
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    }
}

/// Copies a store without its checkpoints and how far it was pushed, so that
/// all of it is on the drive except its logs, which the page cache alone has.
fn copy_unsynced(from: &Path, to: &Path) {
    fs::create_dir(to).unwrap();
    for entry in fs::read_dir(from).unwrap() {
        let path = entry.unwrap().path();
        let name = path.file_name().unwrap();
        if name == "pushed" || name.as_encoded_bytes().starts_with(b"checkpoint-") {
            continue;
        }
        let copy = to.join(name);
        match path.is_dir() {
            true => copy_unsynced(&path, &copy),
            false => {
                fs::copy(&path, &copy).unwrap();
                if fs::metadata(&copy).unwrap().len() < 1 << 20 {
                    File::open(&copy).unwrap().sync_all().unwrap();
                }
            }
        }
    }
    File::open(to).unwrap().sync_all().unwrap();
}

/// Attaches the disk; answers why not, and whether that word is final.
pub(super) async fn attach(server: &Server) -> Result<(), (bool, String)> {
    let attaching = AttachRequest {
        volume: NAME.into(),
        r#as: "data".into(),
    };
    let attached = tokio::time::timeout(PATIENCE, server.storage().attach(attaching)).await;
    let Err(refused) = attached.expect("the disk waits for a worker") else {
        return Ok(());
    };
    let details = String::from_utf8_lossy(refused.details());
    Err((
        details.contains("virtax.storage.NotServed"),
        format!("{:?}: {}", refused.code(), refused.message()),
    ))
}

fn empty_pool(root: &Path) {
    let pool = File::options().write(true).open(root.join("pool")).unwrap();
    pool.set_len(0).unwrap();
    pool.set_len(POOL).unwrap();
    pool.sync_all().unwrap();
}

/// Zeroes the last `blocks` that are written of the newest log in `layers`.
fn cut_log(layers: &Path, blocks: usize) {
    let mut logs = Vec::new();
    for layer in fs::read_dir(layers).unwrap() {
        for file in layer.unwrap().path().read_dir().into_iter().flatten() {
            let path = file.unwrap().path();
            let ordinal = path.file_name().unwrap().to_str().unwrap().parse::<u64>();
            logs.extend(ordinal.ok().map(|ordinal| (ordinal, path)));
        }
    }
    logs.sort();
    // The newest file can be one that was made ahead and holds nothing yet.
    let (path, end) = logs
        .into_iter()
        .rev()
        .find_map(|(_, path)| {
            let log = fs::read(&path).unwrap();
            let last = log.iter().rposition(|byte| *byte != 0)?;
            Some((path, last / BLOCK as usize + 1))
        })
        .expect("a log");
    assert!(end > blocks + 1);
    let from = (end - blocks) as u64 * BLOCK;
    let file = File::options().write(true).open(&path).unwrap();
    std::os::unix::fs::FileExt::write_all_at(&file, &vec![0; blocks * BLOCK as usize], from)
        .unwrap();
    file.sync_all().unwrap();
    println!("CUT {} at {from}", path.display());
}

/// Says that a crash is coming, and waits until all that was said is out: a
/// panic takes what the console still holds with it.
fn announce(what: &str) {
    println!("planting a panic of this Linux {what}");
    // SAFETY: it only waits for the standard output's terminal.
    unsafe { libc::tcdrain(1) };
}

/// Crashes this Linux, if it is one that disk.sh started to be crashed.
fn crash() -> ! {
    let line = fs::read_to_string("/proc/cmdline").unwrap();
    assert!(
        line.split_whitespace()
            .any(|word| word == "disk_round_guest")
    );
    fs::write("/proc/sysrq-trigger", "c").unwrap();
    panic!("this Linux did not crash");
}

/// What the storage server warns of, for whoever reads why a round went wrong.
struct Warnings;

impl tracing::Subscriber for Warnings {
    fn enabled(&self, about: &tracing::Metadata<'_>) -> bool {
        *about.level() <= tracing::Level::WARN
    }
    fn new_span(&self, _: &tracing::span::Attributes<'_>) -> tracing::span::Id {
        tracing::span::Id::from_u64(1)
    }
    fn record(&self, _: &tracing::span::Id, _: &tracing::span::Record<'_>) {}
    fn record_follows_from(&self, _: &tracing::span::Id, _: &tracing::span::Id) {}
    fn event(&self, event: &tracing::Event<'_>) {
        let mut said = String::new();
        event.record(
            &mut |field: &tracing::field::Field, value: &dyn std::fmt::Debug| {
                said += &format!(" {field}={value:?}");
            },
        );
        println!("WARNED{said}");
    }
    fn enter(&self, _: &tracing::span::Id) {}
    fn exit(&self, _: &tracing::span::Id) {}
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
#[ignore = "run by disk.sh on a fresh scratch drive"]
async fn disk_round() {
    tracing::subscriber::set_global_default(Warnings).unwrap();
    // Without a folder that outlives this Linux, one for this life alone.
    let own = tempfile::tempdir().unwrap();
    let root = std::env::var_os("ROUND_ROOT").map_or(own.path().to_owned(), PathBuf::from);
    let kept = std::env::var_os("VIRTAX_KEEP_STORAGE").map(PathBuf::from);
    let kept = kept.map(|root| virtax_storage::kept_disk(&root, NAME).join("inflight"));
    let mut crashed = crashed(&root).filter(|_| kept.is_some());
    let mut server = None;
    let mut worker: Option<AtWork> = None;
    let mut machine: Option<Machine> = None;
    let life = std::env::var("ROUND_LIFE").unwrap();
    for step in life.split(',') {
        let mut words = step.split(':');
        let name = words.next().unwrap();
        let mut number = || -> u64 { words.next().unwrap().parse().unwrap() };
        match name {
            "server" => match serve(&root, crashed.as_deref()).await {
                Ok(started) => server = Some(started),
                Err(why) => {
                    println!("NOT STARTED {why}");
                    break;
                }
            },
            "short-log" => {
                cut_log(&root.join("local/layers"), 16);
                empty_pool(&root);
            }
            "no-log" => {
                fs::rename(root.join("local/layers"), root.join("layers")).unwrap();
                empty_pool(&root);
            }
            // No second Linux was loaded in the one before this: its power
            // was cut, or its crash ended in a plain start.
            "power" | "plain-start" => crashed = None,
            "short-pool" => {
                let pool = File::options().write(true).open(root.join("pool")).unwrap();
                pool.set_len(POOL / 2).unwrap();
            }
            "no-pool" => fs::rename(root.join("pool"), root.join("gone")).unwrap(),
            "other-pool" => {
                fs::rename(root.join("pool"), root.join("gone")).unwrap();
                let pool = File::create(root.join("pool")).unwrap();
                pool.set_len(POOL).unwrap();
            }
            "worker" => worker = Some(AtWork::at(server.as_ref().unwrap(), &root).await),
            // With new memory, as of a machine started again, or with the
            // memory the crash left.
            "attach" | "attach-again" => {
                let server = server.as_ref().unwrap();
                if let Err((refusal, why)) = attach(server).await {
                    let said = if refusal { "REFUSED" } else { "NOT SERVED" };
                    println!("{said} {why}");
                    break;
                }
                let socket = virtax_storage::vhost_socket(&server.blocks(), &NAME.into());
                let mut front = front(&socket);
                if crashed.is_some() {
                    table(&mut front, kept.as_deref());
                }
                let file = match std::env::var_os("ROUND_MEMORY") {
                    Some(path) => File::options()
                        .read(true)
                        .write(true)
                        .create(true)
                        .truncate(false)
                        .open(path)
                        .unwrap(),
                    None => tempfile::tempfile().unwrap(),
                };
                if name == "attach" {
                    table(&mut front, None);
                    let zeroes = vec![0; MEMORY as usize];
                    std::os::unix::fs::FileExt::write_all_at(&file, &zeroes, 0).unwrap();
                    file.sync_all().unwrap();
                }
                machine = Some(Machine::of(file, front));
            }
            "grow" => {
                let size = number() << 30;
                let worker = worker.as_ref().unwrap();
                worker.cluster.lock().unwrap().size = size;
                worker.cluster.lock().unwrap().keep();
                worker.order(ordered::Order::Grow(virtax_storage::OrderGrow {
                    volume: NAME.into(),
                    size,
                }));
                until_size(machine.as_mut().unwrap(), size).await;
            }
            // The layer the writes went to is whole in the pool, or not yet.
            "freeze" | "freeze-only" => {
                let worker = worker.as_ref().unwrap();
                let before = worker.cluster.lock().unwrap().chain.clone();
                let (old, live) = (before.last().unwrap(), format!("{NAME}-{}", before.len()));
                worker.order(ordered::Order::Freeze(virtax_storage::OrderFreeze {
                    volume: NAME.into(),
                    live: live.clone(),
                    if_written: false,
                }));
                worker.until(|cluster| cluster.chain.contains(&live)).await;
                if name == "freeze" {
                    let whole = |cluster: &Cluster| {
                        let mut places = cluster.places.iter().filter(|(layer, _)| layer == old);
                        places.next().is_some_and(|(_, whole)| *whole)
                    };
                    worker.until(whole).await;
                }
            }
            // While this Linux was down another server got the disk.
            "elsewhere" => {
                let mut cluster = Cluster::of(&root);
                cluster.open = "w2".to_owned();
                cluster.keep();
            }
            // The worker's word on it has come.
            "cut-off" => {
                let start = Instant::now();
                loop {
                    if let Err((true, why)) = attach(server.as_ref().unwrap()).await {
                        println!("CUT OFF {why}");
                        break;
                    }
                    assert!(start.elapsed() < PATIENCE, "the disk is still served");
                    tokio::time::sleep(Duration::from_millis(5)).await;
                }
            }
            "size" => {
                let machine = machine.as_mut().unwrap();
                until_size(machine, number() << 30).await;
            }
            "write" => {
                let (from, to, turn) = (number(), number(), number());
                let machine = machine.as_ref().unwrap();
                for block in from..to {
                    machine.one(WRITE, block, turn);
                    machine.one(FLUSH, 0, 0);
                }
                println!("FLUSHED blocks={}", to - from);
            }
            "check" => {
                let (from, to, turn) = (number(), number(), number());
                let machine = machine.as_ref().unwrap();
                let lost = (from..to)
                    .filter(|block| machine.one(READ, *block, turn).1)
                    .count();
                println!("CHECK blocks={} lost={lost}", to - from);
            }
            // The crash comes with requests on their way.
            "storm" => {
                let count = number();
                announce(&format!("after {count} confirmed writes"));
                machine.as_ref().unwrap().storm(count);
            }
            "settle" => {
                machine.as_ref().unwrap().settle();
            }
            // The control: only the used index says what was open.
            "forget-open" => {
                let mut bytes = fs::read(kept.as_ref().unwrap()).unwrap();
                let ring = bytes.len() / RINGS as usize;
                let mut open = 0;
                for (at, byte) in bytes.iter_mut().enumerate() {
                    if at % ring >= 16 && (at % ring).is_multiple_of(16) {
                        open += u32::from(*byte);
                        *byte = 0;
                    }
                }
                fs::write(kept.as_ref().unwrap(), bytes).unwrap();
                println!("FORGOTTEN open={open}");
            }
            // The store as a server left it that was killed, had written nothing
            // through and had reached no checkpoint and no pool.
            "unsynced" => {
                let (local, copy) = (root.join("local"), root.join("copy"));
                drop(machine.take());
                copy_unsynced(&local, &copy);
                server.take().unwrap().stop().await;
                fs::rename(&local, root.join("synced")).unwrap();
                fs::rename(&copy, &local).unwrap();
                empty_pool(&root);
                File::open(&root).unwrap().sync_all().unwrap();
            }
            // Numbered writes, each flushed, until the power is cut.
            "pace" => {
                let pause = Duration::from_micros(number());
                let machine = machine.as_ref().unwrap();
                println!("PACED");
                let mut said = Instant::now();
                for block in 0..GIB / BLOCK {
                    machine.one(WRITE, block, 1);
                    machine.one(FLUSH, 0, 0);
                    if said.elapsed() > Duration::from_millis(50) {
                        // The end of a line can be missing after a cut.
                        println!("CONFIRMED {}.", block + 1);
                        said = Instant::now();
                    }
                    std::thread::sleep(pause);
                }
                panic!("the disk is full, and the power is still on");
            }
            "latency" => latency(machine.as_ref().unwrap(), number()),
            "panic" => {
                announce("now");
                crash();
            }
            other => panic!("no step {other}"),
        }
        println!("DID {step}");
    }
    drop(machine);
    println!("LIFE ended");
}

async fn until_size(machine: &mut Machine, size: u64) {
    let start = Instant::now();
    loop {
        let (_, bytes) = machine
            .front
            .get_config(0, 8, VhostUserConfigFlags::WRITABLE, &[0; 8])
            .unwrap();
        if u64::from_le_bytes(bytes.try_into().unwrap()) * 512 == size {
            return;
        }
        assert!(start.elapsed() < PATIENCE, "the disk is not {size} bytes");
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
}

fn latency(machine: &Machine, count: u64) {
    let mut times: Vec<u128> = (0..count)
        .map(|block| machine.one(WRITE, block, 1).0.as_nanos())
        .collect();
    if let Some(raw) = std::env::var_os("ROUND_TIMES") {
        let lines: String = times.iter().map(|time| format!("{time}\n")).collect();
        fs::write(raw, lines).unwrap();
    }
    times.sort_unstable();
    println!(
        "WRITE_NS n={count} median={} p99={} worst={}",
        times[(times.len() - 1) / 2],
        times[(99 * times.len()).div_ceil(100) - 1],
        times[times.len() - 1]
    );
}
