//! The newest batches of a strict machine's disk: those that the pool does not
//! have yet, or may not have. One file for each disk holds them where a crash
//! of this Linux leaves them as they were, and where the one who saves the
//! machine finds them without asking. One batch lies behind the other in it,
//! with the bytes the pool gets, and round to the start where the file ends.

use std::collections::{BTreeMap, HashMap, VecDeque};
use std::fs::File;
use std::io;
use std::os::fd::AsRawFd as _;
use std::os::unix::fs::FileExt as _;
use std::path::Path;
use std::ptr::NonNull;
use std::sync::atomic::{AtomicU64, Ordering, fence};
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};

use vmm_sys_util::eventfd::EventFd;

use crate::engine::LayerName;
use crate::engine::format::{BLOCK, BLOCK_U64, Descriptor, EntryKind, data_crc, tag};

/// The file's name in the disk's folder.
pub const NAME: &str = "tail";
const MAGIC: [u8; 8] = *b"ayw-tail";
const VERSION: u32 = 1;
/// What the file holds is said twice, in turn, so that a crash while one is
/// written leaves the other.
const HOLDS: [usize; 2] = [BLOCK, 2 * BLOCK];
/// How often a file in use is read again at most, when what was read of it was
/// written over meanwhile.
const READ_AGAIN_MOST: u32 = 1000;
/// The number that is agreed: the only word another program writes.
const AGREED: usize = 3 * BLOCK;
/// The log begins here.
pub const LOG: usize = 4 * BLOCK;
const CRC_AT: usize = BLOCK - 4;
/// A request that is taken has its room twice: a crash can come after its
/// batch is written and before it is answered, and then it is written again.
/// No save may come between, as it waits for every request that is taken.
const TWICE: u64 = 2;

/// The least room for a disk whose requests take up to `bytes` each.
pub fn least_room(bytes: u64) -> u64 {
    TWICE * bytes
}

/// A place between two batches of a log.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Point {
    pub at: u64,
    /// The number of the batch that comes there.
    pub sequence: u64,
    /// The bytes of all batches before it, from the first that this file ever
    /// held: modulo the file's room, where the batch lies in it.
    pub bytes: u64,
    /// Over the descriptors of all batches before it, from the first that
    /// this file ever held.
    pub check: u32,
}

/// Why the file is not taken for what a machine was told is on its disk.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum Broken {
    #[error("it is no file of a disk's newest batches")]
    NotOne,
    #[error("neither of the two places that say what it holds reads back whole")]
    Torn,
    #[error("batch {sequence} at {at} does not read back whole")]
    Batch { at: u64, sequence: u64 },
    #[error("its batches are not the ones it says it holds")]
    Others,
}

#[derive(Debug, thiserror::Error)]
pub enum Unread {
    #[error(transparent)]
    Broken(#[from] Broken),
    #[error(transparent)]
    Io(#[from] io::Error),
}

/// A batch as it lies in the log.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Batch {
    pub at: u64,
    pub sequence: u64,
    pub bytes: Vec<u8>,
}

/// The cut of a disk: every batch of its live layer before `end` and no other.
/// `batches` are those that the pool may lack.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Cut {
    pub layer: LayerName,
    pub segment: u64,
    pub from: Point,
    pub end: Point,
    pub batches: Vec<Batch>,
}

/// What the file is. This never changes.
#[derive(Debug, Clone, PartialEq, Eq)]
struct About {
    layer: LayerName,
    segment: u64,
    room: u64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct Holds {
    turn: u64,
    from: Point,
    end: Point,
    /// The number of the first batch of each segment but the one that `from`
    /// is in. Not only a batch that does not fit goes to the next one: a
    /// server that starts after a crash begins a new one.
    begun: BTreeMap<u32, u64>,
}

struct Put(Vec<u8>);

impl Put {
    fn new() -> Self {
        Self(Vec::with_capacity(BLOCK))
    }

    fn u32(&mut self, value: u32) {
        self.0.extend_from_slice(&value.to_le_bytes());
    }

    fn u64(&mut self, value: u64) {
        self.0.extend_from_slice(&value.to_le_bytes());
    }

    fn text(&mut self, text: &str) {
        self.u32(text.len() as u32);
        self.0.extend_from_slice(text.as_bytes());
    }

    fn point(&mut self, point: &Point) {
        self.u64(point.at);
        self.u64(point.sequence);
        self.u64(point.bytes);
        self.u32(point.check);
    }

    fn sealed(mut self) -> io::Result<Vec<u8>> {
        if self.0.len() > CRC_AT {
            return Err(io::Error::other("it is too much for one page"));
        }
        self.0.resize(CRC_AT, 0);
        let sum = crc32c::crc32c(&self.0);
        self.u32(sum);
        Ok(self.0)
    }
}

struct Get<'a>(&'a [u8]);

impl<'a> Get<'a> {
    fn opened(page: &'a [u8]) -> Option<Self> {
        let (body, sum) = page.split_at_checked(CRC_AT)?;
        (crc32c::crc32c(body).to_le_bytes() == sum).then_some(Self(body))
    }

    fn array<const N: usize>(&mut self) -> Option<[u8; N]> {
        let (value, rest) = self.0.split_first_chunk::<N>()?;
        self.0 = rest;
        Some(*value)
    }

    fn u32(&mut self) -> Option<u32> {
        self.array().map(u32::from_le_bytes)
    }

    fn u64(&mut self) -> Option<u64> {
        self.array().map(u64::from_le_bytes)
    }

    fn text(&mut self) -> Option<String> {
        let len = self.u32()? as usize;
        let (text, rest) = self.0.split_at_checked(len)?;
        self.0 = rest;
        String::from_utf8(text.to_vec()).ok()
    }

    fn point(&mut self) -> Option<Point> {
        Some(Point {
            at: self.u64()?,
            sequence: self.u64()?,
            bytes: self.u64()?,
            check: self.u32()?,
        })
    }
}

impl About {
    fn encode(&self) -> io::Result<Vec<u8>> {
        let mut put = Put::new();
        put.0.extend_from_slice(&MAGIC);
        put.u32(VERSION);
        put.u64(self.segment);
        put.u64(self.room);
        put.text(self.layer.as_str());
        put.sealed()
    }

    fn decode(page: &[u8]) -> Option<Self> {
        let mut get = Get::opened(page)?;
        (get.array()? == MAGIC && get.u32()? == VERSION).then_some(())?;
        let (segment, room) = (get.u64()?, get.u64()?);
        let layer = LayerName::from(get.text()?);
        let whole = |bytes: u64| bytes > 0 && bytes.is_multiple_of(BLOCK_U64);
        (whole(segment) && whole(room)).then_some(Self {
            layer,
            segment,
            room,
        })
    }

    fn ordinal(&self, at: u64) -> u32 {
        u32::try_from(at / self.segment).unwrap_or(u32::MAX)
    }

    /// Where the batch after one that ends at `end` comes.
    fn after(&self, end: u64) -> u64 {
        match end.is_multiple_of(self.segment) {
            true => end + BLOCK_U64,
            false => end,
        }
    }
}

impl Holds {
    fn encode(&self) -> io::Result<Vec<u8>> {
        let mut put = Put::new();
        put.u64(self.turn);
        put.point(&self.from);
        put.point(&self.end);
        put.u32(self.begun.len() as u32);
        for (ordinal, sequence) in &self.begun {
            put.u32(*ordinal);
            put.u64(*sequence);
        }
        put.sealed()
    }

    fn decode(page: &[u8]) -> Option<Self> {
        let mut get = Get::opened(page)?;
        let (turn, from, end) = (get.u64()?, get.point()?, get.point()?);
        let mut begun = BTreeMap::new();
        for _ in 0..get.u32()? {
            begun.insert(get.u32()?, get.u64()?);
        }
        // A page of zeros has a check value of its own, but no turn.
        (turn > 0 && from.sequence <= end.sequence).then_some(Self {
            turn,
            from,
            end,
            begun,
        })
    }
}

/// Reads bytes of the file at an offset: of a file, or of the memory of a
/// Linux that is gone.
pub type Read<'a> = &'a dyn Fn(u64, &mut [u8]) -> io::Result<()>;

fn page(read: Read<'_>, at: usize) -> io::Result<Vec<u8>> {
    let mut page = vec![0; BLOCK];
    read(at as u64, &mut page)?;
    Ok(page)
}

fn read_log(read: Read<'_>, room: u64, at: u64, into: &mut [u8]) -> io::Result<()> {
    let from = at % room;
    let (first, rest) = into.split_at_mut(into.len().min((room - from) as usize));
    read(LOG as u64 + from, first)?;
    match rest.is_empty() {
        true => Ok(()),
        false => read(LOG as u64, rest),
    }
}

fn read_holds(read: Read<'_>) -> Result<(About, Holds), Unread> {
    let about = About::decode(&page(read, 0)?).ok_or(Broken::NotOne)?;
    let mut newest: Option<Holds> = None;
    for at in HOLDS {
        if let Some(holds) = Holds::decode(&page(read, at)?)
            && newest.as_ref().is_none_or(|other| other.turn < holds.turn)
        {
            newest = Some(holds);
        }
    }
    Ok((about, newest.ok_or(Broken::Torn)?))
}

/// The batches that `holds` speaks for, each read back and checked, handed to
/// `each` with the point it begins at.
fn walk(
    read: Read<'_>,
    about: &About,
    holds: &Holds,
    each: &mut dyn FnMut(Point, Vec<u8>),
) -> Result<(), Unread> {
    let of = tag(about.layer.as_str());
    let mut now = holds.from;
    let mut begun = holds.begun.iter().peekable();
    while now.sequence < holds.end.sequence {
        if let Some((ordinal, _)) = begun.next_if(|(_, first)| **first == now.sequence) {
            now.at = u64::from(*ordinal) * about.segment + BLOCK_U64;
        }
        let broken = Broken::Batch {
            at: now.at,
            sequence: now.sequence,
        };
        let mut block = vec![0; BLOCK];
        read_log(read, about.room, now.bytes, &mut block)?;
        let Some(descriptor) = Descriptor::decode(&block).ok().filter(|descriptor| {
            descriptor.tag == of
                && descriptor.seq == now.sequence
                && now.at % about.segment + descriptor.bytes() <= about.segment
                && descriptor.bytes() <= about.room
        }) else {
            return Err(broken.into());
        };
        let check = checked(now.check, &block);
        let bytes = descriptor.bytes();
        block.resize(bytes as usize, 0);
        let payload = now.bytes + BLOCK_U64;
        read_log(read, about.room, payload, &mut block[BLOCK..])?;
        if !is_whole(&descriptor, &block[BLOCK..]) {
            return Err(broken.into());
        }
        each(now, block);
        now = Point {
            at: about.after(now.at + bytes),
            sequence: now.sequence + 1,
            bytes: now.bytes + bytes,
            check,
        };
    }
    match now == holds.end {
        true => Ok(()),
        false => Err(Broken::Others.into()),
    }
}

/// `before`, taken on over the descriptor that `batch` begins with. Not over
/// the sum at its end: a sum over bytes and their own sum is always the same.
fn checked(before: u32, batch: &[u8]) -> u32 {
    crc32c::crc32c_append(before, &batch[..CRC_AT])
}

fn is_whole(descriptor: &Descriptor, payload: &[u8]) -> bool {
    let mut at = 0;
    descriptor.entries.iter().all(|entry| match entry.kind {
        EntryKind::Zero => true,
        EntryKind::Data { crc } => {
            let end = at + entry.sectors as usize * 512;
            let whole = payload
                .get(at..end)
                .is_some_and(|data| data_crc(data) == crc);
            at = end;
            whole
        }
    })
}

/// The cut that the file says it holds, with every batch checked. It can be in
/// use: what is written over while it is read is read again.
pub fn read(read: Read<'_>) -> Result<Cut, Unread> {
    let mut again = 0;
    loop {
        let says = (page(read, HOLDS[0])?, page(read, HOLDS[1])?);
        match read_once(read) {
            Err(Unread::Broken(_))
                if again < READ_AGAIN_MOST
                    && says != (page(read, HOLDS[0])?, page(read, HOLDS[1])?) =>
            {
                again += 1;
            }
            read => return read,
        }
    }
}

fn read_once(read: Read<'_>) -> Result<Cut, Unread> {
    let (about, holds) = read_holds(read)?;
    let mut batches = Vec::new();
    walk(read, &about, &holds, &mut |point, bytes| {
        batches.push(Batch {
            at: point.at,
            sequence: point.sequence,
            bytes,
        });
    })?;
    Ok(Cut {
        layer: about.layer,
        segment: about.segment,
        from: holds.from,
        end: holds.end,
        batches,
    })
}

struct State {
    holds: Holds,
    /// Where each batch that is held begins.
    begins: VecDeque<Point>,
    agreed: u64,
    /// Whether it was said that a number is agreed that no batch here has.
    said: bool,
    /// Bytes for batches of requests that are taken and not written yet.
    kept_free: u64,
    /// The rings that take nothing more before there is room again.
    wakes: HashMap<usize, Arc<EventFd>>,
    /// Nothing waits here any more: the machine is not strict since.
    ended: bool,
}

impl State {
    fn new(holds: Holds, begins: VecDeque<Point>) -> Self {
        Self {
            holds,
            begins,
            agreed: 0,
            said: false,
            kept_free: 0,
            wakes: HashMap::new(),
            ended: false,
        }
    }

    fn held(&self) -> u64 {
        self.holds.end.bytes - self.holds.from.bytes
    }
}

/// The file, as the storage server that writes the disk's log has it.
pub struct Tail {
    file: Mapped,
    about: About,
    state: Mutex<State>,
}

struct Mapped {
    at: NonNull<u8>,
    bytes: usize,
}

// SAFETY: what it points to is mapped until it is dropped. The log and what is
// said of it are written with the state's lock held, the agreed number is only
// read, as an atomic.
unsafe impl Send for Mapped {}
// SAFETY: as above.
unsafe impl Sync for Mapped {}

impl Mapped {
    fn new(file: &File, bytes: usize) -> io::Result<Self> {
        // SAFETY: a new shared mapping of the whole file, which is that long.
        let at = unsafe {
            libc::mmap(
                std::ptr::null_mut(),
                bytes,
                libc::PROT_READ | libc::PROT_WRITE,
                libc::MAP_SHARED,
                file.as_raw_fd(),
                0,
            )
        };
        if at == libc::MAP_FAILED {
            return Err(io::Error::last_os_error());
        }
        NonNull::new(at.cast())
            .map(|at| Self { at, bytes })
            .ok_or_else(|| io::Error::other("the newest batches are mapped at 0"))
    }

    fn write(&self, at: usize, data: &[u8]) {
        assert!(at + data.len() <= self.bytes);
        // SAFETY: within the mapping, checked above, and written by one
        // thread at a time.
        unsafe {
            std::ptr::copy_nonoverlapping(data.as_ptr(), self.at.as_ptr().add(at), data.len());
        }
    }

    fn agreed(&self) -> &AtomicU64 {
        // SAFETY: aligned, within the mapping, and used as an atomic alone.
        unsafe { AtomicU64::from_ptr(self.at.as_ptr().add(AGREED).cast()) }
    }
}

impl Drop for Mapped {
    fn drop(&mut self) {
        // SAFETY: mapped with this size, and used by no one else.
        unsafe { libc::munmap(self.at.as_ptr().cast(), self.bytes) };
    }
}

/// A file with room for batches that does not say yet whose they are: one that
/// is found so is made anew.
pub struct Blank {
    file: File,
    room: u64,
}

impl Blank {
    /// Makes it at `path`, in place of any that is there.
    pub fn at(path: &Path, room: u64) -> io::Result<Self> {
        // Written whole: a page that is a hole is made at the first store to
        // it, and a crash would lose that.
        crate::keep::write_whole(path, &vec![0; LOG + room as usize])?;
        let file = File::options().read(true).write(true).open(path)?;
        Ok(Self { file, room })
    }

    /// It is for `layer` from now on, whose log the pool has up to `from`, an
    /// address and the number of the batch there.
    pub fn begins(self, layer: &LayerName, segment: u64, from: (u64, u64)) -> io::Result<Tail> {
        let about = About {
            layer: layer.clone(),
            segment,
            room: self.room,
        };
        let point = Point {
            at: from.0,
            sequence: from.1,
            bytes: 0,
            check: 0,
        };
        let holds = Holds {
            turn: 0,
            from: point,
            end: point,
            begun: BTreeMap::new(),
        };
        let page = about.encode()?;
        let tail = Tail::over(&self.file, about, State::new(holds, VecDeque::new()))?;
        tail.say(&mut tail.state())?;
        tail.file.write(0, &page);
        Ok(tail)
    }
}

/// How much room the file at `path` has, and the layer it is for, if it says
/// so. None when there is no file.
pub fn left_at(path: &Path) -> io::Result<Option<(u64, Option<LayerName>)>> {
    let file = match File::open(path) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
        file => file?,
    };
    let room = file.metadata()?.len().saturating_sub(LOG as u64);
    let mut first = vec![0; BLOCK];
    let of = match file.read_exact_at(&mut first, 0) {
        Err(error) if error.kind() == io::ErrorKind::UnexpectedEof => None,
        read => read.map(|()| About::decode(&first))?,
    };
    Ok(Some((room, of.map(|about| about.layer))))
}

impl Tail {
    /// The file at `path` as a server before this one left it.
    pub fn again(path: &Path) -> Result<Self, Unread> {
        let file = File::options().read(true).write(true).open(path)?;
        let read = |at, into: &mut [u8]| file.read_exact_at(into, at);
        let (about, holds) = read_holds(&read)?;
        let mut begins = VecDeque::new();
        walk(&read, &about, &holds, &mut |point, _| {
            begins.push_back(point)
        })?;
        let state = State::new(holds, begins);
        Ok(Self::over(&file, about, state)?)
    }

    fn over(file: &File, about: About, state: State) -> io::Result<Self> {
        Ok(Self {
            file: Mapped::new(file, LOG + about.room as usize)?,
            about,
            state: Mutex::new(state),
        })
    }

    fn state(&self) -> MutexGuard<'_, State> {
        self.state.lock().unwrap_or_else(PoisonError::into_inner)
    }

    pub fn is_of(&self, layer: &LayerName, segment: u64) -> bool {
        (&self.about.layer, self.about.segment) == (layer, segment)
    }

    /// Where the batch after the last one here comes, or would.
    pub fn end(&self) -> Point {
        self.state().holds.end
    }

    /// Whether batches of `bytes` fit next to what is held.
    pub fn has_room(&self, bytes: u64) -> bool {
        self.state().held() + bytes <= self.about.room
    }

    /// Whether batches of `bytes` for one request ever fit.
    pub fn is_for(&self, bytes: u64) -> bool {
        least_room(bytes) <= self.about.room
    }

    /// Keeps `bytes` free for a request of ring `ring` that is about to be
    /// taken: one that is taken never waits for a save, as the save waits for
    /// it. None if there is no room, and `wake` is written to once there is
    /// more.
    pub fn keep_free(
        self: &Arc<Self>,
        bytes: u64,
        ring: usize,
        wake: &Arc<EventFd>,
    ) -> Option<KeptFree> {
        let mut state = self.state();
        // One that never fits is taken, and refused as it is written.
        let full = state.held() + TWICE * (state.kept_free + bytes) > self.about.room;
        if full && self.is_for(bytes) && !state.ended {
            state.wakes.insert(ring, Arc::clone(wake));
            return None;
        }
        Some(self.free_for(&mut state, bytes))
    }

    /// The same for a request that a server before this one had taken, and
    /// may have written: it has the room that [`TWICE`] left.
    pub fn keep_free_again(self: &Arc<Self>, bytes: u64) -> KeptFree {
        self.free_for(&mut self.state(), bytes)
    }

    /// Lets every ring that waits for room go on, and none waits from now on.
    pub fn let_all_go(&self) {
        let mut state = self.state();
        state.ended = true;
        Self::wake(&mut state);
    }

    /// The same for the cleaner, which leaves half of the room to the machine
    /// and all of it while a ring waits.
    pub fn keep_free_for_cleaning(self: &Arc<Self>, bytes: u64) -> Option<KeptFree> {
        let mut state = self.state();
        self.cleans(&state, bytes)
            .then(|| self.free_for(&mut state, bytes))
    }

    pub fn has_room_for_cleaning(&self, bytes: u64) -> bool {
        self.cleans(&self.state(), bytes)
    }

    fn cleans(&self, state: &State, bytes: u64) -> bool {
        state.wakes.is_empty() && state.held() + state.kept_free + bytes <= self.about.room / 2
    }

    fn free_for(self: &Arc<Self>, state: &mut State, bytes: u64) -> KeptFree {
        state.kept_free += bytes;
        KeptFree(Some((self.clone(), bytes)))
    }

    fn wake(state: &mut State) {
        for (ring, wake) in state.wakes.drain() {
            if let Err(error) = wake.write(1) {
                tracing::error!(ring, %error, "a ring that waits for room next to the newest batches cannot be woken");
            }
        }
    }

    /// Keeps `batch`, number `sequence` of the log, which is at `at`.
    pub fn add(&self, at: u64, sequence: u64, batch: &[u8]) -> io::Result<()> {
        let mut state = self.state();
        let bytes = batch.len() as u64;
        let end = state.holds.end;
        if sequence != end.sequence || at < end.at {
            return Err(io::Error::other(format!(
                "batch {sequence} at {at} does not come after batch {} at {}",
                end.sequence, end.at
            )));
        }
        let begins = Point { at, ..end };
        let from = match state.begins.is_empty() {
            true => begins,
            false => state.holds.from,
        };
        if state.held() + bytes > self.about.room {
            return Err(io::Error::new(
                io::ErrorKind::StorageFull,
                format!("no room for batch {sequence} next to those that are not agreed yet"),
            ));
        }
        let start = end.bytes % self.about.room;
        let (first, rest) = batch.split_at(batch.len().min((self.about.room - start) as usize));
        self.file.write(LOG + start as usize, first);
        self.file.write(LOG, rest);
        state.holds.from = from;
        let ordinal = self.about.ordinal(at);
        let last = state.begins.back().unwrap_or(&from);
        if ordinal > self.about.ordinal(last.at) {
            state.holds.begun.insert(ordinal, sequence);
        }
        state.holds.end = Point {
            at: self.about.after(at + bytes),
            sequence: sequence + 1,
            bytes: end.bytes + bytes,
            check: checked(end.check, batch),
        };
        state.begins.push_back(begins);
        self.say(&mut state)
    }

    /// Says what the file holds now, after all that it speaks for is there.
    fn say(&self, state: &mut State) -> io::Result<()> {
        state.holds.turn += 1;
        let page = state.holds.encode()?;
        fence(Ordering::Release);
        self.file
            .write(HOLDS[(state.holds.turn % 2) as usize], &page);
        fence(Ordering::Release);
        Ok(())
    }

    /// The pool has the log up to `to` on its drives: what lies before that
    /// makes room.
    pub fn pushed(&self, to: u64) -> io::Result<()> {
        let mut state = self.state();
        let before = state.begins.len();
        while let Some(first) = state.begins.front() {
            let next = state.begins.get(1).unwrap_or(&state.holds.end);
            if first.at + (next.bytes - first.bytes) > to {
                break;
            }
            state.begins.pop_front();
        }
        if state.begins.len() == before {
            return Ok(());
        }
        let from = state.begins.front().copied().unwrap_or(state.holds.end);
        state.holds.from = from;
        let first = self.about.ordinal(from.at);
        state.holds.begun.retain(|ordinal, _| *ordinal > first);
        self.say(&mut state)?;
        Self::wake(&mut state);
        Ok(())
    }

    /// Up to where of the log a save of the machine is agreed: the pool gets
    /// nothing after it.
    pub fn agreed(&self) -> u64 {
        let said = self.file.agreed().load(Ordering::Acquire);
        let mut state = self.state();
        let end = state.holds.end;
        if said > end.sequence {
            if !std::mem::replace(&mut state.said, true) {
                tracing::error!(layer = %self.about.layer, agreed = said, written = end.sequence, "a save is said to be agreed with batches that were never written: nothing more goes to the pool");
            }
        } else if said > state.agreed {
            state.agreed = said;
        }
        let from = state.holds.from;
        match state.agreed.checked_sub(from.sequence) {
            None => from.at,
            Some(held) => state
                .begins
                .get(held as usize)
                .map_or(end.at, |begins| begins.at),
        }
    }
}

/// What a request writes at most: bytes of data, and ranges that it zeroes,
/// each in a batch of its own.
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub struct Writes {
    pub bytes: u64,
    pub zeroes: u64,
}

/// Room for batches that are not written yet, until this is dropped.
#[derive(Default)]
pub struct KeptFree(Option<(Arc<Tail>, u64)>);

impl KeptFree {
    pub fn bytes(&self) -> u64 {
        self.0.as_ref().map_or(0, |(_, bytes)| *bytes)
    }
}

impl Drop for KeptFree {
    fn drop(&mut self) {
        if let Some((tail, bytes)) = &self.0 {
            let mut state = tail.state();
            state.kept_free -= bytes;
            Tail::wake(&mut state);
        }
    }
}

/// The agreed number in the file, for the program that saves the machine.
pub struct Agreed(Mapped);

impl Agreed {
    pub fn open(path: &Path) -> Result<Self, Unread> {
        let file = File::options().read(true).write(true).open(path)?;
        let read = |at, into: &mut [u8]| file.read_exact_at(into, at);
        let (about, _) = read_holds(&read)?;
        Ok(Self(Mapped::new(&file, LOG + about.room as usize)?))
    }

    /// A save that has every batch before number `sequence` is agreed. It
    /// never goes back.
    pub fn to(&self, sequence: u64) {
        self.0.agreed().fetch_max(sequence, Ordering::AcqRel);
    }
}

#[cfg(test)]
#[path = "tail_tests.rs"]
pub(crate) mod tests;
