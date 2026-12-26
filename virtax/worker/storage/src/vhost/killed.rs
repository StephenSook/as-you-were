//! The server is killed at any moment, again and again, and the machine must
//! not notice: whatever it reads, and what is on its disk in the end, could
//! have come from a server that was never killed.
use super::*;
use crate::vhost::{Device, Owed, Table, ending, inflight};
use std::ops::Range;
use std::os::unix::fs::FileExt as _;
use std::os::unix::process::ExitStatusExt as _;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::time::Instant;
use vhost::vhost_user::VhostUserBackendReqHandlerMut as _;
use vhost::vhost_user::message::{
    VhostUserInflight, VhostUserMemoryRegion, VhostUserVringAddrFlags,
};

/// `<first seed>,<how many>` for a longer run, which goes on after a seed that
/// fails and counts them. A seed gives the requests, the waits and the kills,
/// but not which thread goes first: the same seed can end in another way.
const SEEDS: &str = "VIRTAX_TEST_KILLED";
const SERVER: &str = "VIRTAX_TEST_KILLED_SERVER";
const SECTORS: usize = 24;
const SECTOR: usize = 512;
const REQUESTS: usize = 120;
const DESCRIPTORS: u16 = 64;
/// Three descriptors each, and memory for 16 sectors.
const SLOTS: usize = DESCRIPTORS as usize / 3;
const SLOT: u64 = 0x2400;
const APART: u64 = 0x10000;
const IN: u32 = 0;
const DISCARD: u32 = 11;
const PATIENCE: Duration = Duration::from_secs(10);

struct Random(u64);

impl Random {
    /// SplitMix64.
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut x = self.0;
        x = (x ^ (x >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        x = (x ^ (x >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        x ^ (x >> 31)
    }

    fn below(&mut self, end: usize) -> usize {
        (self.next() % end as u64) as usize
    }

    fn micros(&mut self, end: usize) -> Duration {
        Duration::from_micros(self.below(end) as u64)
    }
}

fn die() {
    // SAFETY: kill sends a signal to this process and touches no memory.
    unsafe { libc::kill(libc::getpid(), libc::SIGKILL) };
}

/// Where the server is killed.
#[derive(Clone, Copy)]
enum Cut {
    Never,
    /// Between the two halves of its nth write.
    Half(u32),
    At(ending::Point, u32),
    /// So long after its first ring begins to come back.
    After(Duration),
}

impl Cut {
    fn random(random: &mut Random) -> Self {
        let nth = 1 + random.below(8) as u32;
        match random.below(6) {
            0 => Self::Half(nth),
            1 => Self::At(ending::Point::Written, nth),
            2 => Self::At(ending::Point::Answered, nth),
            _ => {
                let end = 1 + random.below(20_000);
                Self::After(random.micros(end))
            }
        }
    }

    fn words(self) -> String {
        match self {
            Self::Never => "never,0".into(),
            Self::Half(nth) => format!("half,{nth}"),
            Self::At(ending::Point::Written, nth) => format!("written,{nth}"),
            Self::At(ending::Point::Answered, nth) => format!("answered,{nth}"),
            Self::After(time) => format!("after,{}", time.as_micros()),
        }
    }

    fn read(word: &str, number: u32) -> Self {
        match word {
            "half" => Self::Half(number),
            "written" => Self::At(ending::Point::Written, number),
            "answered" => Self::At(ending::Point::Answered, number),
            "after" => Self::After(Duration::from_micros(number.into())),
            _ => Self::Never,
        }
    }
}

/// A plain file. It takes each request in two halves with a wait between, so
/// that a kill can cut it, and two at the same place would mix.
struct Plain {
    file: File,
    /// Whether a half ends where a sector does, as on a real disk. If not, it
    /// ends within one, and a request that comes too early sees that.
    whole: bool,
    random: Mutex<Random>,
    /// The write that is cut; 0 for none.
    cut: AtomicUsize,
}

impl Plain {
    fn half(&self, len: usize) -> usize {
        match self.whole {
            true => (len / 2).next_multiple_of(SECTOR),
            false => len / 2 / SECTOR * SECTOR + SECTOR / 2,
        }
    }

    fn wait(&self) {
        let time = self.random.lock().unwrap().micros(700);
        std::thread::sleep(time);
    }
}

impl Block for Plain {
    type Error = std::io::Error;

    fn size(&self) -> u64 {
        (SECTORS * SECTOR) as u64
    }

    fn read(&self, at: u64, data: &mut [u8]) -> std::io::Result<()> {
        let (first, last) = data.split_at_mut(self.half(data.len()));
        self.file.read_exact_at(first, at)?;
        self.wait();
        self.file.read_exact_at(last, at + first.len() as u64)
    }

    fn write(&self, at: u64, data: &[u8]) -> std::io::Result<()> {
        let (first, last) = data.split_at(self.half(data.len()));
        self.file.write_all_at(first, at)?;
        if self.cut.fetch_sub(1, Ordering::SeqCst) == 1 {
            die();
        }
        self.wait();
        self.file.write_all_at(last, at + first.len() as u64)
    }

    fn write_zeroes(&self, at: u64, len: u64) -> std::io::Result<()> {
        self.write(at, &vec![0; len as usize])
    }

    fn discard(&self, at: u64, len: u64) -> std::io::Result<()> {
        self.write_zeroes(at, len)
    }

    fn flush(&self) -> std::io::Result<()> {
        self.file.sync_data()
    }
}

#[test]
#[ignore = "run by another test as a process of its own"]
fn server_that_is_killed() {
    let Ok(words) = std::env::var(SERVER) else {
        return;
    };
    let words: Vec<_> = words.split(',').collect();
    let [seed, rings, whole, cut, number] = words[..] else {
        panic!("{words:?}");
    };
    let mut random = Random(seed.parse().unwrap());
    let rings: u16 = rings.parse().unwrap();
    let cut = Cut::read(cut, number.parse().unwrap());
    let open = |name| File::options().read(true).write(true).open(name).unwrap();
    let half = match cut {
        Cut::Half(nth) => nth as usize,
        _ => 0,
    };
    if let Cut::At(point, nth) = cut {
        ending::kill_at(point, nth);
    }
    let disk = Plain {
        file: open("disk"),
        whole: whole.parse().unwrap(),
        random: Mutex::new(Random(random.next())),
        cut: AtomicUsize::new(half),
    };
    let table = Table {
        dir: ".".into(),
        owed: Arc::new(Mutex::new(Owed::Open)),
    };
    let mut device = Device::new(
        Arc::new(disk),
        [0; 20],
        rings,
        watcher().gate("killed".into(), || 0),
        Arc::default(),
        "killed".into(),
        Some(table),
    )
    .unwrap();
    let file = open("inflight");
    let bytes = file.metadata().unwrap().len();
    let given = VhostUserInflight::new(bytes, 0, rings, DESCRIPTORS);
    device.set_inflight_fd(&given, file).unwrap();
    let whole = VhostUserMemoryRegion::new(0, MEMORY as u64, 0, 0);
    device
        .set_mem_table(&[whole], vec![open("memory")], None)
        .unwrap();

    let kicks: Vec<_> = (0..rings).map(|_| EventFd::new(0).unwrap()).collect();
    if let Cut::After(time) = cut {
        std::thread::spawn(move || {
            std::thread::sleep(time);
            die();
        });
    }
    let mut order: Vec<_> = (0..u32::from(rings)).collect();
    while !order.is_empty() {
        let ring = order.swap_remove(random.below(order.len()));
        // Long enough at times for the others to do a chain of new requests.
        let end = [1, 300, 5000, 20_000][random.below(4)];
        std::thread::sleep(random.micros(end));
        let at = u64::from(ring) * APART;
        let flags = VhostUserVringAddrFlags::empty();
        device.set_vring_num(ring, DESCRIPTORS.into()).unwrap();
        device
            .set_vring_addr(ring, flags, at + TABLE, at + USED, at + AVAILABLE, 0)
            .unwrap();
        let kick = &kicks[ring as usize];
        // SAFETY: the descriptor is a duplicate nothing else owns.
        let given = unsafe { File::from_raw_fd(libc::dup(kick.as_raw_fd())) };
        device.set_vring_kick(ring as u8, Some(given)).unwrap();
        device.set_vring_enable(ring, true).unwrap();
    }
    for ring in std::io::stdin().lock().bytes() {
        kicks[usize::from(ring.unwrap())].write(1).unwrap();
    }
    device.halt_all();
    let region = device.inflight.as_ref().unwrap();
    assert_eq!(region.left_open().next(), None, "nothing is open any more");
}

struct Server(Child);

impl Server {
    fn start(kept: &Path, words: String) -> Self {
        let child = Command::new(std::env::current_exe().expect("the test knows itself"))
            .args([
                "--exact",
                "vhost::tests::killed::server_that_is_killed",
                "--ignored",
                "--quiet",
                "--test-threads",
                "1",
            ])
            .env(SERVER, words)
            .current_dir(kept)
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .spawn()
            .unwrap();
        Self(child)
    }

    fn kick(&mut self, ring: usize) {
        // One that is dead does not hear it: the next looks into each ring.
        let _ = std::io::Write::write(self.0.stdin.as_mut().unwrap(), &[ring as u8]);
    }
}

impl Drop for Server {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

/// `began` and `answered` are read from one clock that goes on by one at each
/// request that is handed over and at each answer that is seen.
#[derive(Clone)]
struct Request {
    id: usize,
    kind: u32,
    ring: usize,
    slot: usize,
    sectors: Range<usize>,
    began: u64,
    answered: u64,
    read: Vec<u8>,
}

impl std::fmt::Display for Request {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let what = match (self.id, self.kind) {
            (0, _) => "what was there before",
            (_, OUT) => "write",
            (_, IN) if self.began == u64::MAX => "the disk in the end",
            (_, IN) => "read",
            (_, DISCARD) => "discard",
            _ => "flush",
        };
        let Self { id, ring, slot, .. } = self;
        let Range { start, end } = self.sectors;
        write!(
            f,
            "  {}..{}: {what} {id} of sectors {start}..{end}, ring {ring}, head {}",
            self.began,
            self.answered,
            slot * 3
        )
    }
}

/// The bytes that write `id` puts into `sector`: never all zero, and no other
/// write's.
fn bytes_of(id: usize, sector: usize) -> [u8; SECTOR] {
    let mut bytes = [0xa5; SECTOR];
    for (at, part) in bytes.as_chunks_mut::<8>().0.iter_mut().enumerate() {
        part[..4].copy_from_slice(&(id as u32).to_le_bytes());
        part[4..6].copy_from_slice(&[sector as u8, at as u8]);
    }
    bytes
}

/// What the machine will ask for. No sector is discarded twice, so that zeroes
/// say which discard they are of.
fn requests(random: &mut Random, rings: usize) -> Vec<Request> {
    let wide = 3 + random.below(SECTORS - 2).min(random.below(SECTORS - 2));
    let first = random.below(SECTORS + 1 - wide);
    let mut requests: Vec<_> = (1..=REQUESTS)
        .map(|id| {
            let kind = match random.below(20) {
                0 => FLUSH,
                1..=8 => IN,
                _ => OUT,
            };
            let len = match kind {
                FLUSH => 0,
                _ => 1 + random.below(wide.min(16)),
            };
            let start = first + random.below(wide + 1 - len);
            Request {
                id,
                kind,
                ring: random.below(rings),
                slot: 0,
                sectors: start..start + len,
                began: 0,
                answered: 0,
                read: Vec::new(),
            }
        })
        .collect();
    for start in (0..SECTORS).step_by(8) {
        if random.below(2) == 0 {
            let one = &mut requests[random.below(REQUESTS)];
            (one.kind, one.sectors) = (DISCARD, start..start + 8);
        }
    }
    requests
}

struct Machine {
    memory: GuestMemoryMmap,
    random: Random,
    requests: Vec<Request>,
    /// How many of them are handed over.
    handed: usize,
    answered: usize,
    /// How many may be open at once.
    most: usize,
    clock: u64,
    /// For each ring: its indexes, and the slots that no open request has.
    available: Vec<u16>,
    used: Vec<u16>,
    free: Vec<Vec<usize>>,
}

impl Machine {
    fn tick(&mut self) -> u64 {
        self.clock += 1;
        self.clock
    }

    fn at(ring: usize, offset: u64) -> GuestAddress {
        GuestAddress(ring as u64 * APART + offset)
    }

    fn slot(ring: usize, slot: usize) -> u64 {
        4 * APART + (ring * SLOTS + slot) as u64 * SLOT
    }

    fn take_answers(&mut self) -> Result<(), String> {
        for ring in 0..self.used.len() {
            let used: u16 = self
                .memory
                .load(Self::at(ring, USED + 2), Ordering::Acquire)
                .unwrap();
            while self.used[ring] != used {
                let place = u64::from(self.used[ring] % DESCRIPTORS);
                let answer: [u32; 2] = self
                    .memory
                    .read_obj(Self::at(ring, USED + 4 + 8 * place))
                    .unwrap();
                self.used[ring] = self.used[ring].wrapping_add(1);
                self.take_answer(ring, answer)?;
            }
        }
        Ok(())
    }

    fn take_answer(&mut self, ring: usize, [head, written]: [u32; 2]) -> Result<(), String> {
        let now = self.tick();
        let open = self.requests[..self.handed].iter_mut().find(|request| {
            request.answered == 0 && request.ring == ring && request.slot * 3 == head as usize
        });
        let Some(request) = open else {
            return Err(format!(
                "ring {ring} has an answer for head {head}, which is not open"
            ));
        };
        let at = Self::slot(ring, request.slot);
        let status: u8 = self.memory.read_obj(GuestAddress(at + 16)).unwrap();
        let bytes = match request.kind {
            IN => request.sectors.len() * SECTOR,
            _ => 0,
        };
        if status != 0 || written as usize != bytes + 1 {
            return Err(format!(
                "answered with status {status} and {written} bytes:\n{request}"
            ));
        }
        request.answered = now;
        request.read = vec![0; bytes];
        self.memory
            .read_slice(&mut request.read, GuestAddress(at + SECTOR as u64))
            .unwrap();
        self.free[ring].push(request.slot);
        self.answered += 1;
        Ok(())
    }

    /// Hands over what may be open now.
    fn hand_over(&mut self, server: &mut Server) -> Result<(), String> {
        while self.handed < REQUESTS && self.handed - self.answered < self.most {
            let ring = self.requests[self.handed].ring;
            if self.free[ring].is_empty() {
                break;
            }
            let any = self.random.below(self.free[ring].len());
            let slot = self.free[ring].swap_remove(any);
            self.requests[self.handed].slot = slot;
            self.write(&self.requests[self.handed]);
            // Whatever is answered by now comes before it.
            self.take_answers()?;
            self.requests[self.handed].began = self.tick();
            self.handed += 1;
            self.available[ring] = self.available[ring].wrapping_add(1);
            self.memory
                .store(
                    self.available[ring],
                    Self::at(ring, AVAILABLE + 2),
                    Ordering::Release,
                )
                .unwrap();
            server.kick(ring);
        }
        Ok(())
    }

    fn write(&self, request: &Request) {
        let (memory, ring) = (&self.memory, request.ring);
        let header = Self::slot(ring, request.slot);
        let data = header + SECTOR as u64;
        let sectors = &request.sectors;
        let put = |value: u64, at| memory.write_obj(value, GuestAddress(at)).unwrap();
        put(request.kind.into(), header);
        put(sectors.start as u64, header + 8);
        memory.write_obj(0xffu8, GuestAddress(header + 16)).unwrap();
        let len = match request.kind {
            OUT => {
                for (at, sector) in sectors.clone().enumerate() {
                    let at = GuestAddress(data + (at * SECTOR) as u64);
                    memory
                        .write_slice(&bytes_of(request.id, sector), at)
                        .unwrap();
                }
                sectors.len() * SECTOR
            }
            IN => {
                let len = sectors.len() * SECTOR;
                memory
                    .write_slice(&vec![0xff; len], GuestAddress(data))
                    .unwrap();
                len
            }
            DISCARD => {
                put(sectors.start as u64, data);
                put(sectors.len() as u64, data + 8);
                16
            }
            _ => 0,
        };
        let head = request.slot as u16 * 3;
        let second = if len == 0 { head + 2 } else { head + 1 };
        let flags = if request.kind == IN {
            NEXT | WRITE
        } else {
            NEXT
        };
        for (index, at, len, flags, next) in [
            (head, header, 16, NEXT, second),
            (head + 1, data, len as u32, flags, head + 2),
            (head + 2, header + 16, 1, WRITE, 0),
        ] {
            let row = TABLE + u64::from(index) * 16;
            memory.write_obj(at, Self::at(ring, row)).unwrap();
            memory.write_obj(len, Self::at(ring, row + 8)).unwrap();
            memory.write_obj(flags, Self::at(ring, row + 12)).unwrap();
            memory.write_obj(next, Self::at(ring, row + 14)).unwrap();
        }
        let place = u64::from(self.available[ring] % DESCRIPTORS);
        memory
            .write_obj(head, Self::at(ring, AVAILABLE + 4 + 2 * place))
            .unwrap();
    }
}

/// Holds every read, and the disk in the end, against what a machine may see:
///
/// 1. A comes before B if A's answer was in the used ring before B was handed over.
/// 2. For each sector there is one order of all its requests that keeps to line 1.
/// 3. In it a read gives the bytes of the last write or discard before it, and the disk has the last of all.
/// 4. The bytes of a sector are of one write: never a part of one and a part of another.
/// 5. All sectors of one read are as they could be at one moment between its handing over and its answer.
fn check(requests: &[Request], disk: Vec<u8>) -> Result<(), String> {
    let nothing = Request {
        id: 0,
        kind: OUT,
        ring: 0,
        slot: 0,
        sectors: 0..SECTORS,
        began: 0,
        answered: 0,
        read: Vec::new(),
    };
    let end = Request {
        id: requests.len() + 1,
        kind: IN,
        began: u64::MAX,
        answered: u64::MAX,
        read: disk,
        ..nothing.clone()
    };
    let all: Vec<_> = [&nothing]
        .into_iter()
        .chain(requests)
        .chain([&end])
        .collect();
    // For each sector its changes, each with itself and the reads that saw it.
    let mut sectors: Vec<Vec<Vec<&Request>>> = (0..SECTORS)
        .map(|sector| {
            all.iter()
                .filter(|one| matches!(one.kind, OUT | DISCARD) && one.sectors.contains(&sector))
                .map(|change| vec![*change])
                .collect()
        })
        .collect();
    let mut reads = Vec::new();
    for read in all.iter().filter(|one| one.kind == IN) {
        let mut seen = Vec::new();
        for (sector, bytes) in read.sectors.clone().zip(read.read.as_chunks::<SECTOR>().0) {
            let of = sectors[sector]
                .iter_mut()
                .find(|change| match change[0].kind {
                    DISCARD => bytes.iter().all(|byte| *byte == 0),
                    _ => *bytes == bytes_of(change[0].id, sector),
                });
            let Some(change) = of else {
                let halves = [&bytes[..SECTOR / 2], &bytes[SECTOR / 2..]];
                let of = halves.map(|half| {
                    sectors[sector].iter().find(|change| match change[0].kind {
                        DISCARD => half.iter().all(|byte| *byte == 0),
                        _ => {
                            let whole = bytes_of(change[0].id, sector);
                            whole.starts_with(half) || whole.ends_with(half)
                        }
                    })
                });
                let mut story = vec![*read];
                story.extend(of.iter().flatten().map(|change| change[0]));
                return Err(told(sector, "is not of one change", story));
            };
            if read.answered < change[0].began {
                return Err(told(
                    sector,
                    "is read before it is written",
                    vec![read, change[0]],
                ));
            }
            seen.push((sector, change[0]));
            change.push(read);
        }
        reads.push((read, seen));
    }
    for (sector, changes) in sectors.iter().enumerate() {
        ordered(sector, changes)?;
    }
    for (read, seen) in reads {
        // The first moment at which all that it saw was handed over.
        let moment = seen.iter().map(|(_, change)| change.began).max();
        let moment = moment.unwrap_or(0).max(read.began);
        for (sector, change) in seen {
            let over = sectors[sector]
                .iter()
                .find(|over| change.answered < over[0].began && over[0].answered < moment);
            if let Some(over) = over {
                let what = "is older than another sector of the same read";
                return Err(told(sector, what, vec![read, change, over[0]]));
            }
        }
    }
    Ok(())
}

/// `changes` are those of one sector, each with the reads that saw it.
fn ordered(sector: usize, changes: &[Vec<&Request>]) -> Result<(), String> {
    // A change and its reads are one behind the other in the order: from
    // the first answer to the last handing over there is no room for
    // another change that has to be in there too, whole or in part.
    let zone = |change: &[&Request]| {
        let first = change.iter().map(|one| one.answered).min().unwrap_or(0);
        let last = change.iter().map(|one| one.began).max().unwrap_or(0);
        (first, last)
    };
    for (at, one) in changes.iter().enumerate() {
        let (first, last) = zone(one);
        for (at_other, other) in changes.iter().enumerate() {
            let (start, end) = zone(other);
            if at == at_other || first >= last || start >= last || first >= end {
                continue;
            }
            let mut story = Vec::new();
            for change in [one, other] {
                story.push(change[0]);
                story.extend(change[1..].iter().min_by_key(|one| one.answered));
                story.extend(change[1..].iter().max_by_key(|one| one.began));
            }
            return Err(told(sector, "has no order for these", story));
        }
    }
    Ok(())
}

fn told(sector: usize, what: &str, mut story: Vec<&Request>) -> String {
    story.sort_by_key(|one| (one.began, one.id));
    story.dedup_by_key(|one| one.id);
    let story: Vec<_> = story.iter().map(ToString::to_string).collect();
    format!("sector {sector} {what}:\n{}", story.join("\n"))
}

#[derive(Default)]
struct Counted {
    kills: usize,
    /// Kills that came while a request that the last one left open still was.
    soon: usize,
    /// Requests that a kill left open.
    open: usize,
    /// Answers that were in the used ring, and their marks not cleared.
    uncleared: usize,
}

impl Counted {
    /// Looks at what a kill left in the table of open requests.
    fn left(&mut self, machine: &Machine, table: &File, size: u64) {
        self.kills += 1;
        for (ring, seen) in machine.used.iter().enumerate() {
            let queue = ring as u64 * size;
            let mut mark = [0; 1];
            for head in 0..u64::from(DESCRIPTORS) {
                let at = queue + 16 + 16 * head;
                table.read_exact_at(&mut mark, at).unwrap();
                self.open += usize::from(mark[0]);
            }
            let mut known = [0; 2];
            table.read_exact_at(&mut known, queue + 14).unwrap();
            let late = seen.wrapping_sub(u16::from_le_bytes(known)) == 1;
            self.uncleared += usize::from(late);
        }
    }
}

fn run(seed: u64, counted: &mut Counted) -> Result<(), String> {
    let mut random = Random(seed);
    let rings = 1 + random.below(4).max(random.below(4));
    let whole = random.below(3) == 0;
    let cut = if whole { "between" } else { "within" };
    play(random, rings, whole, counted)
        .map_err(|why| format!("{rings} rings, a disk that is cut {cut} sectors: {why}"))
}

fn play(
    mut random: Random,
    rings: usize,
    whole: bool,
    counted: &mut Counted,
) -> Result<(), String> {
    let mut kills = 1 + random.below(5);
    let kept = tempfile::tempdir().unwrap();
    let file = |name| {
        let path = kept.path().join(name);
        let options = File::options()
            .read(true)
            .write(true)
            .create_new(true)
            .open(path);
        options.unwrap()
    };
    let disk = file("disk");
    let before: Vec<_> = (0..SECTORS)
        .flat_map(|sector| bytes_of(0, sector))
        .collect();
    disk.write_all_at(&before, 0).unwrap();
    let memory = file("memory");
    memory.set_len(MEMORY as u64).unwrap();
    let region = MmapRegion::from_file(FileOffset::new(memory, 0), MEMORY).unwrap();
    let region = GuestRegionMmap::new(region, GuestAddress(0)).unwrap();
    let memory = GuestMemoryMmap::from_regions(vec![region]).unwrap();
    let (given, table) = inflight::create(kept.path(), rings as u16, DESCRIPTORS, 4).unwrap();
    // Some rings are about to begin again at 0.
    let index = [0, u16::MAX - 20][random.below(2)];
    for ring in 0..rings {
        for place in [AVAILABLE, USED] {
            memory
                .write_obj(index, Machine::at(ring, place + 2))
                .unwrap();
        }
    }
    let mut machine = Machine {
        memory,
        requests: requests(&mut random, rings),
        handed: 0,
        answered: 0,
        most: 2 + random.below(31),
        clock: 0,
        available: vec![index; rings],
        used: vec![index; rings],
        free: vec![(0..SLOTS).collect(); rings],
        random: Random(random.next()),
    };
    let mut start = |random: &mut Random| {
        let cut = match kills {
            0 => Cut::Never,
            _ => Cut::random(random),
        };
        kills = kills.saturating_sub(1);
        let (seed, cut) = (random.next(), cut.words());
        Server::start(kept.path(), format!("{seed},{rings},{whole},{cut}"))
    };
    let mut server = start(&mut random);
    let mut since = (0, Instant::now());
    let mut left: Vec<usize> = Vec::new();
    loop {
        let ended = server.0.try_wait().unwrap();
        machine.take_answers()?;
        machine.hand_over(&mut server)?;
        let open = machine.requests[..machine.handed].iter();
        let open: Vec<_> = open.filter(|one| one.answered == 0).collect();
        if machine.answered == REQUESTS {
            // It has nothing to do any more, and ends.
            drop(server.0.stdin.take());
        }
        if let Some(status) = ended {
            if status.success() && machine.answered == REQUESTS {
                break;
            }
            if status.signal() != Some(libc::SIGKILL) {
                return Err(format!("the server ended by itself: {status}"));
            }
            counted.left(&machine, &table, given.mmap_size / rings as u64);
            counted.soon += usize::from(open.iter().any(|one| left.contains(&one.id)));
            left = open.iter().map(|one| one.id).collect();
            server = start(&mut random);
        }
        if since.0 != machine.answered || ended.is_some() {
            since = (machine.answered, Instant::now());
        }
        if since.1.elapsed() > PATIENCE {
            let open: Vec<_> = open.iter().map(ToString::to_string).collect();
            let open = open.join("\n");
            return Err(format!("the server does no more, and has open:\n{open}"));
        }
        std::thread::sleep(Duration::from_micros(40));
    }
    let mut end = vec![0; SECTORS * SECTOR];
    disk.read_exact_at(&mut end, 0).unwrap();
    check(&machine.requests, end)
}

#[test]
fn the_check_finds_what_no_machine_may_see() {
    let of = |id, kind, sectors: Range<usize>, began, answered, read: &[usize]| Request {
        id,
        kind,
        ring: 0,
        slot: 0,
        began,
        answered,
        read: sectors
            .clone()
            .zip(read)
            .flat_map(|(sector, id)| bytes_of(*id, sector))
            .collect(),
        sectors,
    };
    let write = |id, sectors, began, answered| of(id, OUT, sectors, began, answered, &[]);
    let read = |id, sectors, began, answered, seen| of(id, IN, sectors, began, answered, seen);
    // The disk in the end: what is in its first two sectors.
    let disk = |first: usize, second: usize| -> Vec<u8> {
        let ids = [first, second].into_iter().chain([0; SECTORS - 2]);
        let sectors = ids.enumerate();
        sectors
            .flat_map(|(sector, id)| bytes_of(id, sector))
            .collect()
    };
    let finds = |requests: &[Request], disk, what: &str| {
        let why = check(requests, disk).unwrap_err();
        assert!(why.contains(what), "{why}");
    };

    // Two writes that were open at once: either may be the last.
    let both = [write(1, 0..1, 1, 3), write(2, 0..1, 2, 4)];
    check(&both, disk(1, 0)).unwrap();
    check(&both, disk(2, 0)).unwrap();
    finds(&both, disk(0, 0), "has no order");
    // Unless the first was answered before the second was handed over.
    let after = [write(1, 0..1, 1, 2), write(2, 0..1, 3, 4)];
    check(&after, disk(2, 0)).unwrap();
    finds(&after, disk(1, 0), "has no order");
    // Or a read has seen the second one, after another saw the first.
    let read_twice = |answered| {
        let [one, two] = [write(1, 0..1, 1, 3), write(2, 0..1, 2, answered)];
        [
            one,
            two,
            read(3, 0..1, 5, 6, &[1]),
            read(4, 0..1, 7, 8, &[2]),
        ]
    };
    check(&read_twice(9), disk(2, 0)).unwrap();
    finds(&read_twice(9), disk(1, 0), "has no order");
    // With both answered nothing may change any more between two reads.
    finds(&read_twice(4), disk(2, 0), "has no order");

    let early = [read(1, 0..1, 1, 2, &[2]), write(2, 0..1, 3, 4)];
    finds(&early, disk(2, 0), "is read before it is written");
    // The second sector was written, and answered, before the first.
    let across = |seen| {
        let second = write(2, 1..2, 2, 3);
        [read(1, 0..2, 1, 6, seen), second, write(3, 0..1, 4, 5)]
    };
    check(&across(&[0, 2]), disk(3, 2)).unwrap();
    finds(&across(&[3, 0]), disk(3, 2), "is older than another sector");
    let mut torn = disk(1, 0);
    torn[SECTOR / 2..SECTOR].copy_from_slice(&bytes_of(0, 0)[SECTOR / 2..]);
    finds(&[write(1, 0..1, 1, 2)], torn, "is not of one change");
}

#[test]
fn a_machine_does_not_notice_that_its_disks_server_is_killed() {
    let given = std::env::var(SEEDS).ok();
    let (first, count) = given.as_deref().unwrap_or("0,100").split_once(',').unwrap();
    let (first, count): (u64, u64) = (first.parse().unwrap(), count.parse().unwrap());
    let (mut counted, mut failed) = (Counted::default(), 0);
    for seed in first..first + count {
        if let Err(why) = run(seed, &mut counted) {
            println!("seed {seed}: {why}");
            failed += 1;
            assert!(given.is_some(), "seed {seed} fails");
        }
    }
    let Counted {
        kills,
        soon,
        open,
        uncleared,
    } = counted;
    println!(
        "{count} runs of {REQUESTS} requests, {kills} kills, {soon} of them before all of the last one was done again, {open} requests left open, {uncleared} answers not cleared, {failed} runs failed"
    );
    assert_eq!(failed, 0);
    assert!(kills as u64 > count && soon > 0 && open > kills && uncleared > 0);
}
