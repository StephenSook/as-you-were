//! The IOMMU does not stop with the Linux that died, and the second one goes on with what it finds: it keeps the table
//! of all devices, the ring of commands and the log, and a device that has no driver here keeps its page tables. All
//! of that lies in the dead Linux' memory. Whoever gives that memory away has to leave every one of these areas out,
//! or a device writes wherever the new owner's data happen to point.

use std::collections::{BTreeMap, BTreeSet};
use std::fs::File;
use std::io;
use std::os::fd::AsRawFd;
use std::path::Path;

use raise_dead::Memory;

/// The firmware's list of AMD's IOMMUs, and of Intel's.
const AMD: &str = "/sys/firmware/acpi/tables/IVRS";
const INTEL: &str = "/sys/firmware/acpi/tables/DMAR";
/// Every IOMMU that a driver of Linux has, of whatever kind.
const AT_WORK: &str = "/sys/class/iommu";

const PAGE: u64 = 4096;
/// The place in a register or in an entry of a table.
const PLACE: u64 = 0x000f_ffff_ffff_f000;
/// More tables than any server has, so the way through them has lost itself.
const MOST: usize = 1 << 20;

/// Registers, by their offset.
const DEVICES: u64 = 0x00;
const CONTROL: u64 = 0x18;
/// Rings that the IOMMU reads or writes: their registers have the size in the same bits.
const RINGS: [(u64, &str); 4] =
    [(0x08, "ring of commands"), (0x10, "log of events"), (0x38, "log of page requests"), (0xe0, "log of interrupts")];
/// With SNP, the page into which it writes that a command is done. Linux after a crash goes on with the dead one's page.
/// Without SNP it is the begin of a range that the firmware set, so it is left out whatever the features say: Linux takes
/// them from the firmware's list, and that may say something else than the register.
const DONE: u64 = 0x20;
/// Where it writes how far the log of interrupts is.
const LOG_END: u64 = 0xe8;

/// Memory of the dead Linux that is still in use, in whole pages.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord)]
pub struct Area {
    pub at: u64,
    pub bytes: u64,
    pub what: String,
}

/// Every area of the dead Linux' memory that an IOMMU of this server still uses. An error means that nobody knows, and
/// then none of that memory may be given away.
pub fn areas(dead: &dyn Memory) -> Result<Vec<Area>, String> {
    if Path::new(INTEL).exists() {
        return Err("the tables of Intel's IOMMU are not read yet".into());
    }
    let list = match std::fs::read(AMD) {
        Ok(list) => list,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return unlisted(Path::new(AT_WORK)),
        Err(error) => return Err(format!("{AMD}: {error}")),
    };
    let mut all = Vec::new();
    for (at, segment) in units(&list)? {
        all.extend(of_one(&|register| self::register(at + register), &outside, dead, segment)?);
    }
    Ok(join(all))
}

/// On a server where the firmware has neither list: no area when Linux has no IOMMU either.
fn unlisted(at_work: &Path) -> Result<Vec<Area>, String> {
    let failed = |error: io::Error| format!("{}: {error}", at_work.display());
    let mut units = match std::fs::read_dir(at_work) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        units => units.map_err(failed)?,
    };
    match units.next().transpose().map_err(failed)? {
        Some(unit) => Err(format!("the tables of the IOMMU {} are not read yet", unit.file_name().display())),
        None => Ok(Vec::new()),
    }
}

/// The address and the PCI segment of each IOMMU on the firmware's list. It names one several times, in older and
/// newer words.
fn units(list: &[u8]) -> Result<BTreeSet<(u64, u16)>, String> {
    let cut = || format!("{AMD} ends in the middle");
    let mut units = BTreeSet::new();
    let mut at = 48;
    while at < list.len() {
        let block = &list[at..];
        let length = usize::from(u16::from_le_bytes([*block.get(2).ok_or_else(cut)?, *block.get(3).ok_or_else(cut)?]));
        if length < 4 || block.len() < length {
            return Err(cut());
        }
        if matches!(block[0], 0x10 | 0x11 | 0x40) {
            let place = block[..length].get(8..16).ok_or_else(cut)?.try_into().map_err(|_| cut())?;
            let segment = block[..length].get(16..18).ok_or_else(cut)?;
            units.insert((u64::from_le_bytes(place), u16::from_le_bytes([segment[0], segment[1]])));
        }
        at += length;
    }
    if units.is_empty() { Err(format!("{AMD} names no IOMMU")) } else { Ok(units) }
}

/// One register of a device, by its physical address.
fn register(at: u64) -> Result<u64, String> {
    Ok(outside(at, 1).map_err(|error| format!("register {error}"))?[0])
}

/// Words that are neither the dead Linux' memory nor this one's own: the kernel refuses to show its own here.
fn outside(at: u64, count: usize) -> Result<Vec<u64>, String> {
    let failed = |error: io::Error| format!("{at:#x}: {error}");
    let file = File::open("/dev/mem").map_err(failed)?;
    let page = libc::off_t::try_from(at & !(PAGE - 1)).map_err(|error| format!("{at:#x}: {error}"))?;
    let from = (at % PAGE) as usize;
    let size = (from + count * 8).next_multiple_of(PAGE as usize);
    // SAFETY: a new mapping, only for reading; the kernel refuses a place that may not be mapped.
    let map =
        unsafe { libc::mmap(std::ptr::null_mut(), size, libc::PROT_READ, libc::MAP_SHARED, file.as_raw_fd(), page) };
    if map == libc::MAP_FAILED {
        return Err(failed(io::Error::last_os_error()));
    }
    // SAFETY: inside what is mapped above, and everything that is read here lies on a border of eight bytes.
    let word = |number: usize| unsafe { map.cast::<u8>().add(from + number * 8).cast::<u64>().read_volatile() };
    let words = (0..count).map(word).collect();
    // SAFETY: the mapping made above, of which nothing is used any more.
    unsafe { libc::munmap(map, size) };
    Ok(words)
}

/// What one IOMMU uses. What does not lie in the dead Linux' memory is this Linux' own, or it is from a Linux before the
/// dead one, which never got it: left out both.
fn of_one(
    register: &dyn Fn(u64) -> Result<u64, String>,
    outside: &dyn Fn(u64, usize) -> Result<Vec<u64>, String>,
    dead: &dyn Memory,
    segment: u16,
) -> Result<Vec<Area>, String> {
    let control = register(CONTROL)?;
    if control & 1 == 0 {
        return Ok(Vec::new());
    }
    if control >> 34 & 7 != 0 {
        return Err("the IOMMU's table of devices is in several pieces, which are not read yet".into());
    }
    let mut areas = Vec::new();
    let mut add = |at: u64, bytes: u64, what: String| {
        if dead.has(at, bytes) {
            areas.push(Area { at, bytes, what });
        } else {
            // The dead one may have had a part of it.
            let pages = (at..at + bytes).step_by(PAGE as usize).filter(|page| dead.has(*page, PAGE));
            areas.extend(pages.map(|at| Area { at, bytes: PAGE, what: what.clone() }));
        }
    };
    for (ring, what) in RINGS {
        let value = register(ring)?;
        if value & PLACE != 0 {
            add(value & PLACE, (16 << (value >> 56 & 15)).max(PAGE), what.into());
        }
    }
    for (place, what) in [(DONE, "page for finished commands"), (LOG_END, "end of the log of interrupts")] {
        let page = register(place)? & PLACE;
        if page != 0 {
            add(page, PAGE, what.into());
        }
    }

    let value = register(DEVICES)?;
    let (table, bytes) = (value & PLACE, ((value & 511) + 1) * PAGE);
    let words = usize::try_from(bytes / 8).map_err(|error| error.to_string())?;
    let entries = if dead.has(table, bytes) {
        dead.words(table, words)?
    } else {
        // Each second Linux goes on with the table that it finds. A copy in this Linux' own memory cannot be read.
        outside(table, words).map_err(|error| {
            format!("the IOMMU's table of devices is not in the dead Linux' memory and cannot be read: {error}")
        })?
    };
    add(table, bytes, "table of devices".into());

    // Several devices may share the same tables.
    let (mut pages, mut interrupts) = (BTreeMap::new(), BTreeMap::new());
    for (number, entry) in entries.as_chunks::<4>().0.iter().enumerate() {
        let name = || format!("{segment:04x}:{:02x}:{:02x}.{}", number >> 8, number >> 3 & 31, number & 7);
        if entry[0] & 3 == 3 {
            if entry[0] >> 55 & 1 != 0 {
                return Err(format!("{} has page tables of a kind that is not read yet", name()));
            }
            let levels = entry[0] >> 9 & 7;
            if levels == 7 {
                return Err(format!("{} has page tables with seven levels, which there are not", name()));
            }
            if levels != 0 {
                pages.entry((entry[0] & PLACE, levels)).or_insert_with(Vec::new).push(name());
            }
        }
        if entry[2] & 1 != 0 {
            let place = entry[2] & 0x000f_ffff_ffff_ffc0;
            // An entry has 4 or 16 bytes, and the larger one is never too small.
            let bytes = 16 << (entry[2] >> 1 & 15);
            interrupts.entry((place, bytes)).or_insert_with(Vec::new).push(name());
        }
    }
    for ((place, bytes), names) in interrupts {
        let from = place & !(PAGE - 1);
        add(from, (place + bytes).next_multiple_of(PAGE) - from, format!("interrupts of {}", some(&names)));
    }
    let mut seen = BTreeSet::new();
    for ((place, levels), names) in pages {
        let names = some(&names);
        let mut open = vec![(place, levels)];
        while let Some((place, level)) = open.pop() {
            if !dead.has(place, PAGE) || !seen.insert(place) {
                continue;
            }
            if seen.len() > MOST {
                return Err(format!("the page tables of {names} have no end"));
            }
            add(place, PAGE, format!("page tables of {names}"));
            for entry in dead.words(place, 512)? {
                let next = entry >> 9 & 7;
                // 0 and 7 are memory, of one size or of another.
                if entry & 1 == 0 || matches!(next, 0 | 7) {
                    continue;
                }
                if next >= level {
                    return Err(format!("the page tables of {names} are damaged at {place:#x}"));
                }
                open.push((entry & PLACE, next));
            }
        }
    }
    Ok(areas)
}

/// The first few names, and how many more there are.
fn some(names: &[String]) -> String {
    match names.len() {
        0..=4 => names.join(", "),
        count => format!("{} and {} more", names[..4].join(", "), count - 4),
    }
}

/// Areas of the same thing that touch become one.
fn join(mut areas: Vec<Area>) -> Vec<Area> {
    areas.sort();
    let mut all: Vec<Area> = Vec::new();
    for area in areas {
        match all.last_mut() {
            Some(last) if last.at + last.bytes >= area.at && last.what == area.what => {
                last.bytes = last.bytes.max(area.at + area.bytes - last.at);
            }
            _ => all.push(area),
        }
    }
    all
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 1 MiB of a dead Linux' memory from this address on.
    const FROM: u64 = 0x10_0000;
    const SIZE: usize = 0x10_0000;
    /// Where its table of devices is: for the devices of the first two buses.
    const TABLE: u64 = FROM;
    /// A table that the dead Linux had found and never got.
    const OLDER: u64 = 0x7200_0000;

    /// An entry of a page table, at this place from the start of the memory, with the level of what it names.
    fn entry(place: u64, level: u64) -> u64 {
        (FROM + place) | (level << 9) | 1
    }

    /// A register with a ring of 512 entries of 16 bytes.
    fn ring(place: u64) -> u64 {
        (FROM + place) | (9 << 56)
    }

    struct Tables {
        memory: Vec<u8>,
        registers: BTreeMap<u64, u64>,
    }

    impl Memory for Tables {
        fn has(&self, at: u64, bytes: u64) -> bool {
            at >= FROM && at + bytes <= FROM + SIZE as u64
        }

        fn read(&self, at: u64, into: &mut [u8]) -> Result<(), String> {
            let from = (at - FROM) as usize;
            into.copy_from_slice(self.memory.get(from..from + into.len()).ok_or("outside")?);
            Ok(())
        }
    }

    impl Tables {
        fn new() -> Tables {
            let registers = BTreeMap::from([
                (DEVICES, TABLE | 3),
                (CONTROL, 1),
                (0x08, ring(0x8000)),
                (0x10, ring(0xa000)),
                (0x38, 0),
                (DONE, 0),
                (0xe0, 0),
                (LOG_END, 0),
            ]);
            Tables { memory: vec![0; SIZE], registers }
        }

        fn word(&mut self, at: u64, value: u64) {
            let from = (at - FROM) as usize;
            self.memory[from..from + 8].copy_from_slice(&value.to_le_bytes());
        }

        fn device(&mut self, number: u64, word: u64, value: u64) {
            self.word(TABLE + number * 32 + word * 8, value);
        }

        fn register(&mut self, at: u64, value: u64) {
            self.registers.insert(at, value);
        }

        fn areas(&self) -> Result<Vec<String>, String> {
            let register = |at| self.registers.get(&at).copied().ok_or("no register".into());
            // From a Linux before the dead one: the first device has page tables of the dead one, the second its own.
            let older = |at, count| {
                let mut words = vec![0; count];
                words[0] = entry(0x20000, 1) | 2;
                words[4] = 0x7100_0203;
                if at == OLDER { Ok(words) } else { Err(format!("{at:#x}: not permitted")) }
            };
            let areas = of_one(&register, &older, self, 0)?;
            Ok(join(areas).iter().map(|area| format!("{:#x} {:#x} {}", area.at, area.bytes, area.what)).collect())
        }
    }

    const ALWAYS: [&str; 3] =
        ["0x100000 0x4000 table of devices", "0x108000 0x2000 ring of commands", "0x10a000 0x2000 log of events"];

    #[test]
    fn one_that_no_list_names_is_not_taken_for_none() {
        let folder = std::env::temp_dir().join(format!("raise-iommu-{}", std::process::id()));
        assert_eq!(unlisted(&folder), Ok(Vec::new()));
        std::fs::create_dir_all(&folder).expect("a folder");
        assert_eq!(unlisted(&folder), Ok(Vec::new()));
        std::fs::create_dir(folder.join("virtio0")).expect("a folder");
        let there = unlisted(&folder);
        std::fs::remove_dir_all(&folder).expect("removed");
        assert!(there.as_ref().is_err_and(|why| why.contains("virtio0")), "{there:?}");
    }

    #[test]
    fn a_table_with_nothing_behind_it() {
        let mut tables = Tables::new();
        // Devices that write without any table.
        (0..512).for_each(|number| tables.device(number, 0, 3));
        assert_eq!(tables.areas().expect("areas"), ALWAYS);
        tables.register(CONTROL, 0);
        assert_eq!(tables.areas(), Ok(Vec::new()));
    }

    #[test]
    fn the_page_that_says_how_far_the_commands_are_stays_away() {
        let mut tables = Tables::new();
        tables.register(DONE, FROM + 0x3_0000);
        let areas = tables.areas().expect("areas");
        assert_eq!(areas[..3], ALWAYS);
        assert_eq!(areas[3..], ["0x130000 0x1000 page for finished commands"]);
        // One of this Linux' own, or of a Linux before the dead one.
        tables.register(DONE, 0x7000_0000);
        assert_eq!(tables.areas().expect("areas"), ALWAYS);
    }

    #[test]
    fn page_tables_are_followed_to_their_end() {
        let mut tables = Tables::new();
        // 00:04.0 has three levels, of which one is left out, and 01:00.1 shares them.
        for number in [0x20, 0x101] {
            tables.device(number, 0, entry(0x20000, 3) | 2);
        }
        tables.word(FROM + 0x20000, entry(0x30000, 2));
        tables.word(FROM + 0x20ff8, entry(0x31000, 1));
        tables.word(FROM + 0x30008, entry(0x32000, 1));
        // Memory, in both words for it, and an entry that is empty.
        tables.word(FROM + 0x32000, entry(0x50000, 0));
        tables.word(FROM + 0x31000, entry(0x60000, 7));
        tables.word(FROM + 0x31008, entry(0x70000, 1) & !1);
        // 00:05.0 has its tables in this Linux' own memory.
        tables.device(0x28, 0, 0x7000_0603);
        // 00:06.0 has 512 interrupts, in the middle of a page.
        tables.device(0x30, 2, (FROM + 0x40800) | (9 << 1) | 1);
        let mut want: Vec<String> = ALWAYS.map(str::to_owned).to_vec();
        want.extend([
            "0x120000 0x1000 page tables of 0000:00:04.0, 0000:01:00.1".into(),
            "0x130000 0x3000 page tables of 0000:00:04.0, 0000:01:00.1".into(),
            "0x140000 0x3000 interrupts of 0000:00:06.0".into(),
        ]);
        assert_eq!(tables.areas().expect("areas"), want);
    }

    #[test]
    fn a_table_from_before_the_dead_linux_is_read_where_it_is() {
        let mut tables = Tables::new();
        tables.register(DEVICES, OLDER | 3);
        assert_eq!(
            tables.areas().expect("areas"),
            [ALWAYS[1], ALWAYS[2], "0x120000 0x1000 page tables of 0000:00:00.0"]
        );
        // The dead one had only the first half of it.
        tables.register(DEVICES, (FROM + SIZE as u64 - 0x2000) | 3);
        assert!(tables.areas().is_err());
        let halves = |at, _| Ok(vec![0; if at == FROM + SIZE as u64 - 0x2000 { 0x800 } else { 0 }]);
        let register = |at| tables.registers.get(&at).copied().ok_or("no register".into());
        let areas = join(of_one(&register, &halves, &tables, 0).expect("areas"));
        let table = areas.iter().find(|area| area.what == "table of devices").expect("its part");
        assert_eq!((table.at, table.bytes), (FROM + SIZE as u64 - 0x2000, 0x2000));
    }

    #[test]
    fn what_cannot_be_read_is_an_error() {
        let broken = |change: &dyn Fn(&mut Tables)| {
            let mut tables = Tables::new();
            tables.device(0x20, 0, entry(0x20000, 3) | 2);
            change(&mut tables);
            tables.areas().expect_err("nobody knows")
        };
        // A table that names itself would never end.
        let why = broken(&|tables| tables.word(FROM + 0x20000, entry(0x20000, 3)));
        assert_eq!(why, "the page tables of 0000:00:04.0 are damaged at 0x120000");
        assert!(
            broken(&|tables| tables.device(0x21, 0, (1 << 55) | 3)).contains("0000:00:04.1 has page tables of a kind")
        );
        assert!(broken(&|tables| tables.device(0x21, 0, 0xe03)).contains("seven levels"));
        assert!(broken(&|tables| tables.register(CONTROL, (1 << 34) | 1)).contains("several pieces"));
        let why = broken(&|tables| tables.register(DEVICES, 0x7000_0003));
        assert!(
            why.ends_with("is not in the dead Linux' memory and cannot be read: 0x70000000: not permitted"),
            "{why}"
        );
        assert_eq!(broken(&|tables| tables.registers.retain(|at, _| *at != 0x10)), "no register");
    }

    #[test]
    fn the_firmware_names_each_one_once_or_more() {
        let block = |kind: u8, place: u64, segment: u16, length: u16| {
            let mut block = vec![0; usize::from(length)];
            block[0] = kind;
            block[2..4].copy_from_slice(&length.to_le_bytes());
            block[8..16].copy_from_slice(&place.to_le_bytes());
            block[16..18].copy_from_slice(&segment.to_le_bytes());
            block
        };
        let list = |blocks: &[Vec<u8>]| [vec![0; 48], blocks.concat()].concat();
        let two = [
            block(0x10, 0xfd00_0000, 0, 40),
            block(0x11, 0xfd00_0000, 0, 56),
            block(0x21, 0x1234, 9, 32),
            block(0x40, 0xfe00_0000, 1, 64),
        ];
        assert_eq!(units(&list(&two)), Ok(BTreeSet::from([(0xfd00_0000, 0), (0xfe00_0000, 1)])));
        let all = list(&two);
        for end in [all.len() - 1, 50, 60] {
            assert!(units(&all[..end]).expect_err("cut").contains("ends in the middle"), "{end}");
        }
        assert!(units(&list(&[])).expect_err("none").contains("names no IOMMU"));
        assert!(units(&list(&[block(0x21, 1, 0, 32)])).is_err());
    }

    #[test]
    fn only_a_few_names_are_said() {
        let names: Vec<String> = (0..6).map(|number| number.to_string()).collect();
        assert_eq!(some(&names[..4]), "0, 1, 2, 3");
        assert_eq!(some(&names), "0, 1, 2, 3 and 2 more");
    }
}
