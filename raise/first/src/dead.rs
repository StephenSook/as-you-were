//! The memory of the Linux that died, read from the second one through /proc/vmcore. It is whole only until some of
//! it is given to this Linux. The kept region is not in it: that belongs to nobody's Linux and is read by its address.

use std::fs::File;
use std::ops::Range;
use std::os::unix::fs::FileExt;
use std::path::Path;

pub const CORE: &str = "/proc/vmcore";

/// Where the kernel's own code is mapped, before it is moved to a place that differs with each start.
const KERNEL_MAP: u64 = 0xffff_ffff_8000_0000;
const PAGE: u64 = 4096;
const PRESENT: u64 = 1;
const LARGE: u64 = 1 << 7;
/// The place in an entry of a page table.
const PLACE: u64 = 0x000f_ffff_ffff_f000;

const LOAD: u32 = 1;
const NOTE: u32 = 4;

/// Memory with physical addresses.
pub trait Memory {
    /// Whether all of these bytes are memory of the dead Linux.
    fn has(&self, at: u64, bytes: u64) -> bool;
    /// Fills `into`, or says why not. Then nothing of what is in `into` counts.
    fn read(&self, at: u64, into: &mut [u8]) -> Result<(), String>;

    /// Words of 64 bits, as page tables have them.
    fn words(&self, at: u64, count: usize) -> Result<Vec<u64>, String> {
        let mut bytes = vec![0; count * 8];
        self.read(at, &mut bytes)?;
        Ok(bytes.as_chunks::<8>().0.iter().map(|word| u64::from_le_bytes(*word)).collect())
    }
}

#[derive(Debug)]
pub struct Dead {
    core: File,
    /// Physical addresses, and where they are in the file.
    pieces: Vec<(Range<u64>, u64)>,
    /// What the dead kernel wrote down about itself, NAME=value lines.
    about: String,
    tables: u64,
    levels: u32,
}

impl Dead {
    /// The Linux that died before this one woke up.
    pub fn open() -> Result<Dead, String> {
        Dead::from(Path::new(CORE))
    }

    pub fn from(path: &Path) -> Result<Dead, String> {
        let failed = |what: &dyn std::fmt::Display| format!("{}: {what}", path.display());
        let core = File::open(path).map_err(|error| failed(&error))?;
        let mut head = [0; 64];
        core.read_exact_at(&mut head, 0).map_err(|error| failed(&error))?;
        // 64 bits, little end first, a core file, for this kind of processor.
        if head[..6] != *b"\x7fELF\x02\x01" || short(&head, 16) != 4 || short(&head, 18) != 62 {
            return Err(failed(&"is no memory of a dead Linux"));
        }
        let (mut pieces, mut about) = (Vec::new(), None);
        for number in 0..u64::from(short(&head, 56)) {
            let mut part = [0; 56];
            core.read_exact_at(&mut part, long(&head, 32) + number * 56).map_err(|error| failed(&error))?;
            let (from, at, bytes) = (long(&part, 8), long(&part, 24), long(&part, 32));
            match int(&part, 0) {
                LOAD => {
                    let end = at.checked_add(bytes).ok_or_else(|| failed(&"has a piece that ends nowhere"))?;
                    pieces.push((at..end, from));
                }
                NOTE if bytes < 1 << 26 => {
                    let mut notes = vec![0; usize::try_from(bytes).unwrap_or(0)];
                    core.read_exact_at(&mut notes, from).map_err(|error| failed(&error))?;
                    about = about.or(own_note(&notes));
                }
                _ => {}
            }
        }
        let about = about.ok_or_else(|| failed(&"the dead kernel wrote nothing about itself"))?;
        let mut dead = Dead { core, pieces, about, tables: 0, levels: 4 };
        let number = |name: &str| dead.about(name).ok_or_else(|| failed(&format_args!("{name} is missing")));
        let base: i64 = number("NUMBER(phys_base)")?.parse().map_err(|error| failed(&error))?;
        let tables = u64::from_str_radix(number("SYMBOL(init_top_pgt)")?, 16).map_err(|error| failed(&error))?;
        let levels = if number("NUMBER(pgtable_l5_enabled)")? == "1" { 5 } else { 4 };
        // With encrypted memory an address in a table has one more bit, and this Linux reads only noise.
        if dead.about("NUMBER(sme_mask)").is_some_and(|mask| mask != "0") {
            return Err(failed(&"the dead Linux' memory is encrypted"));
        }
        (dead.tables, dead.levels) = (tables.wrapping_sub(KERNEL_MAP).wrapping_add_signed(base), levels);
        Ok(dead)
    }

    /// One thing that the dead kernel wrote down about itself, for example `OSRELEASE` or `SYMBOL(_stext)`.
    pub fn about(&self, name: &str) -> Option<&str> {
        self.about.lines().find_map(|line| line.strip_prefix(name)?.strip_prefix('='))
    }

    /// Fills `into` from an address that the dead kernel used itself: of its code, of a module, of the map of all
    /// memory or of an area made of single pages (vmalloc). An address without memory behind it is an error.
    pub fn kernel(&self, at: u64, into: &mut [u8]) -> Result<(), String> {
        let (mut at, mut rest) = (at, into);
        while !rest.is_empty() {
            let (place, room) = self.place(at)?;
            let (now, later) = rest.split_at_mut(rest.len().min(usize::try_from(room).unwrap_or(usize::MAX)));
            self.read(place, now)?;
            at = at.wrapping_add(now.len() as u64);
            rest = later;
        }
        Ok(())
    }

    /// The physical address behind one of the dead kernel's own, and how many bytes from there on are in one piece.
    pub fn place(&self, at: u64) -> Result<(u64, u64), String> {
        let bits = 12 + 9 * self.levels;
        // The bits above are all like the highest one that counts.
        if (at as i64) << (64 - bits) >> (64 - bits) != at as i64 {
            return Err(format!("{at:#x} is no address"));
        }
        let mut table = self.tables;
        for level in (0..self.levels).rev() {
            let shift = 12 + 9 * level;
            let entry = self.words(table + ((at >> shift) & 511) * 8, 1)?[0];
            if entry & PRESENT == 0 {
                return Err(format!("the dead Linux had nothing at {at:#x}"));
            }
            if level == 0 || (level < 3 && entry & LARGE != 0) {
                let size = PAGE << (9 * level);
                return Ok(((entry & PLACE & !(size - 1)) + (at & (size - 1)), size - (at & (size - 1))));
            }
            table = entry & PLACE;
        }
        unreachable!("the last level always returns")
    }
}

impl Memory for Dead {
    fn has(&self, at: u64, bytes: u64) -> bool {
        let (mut at, mut rest) = (at, bytes);
        while rest > 0 {
            let Some((piece, _)) = self.pieces.iter().find(|(piece, _)| piece.contains(&at)) else { return false };
            let now = rest.min(piece.end - at);
            (at, rest) = (at + now, rest - now);
        }
        true
    }

    fn read(&self, at: u64, into: &mut [u8]) -> Result<(), String> {
        let (mut at, mut rest) = (at, into);
        while !rest.is_empty() {
            let (piece, from) = self
                .pieces
                .iter()
                .find(|(piece, _)| piece.contains(&at))
                .ok_or_else(|| format!("{at:#x} is no memory of the dead Linux"))?;
            let room = usize::try_from(piece.end - at).unwrap_or(usize::MAX);
            let (now, later) = rest.split_at_mut(rest.len().min(room));
            self.core
                .read_exact_at(now, from + (at - piece.start))
                .map_err(|error| format!("the dead Linux' memory at {at:#x}: {error}"))?;
            at += now.len() as u64;
            rest = later;
        }
        Ok(())
    }
}

/// What the kernel wrote about itself, among the notes about its processors.
fn own_note(notes: &[u8]) -> Option<String> {
    let mut at = 0;
    while at + 12 <= notes.len() {
        let (name, text) = (int(notes, at) as usize, int(notes, at + 4) as usize);
        let from = at + 12 + name.next_multiple_of(4);
        if notes.get(at + 12..)?.starts_with(b"VMCOREINFO\0") {
            return Some(String::from_utf8_lossy(notes.get(from..from + text)?).into_owned());
        }
        at = from + text.next_multiple_of(4);
    }
    None
}

fn short(bytes: &[u8], at: usize) -> u16 {
    u16::from_le_bytes([bytes[at], bytes[at + 1]])
}

fn int(bytes: &[u8], at: usize) -> u32 {
    u32::from(short(bytes, at)) | u32::from(short(bytes, at + 2)) << 16
}

fn long(bytes: &[u8], at: usize) -> u64 {
    u64::from(int(bytes, at)) | u64::from(int(bytes, at + 4)) << 32
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicU32, Ordering};

    /// Two pieces of memory, from 0x10000 and from 0x40000, sixteen pages each, with the kernel's tables in the first.
    const FIRST: u64 = 0x10000;
    const SECOND: u64 = 0x40000;
    const SIZE: usize = 0x10000;

    struct Core(PathBuf, Vec<u8>);

    impl Core {
        fn new(about: &str) -> Core {
            static NEXT: AtomicU32 = AtomicU32::new(0);
            let name = format!("raise-core-{}-{}", std::process::id(), NEXT.fetch_add(1, Ordering::Relaxed));
            let mut notes = Vec::new();
            for (name, text) in [("CORE", &b"xyz"[..]), ("VMCOREINFO", about.as_bytes())] {
                notes.extend((name.len() as u32 + 1).to_le_bytes());
                notes.extend((text.len() as u32).to_le_bytes());
                notes.extend([0; 4]);
                for part in [[name.as_bytes(), b"\0"].concat(), text.to_vec()] {
                    notes.extend(&part);
                    notes.resize(notes.len().next_multiple_of(4), 0);
                }
            }
            let mut file = vec![0; 0x1000];
            file[..6].copy_from_slice(b"\x7fELF\x02\x01");
            file[16] = 4;
            file[18] = 62;
            file[32] = 64;
            file[56] = 3;
            for (number, (kind, from, at, bytes)) in [
                (NOTE, 0x800, 0, notes.len() as u64),
                (LOAD, 0x1000, FIRST, SIZE as u64),
                (LOAD, 0x1000 + SIZE as u64, SECOND, SIZE as u64),
            ]
            .into_iter()
            .enumerate()
            {
                let part = 64 + number * 56;
                file[part..part + 4].copy_from_slice(&u32::to_le_bytes(kind));
                for (to, value) in [(8, from), (24, at), (32, bytes)] {
                    file[part + to..part + to + 8].copy_from_slice(&u64::to_le_bytes(value));
                }
            }
            file[0x800..0x800 + notes.len()].copy_from_slice(&notes);
            file.resize(0x1000 + 2 * SIZE, 0);
            Core(std::env::temp_dir().join(name), file)
        }

        fn put(&mut self, at: u64, bytes: &[u8]) {
            let from = if at >= SECOND { at - SECOND + SIZE as u64 } else { at - FIRST } as usize + 0x1000;
            self.1[from..from + bytes.len()].copy_from_slice(bytes);
        }

        fn entry(&mut self, table: u64, number: u64, value: u64) {
            self.put(table + number * 8, &value.to_le_bytes());
        }

        fn dead(&self) -> Result<Dead, String> {
            fs::write(&self.0, &self.1).expect("a core file");
            Dead::from(&self.0)
        }
    }

    impl Drop for Core {
        fn drop(&mut self) {
            drop(fs::remove_file(&self.0));
        }
    }

    /// The kernel lies at 0x10000 and its first table is its first page.
    const ABOUT: &str = "OSRELEASE=7.0.0\nNUMBER(phys_base)=-16711680\nSYMBOL(init_top_pgt)=ffffffff81000000\n\
                         NUMBER(pgtable_l5_enabled)=0\nNUMBER(sme_mask)=0\n";
    const HIGH: u64 = 1 << 63;

    #[test]
    fn memory_is_read_by_its_physical_address() {
        let mut core = Core::new(ABOUT);
        core.put(FIRST + 0x5000, b"here");
        core.put(SECOND + 0xfffc, b"last");
        let dead = core.dead().expect("a dead Linux");
        assert_eq!(dead.about("OSRELEASE"), Some("7.0.0"));
        assert_eq!(dead.about("RELEASE"), None);
        let mut text = [0; 4];
        dead.read(FIRST + 0x5000, &mut text).expect("memory");
        assert_eq!(&text, b"here");
        dead.read(SECOND + 0xfffc, &mut text).expect("memory");
        assert_eq!(&text, b"last");
        assert!(dead.has(FIRST, SIZE as u64) && !dead.has(FIRST, SIZE as u64 + 1) && !dead.has(FIRST - 1, 2));
        for at in [0, FIRST - 1, FIRST + SIZE as u64 - 2, SECOND - 1, SECOND + 0xfffe] {
            assert!(dead.read(at, &mut text).expect_err("a hole").contains("is no memory of the dead Linux"));
        }
    }

    #[test]
    fn pages_that_are_not_beside_each_other_are_one_area_to_the_dead_kernel() {
        let mut core = Core::new(ABOUT);
        let (high, middle, low) = (FIRST + 0x1000, FIRST + 0x2000, FIRST + 0x3000);
        // The area 0xffffc90000000000, where vmalloc begins.
        core.entry(FIRST, 0x192, high | 3 | HIGH);
        core.entry(high, 0, middle | 3);
        core.entry(middle, 0, low | 3);
        core.entry(low, 0, (SECOND + 0x4000) | 3 | HIGH);
        core.entry(low, 1, (FIRST + 0x7000) | 3 | HIGH);
        // Bit 8 without the first one: a page that is taken away for a while.
        core.entry(low, 2, (FIRST + 0x8000) | 1 << 8);
        core.put(SECOND + 0x4ffe, b"ab");
        core.put(FIRST + 0x7000, b"cd");
        let dead = core.dead().expect("a dead Linux");
        let mut text = [0; 4];
        dead.kernel(0xffff_c900_0000_0ffe, &mut text).expect("both pages");
        assert_eq!(&text, b"abcd");
        for hole in [0xffff_c900_0000_2000, 0xffff_c900_0000_1ffe, 0xffff_c900_0020_0000, 0xffff_8000_0000_0000] {
            let why = dead.kernel(hole, &mut text).expect_err("a hole");
            assert!(why.contains("the dead Linux had nothing at"), "{why}");
        }
        assert!(dead.kernel(0x0000_c900_0000_0000, &mut text).expect_err("no address").contains("is no address"));
    }

    #[test]
    fn large_pages_count_too() {
        let mut core = Core::new(ABOUT);
        core.entry(FIRST, 0x111, (FIRST + 0x1000) | 3);
        core.entry(FIRST + 0x1000, 0, (FIRST + 0x2000) | 3);
        // Two MiB from address 0, and in the next entry of the table above a whole GiB.
        core.entry(FIRST + 0x2000, 0, LARGE | 3 | 1 << 12);
        core.entry(FIRST + 0x1000, 1, LARGE | 3);
        core.put(SECOND + 0x123, b"far");
        let dead = core.dead().expect("a dead Linux");
        let mut text = [0; 3];
        for base in [0xffff_8880_0000_0000_u64, 0xffff_8880_4000_0000] {
            dead.kernel(base + SECOND + 0x123, &mut text).expect("a large page");
            assert_eq!(&text, b"far");
        }
        assert_eq!(dead.place(0xffff_8880_0000_1000), Ok((0x1000, 0x1f_f000)));
        assert_eq!(dead.place(0xffff_8880_4000_1000), Ok((0x1000, 0x3fff_f000)));
    }

    #[test]
    fn five_levels_are_walked() {
        let mut core = Core::new(&ABOUT.replace("l5_enabled)=0", "l5_enabled)=1"));
        for level in 0..4 {
            core.entry(FIRST + level * 0x1000, if level == 0 { 0x111 } else { 0 }, (FIRST + (level + 1) * 0x1000) | 3);
        }
        core.entry(FIRST + 0x4000, 0, SECOND | 3);
        core.put(SECOND, b"deep");
        let mut text = [0; 4];
        core.dead().expect("a dead Linux").kernel(0xff11_0000_0000_0000, &mut text).expect("five levels");
        assert_eq!(&text, b"deep");
    }

    #[test]
    fn a_file_that_is_no_dead_linux_is_refused() {
        for (about, why) in [
            (ABOUT.replace("sme_mask)=0", "sme_mask)=800000000000"), "encrypted"),
            (ABOUT.replace("init_top_pgt", "other"), "SYMBOL(init_top_pgt) is missing"),
            (ABOUT.replace("NUMBER(phys_base)", "phys"), "NUMBER(phys_base) is missing"),
        ] {
            let error = Core::new(&about).dead().expect_err("not one to read");
            assert!(error.contains(why), "{error}");
        }
        let mut core = Core::new(ABOUT);
        core.1[18] = 183;
        assert!(core.dead().expect_err("another processor").contains("is no memory of a dead Linux"));
        core.1.truncate(100);
        core.1[18] = 62;
        assert!(core.dead().is_err());
        assert!(Dead::from(Path::new("/none")).is_err());
    }
}
