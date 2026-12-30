//! The memory of the Linux that died, for the one that came after it: which of it may be taken, and the place for the
//! next second Linux in it. A page is taken only when its whole block was memory, of the dead kernel or in a piece that one
//! before it left free, when nothing in this Linux has a name for that block, and when no area of [`crate::iommu`] is on the
//! page. Whatever nobody can say anything about stays away.

use std::collections::BTreeSet;
use std::fs::{self, File, OpenOptions};
use std::io;
use std::os::fd::AsRawFd;
use std::path::{Path, PathBuf};

use crate::iommu::Area;

/// The module's door (virtax/worker/kernel/c/next.h), which is there only in a Linux that woke after a crash.
pub const DOOR: &str = "/dev/virtax-next";
/// The blocks in which the kernel takes memory, and those that it has.
pub const BLOCKS: &str = "/sys/devices/system/memory";
const PAGE: u64 = 4096;
const BELOW_4G: u64 = 1 << 32;
/// A Linux that has memory above this takes more of it in blocks of up to 2 GiB (MEM_SIZE_FOR_LARGE_BLOCK in
/// arch/x86/mm/init_64.c). Then much more of it stays away, and below 4 GiB there is no whole block for the next one.
const SMALL_BLOCKS: u64 = 64 << 30;
/// What a second Linux that runs above 4 GiB needs below: as much as the kernel sets aside at a start
/// (DEFAULT_CRASH_KERNEL_LOW_SIZE), for devices that reach no further.
const LOW: u64 = 256 << 20;
/// Where such a piece may begin that is no whole block (VIRTAX_NEXT_LOW_ALIGN in virtax/worker/kernel/c/next.h).
const LOW_ALIGN: u64 = 16 << 20;
/// The larger piece of two has at least this, as at the start of the server (raise/install/place.sh): it holds all that is
/// loaded, the kernel and its image.
const LEAST_PLACE: u64 = 512 << 20;
/// The most that the list of a dead Linux' memory takes: one entry for each processor and each piece of memory that the
/// kernel can have, in whole pages (crash_load_segments in arch/x86/kernel/crash.c, with 8192 of each).
const LIST: u64 = (64 + 56 * (2 + 8192 + 8192u64)).next_multiple_of(PAGE);
/// To describe a block the kernel needs a 64th of it. One that has less than this is no gain.
const LEAST: u64 = 16;
/// A place for a second Linux begins and ends at whole MiB, so smaller pieces beside it are never the rest of a block.
/// There can be many of them, between pages that devices use.
const SMALL: u64 = 1 << 20;
/// Linux writes this behind each piece of its own memory, up to the next 64 MiB, so that no card gets an address there
/// (e820__reserve_resources_late in arch/x86/kernel/e820.c). Nobody is in it. It is the only name there of that kind.
const NOBODY: &str = "RAM buffer";

/// A piece of memory: its address and its bytes.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Span {
    pub at: u64,
    pub bytes: u64,
}

impl Span {
    pub fn end(&self) -> u64 {
        self.at.saturating_add(self.bytes)
    }

    fn touches(&self, other: &Span) -> bool {
        self.at < other.end() && other.at < self.end()
    }
}

/// Memory of the dead Linux that this one does not get, in whole blocks, and why.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Left {
    pub at: u64,
    /// What the dead one had there.
    pub bytes: u64,
    pub why: String,
    /// Pieces of it that nothing is in. A later Linux can take them, when it gets the rest of the block too, or have
    /// the low part of the next one there.
    pub free: Vec<Span>,
}

/// A block, and the pages in it that nobody gets.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Block {
    pub at: u64,
    pub holes: Vec<Span>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Plan {
    /// The size of every block.
    pub size: u64,
    /// The place for the next second Linux, or why there is none.
    pub place: Result<Span, String>,
    /// Its part below 4 GiB, when it lies above. It can be a piece of blocks that stay away.
    pub low: Option<Span>,
    pub blocks: Vec<Block>,
    pub left: Vec<Left>,
}

impl Plan {
    /// All memory that does not stay away any more, in order.
    pub fn taken(&self) -> Vec<Span> {
        let blocks = self.blocks.iter().map(|block| Span { at: block.at, bytes: self.size });
        join(self.place.iter().chain(&self.low).copied().chain(blocks).collect())
    }
}

/// What is known when the plan is made.
pub struct Known<'a> {
    /// The size of a block, and the numbers of those that this Linux has already.
    pub size: u64,
    pub own: &'a BTreeSet<u64>,
    /// What was memory for the dead Linux.
    pub dead: &'a [Span],
    /// Everything that this Linux has a name for (/proc/iomem).
    pub named: &'a [(Span, String)],
    /// The kept region and the kept disk, as the installer wrote them down.
    pub kept: &'a [Span],
    /// What devices still use.
    pub used: &'a [Area],
    /// The free pieces of what the Linuxes before the dead one left. It never had them, so it does not name them, and
    /// nobody can have begun to use them.
    pub spare: &'a [Span],
    /// Where the dead Linux found the list of the memory of the one before it, when it was a second Linux itself.
    pub list: Option<u64>,
    /// How many bytes the next second Linux needs.
    pub second: u64,
}

pub fn plan(known: &Known) -> Result<Plan, String> {
    let size = known.size;
    if !size.is_power_of_two() || size < PAGE {
        return Err(format!("the kernel takes memory in blocks of {size} bytes, which cannot be"));
    }
    let dead = memory(known.dead, known.list);
    // The dead one may have woken in a part of a block, and the one before it had left the rest because of that.
    let was = join(dead.iter().chain(known.spare).copied().collect());
    let numbers: BTreeSet<u64> = dead.iter().flat_map(|span| span.at / size..span.end().div_ceil(size)).collect();
    let used = join(known.used.iter().map(|area| Span { at: area.at, bytes: area.bytes }).collect());
    let (mut blocks, mut left) = (Vec::new(), Vec::new());
    for number in numbers {
        let block = Span { at: number * size, bytes: size };
        let holes = holes(block, &used);
        let missing: u64 = holes.iter().map(|hole| hole.bytes).sum();
        let had = had(block, &dead);
        let name = || known.named.iter().find(|(span, _)| span.touches(&block)).map(|(_, name)| name);
        let why = if known.kept.iter().any(|kept| kept.touches(&block)) {
            Some("it touches kept memory".into())
        } else if known.own.contains(&number) {
            Some("this Linux woke in a part of it".into())
        } else if let Some(name) = name() {
            Some(format!("{name} is in it"))
        } else if self::had(block, &was) < size {
            // Broken or persistent memory, for example. Only the Linux that the firmware started has a name for it, so the
            // one after this one would find a hole in this block to be memory like all the rest of it.
            Some("a part of it was no memory of the dead Linux".into())
        } else if size - missing < size / LEAST {
            Some("devices still use nearly all of it".into())
        } else {
            None
        };
        match why {
            Some(why) => left.push(Left { at: block.at, bytes: had, why, free: Vec::new() }),
            None => blocks.push(Block { at: block.at, holes }),
        }
    }
    let whole: BTreeSet<u64> = blocks.iter().filter(|block| block.holes.is_empty()).map(|block| block.at).collect();
    let own = left.iter().map(|left| Span { at: left.at, bytes: size }).collect::<Vec<_>>();
    let own = common(&dead, &join(own));
    // What an earlier Linux left in a block that is whole again comes with this block, and stays away no more.
    let given = join(blocks.iter().map(|block| Span { at: block.at, bytes: size }).collect());
    let away = join(own.iter().copied().chain(without(known.spare, &given)).collect());
    let free = |names: &dyn Fn(&str) -> bool| {
        let named = known.named.iter().filter(|(_, name)| names(name)).map(|(span, _)| *span);
        without(&away, &join(named.chain(known.kept.iter().copied()).chain(used.iter().copied()).collect()))
    };
    // This kernel refuses a piece in which it has any name (virtax_next_wrong in next.c). A later one has not this one's.
    let (place, low) = place(&whole, &free(&|_| true), size, known.second);
    let free = without(&common(&free(&|name| name != NOBODY), &own), low.as_slice());
    // The small piece can also come out of what an earlier Linux left in the same block, and that was never counted here.
    let of_dead = common(low.as_slice(), &dead);
    for left in &mut left {
        let block = [Span { at: left.at, bytes: size }];
        left.bytes -= common(&of_dead, &block).iter().map(|span| span.bytes).sum::<u64>();
        left.free = common(&free, &block);
        left.free.retain(|span| span.bytes >= SMALL);
    }
    left.retain(|left| left.bytes > 0);
    let taken: Vec<Span> = place.iter().chain(&low).copied().collect();
    blocks.retain(|block| !taken.iter().any(|span| (span.at..span.end()).contains(&block.at)));
    Ok(Plan { size, place, low, blocks, left })
}

/// A row of whole blocks for the next second Linux: below 4 GiB, or above with a small one below. Where memory is short,
/// both together are as much as it needs. The highest one each time, because what is lowest is what old devices need,
/// but above [`SMALL_BLOCKS`] only when nothing else is left.
///
/// The small one is only written down as set aside. This Linux never reads or writes it, so it need not get that memory in
/// whole blocks, and `free` are the pieces of the blocks that stay away. Where blocks are large it comes out of these, and
/// where memory is short it is whole blocks and such a piece beside them. Such a piece lies below the other one: the kernel
/// takes no place that ends above all the memory it has (next.c).
fn place(whole: &BTreeSet<u64>, free: &[Span], size: u64, second: u64) -> (Result<Span, String>, Option<Span>) {
    let row = |bytes: u64, below: u64, beside: Span| {
        let bytes = bytes.next_multiple_of(size);
        let fits = |at: &u64| {
            at + bytes <= below
                && !beside.touches(&Span { at: *at, bytes })
                && (0..bytes / size).all(|number| whole.contains(&(at + number * size)))
        };
        whole.iter().rev().copied().find(fits).map(|at| Span { at, bytes })
    };
    let nothing = Span { at: 0, bytes: 0 };
    if second == 0 {
        return (Err("nobody says how large the next second Linux has to be".into()), None);
    }
    if let Some(place) = row(second, BELOW_4G, nothing) {
        return (Ok(place), None);
    }
    let piece = |below: u64| {
        let highest = |span: &Span| {
            let at = span.end().min(below).checked_sub(LOW)? / LOW_ALIGN * LOW_ALIGN;
            (at >= span.at).then_some(Span { at, bytes: LOW })
        };
        free.iter().rev().find_map(highest)
    };
    let small = |beside: Span| {
        let row = || row(LOW, BELOW_4G, beside);
        let piece = || piece(if beside == nothing { BELOW_4G } else { BELOW_4G.min(beside.at) });
        if size > LOW { piece().or_else(row) } else { row().or_else(piece) }
    };
    let two = |place: u64, low: u64, below: u64| {
        let place = row(place, below, nothing)?;
        Some((place, if low == LOW { small(place)? } else { row(low, BELOW_4G, place)? }))
    };
    // The larger one holds the kernel and its image, so it is never the smaller half. Both are whole blocks.
    let half = second.next_multiple_of(size) / 2;
    let lows = || (LOW.next_multiple_of(size)..=half).step_by(usize::try_from(size).unwrap_or(usize::MAX));
    let found = [SMALL_BLOCKS, u64::MAX]
        .into_iter()
        .find_map(|below| two(second, LOW, below).or_else(|| lows().find_map(|low| two(second - low, low, below))));
    // A whole block that only a part of the small one lies in would be lost for this Linux.
    let cuts = |at: u64| !at.is_multiple_of(size) && whole.contains(&(at / size * size));
    let blocks = whole.iter().map(|at| Span { at: *at, bytes: size });
    let both = join(blocks.chain(free.iter().copied()).collect());
    let beside = |place: Span, low: u64| {
        let highest = |span: &Span| {
            let last = span.end().min(BELOW_4G).min(place.at).checked_sub(low)? / LOW_ALIGN;
            let first = span.at.div_ceil(LOW_ALIGN);
            (first..=last).rev().map(|at| at * LOW_ALIGN).find(|at| !cuts(*at) && !cuts(at + low))
        };
        both.iter().rev().find_map(highest).map(|at| Span { at, bytes: low })
    };
    let less = || {
        let places = (1..=second / size).rev().map(|blocks| blocks * size).take_while(|bytes| *bytes >= LEAST_PLACE);
        places.map(|bytes| (bytes, (second - bytes).next_multiple_of(LOW_ALIGN))).filter(|(_, low)| *low >= LOW)
    };
    let found = found.or_else(|| {
        [SMALL_BLOCKS, u64::MAX].into_iter().find_map(|below| {
            less().find_map(|(bytes, low)| {
                let place = row(bytes, below, nothing)?;
                Some((place, beside(place, low)?))
            })
        })
    });
    if let Some((place, low)) = found {
        return (Ok(place), Some(low));
    }
    let why = if small(nothing).is_none() {
        format!("below 4 GiB no {} MiB are free for the next second Linux", LOW >> 20)
    } else {
        format!("nowhere are {} MiB free in one piece or two for the next second Linux", second >> 20)
    };
    (Err(why), None)
}

/// What was memory for the dead Linux. It has no name for the piece from which it learned that itself, because it was told
/// to leave that alone: memory all the same, and nobody needs it any more.
fn memory(dead: &[Span], list: Option<u64>) -> Vec<Span> {
    let mut dead = join(dead.to_vec());
    if let Some(at) = list
        && !dead.iter().any(|span| (span.at..span.end()).contains(&at))
        && let Some(bytes) = dead.iter().filter(|span| span.at > at).map(|span| span.at - at).min()
        && bytes <= LIST
    {
        dead.push(Span { at, bytes });
    }
    join(dead)
}

/// How many bytes of a block were memory. A page that was memory only in part was none.
fn had(block: Span, dead: &[Span]) -> u64 {
    let pages = |span: &Span| {
        let (at, end) = (span.at.next_multiple_of(PAGE).max(block.at), (span.end() / PAGE * PAGE).min(block.end()));
        end.saturating_sub(at)
    };
    dead.iter().map(pages).sum()
}

/// The pages of a block that somebody still uses.
fn holes(block: Span, used: &[Span]) -> Vec<Span> {
    let hole = |span: &Span| {
        let (at, end) = ((span.at / PAGE * PAGE).max(block.at), span.end().next_multiple_of(PAGE).min(block.end()));
        Span { at, bytes: end - at }
    };
    join(used.iter().filter(|span| span.touches(&block)).map(hole).collect())
}

/// What is in both. Each of the two is in order.
pub fn common(some: &[Span], others: &[Span]) -> Vec<Span> {
    let both = |one: &Span, other: &Span| {
        let (at, end) = (one.at.max(other.at), one.end().min(other.end()));
        (at < end).then(|| Span { at, bytes: end - at })
    };
    join(some.iter().flat_map(|one| others.iter().filter_map(move |other| both(one, other))).collect())
}

/// What is in the one and not in the others, which are in order and do not touch.
pub fn without(some: &[Span], others: &[Span]) -> Vec<Span> {
    let begins = std::iter::once(0).chain(others.iter().map(Span::end));
    let ends = others.iter().map(|span| span.at).chain([u64::MAX]);
    let between: Vec<Span> = begins.zip(ends).map(|(at, end)| Span { at, bytes: end - at }).collect();
    common(some, &between)
}

/// In order, and one for all that touch.
fn join(mut spans: Vec<Span>) -> Vec<Span> {
    spans.retain(|span| span.bytes > 0);
    spans.sort();
    let mut all: Vec<Span> = Vec::new();
    for span in spans {
        match all.last_mut() {
            Some(last) if last.end() >= span.at => last.bytes = last.end().max(span.end()) - last.at,
            _ => all.push(span),
        }
    }
    all
}

/// The size of a block, and the numbers of all that this Linux has.
pub fn blocks(folder: &Path) -> Result<(u64, BTreeSet<u64>), String> {
    let failed = |path: &Path, error: &dyn std::fmt::Display| format!("{}: {error}", path.display());
    let path = folder.join("block_size_bytes");
    let text = fs::read_to_string(&path).map_err(|error| failed(&path, &error))?;
    let size = u64::from_str_radix(text.trim(), 16).map_err(|error| failed(&path, &error))?;
    let mut own = BTreeSet::new();
    for entry in fs::read_dir(folder).map_err(|error| failed(folder, &error))? {
        let name = entry.map_err(|error| failed(folder, &error))?.file_name();
        if let Some(number) = name.to_str().and_then(|name| name.strip_prefix("memory")?.parse().ok()) {
            own.insert(number);
        }
    }
    if own.is_empty() { Err(format!("{} names no block of memory", folder.display())) } else { Ok((size, own)) }
}

/// Everything that has a name in the list of all memory. What lies inside of something else is in that already.
pub fn named(text: &str) -> Result<Vec<(Span, String)>, String> {
    let mut all = Vec::new();
    for line in text.lines().filter(|line| !line.starts_with(' ')) {
        let read = || {
            let (span, name) = line.split_once(" : ")?;
            let (first, last) = span.split_once('-')?;
            let [first, last] = [first, last].map(|text| u64::from_str_radix(text, 16).ok());
            Some((Span { at: first?, bytes: (last? - first?).checked_add(1)? }, name.to_owned()))
        };
        all.push(read().ok_or(format!("the list of all memory has a line that is none: {line}"))?);
    }
    // To a program that may not know them the kernel shows zeros.
    if all.iter().all(|(span, _)| span.at == 0) {
        Err("the list of all memory has no addresses".into())
    } else {
        Ok(all)
    }
}

/// What the module calls a hole and a piece (next.h).
#[repr(C)]
struct Hole {
    at: u64,
    size: u64,
}

#[repr(C)]
struct Give {
    at: u64,
    size: u64,
    holes: u64,
    holes_count: u32,
    what: u32,
    resource: u64,
    given: u64,
    refused: [u8; 128],
}

/// What a piece is for.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Use {
    Memory,
    /// With the address of the kernel's own entry for it.
    Place(u64),
    Low(u64),
}

/// `_IOWR('x', 96, struct virtax_next_give)`
const GIVE: libc::Ioctl = 0xc0b0_7860_u32 as libc::Ioctl;
const _: () = assert!(size_of::<Give>() == 0xb0);

/// Gives memory of the dead Linux to this one. Whoever calls it has said so before ([`raise_dead::give_away`]).
pub struct Door(File);

impl Door {
    pub fn open(path: &Path) -> Result<Door, String> {
        let door = OpenOptions::new().read(true).write(true).open(path);
        door.map(Door).map_err(|error| format!("{}: {error}", path.display()))
    }

    /// The bytes that this Linux has got. An error says what is left out; some of it may have been taken all the same.
    pub fn give(&self, piece: Span, holes: &[Span], what: Use) -> Result<u64, String> {
        let holes: Vec<Hole> = holes.iter().map(|hole| Hole { at: hole.at, size: hole.bytes }).collect();
        let (what, resource) = match what {
            Use::Memory => (0, 0),
            Use::Place(resource) => (1, resource),
            Use::Low(resource) => (2, resource),
        };
        let mut give = Give {
            at: piece.at,
            size: piece.bytes,
            holes: holes.as_ptr() as u64,
            holes_count: u32::try_from(holes.len()).map_err(|error| error.to_string())?,
            what,
            resource,
            given: 0,
            refused: [0; 128],
        };
        // SAFETY: the module reads and writes this one struct, reads the list that it names, and keeps neither.
        let done = unsafe { libc::ioctl(self.0.as_raw_fd(), GIVE, &raw mut give) };
        if done == 0 {
            return Ok(give.given);
        }
        let error = io::Error::last_os_error();
        let words = give.refused.split(|byte| *byte == 0).next().unwrap_or_default();
        Err(format!("the memory at {:#x}: {} ({error})", piece.at, String::from_utf8_lossy(words)))
    }
}

/// While it lives, memory that is added comes online at once, as the module needs it.
pub struct Online(PathBuf, String);

impl Online {
    pub fn set(folder: &Path) -> Result<Online, String> {
        let path = folder.join("auto_online_blocks");
        let failed = |error: io::Error| format!("{}: {error}", path.display());
        let before = fs::read_to_string(&path).map_err(failed)?;
        fs::write(&path, "online").map_err(failed)?;
        Ok(Online(path, before.trim().into()))
    }
}

impl Drop for Online {
    fn drop(&mut self) {
        // ignored: it was written a moment ago, and what this Linux does with later memory is nobody's loss
        let _ = fs::write(&self.0, &self.1);
    }
}

#[cfg(test)]
mod servers;

#[cfg(test)]
mod tests {
    use super::*;

    const MIB: u64 = 1 << 20;
    const SIZE: u64 = 128 * MIB;

    fn span(at: u64, bytes: u64) -> Span {
        Span { at, bytes }
    }

    fn area(at: u64, bytes: u64) -> Area {
        Area { at, bytes, what: "table of devices".into() }
    }

    /// A server with 1 GiB below 4 GiB and 1 GiB above. This Linux woke at 512 MiB, in 200 MiB.
    struct Server {
        own: BTreeSet<u64>,
        dead: Vec<Span>,
        named: Vec<(Span, String)>,
        kept: Vec<Span>,
        used: Vec<Area>,
        spare: Vec<Span>,
        list: Option<u64>,
        second: u64,
    }

    impl Server {
        fn new() -> Server {
            let own = span(512 * MIB, 200 * MIB);
            Server {
                own: [0, 4, 5].into(),
                dead: vec![span(MIB, 511 * MIB), span(own.end(), 1024 * MIB - own.end()), span(BELOW_4G, 1024 * MIB)],
                named: vec![(own, "System RAM".into())],
                kept: Vec::new(),
                used: Vec::new(),
                spare: Vec::new(),
                list: None,
                second: 200 * MIB,
            }
        }

        fn plan(&self) -> Plan {
            self.in_blocks(SIZE)
        }

        fn in_blocks(&self, size: u64) -> Plan {
            let Server { own, dead, named, kept, used, spare, list, second } = self;
            let (list, second) = (*list, *second);
            plan(&Known { size, own, dead, named, kept, used, spare, list, second }).expect("a plan")
        }
    }

    fn numbers(plan: &Plan) -> Vec<u64> {
        plan.blocks.iter().map(|block| block.at / SIZE).collect()
    }

    fn left(plan: &Plan) -> Vec<(u64, u64, &str)> {
        plan.left.iter().map(|left| (left.at / SIZE, left.bytes / MIB, left.why.as_str())).collect()
    }

    #[test]
    fn all_but_what_this_linux_woke_in_is_taken() {
        let plan = Server::new().plan();
        // The two highest whole blocks below 4 GiB.
        assert_eq!(plan.place, Ok(span(6 * SIZE, 2 * SIZE)));
        assert_eq!(plan.low, None);
        assert_eq!(numbers(&plan), [1, 2, 3, 32, 33, 34, 35, 36, 37, 38, 39]);
        assert!(plan.blocks.iter().all(|block| block.holes.is_empty()));
        let woke = "this Linux woke in a part of it";
        assert_eq!(left(&plan), [(0, 127, woke), (5, 56, woke)]);
    }

    #[test]
    fn what_devices_still_use_is_a_hole_in_whole_pages() {
        let mut server = Server::new();
        // Two that touch, one across the border of two blocks, one that begins and ends within a page.
        let border = BELOW_4G + SIZE;
        server.used = vec![
            area(BELOW_4G + 8 * PAGE, 2 * PAGE),
            area(BELOW_4G + 10 * PAGE, PAGE),
            area(border - PAGE, 3 * PAGE),
            area(border + 9 * PAGE + 2048, 4096),
        ];
        let plan = server.plan();
        let of = |number| &plan.blocks.iter().find(|block| block.at == number * SIZE).expect("a block").holes;
        assert_eq!(*of(32), [span(BELOW_4G + 8 * PAGE, 3 * PAGE), span(border - PAGE, PAGE)]);
        assert_eq!(*of(33), [span(border, 2 * PAGE), span(border + 9 * PAGE, 2 * PAGE)]);
        assert!(of(34).is_empty());
    }

    #[test]
    fn no_place_for_the_next_one_has_a_hole() {
        let mut server = Server::new();
        server.used = vec![area(7 * SIZE, PAGE)];
        let plan = server.plan();
        assert_eq!(plan.place, Ok(span(2 * SIZE, 2 * SIZE)));
        assert_eq!(numbers(&plan)[..3], [1, 6, 7]);
        server.used.push(area(2 * SIZE, PAGE));
        // Only single blocks are whole below 4 GiB now: the place goes above, and a small one stays below.
        assert!(server.plan().place.is_err_and(|why| why.contains("below 4 GiB no 256 MiB")));
        server.used.pop();
        server.used.push(area(3 * SIZE, PAGE));
        server.used.remove(0);
        server.second = 300 * MIB;
        let plan = server.plan();
        assert_eq!(plan.place, Ok(span(37 * SIZE, 3 * SIZE)));
        assert_eq!(plan.low, Some(span(6 * SIZE, 2 * SIZE)));
        assert_eq!(numbers(&plan), [1, 2, 3, 32, 33, 34, 35, 36]);
        server.second = 2048 * MIB;
        assert!(server.plan().place.is_err_and(|why| why.contains("nowhere are 2048 MiB")));
        // The memory comes back all the same.
        assert_eq!(numbers(&server.plan()).len(), 13);
        server.second = 0;
        assert!(server.plan().place.is_err());
    }

    #[test]
    fn where_no_piece_is_large_enough_two_are() {
        let mut server = Server::new();
        // Eight whole blocks above 4 GiB, and below them 1, 2, 3 and 6, 7.
        server.second = 1024 * MIB;
        let plan = server.plan();
        assert_eq!((plan.place, plan.low), (Ok(span(32 * SIZE, 8 * SIZE)), Some(span(6 * SIZE, 2 * SIZE))));
        // One more than are above: both together are as much as was asked for.
        for (second, above) in [(1152, 7), (1280, 8), (1200, 8)] {
            server.second = second * MIB;
            let plan = server.plan();
            assert_eq!(plan.place, Ok(span((40 - above) * SIZE, above * SIZE)), "{second}");
            assert_eq!(plan.low, Some(span(6 * SIZE, 2 * SIZE)), "{second}");
        }
        // Three are in one piece below.
        server.second = 1408 * MIB;
        assert_eq!(server.plan().low, Some(span(SIZE, 3 * SIZE)));
        // What stays away beside them is memory for the low piece too, all but the first MiB.
        server.second = 1409 * MIB;
        let plan = server.plan();
        assert_eq!((plan.place, plan.low), (Ok(span(32 * SIZE, 8 * SIZE)), Some(span(112 * MIB, 400 * MIB))));
        server.second = 1521 * MIB;
        assert!(server.plan().place.is_err_and(|why| why.contains("nowhere are 1521 MiB")));
        // Both below 4 GiB, and not one in the other.
        server.dead.pop();
        server.second = 640 * MIB;
        let plan = server.plan();
        assert_eq!((plan.place, plan.low), (Ok(span(SIZE, 3 * SIZE)), Some(span(6 * SIZE, 2 * SIZE))));
    }

    /// 7680 MiB after the first crash of the round once-6db2bdf1b0-26-2129. In whole blocks alone 1920 MiB are the most.
    fn small_server() -> Server {
        let (low, high) = (span(1328 * MIB, 704 * MIB), span(0x1_df00_0000, 1248 * MIB));
        Server {
            own: [0, 10, 11, 12, 13, 14, 15, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69].into(),
            dead: vec![
                span(MIB, low.at - MIB),
                span(0x1_c000_0000, high.at - 0x1_c000_0000),
                span(high.end(), 0x2_6000_0000 - high.end()),
            ],
            named: vec![(low, "System RAM".into()), (high, "System RAM".into())],
            kept: vec![span(BELOW_4G, 3072 * MIB)],
            used: Vec::new(),
            spare: Vec::new(),
            list: None,
            second: 1952 * MIB,
        }
    }

    #[test]
    fn a_low_piece_can_be_whole_blocks_and_what_stays_away_beside_them() {
        let mut server = small_server();
        let plan = server.plan();
        assert_eq!(plan.place, Ok(span(0x2_3000_0000, 768 * MIB)));
        // The highest begin, at 144 MiB, is within a whole block: this Linux would lose the rest of that one.
        assert_eq!(plan.low, Some(span(SIZE, 1184 * MIB)));
        assert_eq!(numbers(&plan), [56, 57, 58]);
        // The rest of the last block that it reaches into is free for a later one.
        let rest = plan.left.iter().find(|left| left.at == 10 * SIZE).expect("a block that stays away");
        assert_eq!((rest.bytes, rest.free.clone()), (16 * MIB, vec![span(1312 * MIB, 16 * MIB)]));
        // What is loaded needs 512 MiB in one piece.
        server.dead.remove(1);
        server.dead[1] = span(0x2_3000_0000, 512 * MIB);
        server.second = 1712 * MIB;
        assert_eq!(server.plan().place, Ok(span(0x2_3000_0000, 512 * MIB)));
        server.dead[1] = span(0x2_3000_0000, 384 * MIB);
        server.second = 1584 * MIB;
        assert!(server.plan().place.is_err_and(|why| why.contains("nowhere are 1584 MiB")));
    }

    #[test]
    fn what_is_not_free_is_never_in_a_low_piece() {
        // Beside the whole blocks: a page that a device uses, then something with a name. It ends before that.
        let mut server = small_server();
        server.used = vec![area(1300 * MIB, PAGE)];
        assert_eq!(server.plan().low, Some(span(112 * MIB, 1184 * MIB)));
        server.used.clear();
        server.named.push((span(1300 * MIB, PAGE), "Reserved".into()));
        assert_eq!(server.plan().low, Some(span(112 * MIB, 1184 * MIB)));
        // On its other side too: from there on 1168 MiB are free, and that is too little.
        server.named.push((span(128 * MIB - PAGE, PAGE), "ACPI Tables".into()));
        assert!(server.plan().place.is_err_and(|why| why.contains("nowhere are 1952 MiB")));
        server.second = 1936 * MIB;
        assert_eq!(server.plan().low, Some(span(SIZE, 1168 * MIB)));
        // In a whole block: this Linux gets that one, with a hole, and nothing of it is set aside.
        let mut server = small_server();
        server.used = vec![area(1200 * MIB, PAGE)];
        assert!(server.plan().place.is_err_and(|why| why.contains("nowhere are 1952 MiB")));
        server.second = 1888 * MIB;
        let plan = server.plan();
        assert_eq!(plan.low, Some(span(32 * MIB, 1120 * MIB)));
        assert_eq!(numbers(&plan), [9, 56, 57, 58]);
        // It ends before what is kept.
        let mut server = small_server();
        server.kept.push(span(1200 * MIB, 2 * MIB));
        let plan = server.plan();
        assert_eq!(plan.low, Some(span(16 * MIB, 1184 * MIB)));
        assert_eq!(numbers(&plan), [56, 57, 58]);
        server.kept.push(span(1184 * MIB, 2 * MIB));
        assert!(server.plan().place.is_err_and(|why| why.contains("nowhere are 1952 MiB")));
    }

    #[test]
    fn a_place_above_64_gib_is_the_last_that_is_taken() {
        let mut server = Server::new();
        server.second = 1024 * MIB;
        // From 63 to 66 GiB, and two blocks that touch at 64 GiB are not one piece.
        server.dead[2] = span(63 * 1024 * MIB - SIZE, 3 * 1024 * MIB + SIZE);
        let plan = server.plan();
        assert_eq!(plan.place, Ok(span(63 * 1024 * MIB, 1024 * MIB)));
        assert_eq!(plan.low, Some(span(6 * SIZE, 2 * SIZE)));
        // Less than all of it is there: a larger piece below 4 GiB makes up for it.
        server.dead[2] = span(63 * 1024 * MIB + SIZE, 3 * 1024 * MIB - SIZE);
        server.second = 1152 * MIB;
        let plan = server.plan();
        assert_eq!(plan.place, Ok(span(63 * 1024 * MIB + SIZE, 7 * SIZE)));
        assert_eq!(plan.low, Some(span(6 * SIZE, 2 * SIZE)));
        server.dead[2] = span(64 * 1024 * MIB, 2 * 1024 * MIB);
        assert_eq!(server.plan().place, Ok(span(66 * 1024 * MIB - 9 * SIZE, 9 * SIZE)));
    }

    #[test]
    fn in_blocks_of_2_gib_the_low_piece_comes_out_of_what_is_left() {
        let gib = 1024 * MIB;
        let (low, high) = (span(1472 * MIB, 256 * MIB), span(126 * gib, 1824 * MIB));
        let mut server = Server {
            own: [0, 63].into(),
            dead: vec![span(MIB, low.at - MIB), span(low.end(), 3000 * MIB - low.end()), span(6 * gib, 120 * gib)],
            named: vec![
                (low, "System RAM".into()),
                (high, "System RAM".into()),
                (span(2100 * MIB, PAGE), "ACPI".into()),
            ],
            kept: vec![span(4 * gib, 2 * gib)],
            used: vec![area(2900 * MIB, PAGE)],
            spare: Vec::new(),
            list: None,
            second: 1824 * MIB,
        };
        let plan = |server: &Server| server.in_blocks(2 * gib);
        // The highest one between what has a name and what devices use, at an address as the kernel itself takes them.
        let found = plan(&server);
        assert_eq!(found.place, Ok(span(62 * gib, 2 * gib)));
        assert_eq!(found.low, Some(span(2640 * MIB, 256 * MIB)));
        assert_eq!(found.blocks.len(), 59);
        let woke = "this Linux woke in a part of it";
        let all: Vec<_> = found.left.iter().map(|left| (left.at / gib, left.bytes / MIB, left.why.as_str())).collect();
        assert_eq!(all, [(0, 1791, woke), (2, 952 - 256, "ACPI is in it")]);
        // Over the border of two blocks that stay away anyway.
        server.dead[1].bytes = 2100 * MIB - low.end();
        assert_eq!(plan(&server).low, Some(span(1840 * MIB, 256 * MIB)));
        // It is never kept memory, and never a piece that is too small.
        server.kept.push(span(2000 * MIB, PAGE));
        assert_eq!(plan(&server).low, Some(span(1744 * MIB, 256 * MIB)));
        server.kept.push(span(1900 * MIB, PAGE));
        assert_eq!(plan(&server).low, Some(span(1216 * MIB, 256 * MIB)));
        server.dead[0].bytes = 200 * MIB;
        assert!(plan(&server).place.is_err_and(|why| why.contains("below 4 GiB no 256 MiB")));
    }

    #[test]
    fn the_rest_of_the_block_that_the_dead_linux_woke_in_comes_with_it() {
        let mut server = Server::new();
        // The dead one had woken from 34.5 blocks on, and the one before it had left the first half of that block.
        let half = span(34 * SIZE, SIZE / 2);
        let end = server.dead[2].end();
        server.dead[2] = span(BELOW_4G, half.at - BELOW_4G);
        server.dead.push(span(half.end(), end - half.end()));
        let block = |server: &Server| server.plan().blocks.iter().find(|block| block.at == half.at).cloned();
        assert_eq!(block(&server), None);
        server.spare = vec![half];
        assert_eq!(block(&server).expect("the whole block").holes, []);
        assert!(server.plan().taken().iter().any(|taken| taken.at <= half.at && end <= taken.end()));
        // What devices still use there is left out all the same.
        server.used = vec![area(half.at + PAGE, PAGE)];
        assert_eq!(block(&server).expect("the block").holes, [span(half.at + PAGE, PAGE)]);
        // A page that nobody knows anything of is enough, and what is named or kept never comes.
        server.spare[0].bytes -= PAGE;
        assert_eq!(block(&server), None);
        assert!(left(&server.plan()).contains(&(34, 64, "a part of it was no memory of the dead Linux")));
        server.spare = vec![half];
        server.kept = vec![span(half.at, PAGE)];
        assert_eq!(block(&server), None);
        server.kept.clear();
        server.named.push((span(half.at, PAGE), "ACPI Tables".into()));
        assert_eq!(block(&server), None);
    }

    #[test]
    fn a_later_linux_finds_a_low_piece_in_what_an_earlier_one_left() {
        let gib = 1024 * MIB;
        // The second Linux of a large server. The firmware has something in both blocks below 4 GiB.
        let firmware = [span(2100 * MIB, PAGE), span(1000 * MIB, PAGE)].map(|at| (at, "ACPI".to_owned()));
        let (low, high) = (span(1472 * MIB, 256 * MIB), span(126 * gib, 1824 * MIB));
        let mut server = Server {
            own: [0, 63].into(),
            dead: vec![span(MIB, low.at - MIB), span(low.end(), 3000 * MIB - low.end()), span(6 * gib, 120 * gib)],
            named: firmware.iter().cloned().chain([low, high].map(|at| (at, "System RAM".into()))).collect(),
            second: 1824 * MIB,
            ..Server::new()
        };
        let second = server.in_blocks(2 * gib);
        let (high, next) = (second.place.expect("a place"), second.low.expect("a low part"));
        assert_eq!(next, span(2736 * MIB, 256 * MIB));
        let spare: Vec<Span> = second.left.iter().flat_map(|left| left.free.clone()).collect();
        assert_eq!(spare[..2], [span(MIB, 999 * MIB), span(1000 * MIB + PAGE, 472 * MIB - PAGE)]);
        assert_eq!(spare[4..], [span(2100 * MIB + PAGE, 636 * MIB - PAGE), span(next.end(), 8 * MIB)]);
        assert!(spare.iter().all(|span| !span.touches(&next)));

        // It dies too. Below 4 GiB it had only the part it woke with, and its devices still use a page there.
        server.own = [21, 22, 23].into_iter().chain(high.at / SIZE..high.end() / SIZE).collect();
        server.dead = second.blocks.iter().map(|block| span(block.at, 2 * gib)).chain([low]).collect();
        server.named = firmware.iter().cloned().chain([next, high].map(|at| (at, "System RAM".into()))).collect();
        server.used = vec![area(low.at + 100 * MIB, PAGE)];
        assert!(server.plan().place.is_err_and(|why| why.contains("below 4 GiB no 256 MiB")));
        server.spare = spare;
        let third = server.plan();
        assert!(third.place.is_ok());
        assert_eq!(third.low, Some(span(2480 * MIB, 256 * MIB)));
        // What the first one left stands there already.
        assert!(third.left.iter().flat_map(|left| &left.free).all(|free| low.at <= free.at && free.end() <= low.end()));
        // What is kept or in use is never given out, whoever left it.
        server.kept = vec![span(2400 * MIB, 300 * MIB)];
        assert_eq!(server.plan().low, Some(span(2144 * MIB, 256 * MIB)));
    }

    /// What Linux writes behind its own memory up to the next 64 MiB (ram_alignment in arch/x86/kernel/e820.c).
    fn behind(end: u64) -> (Span, String) {
        (span(end, end.next_multiple_of(64 * MIB) - end), "RAM buffer".into())
    }

    /// Several Linuxes in a row on one server, each the second one of the one before it: how many MiB stay away after each
    /// crash. What one of them has is what its kernel's list names: whole blocks, also where devices still use a page. What
    /// stays away has to be what `raise grow` names, but for less than 1 MiB. `size` is that of the blocks of a Linux that
    /// woke in this place.
    fn row(
        size: fn(Span) -> u64,
        first: &[Span],
        firmware: &[Span],
        kept: Span,
        used: &[Area],
        next: (Span, Span),
        crashes: u32,
    ) -> Vec<u64> {
        let bytes = |all: &[Span]| all.iter().map(|span| span.bytes).sum::<u64>();
        // The installer asks for so much, and the kernel had set it aside there.
        let (mut place, mut low, second) = (next.0, Some(next.1), next.0.bytes);
        let (mut has, mut spare, mut list, mut away) = (first.to_vec(), Vec::new(), None, Vec::new());
        let mut named = 0;
        for crash in 1..=crashes {
            let size = size(place);
            let next = join(low.into_iter().chain([place]).collect());
            // Below 1 MiB each one has the same, and the list of the memory lies at the begin of its place.
            let woke = span(place.at + LIST, place.bytes - LIST);
            let mut own = join(low.into_iter().chain([woke, span(0x1000, 0x9_f000)]).collect());
            let names = firmware.iter().chain(&own).map(|span| (*span, "a name".to_owned()));
            let ends = own.iter().map(Span::end).filter(|end| *end > MIB && end % (64 * MIB) != 0);
            let plan = plan(&Known {
                size,
                own: &own.iter().flat_map(|span| span.at / size..span.end().div_ceil(size)).collect(),
                dead: &without(&without(&has, &next), &[span(0, MIB)]),
                named: &names.chain(ends.map(behind)).collect::<Vec<_>>(),
                kept: &[kept],
                used,
                spare: &spare,
                list,
                second,
            })
            .expect("a plan");
            // As raise/arm writes it down: what this one leaves, and what those before it had left without what it takes of that.
            named += plan.left.iter().map(|left| left.bytes).sum::<u64>();
            named -= bytes(&common(&spare, &plan.taken()));
            own.extend(plan.blocks.iter().map(|block| span(block.at, size)));
            has = join(own);
            list = Some(place.at);
            place = plan.place.expect("a place");
            low = plan.low;
            let all = join(has.iter().copied().chain([place]).chain(low).collect());
            assert!(without(&all, first).is_empty(), "{crash}: memory that the first one had not");
            let missing = bytes(&without(first, &all));
            assert!(missing.abs_diff(named) < MIB, "{crash}: {missing} bytes stay away, and {named} are named");
            away.push(missing / MIB);
            spare = without(&spare, &all);
            spare.extend(plan.left.iter().flat_map(|left| left.free.clone()));
            spare = join(spare);
            assert!(without(&spare, first).is_empty(), "{crash}: a later one would take what the first one had not");
        }
        away
    }

    #[test]
    fn what_linux_writes_behind_its_own_memory_is_free_for_a_later_one() {
        // A virtual server with 8448 MiB, as five crashes in a row found it. The second Linux wrote "RAM buffer" behind its
        // place from 0x1ab000000 and behind its low part, whose block ends with something of the firmware's.
        let first = [span(0x1000, 0x9_f000), span(MIB, 0x7ffd_a000 - MIB), span(0x1_8000_0000, 4352 * MIB)];
        let firmware = [span(0x7ffd_a000, 0x2_6000), span(0xfeff_c000, 0x4000)];
        let next = (span(0x1_ab00_0000, 1824 * MIB), span(0x6f00_0000, 256 * MIB));
        let away = row(|_| SIZE, &first, &firmware, span(BELOW_4G, 2048 * MIB), &[], next, 5);
        // From the second crash on it is the first block and the one with the firmware's piece, and nothing else.
        assert_eq!(away, [351, 255, 255, 255, 255]);
    }

    #[test]
    fn in_blocks_of_2_gib_a_low_piece_is_free_again_after_the_linux_that_woke_in_it() {
        // A virtual server with 66 GiB, as two crashes in a row found it. Below 4 GiB it has no whole block, so each next
        // second Linux gets its low piece out of what an earlier one left, and that lies in the block that this one woke in.
        let first = [span(0x1000, 0x9_f000), span(MIB, 0x7ffd_a000 - MIB), span(0x1_8000_0000, 0xf_8000_0000)];
        let firmware = [span(0x7ffd_a000, 0x2_6000), span(0xfeff_c000, 0x4000)];
        let next = (span(0x10_8900_0000, 1824 * MIB), span(0x6f00_0000, 256 * MIB));
        // Far more than one server will see. Each one has to find a place for the next.
        let away = row(|_| 2048 * MIB, &first, &firmware, span(BELOW_4G, 2048 * MIB), &[], next, 100);
        assert_eq!((away[0], &away[1..]), (1759, &[1535; 99][..]));
        // As eight crashes in a row went: every other one has its place below 64 GiB, and takes memory in small blocks.
        let size = |place: Span| if place.end() < SMALL_BLOCKS { SIZE } else { 2048 * MIB };
        let away = row(size, &first, &firmware, span(BELOW_4G, 2048 * MIB), &[], next, 100);
        assert_eq!((&away[..3], &away[3..]), (&[1759, 1535, 1535][..], &[1663; 97][..]));
    }

    #[test]
    fn a_low_piece_out_of_what_an_earlier_one_left_is_not_taken_from_what_this_one_leaves() {
        let gib = 1024 * MIB;
        let mut server = Server {
            own: [0, 63].into(),
            dead: vec![span(1100 * MIB, 100 * MIB), span(6 * gib, 120 * gib)],
            named: vec![(span(800 * MIB, 256 * MIB), "System RAM".into())],
            spare: vec![span(200 * MIB, 300 * MIB)],
            second: 1824 * MIB,
            ..Server::new()
        };
        let plan = server.in_blocks(2 * gib);
        assert_eq!(plan.low, Some(span(240 * MIB, 256 * MIB)));
        assert_eq!((plan.left[0].at, plan.left[0].bytes / MIB), (0, 100));
        assert_eq!(plan.left[0].free, [span(1100 * MIB, 100 * MIB)]);
        // One that lies in both is taken from each.
        server.spare = vec![span(900 * MIB, 200 * MIB)];
        server.named.clear();
        let plan = server.in_blocks(2 * gib);
        assert_eq!(plan.low, Some(span(944 * MIB, 256 * MIB)));
        assert_eq!(plan.left.iter().map(|left| left.bytes).sum::<u64>(), 0);
    }

    #[test]
    fn a_low_piece_is_never_in_a_block_that_this_linux_gets() {
        // The dead one had the first half of this block, and an earlier one had left the other half of it: now it is whole.
        let mut server = Server {
            own: [0].into(),
            dead: vec![span(MIB, 191 * MIB), span(BELOW_4G, 1024 * MIB)],
            named: Vec::new(),
            spare: vec![span(192 * MIB, 256 * MIB)],
            ..Server::new()
        };
        let plan = server.plan();
        assert_eq!(numbers(&plan)[0], 1);
        // Behind that block 192 MiB are left, which is too little.
        assert!(plan.place.is_err_and(|why| why.contains("below 4 GiB no 256 MiB")));
        assert_eq!(plan.low, None);
        // Here too, but further down there is enough in the blocks that this one woke in.
        server.dead = vec![span(MIB, 511 * MIB), span(1024 * MIB, 64 * MIB), span(BELOW_4G, 1024 * MIB)];
        server.own = [0, 1, 2, 3].into();
        server.spare = vec![span(1088 * MIB, 256 * MIB)];
        let plan = server.plan();
        assert_eq!(plan.low, Some(span(256 * MIB, 256 * MIB)));
        assert_eq!(numbers(&plan)[0], 8);
        assert!(plan.place.is_ok());
    }

    #[test]
    fn behind_the_end_of_all_memory_nothing_is_free() {
        // This Linux woke in the last piece of the memory below 4 GiB. That ends in the middle of a block.
        let mut server = Server::new();
        let end = 1000 * MIB + 5 * PAGE;
        server.own = [0, 6, 7].into();
        server.dead = vec![span(MIB, 767 * MIB), span(960 * MIB, end - 960 * MIB), span(BELOW_4G, 1024 * MIB)];
        server.named = vec![(span(768 * MIB, 192 * MIB), "System RAM".into()), behind(960 * MIB + PAGE)];
        let free = |server: &Server| server.plan().left.last().expect("the last block").free.clone();
        assert_eq!(free(&server), [span(960 * MIB, end - 960 * MIB)]);
        // Whoever else has a name there keeps it.
        server.named.push((span(970 * MIB, PAGE), "ACPI Tables".into()));
        assert_eq!(free(&server), [span(960 * MIB, 10 * MIB), span(970 * MIB + PAGE, 30 * MIB + 4 * PAGE)]);
    }

    #[test]
    fn a_low_piece_is_never_where_this_linux_wrote_a_name_itself() {
        // The kernel refuses that, also when it is only the name behind its own memory (region_intersects in next.c).
        let gib = 1024 * MIB;
        let (low, high) = (span(1480 * MIB, 256 * MIB), span(126 * gib, 1824 * MIB));
        let server = Server {
            own: [0, 63].into(),
            dead: vec![span(low.end(), 288 * MIB), span(6 * gib, 120 * gib)],
            named: vec![(low, "System RAM".into()), behind(low.end()), (high, "System RAM".into())],
            second: 1824 * MIB,
            ..Server::new()
        };
        assert_eq!(server.named[1].0.bytes, 56 * MIB);
        let plan = server.in_blocks(2 * gib);
        assert!(plan.place.is_err_and(|why| why.contains("below 4 GiB no 256 MiB")));
        assert_eq!(plan.left[0].free, [span(low.end(), 288 * MIB)]);
    }

    #[test]
    fn after_many_crashes_in_a_row_only_the_blocks_of_the_firmware_stay_away() {
        // A rented server with 32 GiB: its memory, and what its firmware and its devices have a name for. All from
        // 0xfec00000 to 14 GiB is one here: devices, the kept region and the kept disk.
        let pieces = |all: &[(u64, u64)]| all.iter().map(|(at, end)| span(*at, end - at)).collect::<Vec<_>>();
        let first = pieces(&[
            (0x1000, 0xa_0000),
            (0x10_0000, 0x7a0_0000),
            (0x8a0_0000, 0x9af_f000),
            (0xa00_0000, 0xa20_0000),
            (0xa22_0000, 0x6d96_b000),
            (0x6dba_c000, 0x8030_0000),
            (0x8030_1000, 0x8837_f000),
            (0x985f_f000, 0x99ff_9000),
            (0x3_8000_0000, 0x8_3de8_0000),
        ]);
        let firmware = pieces(&[
            (0x7a0_0000, 0x8a0_0000),
            (0x9af_f000, 0xa00_0000),
            (0xa20_0000, 0xa22_0000),
            (0x6d96_b000, 0x6dba_c000),
            (0x8030_0000, 0x8030_1000),
            (0x8837_f000, 0x985f_f000),
            (0x99ff_9000, 0x99ff_e000),
            (0xa000_0000, 0xf800_0000),
            (0xfec0_0000, 0x3_8000_0000),
            (0x8_3eec_0000, 0x8_6000_0000),
        ]);
        // The IOMMU goes on with what the first one had given it.
        let used = [area(0x4_0020_0000, 2 * MIB), area(0x4_1234_5000, 2 * PAGE), area(0x7_0000_1000, PAGE)];
        let next = (span(0x7_8900_0000, 2880 * MIB), span(0x5c00_0000, 256 * MIB));
        let away = row(|_| SIZE, &first, &firmware, span(BELOW_4G, 10240 * MIB), &used, next, 12);
        // The second one has the parts of them that it woke in. Seven blocks have something of the firmware's in them.
        assert_eq!((away[0], &away[1..]), (548, &[612; 11][..]));
    }

    #[test]
    fn a_low_piece_that_is_no_block_lies_below_the_other_one() {
        let whole = |first: u64| (first..first + 3).map(|number| number * SIZE).collect::<BTreeSet<u64>>();
        let free = [span(5 * SIZE + PAGE, 3 * SIZE - PAGE)];
        let found = place(&whole(9), &free, SIZE, 640 * MIB);
        assert_eq!(found, (Ok(span(9 * SIZE, 3 * SIZE)), Some(span(6 * SIZE, 2 * SIZE))));
        let (none, low) = place(&whole(1), &free, SIZE, 640 * MIB);
        assert!(none.is_err_and(|why| why.contains("nowhere are 640 MiB")) && low.is_none());
    }

    #[test]
    fn two_pieces_have_to_be_as_large_together_as_the_place_in_whole_blocks() {
        let gib = 1024 * MIB;
        let whole = |pieces: &[Span], size: u64| {
            pieces
                .iter()
                .flat_map(|piece| (piece.at..piece.end()).step_by(usize::try_from(size).expect("small")))
                .collect()
        };
        // 2016 MiB are 16 blocks, so each piece takes half of it.
        let mut pieces = vec![span(gib, gib), span(4 * gib, gib)];
        let found = (Ok(span(4 * gib, gib)), Some(span(gib, gib)));
        assert_eq!(place(&whole(&pieces, SIZE), &[], SIZE, 2016 * MIB), found);
        pieces.push(span(65 * gib, 4 * gib));
        assert_eq!(place(&whole(&pieces, SIZE), &[], SIZE, 2016 * MIB), found);
        // Two blocks of 2 GiB that do not touch are enough for a place that is a little larger than one.
        let pieces = [span(2 * gib, 2 * gib), span(6 * gib, 2 * gib)];
        let found = (Ok(span(6 * gib, 2 * gib)), Some(span(2 * gib, 2 * gib)));
        for second in [2100, 4096] {
            assert_eq!(place(&whole(&pieces, 2 * gib), &[], 2 * gib, second * MIB), found, "{second}");
        }
    }

    #[test]
    fn a_block_with_anything_that_has_a_name_stays() {
        let mut server = Server::new();
        server.named.push((span(2 * SIZE + 5 * PAGE, PAGE), "ACPI Tables".into()));
        server.kept = vec![span(33 * SIZE, SIZE)];
        let plan = server.plan();
        assert_eq!(numbers(&plan), [1, 3, 32, 34, 35, 36, 37, 38, 39]);
        assert!(left(&plan).contains(&(2, 128, "ACPI Tables is in it")));
        assert!(left(&plan).contains(&(33, 128, "it touches kept memory")));
    }

    #[test]
    fn a_block_with_a_gap_that_has_no_name_stays_as_a_whole() {
        let mut server = Server::new();
        // Broken or persistent memory has a name only in the Linux that the firmware started.
        let gap = 34 * SIZE + 100 * PAGE;
        let end = server.dead[2].end();
        server.dead[2] = span(BELOW_4G, gap - BELOW_4G);
        server.dead.push(span(gap + PAGE, end - gap - PAGE - 8 * PAGE));
        let plan = server.plan();
        assert_eq!(numbers(&plan), [1, 2, 3, 32, 33, 35, 36, 37, 38]);
        let why = "a part of it was no memory of the dead Linux";
        assert_eq!(left(&plan)[2..], [(34, 127, why), (39, 127, why)]);
        // No row of blocks for the next second Linux goes over them, so there is none of five.
        server.second = 640 * MIB;
        let plan = server.plan();
        assert_eq!((plan.place, plan.low), (Ok(span(36 * SIZE, 3 * SIZE)), Some(span(6 * SIZE, 2 * SIZE))));
    }

    #[test]
    fn the_list_with_which_the_dead_linux_woke_is_memory() {
        let mut server = Server::new();
        let list = 34 * SIZE;
        let end = server.dead[2].end();
        server.dead[2] = span(BELOW_4G, list - BELOW_4G);
        server.dead.push(span(list + LIST, end - list - LIST));
        server.list = Some(list);
        let plan = server.plan();
        assert_eq!(numbers(&plan), [1, 2, 3, 32, 33, 34, 35, 36, 37, 38, 39]);
        assert!(plan.blocks.iter().all(|block| block.holes.is_empty()));
        // The kernel takes whole pages for it, as a trial showed.
        assert_eq!(LIST, 225 * PAGE);
        // Larger than the kernel makes it, or somewhere else, or behind the end of all memory: that is something else.
        let block = |server: &Server| numbers(&server.plan()).contains(&34);
        server.dead[3] = span(list + LIST + 1, end - list - LIST - 1);
        assert!(!block(&server));
        server.dead[3] = span(list + LIST, end - list - LIST);
        for wrong in [None, Some(list - PAGE), Some(list + PAGE), Some(u64::MAX)] {
            server.list = wrong;
            assert!(!block(&server), "{wrong:x?}");
        }
        server.list = Some(list);
        server.dead.pop();
        assert!(!block(&server));
    }

    #[test]
    fn every_page_is_counted_once() {
        let mut server = Server::new();
        server.used = vec![area(BELOW_4G, 5 * PAGE), area(BELOW_4G + PAGE, PAGE), area(6 * SIZE, 2 * SIZE + PAGE)];
        let plan = server.plan();
        let holes = |block: &Block| block.holes.iter().map(|hole| hole.bytes).sum::<u64>();
        let taken: u64 = plan.blocks.iter().map(|block| SIZE - holes(block)).sum();
        let left: u64 = plan.left.iter().map(|left| left.bytes).sum();
        let had: u64 = server.dead.iter().map(|span| span.bytes).sum();
        // The place, and what was held back: 5 pages above, and one of the blocks below was a hole as a whole.
        assert_eq!(taken + left + plan.place.expect("a place").bytes + 5 * PAGE, had);
    }

    #[test]
    fn the_lists_of_the_kernel_are_read() {
        let text = "00000000-00000fff : Reserved\n00001000-0009fbff : System RAM\n  00001000-00001fff : x\n\
                    100000000-13fffffff : Persistent Memory (legacy)\n";
        let all = named(text).expect("a list");
        assert_eq!(all.len(), 3);
        assert_eq!(all[2], (span(BELOW_4G, 1024 * MIB), "Persistent Memory (legacy)".into()));
        assert!(named("00000000-00000000 : Reserved\n00000000-00000000 : System RAM\n").is_err());
        assert!(named("nothing\n").is_err());

        let folder = std::env::temp_dir().join(format!("raise-grow-{}", std::process::id()));
        for name in ["memory0", "memory17", "power"] {
            fs::create_dir_all(folder.join(name)).expect("a folder");
        }
        assert!(blocks(&folder).is_err());
        fs::write(folder.join("block_size_bytes"), "8000000\n").expect("a file");
        assert_eq!(blocks(&folder), Ok((SIZE, [0, 17].into())));
        fs::write(folder.join("auto_online_blocks"), "offline\n").expect("a file");
        let said = || fs::read_to_string(folder.join("auto_online_blocks")).expect("a file");
        let online = Online::set(&folder).expect("set");
        assert_eq!(said(), "online");
        drop(online);
        assert_eq!(said(), "offline");
        fs::remove_dir_all(folder).expect("removed");
    }
}
