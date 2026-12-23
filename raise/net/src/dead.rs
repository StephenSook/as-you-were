//! The memory of the Linux that died, read by the one that came after it.
//!
//! Nothing here is trusted: the Linux died of something, and that may be the very thing that is read. Every address is
//! looked up in the dead kernel's own page tables before it is followed, and a place that is not there is an error.

use std::cell::RefCell;
use std::collections::HashMap;
use std::fs::File;
use std::io::{self, Read};
use std::os::fd::AsRawFd;
use std::os::unix::fs::FileExt;
use std::ptr::NonNull;

use crate::shape::{BEGINNING, Shape};

/// Memory by its physical address.
pub trait Memory {
    /// Fills `to`, or says why this place cannot be read. Memory that is not there never reads as zeros.
    fn read(&self, physical: u64, to: &mut [u8]) -> Result<(), String>;
}

const PAGE: u64 = 4096;
/// As much as one entry of the page tables covers in most of the kernel's memory, and as much as is mapped at once.
const LARGE: u64 = 2 << 20;
const HUGE: u64 = 1 << 30;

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
    /// `told` is what the dead kernel left for readers of its memory (vmcoreinfo). It has to be the kernel of `shape`,
    /// in the same start.
    pub fn new(memory: M, told: &str, shape: &Shape) -> Result<Self, String> {
        let word = |name: &str| told.lines().find_map(|line| line.strip_prefix(name)?.strip_prefix('='));
        let missing = |name: &str| format!("the dead kernel does not tell its {name}");
        let address = |name: &str| {
            let found = word(name).and_then(|text| u64::from_str_radix(text, 16).ok());
            found.ok_or_else(|| missing(name))
        };
        let number = |name: &str| word(name).and_then(|text| text.parse::<i64>().ok()).ok_or_else(|| missing(name));
        let build = word("BUILD-ID").ok_or_else(|| missing("build id"))?;
        if build != shape.build {
            return Err(format!("the dead kernel is build {build}, and what is known is about {}", shape.build));
        }
        if address(&format!("SYMBOL({BEGINNING})"))? != shape.address(BEGINNING)? {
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
    pub fn open(shape: &Shape) -> Result<Self, String> {
        let (memory, told) = Vmcore::open()?;
        let dead = Self::new(memory, &told, shape)?;
        dead.is_untouched()?;
        Ok(dead)
    }

    /// Whether this Linux still keeps out of the dead one's memory. Once it was given some of it, that may hold anything,
    /// so all of it has to be read before, and this has to be asked again after.
    pub fn is_untouched(&self) -> Result<(), String> {
        const MEMORY: &str = "/proc/iomem";
        let text = std::fs::read_to_string(MEMORY).map_err(|error| format!("{MEMORY}: {error}"))?;
        let own = own(&text).ok_or(format!("{MEMORY} does not tell which memory this Linux uses"))?;
        let given = own.iter().find(|(first, last)| {
            self.memory.parts.iter().any(|part| *first < part.physical + part.length && part.physical <= *last)
        });
        given.map_or(Ok(()), |(first, _)| {
            Err(format!("the memory at {first:#x} was the dead Linux', and this one uses it already"))
        })
    }
}

/// The first and the last byte of each piece of memory that a Linux uses as its own.
fn own(text: &str) -> Option<Vec<(u64, u64)>> {
    let lines =
        text.lines().filter(|line| line.split_once(" : ").is_some_and(|(_, what)| what.starts_with("System RAM")));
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
        let failed = |error: io::Error| format!("{VMCORE}: {error}");
        let mut file = File::open(VMCORE).map_err(failed)?;
        let mut head = [0; 64];
        file.read_exact(&mut head).map_err(failed)?;
        let list = usize::from(u16::from_ne_bytes([head[56], head[57]])) * 56;
        let mut entries = vec![0; list];
        file.read_exact_at(&mut entries, long(&head, 32)).map_err(failed)?;
        let (parts, (at, length)) = parts(&head, &entries).ok_or(format!("{VMCORE} is not laid out as expected"))?;
        let mut notes = vec![0; usize::try_from(length).unwrap_or(0).min(16 << 20)];
        file.read_exact_at(&mut notes, at).map_err(failed)?;
        let told = told(&notes).ok_or(format!("{VMCORE}: the dead kernel left nothing for its readers"))?;
        Ok((Self { file, parts, mapped: RefCell::default() }, told))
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
}

/// Eight bytes that are known to be there.
fn long(bytes: &[u8], at: usize) -> u64 {
    bytes.get(at..at + 8).and_then(|eight| eight.try_into().ok()).map_or(0, u64::from_ne_bytes)
}

/// The parts with memory, and where the notes are, in the list of an ELF file for a computer with 64 bits.
fn parts(head: &[u8], entries: &[u8]) -> Option<(Vec<Part>, (u64, u64))> {
    if head.get(..5)? != b"\x7fELF\x02" || head.get(54..56)? != 56_u16.to_ne_bytes() {
        return None;
    }
    let (mut parts, mut notes) = (Vec::new(), None);
    for entry in entries.as_chunks::<56>().0 {
        let kind = u32::from_ne_bytes(entry[..4].try_into().ok()?);
        let (at, physical, length) = (long(entry, 8), long(entry, 24), long(entry, 32));
        match kind {
            1 => parts.push(Part { physical, length, at }),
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
#[cfg(test)]
pub mod made_up {
    use super::*;

    #[derive(Default)]
    pub struct Pages(pub RefCell<HashMap<u64, Vec<u8>>>);

    impl Memory for &Pages {
        fn read(&self, physical: u64, to: &mut [u8]) -> Result<(), String> {
            for (more, byte) in to.iter_mut().enumerate() {
                let at = physical + more as u64;
                let pages = self.0.borrow();
                let page = pages.get(&(at / PAGE)).ok_or(format!("the memory at {at:#x} was not kept"))?;
                *byte = page[usize::try_from(at % PAGE).expect("small")];
            }
            Ok(())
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

    fn shape() -> Shape {
        Shape::of("ab", &[(BEGINNING, 0xffff_ffff_8100_0000)], &[])
    }

    #[test]
    fn an_address_is_looked_up_in_the_dead_kernels_own_tables() {
        let pages = pages();
        pages.write(SMALL_AT + 8, &7_u64.to_ne_bytes());
        pages.write(LARGE_AT + PAGE - 2, &[1, 2, 3, 4]);
        let dead = Dead::new(&pages, TOLD, &shape()).expect("it is the kernel that was asked");
        assert_eq!(dead.u64(SMALL + 8), Ok(7));
        for _ in 0..2 {
            assert_eq!(dead.u32(IN_LARGE + PAGE - 2), Ok(u32::from_ne_bytes([1, 2, 3, 4])));
        }
    }

    #[test]
    fn what_is_not_there_is_an_error_and_never_zero() {
        let pages = pages();
        let dead = Dead::new(&pages, TOLD, &shape()).expect("it is the kernel that was asked");
        // No page there, the end of one, no kernel address, and a page whose memory was not kept.
        for address in
            [SMALL + PAGE, SMALL + PAGE - 4, 0, 0x7fff_0000_0000, 0x8000_0000_0000_0000, IN_LARGE + 0x10_0000]
        {
            assert!(dead.u64(address).is_err(), "{address:#x}");
        }
    }

    #[test]
    fn another_kernel_and_another_start_are_refused() {
        let pages = pages();
        let refused = |told: &str| Dead::new(&pages, told, &shape()).err().unwrap_or_default();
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
    fn the_files_head_names_the_memory_and_the_notes() {
        let mut head = [0; 64];
        head[..5].copy_from_slice(b"\x7fELF\x02");
        head[54] = 56;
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
    }
}
