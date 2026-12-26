//! The memory of the Linux that died, read by the one that came after it.
//!
//! Nothing here is trusted: the Linux died of something, and that may be the very thing that is read. Every address is
//! looked up in the dead kernel's own page tables before it is followed, and a place that is not there is an error.
//!
//! The kept memory is not in here: that belonged to no Linux, and is read by its physical address.

use std::cell::RefCell;
use std::collections::HashMap;
use std::fs::{DirBuilder, File};
use std::io::{self, Read, Write};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{DirBuilderExt, FileExt, OpenOptionsExt};
use std::path::Path;
use std::ptr::NonNull;

pub mod words;

/// The beginning of the kernel's code. It is moved at every start, so it tells one start from another.
const BEGINNING: &str = "_stext";

/// Memory by its physical address.
pub trait Memory {
    /// Fills `to`, or says why this place cannot be read. Memory that is not there never reads as zeros.
    fn read(&self, physical: u64, to: &mut [u8]) -> Result<(), String>;

    /// Whether all of these bytes can be read.
    fn has(&self, physical: u64, bytes: u64) -> bool;

    /// Words of 64 bits, as page tables have them.
    fn words(&self, physical: u64, count: usize) -> Result<Vec<u64>, String> {
        let mut bytes = vec![0; count * 8];
        self.read(physical, &mut bytes)?;
        Ok(bytes.as_chunks::<8>().0.iter().map(|word| u64::from_ne_bytes(*word)).collect())
    }
}

impl<M: Memory + ?Sized> Memory for &M {
    fn read(&self, physical: u64, to: &mut [u8]) -> Result<(), String> {
        (**self).read(physical, to)
    }

    fn has(&self, physical: u64, bytes: u64) -> bool {
        (**self).has(physical, bytes)
    }
}

const PAGE: u64 = 4096;
/// As much as one entry of the page tables covers in most of the kernel's memory, and as much as is mapped at once.
const LARGE: u64 = 2 << 20;
const HUGE: u64 = 1 << 30;

/// What the kernel that `told` is about says of itself under this name.
fn word<'a>(told: &'a str, name: &str) -> Option<&'a str> {
    told.lines().find_map(|line| line.strip_prefix(name)?.strip_prefix('='))
}

/// Where the code of the kernel that `told` is about began.
pub fn beginning(told: &str) -> Result<u64, String> {
    let begins = word(told, &format!("SYMBOL({BEGINNING})")).and_then(|text| u64::from_str_radix(text, 16).ok());
    begins.ok_or(format!("the dead kernel does not tell its {BEGINNING}"))
}

/// The dead Linux' kernel: its memory by the addresses that it used itself.
pub struct Dead<M> {
    memory: M,
    /// Its uppermost page table, and how many there are above each other.
    root: u64,
    levels: u32,
    /// Large pages that were looked up before.
    large: RefCell<HashMap<u64, u64>>,
}

impl<M: Memory> Dead<M> {
    /// The kernel that `told` is about, whichever it is: for what it describes there itself.
    pub fn any(memory: M, told: &str) -> Result<Self, String> {
        Self::new(memory, told, word(told, "BUILD-ID").unwrap_or_default(), beginning(told)?)
    }

    /// `told` is what the dead kernel left for readers of its memory (vmcoreinfo). It has to be the kernel with this
    /// build id (in hexadecimal digits), in the start in which its code began at this address: what is known about
    /// another one says nothing about the places in this one.
    pub fn new(memory: M, told: &str, known_build: &str, beginning: u64) -> Result<Self, String> {
        let word = |name: &str| word(told, name);
        let missing = |name: &str| format!("the dead kernel does not tell its {name}");
        let address = |name: &str| {
            let found = word(name).and_then(|text| u64::from_str_radix(text, 16).ok());
            found.ok_or_else(|| missing(name))
        };
        let number = |name: &str| word(name).and_then(|text| text.parse::<i64>().ok()).ok_or_else(|| missing(name));
        let build = word("BUILD-ID").ok_or_else(|| missing("build id"))?;
        if build != known_build {
            return Err(format!("the dead kernel is build {build}, and what is known is about {known_build}"));
        }
        if address(&format!("SYMBOL({BEGINNING})"))? != beginning {
            return Err("what is known is from another start of this server".to_owned());
        }
        if number("NUMBER(sme_mask)").is_ok_and(|mask| mask != 0) {
            return Err("the dead kernel's memory is encrypted".to_owned());
        }
        /// Where the kernel's own code is mapped (__START_KERNEL_map).
        const CODE: u64 = 0xffff_ffff_8000_0000;
        let root =
            address("SYMBOL(init_top_pgt)")?.wrapping_sub(CODE).wrapping_add_signed(number("NUMBER(phys_base)")?);
        let levels = if number("NUMBER(pgtable_l5_enabled)")? == 0 { 4 } else { 5 };
        Ok(Self { memory, root, levels, large: RefCell::default() })
    }

    /// The physical address, and how many bytes from there on are in the same page.
    fn physical(&self, address: u64) -> Result<(u64, u64), String> {
        let gone = || format!("{address:#x} is no address of the dead kernel");
        if let Some(page) = self.large.borrow().get(&(address / LARGE)) {
            return Ok((page + address % LARGE, LARGE - address % LARGE));
        }
        // The kernel's half of the addresses: every bit above those that are looked up is one.
        if address >> (11 + 9 * self.levels) != u64::MAX >> (11 + 9 * self.levels) {
            return Err(gone());
        }
        let mut table = self.root;
        for level in (0..self.levels).rev() {
            /// The bits of an entry that are an address, "is there", and "is a large page and no further table".
            const ADDRESS: u64 = 0x000f_ffff_ffff_f000;
            const THERE: u64 = 1;
            const LEAF: u64 = 1 << 7;
            let covers = PAGE << (9 * level);
            let mut entry = [0; 8];
            self.memory.read(table + address / covers % 512 * 8, &mut entry)?;
            let entry = u64::from_ne_bytes(entry);
            if entry & THERE == 0 {
                return Err(gone());
            }
            table = entry & ADDRESS;
            if level == 0 || entry & LEAF != 0 {
                if covers > HUGE {
                    return Err(gone());
                }
                let page = table & !(covers - 1);
                if covers >= LARGE {
                    self.large.borrow_mut().insert(address / LARGE, page + address % covers / LARGE * LARGE);
                }
                return Ok((page + address % covers, covers - address % covers));
            }
        }
        Err(gone())
    }

    pub fn read(&self, mut address: u64, mut to: &mut [u8]) -> Result<(), String> {
        while !to.is_empty() {
            let (physical, left) = self.physical(address)?;
            let some = to.len().min(usize::try_from(left).unwrap_or(usize::MAX));
            let (now, later) = to.split_at_mut(some);
            self.memory.read(physical, now)?;
            address = address.wrapping_add(some as u64);
            to = later;
        }
        Ok(())
    }

    pub fn u32(&self, address: u64) -> Result<u32, String> {
        let mut bytes = [0; 4];
        self.read(address, &mut bytes)?;
        Ok(u32::from_ne_bytes(bytes))
    }

    pub fn u64(&self, address: u64) -> Result<u64, String> {
        let mut bytes = [0; 8];
        self.read(address, &mut bytes)?;
        Ok(u64::from_ne_bytes(bytes))
    }
}

impl Dead<Vmcore> {
    /// The Linux that died before this one, while this one still keeps out of all of its memory.
    pub fn open(known_build: &str, beginning: u64) -> Result<Self, String> {
        let (memory, told) = Vmcore::open()?;
        Self::new(memory, &told, known_build, beginning)
    }

    /// See [`Vmcore::is_untouched`].
    pub fn is_untouched(&self) -> Result<(), String> {
        self.memory.is_untouched()
    }
}

/// Where it is written that memory of the dead Linux was given away.
pub const GIVEN: &str = "/run/raise/given";
const MEMORY: &str = "/proc/iomem";
const CARDS: &str = "/sys/bus/pci/devices";
/// How memory is named that this Linux uses: what was added to it, what virtax's module gives to machines, and the
/// place for the next second Linux.
const USED: [&str; 3] = ["System RAM", "virtax ", "Crash kernel"];

/// Has to be called by everybody who gives memory of the dead Linux away, in whatever way, before the first byte of it:
/// from then on nobody reads that memory any more. After an error none of it may be given.
pub fn give_away(what: &str) -> Result<(), String> {
    silent(Path::new(CARDS))?;
    mark(Path::new(GIVEN), what)
}

/// Whether a card of this kind, the first two bytes of its class, writes nothing into memory of its own: a bridge that only
/// passes on what others send (include/linux/pci_ids.h:58 to 67), or the IOMMU, which writes its own log. Memory of another
/// computer can lie behind the bridges after those, and a switch between graphics cards is an "other" one as well.
pub fn passes_on(kind: u32) -> bool {
    matches!(kind, 0x0600..=0x0607 | 0x0806)
}

/// A card that no driver of this Linux has taken still works with the dead one's tables. The first program took the bus
/// from it, but anybody may have given it back. `raise old` takes it away again.
fn silent(cards: &Path) -> Result<(), String> {
    for entry in std::fs::read_dir(cards).map_err(|error| format!("{}: {error}", cards.display()))? {
        let card = entry.map_err(|error| format!("{}: {error}", cards.display()))?.path();
        let failed = |error: &dyn std::fmt::Display| format!("{}: {error}", card.display());
        let class = std::fs::read_to_string(card.join("class")).map_err(|error| failed(&error))?;
        let kind = u32::from_str_radix(class.trim().trim_start_matches("0x"), 16).map_err(|error| failed(&error))? >> 8;
        if card.join("driver").exists() || passes_on(kind) {
            continue;
        }
        let mut command = [0; 2];
        let config = File::open(card.join("config")).map_err(|error| failed(&error))?;
        config.read_exact_at(&mut command, 4).map_err(|error| failed(&error))?;
        if command[0] & 4 != 0 {
            let at = card.file_name().unwrap_or_default().to_string_lossy();
            return Err(format!("card {at} has no driver here and may still write where the dead Linux told it to"));
        }
    }
    Ok(())
}

fn mark(given: &Path, what: &str) -> Result<(), String> {
    let failed = |error: io::Error| format!("{}: {error}", given.display());
    if let Some(folder) = given.parent() {
        DirBuilder::new().recursive(true).mode(0o700).create(folder).map_err(failed)?;
    }
    let mut file = File::options().create(true).append(true).mode(0o600).open(given).map_err(failed)?;
    writeln!(file, "{what}").map_err(failed)
}

fn untouched(parts: &[Part], text: &str, given: &Path) -> Result<(), String> {
    match std::fs::read_to_string(given) {
        Ok(what) => return Err(format!("memory of the dead Linux was given away already: {}", what.trim_end())),
        Err(error) if error.kind() == io::ErrorKind::NotFound => {}
        Err(error) => return Err(format!("{}: {error}", given.display())),
    }
    let own = own(text).ok_or(format!("{MEMORY} does not tell which memory this Linux uses"))?;
    let used = own
        .iter()
        .find(|(first, last)| parts.iter().any(|part| *first < part.physical + part.length && part.physical <= *last));
    used.map_or(Ok(()), |(first, _)| {
        Err(format!("the memory at {first:#x} was the dead Linux', and this one uses it already"))
    })
}

/// The first and the last byte of each piece of memory that a Linux uses.
fn own(text: &str) -> Option<Vec<(u64, u64)>> {
    let lines = text
        .lines()
        .filter(|line| line.split_once(" : ").is_some_and(|(_, what)| USED.iter().any(|name| what.starts_with(name))));
    let pieces = lines.map(|line| {
        let (first, last) = line.split_once(" : ")?.0.trim().split_once('-')?;
        let number = |text: &str| u64::from_str_radix(text, 16).ok();
        // Whoever may not know the addresses is told zeros.
        Some((number(first)?, number(last).filter(|last| *last != 0)?))
    });
    pieces.collect::<Option<Vec<_>>>().filter(|pieces| !pieces.is_empty())
}

/// The dead Linux' memory as this kernel shows it. What this Linux runs in is not in it, and neither is the first MiB.
pub struct Vmcore {
    file: File,
    parts: Vec<Part>,
    /// Pieces of the file that are mapped already, by their part and the physical address where they begin. They stay
    /// for as long as the program does: there are few, and they are only looked at.
    mapped: RefCell<HashMap<(u64, u64), NonNull<u8>>>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Part {
    physical: u64,
    length: u64,
    /// Where it begins in the file.
    at: u64,
}

const VMCORE: &str = "/proc/vmcore";

impl Vmcore {
    /// The memory, and what the dead kernel left for its readers.
    pub fn open() -> Result<(Self, String), String> {
        let opened = Self::open_at(Path::new(VMCORE))?;
        opened.0.is_untouched()?;
        Ok(opened)
    }

    pub fn open_at(path: &Path) -> Result<(Self, String), String> {
        let name = path.display();
        let failed = |error: io::Error| format!("{name}: {error}");
        let mut file = File::open(path).map_err(failed)?;
        let mut head = [0; 64];
        file.read_exact(&mut head).map_err(failed)?;
        let list = usize::from(u16::from_ne_bytes([head[56], head[57]])) * 56;
        let mut entries = vec![0; list];
        file.read_exact_at(&mut entries, long(&head, 32)).map_err(failed)?;
        let (parts, (at, length)) = parts(&head, &entries).ok_or(format!("{name} is no memory of a dead Linux"))?;
        let mut notes = vec![0; usize::try_from(length).unwrap_or(0).min(16 << 20)];
        file.read_exact_at(&mut notes, at).map_err(failed)?;
        let told = told(&notes).ok_or(format!("{name}: the dead kernel left nothing for its readers"))?;
        Ok((Self { file, parts, mapped: RefCell::default() }, told))
    }

    /// What was memory for the dead Linux: address and bytes of each piece.
    pub fn memory(&self) -> impl Iterator<Item = (u64, u64)> {
        self.parts.iter().map(|part| (part.physical, part.length))
    }

    /// Whether this Linux still keeps out of the dead one's memory. Once some of it was given away it may hold anything,
    /// so all of it has to be read before, and this has to be asked again after.
    ///
    /// The kernel names only some of the ways to use memory. Pages that a module maps without asking for them have no
    /// name, so each way has to begin with [`give_away`]. The names are looked at all the same: they do not depend on
    /// anybody who might forget that.
    pub fn is_untouched(&self) -> Result<(), String> {
        let text = std::fs::read_to_string(MEMORY).map_err(|error| format!("{MEMORY}: {error}"))?;
        untouched(&self.parts, &text, Path::new(GIVEN))
    }

    /// The memory from `physical` on that lies in one mapped piece, and its length.
    fn piece(&self, physical: u64) -> Result<(NonNull<u8>, u64), String> {
        let part = self.parts.iter().find(|part| physical.wrapping_sub(part.physical) < part.length);
        let part = part.ok_or(format!("the memory at {physical:#x} was not kept"))?;
        // The file has whole pages, also where a part begins or ends within one.
        let begin = (physical / LARGE * LARGE).max(part.physical / PAGE * PAGE);
        let end = ((physical / LARGE + 1) * LARGE).min(part.physical + part.length);
        let there = self.mapped.borrow().get(&(part.at, begin)).copied();
        let start = match there {
            Some(start) => start,
            None => {
                let length = usize::try_from((end - begin).next_multiple_of(PAGE)).unwrap_or(0);
                let at = (part.at + begin).checked_sub(part.physical).and_then(|at| libc::off_t::try_from(at).ok());
                // SAFETY: a new mapping at a place that the kernel chooses. Nothing writes this memory any more: the
                // Linux that did is dead, and this one keeps out of it.
                let start = unsafe {
                    libc::mmap(
                        std::ptr::null_mut(),
                        length,
                        libc::PROT_READ,
                        libc::MAP_PRIVATE,
                        self.file.as_raw_fd(),
                        at.unwrap_or(-1),
                    )
                };
                if start == libc::MAP_FAILED {
                    return Err(format!("the memory at {begin:#x}: {}", io::Error::last_os_error()));
                }
                let start = NonNull::new(start.cast::<u8>()).ok_or("the memory was mapped at 0")?;
                self.mapped.borrow_mut().insert((part.at, begin), start);
                start
            }
        };
        let inside = physical - begin;
        // SAFETY: `inside` is less than the length of this mapping.
        Ok((unsafe { start.add(usize::try_from(inside).unwrap_or(0)) }, end - physical))
    }
}

impl Memory for Vmcore {
    fn read(&self, mut physical: u64, mut to: &mut [u8]) -> Result<(), String> {
        while !to.is_empty() {
            let (from, left) = self.piece(physical)?;
            let some = to.len().min(usize::try_from(left).unwrap_or(usize::MAX));
            // SAFETY: `left` bytes from `from` on are mapped, `some` is not more than that, and a mapping that was just
            // made does not overlap a buffer of this program.
            unsafe { std::ptr::copy_nonoverlapping(from.as_ptr(), to.as_mut_ptr(), some) };
            physical += some as u64;
            to = &mut to[some..];
        }
        Ok(())
    }

    fn has(&self, mut physical: u64, mut bytes: u64) -> bool {
        while bytes > 0 {
            let Some(part) = self.parts.iter().find(|part| physical.wrapping_sub(part.physical) < part.length) else {
                return false;
            };
            let some = bytes.min(part.length - (physical - part.physical));
            (physical, bytes) = (physical + some, bytes - some);
        }
        true
    }
}

/// Eight bytes that are known to be there.
fn long(bytes: &[u8], at: usize) -> u64 {
    bytes.get(at..at + 8).and_then(|eight| eight.try_into().ok()).map_or(0, u64::from_ne_bytes)
}

/// The parts with memory, and where the notes are, in the list of an ELF file of memory of an x86-64 computer.
fn parts(head: &[u8], entries: &[u8]) -> Option<(Vec<Part>, (u64, u64))> {
    // 64 bits, little end first, memory of something that died, x86-64, and the length of an entry.
    let right = head.get(..6)? == b"\x7fELF\x02\x01"
        && head.get(16..20)? == [4, 0, 62, 0]
        && head.get(54..56)? == 56_u16.to_ne_bytes();
    if !right {
        return None;
    }
    let (mut parts, mut notes) = (Vec::new(), None);
    for entry in entries.as_chunks::<56>().0 {
        let kind = u32::from_ne_bytes(entry[..4].try_into().ok()?);
        let (at, physical, length) = (long(entry, 8), long(entry, 24), long(entry, 32));
        match kind {
            1 => {
                physical.checked_add(length)?;
                parts.push(Part { physical, length, at });
            }
            4 => notes = Some((at, length)),
            _ => {}
        }
    }
    Some((parts, notes?))
}

/// The text "VMCOREINFO" among the notes.
fn told(notes: &[u8]) -> Option<String> {
    let mut at = 0;
    loop {
        let word = |at: usize| Some(u32::from_ne_bytes(notes.get(at..at + 4)?.try_into().ok()?) as usize);
        let (name, length) = (word(at)?, word(at + 4)?);
        let value = at + 12 + name.next_multiple_of(4);
        if notes.get(at + 12..at + 12 + name)? == b"VMCOREINFO\0" {
            return Some(String::from_utf8_lossy(notes.get(value..value + length)?).into_owned());
        }
        at = value + length.next_multiple_of(4);
    }
}

/// A made-up dead kernel for tests: some pages of memory, and page tables that map its addresses to them.
#[cfg(any(test, feature = "made-up"))]
pub mod made_up {
    use super::*;

    #[derive(Default)]
    pub struct Pages(pub RefCell<HashMap<u64, Vec<u8>>>);

    impl Memory for Pages {
        fn read(&self, physical: u64, to: &mut [u8]) -> Result<(), String> {
            for (more, byte) in to.iter_mut().enumerate() {
                let at = physical + more as u64;
                let pages = self.0.borrow();
                let page = pages.get(&(at / PAGE)).ok_or(format!("the memory at {at:#x} was not kept"))?;
                *byte = page[usize::try_from(at % PAGE).expect("small")];
            }
            Ok(())
        }

        fn has(&self, physical: u64, bytes: u64) -> bool {
            let pages = self.0.borrow();
            bytes == 0 || (physical / PAGE..=(physical + bytes - 1) / PAGE).all(|page| pages.contains_key(&page))
        }
    }

    impl Pages {
        pub fn write(&self, physical: u64, bytes: &[u8]) {
            for (more, byte) in bytes.iter().enumerate() {
                let at = physical + more as u64;
                let mut pages = self.0.borrow_mut();
                let page = pages.entry(at / PAGE).or_insert_with(|| vec![0; PAGE as usize]);
                page[usize::try_from(at % PAGE).expect("small")] = *byte;
            }
        }
    }

    /// Where the made-up kernel has all its things: a small page, and the same again within a large one.
    pub const SMALL: u64 = 0xffff_c900_0000_3000;
    pub const IN_LARGE: u64 = 0xffff_8880_0040_0000;
    /// Their physical places.
    pub const SMALL_AT: u64 = 0x9000;
    pub const LARGE_AT: u64 = 0x60_0000;
    /// What it left for its readers, and what has to be known about it.
    pub const BUILD: &str = "ab";
    pub const BEGINS: u64 = 0xffff_ffff_8100_0000;
    pub const TOLD: &str = "BUILD-ID=ab\nSYMBOL(_stext)=ffffffff81000000\nSYMBOL(init_top_pgt)=ffffffff80001000\n\
                            NUMBER(phys_base)=4096\nNUMBER(pgtable_l5_enabled)=0\nNUMBER(sme_mask)=0\n";

    pub fn pages() -> Pages {
        let pages = Pages::default();
        let entry = |table: u64, address: u64, level: u32, value: u64| {
            pages.write(table + address / (PAGE << (9 * level)) % 512 * 8, &value.to_ne_bytes());
        };
        for (address, tables, last) in [(SMALL, [0x3000, 0x4000, 0x5000], 0), (IN_LARGE, [0x6000, 0x7000, 0], 1)] {
            entry(0x2000, address, 3, tables[0] | 1);
            entry(tables[0], address, 2, tables[1] | 1);
            entry(tables[1], address, 1, if last == 1 { LARGE_AT | 0x81 } else { tables[2] | 1 });
            if last == 0 {
                entry(tables[2], address, 0, SMALL_AT | 1);
            }
        }
        pages.write(SMALL_AT, &[0; PAGE as usize]);
        pages
    }
}

#[cfg(test)]
mod tests {
    use super::made_up::*;
    use super::*;

    fn dead(pages: &Pages) -> Dead<&Pages> {
        Dead::new(pages, TOLD, BUILD, BEGINS).expect("it is the kernel that was asked")
    }

    #[test]
    fn an_address_is_looked_up_in_the_dead_kernels_own_tables() {
        let pages = pages();
        pages.write(SMALL_AT + 8, &7_u64.to_ne_bytes());
        pages.write(LARGE_AT + PAGE - 2, &[1, 2, 3, 4]);
        let dead = dead(&pages);
        assert_eq!(dead.u64(SMALL + 8), Ok(7));
        for _ in 0..2 {
            assert_eq!(dead.u32(IN_LARGE + PAGE - 2), Ok(u32::from_ne_bytes([1, 2, 3, 4])));
        }
    }

    #[test]
    fn what_is_not_there_is_an_error_and_never_zero() {
        let pages = pages();
        let dead = dead(&pages);
        // No page there, the end of one, no kernel address, and a page whose memory was not kept.
        for address in
            [SMALL + PAGE, SMALL + PAGE - 4, 0, 0x7fff_0000_0000, 0x8000_0000_0000_0000, IN_LARGE + 0x10_0000]
        {
            assert!(dead.u64(address).is_err(), "{address:#x}");
        }
    }

    #[test]
    fn damaged_page_tables_lead_nowhere() {
        // The entry of the uppermost table for SMALL, and the one below it.
        let (first, second) = (0x2000 + SMALL / (512 * HUGE) % 512 * 8, 0x3000 + SMALL / HUGE % 512 * 8);
        let before = pages();
        assert_eq!(dead(&before).u64(SMALL), Ok(0));
        for (what, at, entry) in [
            ("a large page where there are none", first, 0x3081_u64),
            ("not there", first, 0x3000),
            ("a table that was not kept", second, 0x7f_ffff_f001),
            ("a table that leads to itself", second, 0x3001),
        ] {
            let pages = pages();
            pages.write(at, &entry.to_ne_bytes());
            assert!(dead(&pages).u64(SMALL).is_err(), "{what}");
        }
    }

    #[test]
    fn five_levels_are_walked() {
        let pages = pages();
        let told = TOLD.replace("l5_enabled)=0", "l5_enabled)=1");
        for (level, table) in [0x2000_u64, 0xa000, 0xb000, 0xc000, 0xd000].into_iter().enumerate() {
            let next = [0xa001_u64, 0xb001, 0xc001, 0xd001, SMALL_AT | 1][level];
            pages.write(table + if level == 0 { 0x110 * 8 } else { 0 }, &next.to_ne_bytes());
        }
        pages.write(SMALL_AT, &9_u64.to_ne_bytes());
        let dead = Dead::new(&pages, &told, BUILD, BEGINS).expect("it is the kernel that was asked");
        assert_eq!(dead.u64(0xff10_0000_0000_0000), Ok(9));
    }

    #[test]
    fn another_kernel_and_another_start_are_refused() {
        let pages = pages();
        let refused = |told: &str| Dead::new(&pages, told, BUILD, BEGINS).err().unwrap_or_default();
        assert!(refused(&TOLD.replace("ID=ab", "ID=cd")).contains("is build cd"));
        assert!(refused(&TOLD.replace("81000000", "91000000")).contains("another start"));
        assert!(refused(&TOLD.replace("sme_mask)=0", "sme_mask)=140737488355328")).contains("encrypted"));
        assert!(refused(&TOLD.replace("NUMBER(phys_base)", "x")).contains("phys_base"));
    }

    #[test]
    fn the_memory_that_a_linux_uses_is_told_in_bytes() {
        let text = "00000000-00000fff : Reserved\n00001000-0009fbff : System RAM\n6f000000-7effffff : System RAM (more)\n  \
                    70000000-70ffffff : Kernel code\n";
        assert_eq!(own(text), Some(vec![(0x1000, 0x9_fbff), (0x6f00_0000, 0x7eff_ffff)]));
        assert_eq!(own("00000000-00000000 : System RAM\n"), None);
        assert_eq!(own(""), None);
    }

    #[test]
    fn every_way_to_give_memory_away_ends_the_reading() {
        let parts = [(0x10_0000, 0x5ef0_0000), (0x7f00_0000, 0xfd_a000), (0x1_8000_0000, 0x4000_0000)]
            .map(|(physical, length)| Part { physical, length, at: 0 });
        // Of a second Linux, which keeps out of all that. Nobody uses what is called "RAM buffer".
        let before = "00001000-0009fbff : System RAM\n5f0e00b0-7effffff : System RAM\n7f000000-7ffd9fff : RAM buffer\n\
                      140000000-17fffffff : Persistent Memory (legacy)\n";
        let given = std::env::temp_dir().join(format!("raise-given-{}/raise/given", std::process::id()));
        assert_eq!(untouched(&parts, before, &given), Ok(()));
        for line in [
            // add_memory(), which is also what the kernel's own files for it do.
            "180000000-187ffffff : System RAM",
            // add_memory_driver_managed(), which takes no other names than such.
            "180000000-187ffffff : System RAM (virtax)",
            // Pages for machines from virtax's module.
            "180000000-187ffffff : virtax kept region",
            // The place of the next second Linux, also as a part of something else.
            "180000000-187ffffff : Reserved\n  180000000-187ffffff : Crash kernel",
        ] {
            let why = untouched(&parts, &format!("{before}{line}\n"), &given).expect_err(line);
            assert!(why.starts_with("the memory at 0x180000000 was the dead Linux'"), "{why}");
        }
        // Without a name: only the mark tells.
        mark(&given, "pages of a module").expect("a mark");
        mark(&given, "and more").expect("a second one");
        let why = untouched(&parts, before, &given).expect_err("a mark");
        assert_eq!(why, "memory of the dead Linux was given away already: pages of a module\nand more");
        let folder = given.ancestors().nth(2).expect("a folder");
        std::fs::remove_file(&given).expect("removed");
        // A mark that cannot be read is no answer.
        std::fs::create_dir(&given).expect("a folder in its place");
        assert!(untouched(&parts, before, &given).is_err() && mark(&given, "more").is_err());
        std::fs::remove_dir_all(folder).expect("removed");
    }

    #[test]
    fn a_card_with_the_dead_ones_tables_has_to_be_silent() {
        let cards = std::env::temp_dir().join(format!("raise-silent-{}", std::process::id()));
        let card = |at: &str, class: &str, command: u8, driver: bool| {
            let card = cards.join(at);
            std::fs::create_dir_all(&card).expect("a card");
            std::fs::write(card.join("class"), class).expect("class");
            std::fs::write(card.join("config"), [0, 0, 0, 0, command, 0]).expect("config");
            if driver {
                std::fs::create_dir(card.join("driver")).expect("driver");
            }
        };
        card("0000:00:00.2", "0x080600\n", 7, false);
        card("0000:00:01.0", "0x060400\n", 7, false);
        card("0000:01:00.0", "0x010802\n", 7, true);
        card("0000:02:00.0", "0x030000\n", 3, false);
        assert_eq!(silent(&cards), Ok(()));
        card("0000:03:00.0", "0x030000\n", 7, false);
        let why = silent(&cards).expect_err("it may write");
        assert!(why.starts_with("card 0000:03:00.0 has no driver here"), "{why}");
        std::fs::remove_dir_all(cards.join("0000:03:00.0")).expect("removed");
        // Behind this kind of bridge is another computer, and the power management of an old chipset has it too.
        card("0000:00:01.3", "0x068000\n", 3, false);
        assert_eq!(silent(&cards), Ok(()));
        card("0000:03:00.0", "0x068000\n", 7, false);
        assert!(silent(&cards).is_err_and(|why| why.starts_with("card 0000:03:00.0 has no driver here")));
        // One that does not tell is no answer.
        std::fs::remove_file(cards.join("0000:03:00.0/config")).expect("removed");
        assert!(silent(&cards).is_err());
        std::fs::remove_dir_all(&cards).expect("removed");
        assert!(silent(&cards).is_err());
    }

    #[test]
    fn the_files_head_names_the_memory_and_the_notes() {
        let mut head = [0; 64];
        head[..6].copy_from_slice(b"\x7fELF\x02\x01");
        (head[16], head[18], head[54]) = (4, 62, 56);
        let entry = |kind: u32, at: u64, physical: u64, length: u64| {
            let mut entry = [0; 56];
            entry[..4].copy_from_slice(&kind.to_ne_bytes());
            for (place, value) in [(8, at), (24, physical), (32, length)] {
                entry[place..place + 8].copy_from_slice(&value.to_ne_bytes());
            }
            entry
        };
        let list = [entry(4, 0x1000, 0, 0x100), entry(1, 0x2000, 0x10_0000, 0x5000)].concat();
        assert_eq!(
            parts(&head, &list),
            Some((vec![Part { physical: 0x10_0000, length: 0x5000, at: 0x2000 }], (0x1000, 0x100)))
        );
        assert_eq!(parts(&head, &list[56..]), None);
        assert_eq!(parts(&head, &[entry(4, 0, 0, 1), entry(1, 0, u64::MAX, 2)].concat()), None);
        // The memory of another kind of processor.
        let mut other = head;
        other[18] = 183;
        assert_eq!(parts(&other, &list), None);

        let mut notes = Vec::new();
        for (name, value) in [("CORE\0", "abcde"), ("VMCOREINFO\0", "A=1\nB=2\n")] {
            for word in [name.len(), value.len(), 1] {
                notes.extend(u32::try_from(word).expect("small").to_ne_bytes());
            }
            for text in [name, value] {
                notes.extend(text.as_bytes());
                notes.resize(notes.len().next_multiple_of(4), 0);
            }
        }
        assert_eq!(told(&notes).as_deref(), Some("A=1\nB=2\n"));
        assert_eq!(told(&notes[..24]), None);

        // The same as a file: two parts beside each other and one apart, all read by their physical address.
        let mut file = vec![0; 0x5000];
        let list = [
            entry(4, 0x200, 0, notes.len() as u64),
            entry(1, 0x1000, 0x10_0000, 0x1000),
            entry(1, 0x2000, 0x10_1000, 0x1000),
            entry(1, 0x3000, 0x40_0000, 0x2000),
        ];
        (head[32], head[56]) = (64, 4);
        file[..64].copy_from_slice(&head);
        file[64..64 + 4 * 56].copy_from_slice(&list.concat());
        file[0x200..0x200 + notes.len()].copy_from_slice(&notes);
        file[0x1ffc..0x2004].copy_from_slice(&7_u64.to_ne_bytes());
        file[0x4ff8..].copy_from_slice(&8_u64.to_ne_bytes());
        let path = std::env::temp_dir().join(format!("raise-dead-{}", std::process::id()));
        std::fs::write(&path, &file).expect("a file");
        let opened = Vmcore::open_at(&path);
        std::fs::remove_file(&path).expect("removed");
        let (memory, told) = opened.expect("memory of a dead Linux");
        assert_eq!(told, "A=1\nB=2\n");
        assert_eq!(memory.words(0x10_0ffc, 1), Ok(vec![7]));
        assert_eq!(memory.words(0x40_1ff0, 2), Ok(vec![0, 8]));
        assert!(memory.has(0x10_0000, 0x2000) && memory.has(0x40_0000, 0x2000) && !memory.has(0x10_0000, 0x2001));
        for hole in [0, 0xf_fffc, 0x10_1ffc, 0x40_1ffc] {
            assert!(memory.words(hole, 1).expect_err("a hole").contains("was not kept"), "{hole:#x}");
        }
        assert!(Vmcore::open_at(&path).is_err());
    }
}
