//! The record of a crash as it lies in kept memory: virtax/worker/kernel/c/crash.h has the layout.

use crate::names::{self, Name, Places};
use zerocopy::{FromBytes, Immutable, KnownLayout};

pub const MAGIC: u64 = u64::from_le_bytes(*b"VXCRASH1");
pub const VERSION: u32 = 1;
/// Where the record starts in the crash path's room, after the answers of the processors.
pub const START: usize = 128 << 10;
pub const WHOLE: u32 = 3;
pub const LOOK: u32 = 4;
pub const NOBODY: u32 = u32::MAX;
pub const NOT_KNOWN: u32 = u32::MAX - 1;
pub const NOT_RUN: u32 = 0x5658_5254;
pub const LOADED: u64 = 1 << 62;
pub const HAS_PKRU: u32 = 1;
pub const SPEC_CTRL: u32 = 1;
pub const OFFER_TAKEN: u32 = 2;
pub const OFFER_LOST: u32 = 3;

/// The pieces of a machine and of a processor, in the header's order.
pub const KVM: usize = 0;
pub const IOAPIC: usize = 1;
pub const PIC: usize = 2;
pub const SVM: usize = 0;
pub const VMCB: usize = 1;
pub const LAPIC: usize = 2;
pub const APIC: usize = 3;
pub const FPSTATE: usize = 4;
pub const CPUID: usize = 5;
pub const RUN: usize = 6;
pub const PORT: usize = 7;
pub const HYPERV: usize = 8;

#[derive(Debug, Clone, FromBytes, KnownLayout, Immutable)]
#[repr(C)]
pub struct Head {
    pub magic: u64,
    pub version: u32,
    pub state: u32,
    pub number: u64,
    pub names: u64,
    pub names_size: u64,
    pub hosts: u64,
    pub machines: u64,
    pub processors: u64,
    pub hosts_count: u32,
    pub host_size: u32,
    pub machines_count: u32,
    pub machine_size: u32,
    pub processors_count: u32,
    pub processor_size: u32,
    pub machine_at: [u32; 4],
    pub processor_at: [u32; 12],
    pub khz: u32,
    pub crashed: u32,
    pub counter: u64,
    pub realtime: u64,
    pub monotonic: u64,
    pub base: u64,
    pub flags: u32,
    pub reserved: u32,
    pub parts: u64,
    pub supervisor_parts: u64,
    pub part_size: [u32; 32],
    pub part_at: [u32; 32],
    pub part_flags: [u32; 32],
}

/// What a processor of the server had in its registers when it stopped.
#[derive(Debug, Clone, FromBytes, KnownLayout, Immutable)]
#[repr(C)]
pub struct Host {
    pub written: u32,
    pub processor: u32,
    pub counter: u64,
    pub flags: u32,
    pub pkru: u32,
    pub debug: [u64; 4],
    pub parts: u64,
    pub address: u64,
    pub r#where: [u8; 96],
    pub guilty: u32,
    gap: [u8; 20],
    pub xsave: [u8; 3904],
}

#[derive(Debug, Clone, FromBytes, KnownLayout, Immutable)]
#[repr(C)]
pub struct Machine {
    pub machine: u64,
    pub used: u32,
    pub whole: u32,
    pub size: [u32; 3],
}

#[derive(Debug, Clone, FromBytes, KnownLayout, Immutable)]
#[repr(C)]
pub struct Processor {
    pub used: u32,
    pub machine: u32,
    pub id: u32,
    pub whole: u32,
    pub host: u32,
    pub inside: u32,
    pub entries: u64,
    pub runtime: u64,
    pub pkru_in: u64,
    pub debug_in: u64,
    pub debug: [u64; 4],
    pub pkru: u32,
    pub stepping: u32,
    pub taken_in: u64,
    pub taken: u32,
    pub ended: u32,
    pub ended_in: u64,
    pub nmis_in: u64,
    pub nmis: u32,
    pub reserved: u32,
    pub back_in: u64,
    pub left: u64,
    pub old_in: u64,
    pub offer: u32,
    pub size: [u32; 9],
}

/// A copy of one of the kernel's structs, read by the names of its members.
#[derive(Clone, Copy)]
pub struct Object<'a> {
    pub names: &'a Places,
    pub bytes: &'a [u8],
}

impl<'a> Object<'a> {
    /// A number of up to 8 bytes, or the bits of one.
    pub fn get(&self, name: Name) -> u64 {
        let place = self.names.at(name);
        let part = self.part(name);
        let mut bytes = [0; 8];
        let size = part.len().min(8);
        bytes[..size].copy_from_slice(&part[..size]);
        let value = u64::from_le_bytes(bytes);
        if place.bits == 0 { value } else { value >> place.bit & ((1 << place.bits) - 1) }
    }

    /// All bytes of a member; none, and that is remembered, when it does not lie in the copy.
    pub fn part(&self, name: Name) -> &'a [u8] {
        let place = self.names.at(name);
        let at = place.at as usize;
        self.bytes.get(at..at.saturating_add(place.size as usize)).unwrap_or_else(|| {
            self.names.miss(name);
            &[]
        })
    }

    /// A member that is a struct of its own.
    pub fn inner(&self, name: Name) -> Object<'a> {
        Object { names: self.names, bytes: self.part(name) }
    }

    /// The struct at a place of an array of them, or none past its end.
    pub fn element(&self, array: Name, element: Name, at: usize) -> Option<Object<'a>> {
        let size = self.names.at(element).size as usize;
        let bytes = self.part(array).get(size.checked_mul(at)?..size.checked_mul(at + 1)?)?;
        Some(Object { names: self.names, bytes })
    }

    /// A number at a place of an array of 64-bit ones.
    pub fn long(&self, array: Name, at: usize) -> u64 {
        long(self.part(array), 8 * at)
    }
}

/// 0 past the end.
pub fn word(bytes: &[u8], at: usize) -> u32 {
    bytes.get(at..at + 4).map_or(0, |part| u32::from_le_bytes([part[0], part[1], part[2], part[3]]))
}

/// 0 past the end.
pub fn long(bytes: &[u8], at: usize) -> u64 {
    u64::from(word(bytes, at)) | u64::from(word(bytes, at + 4)) << 32
}

/// A whole record: its tables lie inside it, and the names it was made with are read.
pub struct Record<'a> {
    pub head: Head,
    pub names: Places,
    raw: &'a [u8],
}

fn head(raw: &[u8]) -> Result<Head, String> {
    let (head, _) = Head::read_from_prefix(raw).map_err(|_| "the record of the crash is too short")?;
    if head.magic != MAGIC {
        return Err("nothing in kept memory says what the machines' processors were doing".into());
    }
    if head.version != VERSION {
        return Err(format!("the record of the crash has version {}, and not {VERSION}", head.version));
    }
    Ok(head)
}

/// How many bytes a record takes that begins with these.
pub fn size(raw: &[u8]) -> Result<usize, String> {
    let head = head(raw)?;
    let table = |at: u64, count: u32, size: u32| at.checked_add(u64::from(count) * u64::from(size));
    let ends = [
        head.names.checked_add(head.names_size),
        table(head.hosts, head.hosts_count, head.host_size),
        table(head.machines, head.machines_count, head.machine_size),
        table(head.processors, head.processors_count, head.processor_size),
    ];
    let end = ends.into_iter().collect::<Option<Vec<_>>>().and_then(|ends| ends.into_iter().max());
    end.and_then(|end| usize::try_from(end).ok()).ok_or("the record of the crash has no end".into())
}

impl<'a> Record<'a> {
    /// The record of the crash that ended the watch with this number (virtax/worker/kernel/c/still.h). The same place
    /// may still hold that of an earlier crash, whose machines were others.
    pub fn read(raw: &'a [u8], number: u64) -> Result<Self, String> {
        let record = Self::any(raw)?;
        if record.head.number != number {
            return Err(format!("the record is of another crash: {:#x}, and not {number:#x}", record.head.number));
        }
        Ok(record)
    }

    /// Whatever record is there, for a look at it. No machine may go on from it.
    pub fn any(raw: &'a [u8]) -> Result<Self, String> {
        let head = head(raw)?;
        match head.state {
            WHOLE | LOOK => {}
            1 => return Err("the kernel that crashed wrote nothing down about its machines".into()),
            2 => return Err("the kernel that crashed did not finish writing down its machines".into()),
            other => return Err(format!("the record of the crash is in state {other}, which is none")),
        }
        let inside = |at: u64, count: u32, size: u32, least: usize| {
            let end = at.checked_add(u64::from(count) * u64::from(size));
            end.is_some_and(|end| end <= raw.len() as u64) && (count == 0 || size as usize >= least)
        };
        let pieces = |at: &[u32], count: usize, size: u32, least: usize| {
            at[0] as usize >= least && at[..=count].is_sorted() && at[count] <= size
        };
        if !inside(head.names, 1, u32::try_from(head.names_size).unwrap_or(u32::MAX), 0)
            || !inside(head.hosts, head.hosts_count, head.host_size, size_of::<Host>())
            || !inside(head.machines, head.machines_count, head.machine_size, size_of::<Machine>())
            || !inside(head.processors, head.processors_count, head.processor_size, size_of::<Processor>())
            || !pieces(&head.machine_at, 3, head.machine_size, size_of::<Machine>())
            || !pieces(&head.processor_at, 9, head.processor_size, size_of::<Processor>())
        {
            return Err("the record of the crash points out of itself".into());
        }
        let text = &raw[head.names as usize..(head.names + head.names_size) as usize];
        let text = std::str::from_utf8(text).map_err(|_| "the names in the record of the crash are no text")?;
        let names = Places::read(text)?;
        Ok(Self { head, names, raw })
    }

    fn entry(&self, table: u64, size: u32, at: u32) -> &'a [u8] {
        let from = (table + u64::from(at) * u64::from(size)) as usize;
        &self.raw[from..from + size as usize]
    }

    /// What this processor of the server had in its registers, if it wrote it down.
    pub fn host(&self, at: u32) -> Option<Host> {
        if at >= self.head.hosts_count {
            return None;
        }
        let (host, _) = Host::read_from_prefix(self.entry(self.head.hosts, self.head.host_size, at)).ok()?;
        (host.written != 0).then_some(host)
    }

    /// The machine whose guest or monitor the processor was at work for that crashed, by the number that the monitor
    /// gave it. None also when an interrupt crashed that only happened to come there.
    pub fn guilty(&self) -> Option<u64> {
        let place = self.host(self.head.crashed)?.guilty.checked_sub(1)?;
        self.machines().find(|(at, _)| *at == place).map(|(_, machine)| machine.machine)
    }

    /// How many of the server's processors had the thread of a machine's processor as they stopped, and how many of them
    /// wrote down what they had. After a change that was ordered the first one is 0: each thread was switched away from
    /// before.
    pub fn at_work(&self) -> (usize, usize) {
        let hosts: Vec<Host> = (0..self.head.hosts_count).filter_map(|at| self.host(at)).collect();
        (hosts.iter().filter(|host| host.processor != NOBODY).count(), hosts.len())
    }

    pub fn machines(&self) -> impl Iterator<Item = (u32, Machine)> + '_ {
        (0..self.head.machines_count).filter_map(|at| {
            let entry = self.entry(self.head.machines, self.head.machine_size, at);
            let (machine, _) = Machine::read_from_prefix(entry).ok()?;
            (machine.used != 0).then_some((at, machine))
        })
    }

    /// The processors of a machine, by its place in the table.
    pub fn processors(&self, machine: u32) -> impl Iterator<Item = (u32, Processor)> + '_ {
        (0..self.head.processors_count).filter_map(move |at| {
            let entry = self.entry(self.head.processors, self.head.processor_size, at);
            let (processor, _) = Processor::read_from_prefix(entry).ok()?;
            (processor.used != 0 && processor.machine == machine).then_some((at, processor))
        })
    }

    /// The copy of one of a machine's structs; an error when it is not all there.
    pub fn of_machine(&self, at: u32, entry: &Machine, piece: usize, whole: Name) -> Result<Object<'_>, String> {
        let bytes = self.entry(self.head.machines, self.head.machine_size, at);
        self.object(&bytes[self.head.machine_at[piece] as usize..], entry.size[piece], whole)
    }

    pub fn of_processor(&self, at: u32, entry: &Processor, piece: usize, whole: Name) -> Result<Object<'_>, String> {
        self.object(self.bytes(at, entry, piece)?, entry.size[piece], whole)
    }

    /// The copy as it lies there, for what is no struct of the kernel's own.
    pub fn bytes(&self, at: u32, entry: &Processor, piece: usize) -> Result<&'a [u8], String> {
        let bytes = self.entry(self.head.processors, self.head.processor_size, at);
        let from = self.head.processor_at[piece] as usize;
        let room = self.head.processor_at[piece + 1] as usize - from;
        let size = entry.size[piece] as usize;
        if size > room {
            return Err("a copy in the record of the crash is larger than its room".into());
        }
        Ok(&bytes[from..from + size])
    }

    fn object<'b>(&'b self, bytes: &'b [u8], size: u32, whole: Name) -> Result<Object<'b>, String> {
        let needs = self.names.at(whole).size;
        if size < needs || bytes.len() < size as usize {
            return Err(format!("{} was not copied whole: {size} bytes of {needs}", names::ALL[whole.index()].0));
        }
        Ok(Object { names: &self.names, bytes: &bytes[..size as usize] })
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use std::mem::offset_of;

    const HEADER: &str = include_str!("../../../virtax/worker/kernel/c/crash.h");

    /// The members of a struct in the header with their places, as a C compiler lays them out.
    fn members(name: &str) -> (Vec<(String, usize)>, usize) {
        let constant = |text: &str| -> usize {
            text.parse().unwrap_or_else(|_| {
                let line = |line: &&str| line.split_whitespace().nth(1) == Some(text);
                match HEADER.lines().filter(|line| line.starts_with("#define")).find(line) {
                    Some(line) => line.split_whitespace().nth(2).and_then(|value| value.parse().ok()),
                    // An enumeration's last name is the count of those before it.
                    None => HEADER.split("enum ").find_map(|part| {
                        let names = part.split_once('{')?.1.split_once('}')?.0;
                        names
                            .lines()
                            .filter(|line| line.trim().ends_with(','))
                            .position(|line| line.trim() == format!("{text},"))
                    }),
                }
                .unwrap_or_else(|| panic!("{text} is no number"))
            })
        };
        let body =
            HEADER.split(&format!("struct {name} {{\n")).nth(1).expect(name).split("\n};").next().expect("its end");
        let (mut at, mut widest) = (0usize, 1);
        let mut members = Vec::new();
        for line in body.lines().map(str::trim).filter(|line| line.ends_with(';')) {
            let (kind, rest) = line.split_once(' ').expect("a member");
            let size = match kind {
                "u64" => 8,
                "u32" | "s32" => 4,
                "u8" | "char" => 1,
                other => panic!("{other}"),
            };
            let border = if line.contains("__aligned(64)") { 64 } else { size };
            let member = rest.split([';', '[', ' ']).next().expect("its name");
            let count =
                rest.split_once('[').map_or(1, |(_, count)| constant(count.split(']').next().expect("a number")));
            at = at.next_multiple_of(border);
            members.push((member.to_owned(), at));
            at += size * count;
            widest = widest.max(border);
        }
        (members, at.next_multiple_of(widest))
    }

    macro_rules! same {
        ($name:literal, $kind:ty, $($member:ident)*) => {
            let (members, size) = members($name);
            let ours = vec![$((stringify!($member).trim_start_matches("r#").to_owned(), offset_of!($kind, $member))),*];
            assert_eq!(members, ours, $name);
            assert_eq!(size, size_of::<$kind>(), $name);
        };
    }

    #[test]
    fn the_layout_is_the_modules() {
        same!("virtax_crash_head", Head, magic version state number names names_size hosts machines processors
            hosts_count host_size machines_count machine_size processors_count processor_size machine_at processor_at
            khz crashed counter realtime monotonic base flags reserved parts supervisor_parts part_size part_at
            part_flags);
        same!("virtax_crash_host", Host, written processor counter flags pkru debug parts address r#where guilty xsave);
        same!("virtax_crash_machine", Machine, machine used whole size);
        same!("virtax_crash_processor", Processor, used machine id whole host inside entries runtime pkru_in debug_in
            debug pkru stepping taken_in taken ended ended_in nmis_in nmis reserved back_in left old_in offer size);
    }

    #[test]
    fn the_numbers_are_the_modules() {
        for line in [
            format!("VIRTAX_CRASH_MAGIC 0x{MAGIC:x}ULL"),
            format!("VIRTAX_CRASH_VERSION {VERSION}\n"),
            format!("VIRTAX_CRASH_WHOLE {WHOLE}\t"),
            format!("VIRTAX_CRASH_LOOK {LOOK}\t"),
            format!("VIRTAX_CRASH_NOT_RUN 0x{NOT_RUN:x}U"),
            format!("VIRTAX_CRASH_LOADED (1ULL << {})", LOADED.trailing_zeros()),
            format!("VIRTAX_CRASH_HAS_PKRU {HAS_PKRU}\n"),
            format!("VIRTAX_CRASH_SPEC_CTRL {SPEC_CTRL}\n"),
            format!("VIRTAX_CRASH_OFFER_TAKEN {OFFER_TAKEN}\n"),
            format!("VIRTAX_CRASH_OFFER_LOST {OFFER_LOST}\n"),
            "VIRTAX_CRASH_NOBODY (~0U)".into(),
            "VIRTAX_CRASH_NOT_KNOWN (~0U - 1)".into(),
            "\tVIRTAX_CRASH_KVM,\n\tVIRTAX_CRASH_IOAPIC,\n\tVIRTAX_CRASH_PIC,\n".into(),
            "\tVIRTAX_CRASH_SVM,\n\tVIRTAX_CRASH_VMCB,\n\tVIRTAX_CRASH_LAPIC,\n\tVIRTAX_CRASH_APIC,\n\
             \tVIRTAX_CRASH_FPSTATE,\n\tVIRTAX_CRASH_CPUID,\n\tVIRTAX_CRASH_RUN,\n\tVIRTAX_CRASH_PORT,\n\
             \tVIRTAX_CRASH_HYPERV,\n"
                .into(),
        ] {
            assert!(HEADER.to_lowercase().contains(&line.to_lowercase()), "{line:?}");
        }
        let still = include_str!("../../../virtax/worker/kernel/c/still.h");
        assert!(still.contains(&format!("VIRTAX_STILL_ROOM ({}UL << 10)", START >> 10)));
    }

    fn put(raw: &mut [u8], at: usize, value: u32) {
        raw[at..at + 4].copy_from_slice(&value.to_le_bytes());
    }

    /// A whole record without a machine.
    pub(crate) fn empty() -> Vec<u8> {
        let names = names::tests::made_up().text();
        let mut raw = vec![0u8; 4096 + names.len()];
        raw[..8].copy_from_slice(b"VXCRASH1");
        put(&mut raw, offset_of!(Head, version), 1);
        put(&mut raw, offset_of!(Head, state), LOOK);
        put(&mut raw, offset_of!(Head, names), 4096);
        put(&mut raw, offset_of!(Head, names_size), names.len() as u32);
        for at in 0..4 {
            put(&mut raw, offset_of!(Head, machine_at) + 4 * at, 64);
        }
        for at in 0..12 {
            put(&mut raw, offset_of!(Head, processor_at) + 4 * at, 256);
        }
        for table in [offset_of!(Head, hosts), offset_of!(Head, machines), offset_of!(Head, processors)] {
            put(&mut raw, table, 4096 + names.len() as u32);
        }
        put(&mut raw, offset_of!(Head, machine_size), 4096);
        put(&mut raw, offset_of!(Head, processor_size), 4096);
        raw[4096..].copy_from_slice(names.as_bytes());
        raw
    }

    #[test]
    fn a_crash_is_a_machines_only_when_the_record_says_so() {
        let end = u32::try_from(empty().len()).expect("small");
        let host = size_of::<Host>() as u32;
        assert!(size_of::<Machine>() <= 64);
        // Two processors of the server and three places for machines, the last two in use.
        let guilty = |crashed: u32, of: [u32; 2]| {
            let mut raw = empty();
            raw.resize(raw.len() + 2 * host as usize + 3 * 64, 0);
            for (at, value) in [
                (offset_of!(Head, crashed), crashed),
                (offset_of!(Head, hosts), end),
                (offset_of!(Head, hosts_count), 2),
                (offset_of!(Head, host_size), host),
                (offset_of!(Head, machines), end + 2 * host),
                (offset_of!(Head, machines_count), 3),
                (offset_of!(Head, machine_size), 64),
            ] {
                put(&mut raw, at, value);
            }
            for (at, guilty) in of.into_iter().enumerate() {
                let entry = end as usize + at * host as usize;
                put(&mut raw, entry + offset_of!(Host, written), 1);
                put(&mut raw, entry + offset_of!(Host, guilty), guilty);
            }
            for at in 1..3 {
                let entry = (end + 2 * host + at * 64) as usize;
                put(&mut raw, entry + offset_of!(Machine, machine), 70 + at);
                put(&mut raw, entry + offset_of!(Machine, used), 1);
            }
            Record::any(&raw).unwrap_or_else(|why| panic!("{why}")).guilty()
        };
        assert_eq!(guilty(0, [2, 3]), Some(71));
        assert_eq!(guilty(1, [2, 3]), Some(72));
        // No machine, a place that is not in use, one past the end, and a processor that the server does not have.
        assert_eq!(guilty(0, [0, 3]), None);
        assert_eq!(guilty(0, [1, 3]), None);
        assert_eq!(guilty(0, [4, 3]), None);
        assert_eq!(guilty(2, [2, 3]), None);
    }

    #[test]
    fn who_ran_a_machine_at_the_stop_is_counted() {
        let (end, host) = (empty().len(), size_of::<Host>());
        // Four processors of the server, and the last one wrote nothing down.
        let at_work = |of: [u32; 4]| {
            let mut raw = empty();
            raw.resize(end + 4 * host, 0);
            put(&mut raw, offset_of!(Head, hosts_count), 4);
            put(&mut raw, offset_of!(Head, host_size), host as u32);
            for (at, processor) in of.into_iter().enumerate() {
                put(&mut raw, end + at * host + offset_of!(Host, written), u32::from(at < 3));
                put(&mut raw, end + at * host + offset_of!(Host, processor), processor);
            }
            Record::any(&raw).unwrap_or_else(|why| panic!("{why}")).at_work()
        };
        assert_eq!(at_work([NOBODY; 4]), (0, 3));
        assert_eq!(at_work([0, NOBODY, 5, 1]), (2, 3));
    }

    #[test]
    fn a_record_that_is_not_whole_is_refused() {
        let mut raw = empty();
        assert!(Record::any(&raw).is_ok());
        put(&mut raw, offset_of!(Head, number), 7);
        assert!(Record::read(&raw, 7).is_ok());
        assert!(Record::read(&raw, 8).is_err_and(|why| why.contains("another crash")));
        assert_eq!(size(&raw[..size_of::<Head>()]), Ok(raw.len()));
        let mut longer = raw.clone();
        put(&mut longer, offset_of!(Head, processors_count), 3);
        assert_eq!(size(&longer), Ok(raw.len() + 3 * 4096));
        put(&mut longer, offset_of!(Head, processors) + 4, u32::MAX);
        put(&mut longer, offset_of!(Head, processors), u32::MAX);
        assert!(size(&longer).is_err_and(|why| why.contains("no end")));
        let refused = |at: usize, value: u32| {
            let mut raw = raw.clone();
            put(&mut raw, at, value);
            Record::any(&raw).err().expect("it must be refused")
        };
        assert!(refused(0, 0).contains("nothing in kept memory"));
        assert!(refused(offset_of!(Head, version), 2).contains("version 2"));
        assert!(refused(offset_of!(Head, state), 1).contains("nothing down"));
        assert!(refused(offset_of!(Head, state), 2).contains("did not finish"));
        assert!(refused(offset_of!(Head, state), 9).contains("state 9"));
        for (at, value) in [
            (offset_of!(Head, names), 5000),
            (offset_of!(Head, names) + 4, 1),
            (offset_of!(Head, names_size) + 4, 1),
            (offset_of!(Head, processors_count), 1),
            (offset_of!(Head, machines_count), 1),
            (offset_of!(Head, hosts_count), 1),
            (offset_of!(Head, machine_at), 8),
            (offset_of!(Head, processor_at) + 4 * 4, 64),
            (offset_of!(Head, processor_at) + 4 * 9, 4097),
        ] {
            assert!(refused(at, value).contains("points out of itself"), "{at}");
        }
        assert!(Record::any(&raw[..100]).err().expect("too short").contains("too short"));
    }
}
