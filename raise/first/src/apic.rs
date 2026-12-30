//! A card's interrupt that comes while a Linux dies, with its interrupts off, waits in the local APIC of the processor on
//! which that Linux ends. The next Linux starts on that processor and gets it early, before it has given any number to a
//! card. It takes the numbers 0x30 to 0x3f for those of the old 8259 then (`init_IRQ` in arch/x86/kernel/irqinit.c of
//! Linux 7.0) and tells only the 8259 that such an interrupt is over, never the local APIC. That goes on holding back
//! every interrupt up to 0x3f on this processor: those of the network cards, the serial port and a queue of each drive.
//! Later Linux ends one such interrupt (`apic_clear_isr` in arch/x86/kernel/apic/apic.c). When two were waiting, the
//! second one takes the place of the first in that moment and stays. On a real server under load that happened with 0x33
//! and 0x31.
//!
//! So this program ends whatever is left, as its first act. It cannot take an interrupt from this Linux: a program runs
//! only when no interrupt is being served, and one that comes in between is over, with its own end, before the program
//! goes on. What the local APIC still calls served here is served by nobody.
//!
//! A program sees the local APIC of the processor that it runs on, and it can run on another one than the dead Linux ended
//! on. `maxcpus=1` lets one processor run, but not always: when that Linux ended on the second thread of a core, Linux 7.0
//! starts one processor more, then takes 2 from 1, and starts the second threads of all cores
//! (`cpuhp_bringup_cpus_parallel` in kernel/cpu.c). So this program goes to each processor that runs, one after the other.

use std::fs::{File, OpenOptions};
use std::io;
use std::os::fd::AsRawFd;
use std::os::unix::fs::{FileExt, OpenOptionsExt};
use std::path::Path;

use serde::Serialize;

/// Where every processor has the registers of its local APIC, unless they are reached in the newer way (x2APIC): then
/// nothing answers there. Linux moves them nowhere else.
const PLACE: libc::off_t = 0xfee0_0000;
const PAGE: usize = 4096;
/// Registers by their offset (arch/x86/include/asm/apicdef.h). In the newer way it is their number, shifted by four.
const VERSION: usize = 0x30;
const END: usize = 0xb0;
const SERVED: usize = 0x100;
const NEWER: u64 = 0x800;
/// The highest number that a processor can have (`NR_CPUS` of the kernels that virtax runs on), and one more.
const PROCESSORS: usize = 8192;

/// As many as there are numbers. More ends than that mean that something else is wrong.
const MOST: usize = 256;

pub trait Registers {
    fn read(&self, register: usize) -> Result<u32, String>;
    /// Says that the interrupt that is served now, the one with the highest number, is over.
    fn end(&self) -> Result<(), String>;
}

type Way = Box<dyn Registers>;

/// What the look at one processor found, for the console and for `wakes.jsonl`. It is written down after every crash. Else
/// a look that found nothing would be the same as one that was not made.
#[derive(Debug, Default, PartialEq, Eq, Serialize)]
pub struct Found {
    processor: u32,
    /// "xAPIC" or "x2APIC". Empty when the local APIC was reached in neither way.
    way: &'static str,
    /// What its register of the version says.
    version: u32,
    /// Those that were ended, in this order.
    ended: Vec<u32>,
    /// One that is still served after all the ends that it got.
    stuck: Option<u32>,
    /// Why it is not known whether there are more.
    wrong: Option<String>,
}

/// What was found on all of them, in one line.
pub fn text(all: &[Found]) -> String {
    let of = |some: &dyn Fn(&&Found) -> bool| all.iter().filter(some).map(|found| found.processor).collect::<Vec<_>>();
    let mut reached: Vec<(&str, u32)> = Vec::new();
    for found in all.iter().filter(|found| !found.way.is_empty()) {
        if !reached.contains(&(found.way, found.version)) {
            reached.push((found.way, found.version));
        }
    }
    let reached = reached.iter().map(|(way, version)| {
        format!("{} ({way}, version {version:#x})", named(&of(&|found| (found.way, found.version) == (*way, *version))))
    });
    let reached: Vec<String> = reached.collect();
    let mut parts = vec![match reached.len() {
        0 => "no local APIC was reached".into(),
        _ => format!("the local APIC of {}", reached.join(" and of ")),
    }];
    let ended = all.iter().filter(|found| !found.ended.is_empty()).map(|found| {
        let numbers: Vec<String> = found.ended.iter().map(|number| format!("{number:#04x}")).collect();
        format!("{} on processor {}", numbers.join(" "), found.processor)
    });
    let ended: Vec<String> = ended.collect();
    if !ended.is_empty() {
        parts[0] += &format!(": interrupts of the dead Linux were left in it and are ended now: {}", ended.join(", "));
    } else if all.iter().all(|found| found.stuck.is_none() && found.wrong.is_none()) {
        parts[0] += ": no interrupt of the dead Linux was left in it";
    }
    for found in all {
        if let Some(stuck) = found.stuck {
            parts.push(format!("{stuck:#04x} on processor {} is still served after {MOST} ends", found.processor));
        }
    }
    // Each reason once: the kernel's log takes no line of more than 1024 bytes, and many processors can have the same.
    let mut reasons: Vec<&String> = Vec::new();
    for wrong in all.iter().filter_map(|found| found.wrong.as_ref()) {
        if !reasons.contains(&wrong) {
            reasons.push(wrong);
            let of = named(&of(&|found| found.wrong.as_ref() == Some(wrong)));
            parts.push(format!("whether one is left on {of} is not known: {wrong}"));
        }
    }
    parts.join("; ")
}

/// As the kernel writes a list of processors: "processors 0-1,6-10".
fn named(processors: &[u32]) -> String {
    let mut ranges: Vec<(u32, u32)> = Vec::new();
    for processor in processors {
        match ranges.last_mut() {
            Some((_, last)) if *last + 1 == *processor => *last = *processor,
            _ => ranges.push((*processor, *processor)),
        }
    }
    let ranges =
        ranges.iter().map(|(first, last)| if first == last { first.to_string() } else { format!("{first}-{last}") });
    format!("processor{} {}", if processors.len() == 1 { "" } else { "s" }, ranges.collect::<Vec<_>>().join(","))
}

/// The processors of such a list. None when it is no list, or names none.
fn listed(list: &str) -> Option<Vec<u32>> {
    let mut all = Vec::new();
    for range in list.trim().split(',') {
        let (first, last) = range.split_once('-').unwrap_or((range, range));
        let (first, last) = (first.parse::<u32>().ok()?, last.parse::<u32>().ok()?);
        if last < first || last as usize >= PROCESSORS {
            return None;
        }
        all.extend(first..=last);
    }
    (!all.is_empty()).then_some(all)
}

/// Ends every interrupt that nobody will end, on each processor of `online`, which is the kernel's list of those that run.
/// `load` gets the module for the newer way, where it is needed and no part of the kernel. With what was found comes what
/// went wrong on the way.
pub fn look(online: &str, load: impl Fn() -> Result<(), String>) -> (Vec<Found>, Vec<String>) {
    on_each(online, |processor| {
        let numbers = || {
            let path = format!("/dev/cpu/{processor}/msr");
            if !Path::new(&path).exists() {
                load()?;
            }
            Ok(Box::new(Numbered::open(&path)?) as Way)
        };
        match reach(|| Ok(Box::new(Window::open()?) as Way), numbers) {
            Ok((way, version, local)) => end_all(&*local, Found { way, version, ..Found::default() }),
            Err(wrong) => Found { wrong: Some(wrong), ..Found::default() },
        }
    })
}

/// Looks on each processor of that list, and then this thread may run on all of them again.
fn on_each(online: &str, look: impl Fn(u32) -> Found) -> (Vec<Found>, Vec<String>) {
    let mut wrong = Vec::new();
    // Without that list it is looked at where the dead Linux ended: the processor that this one started on is its first.
    let processors = listed(online).unwrap_or_else(|| {
        wrong
            .push(format!("which processors run is not known ({:?}), so only processor 0 is looked at", online.trim()));
        vec![0]
    });
    let (all, stays) = each(&processors, on, look, anywhere);
    wrong.extend(stays.err());
    (all, wrong)
}

/// Goes to one processor after the other, and back in the end. One that it cannot go to does not keep it from the others.
fn each(
    processors: &[u32],
    go: impl Fn(u32) -> Result<(), String>,
    look: impl Fn(u32) -> Found,
    back: impl FnOnce() -> Result<(), String>,
) -> (Vec<Found>, Result<(), String>) {
    let one = |processor: &u32| {
        let found = match go(*processor) {
            Ok(()) => look(*processor),
            Err(wrong) => Found { wrong: Some(wrong), ..Found::default() },
        };
        Found { processor: *processor, ..found }
    };
    let all = processors.iter().map(one).collect();
    (all, back())
}

type Set = [u64; PROCESSORS / 64];

/// From here on this thread runs on that processor only.
fn on(processor: u32) -> Result<(), String> {
    let mut set: Set = [0; PROCESSORS / 64];
    set[processor as usize / 64] = 1 << (processor % 64);
    run_on(&set).map_err(|error| format!("this program cannot go there: {error}"))
}

/// This thread may run on every processor again, also on those that start later. As the first program of a Linux it had
/// all of them before. The kernel would name only those that run now, so it is not asked. That it gives those that do not
/// run yet as well holds from Linux 6.2 on (`__sched_setaffinity`); virtax's machines are kept on 6.17 and 7.0.
fn anywhere() -> Result<(), String> {
    let all = run_on(&[u64::MAX; PROCESSORS / 64]);
    all.map_err(|error| format!("this program and all that it starts stay on one processor: {error}"))
}

fn run_on(set: &Set) -> io::Result<()> {
    // SAFETY: the kernel reads as many bytes as it is told, and the set lives until the call is over. 0 is this thread.
    match unsafe { libc::sched_setaffinity(0, size_of::<Set>(), set.as_ptr().cast()) } {
        0 => Ok(()),
        _ => Err(io::Error::last_os_error()),
    }
}

/// The way in which this processor's local APIC answers. The other one is tried whatever is wrong with the first.
fn reach(
    window: impl FnOnce() -> Result<Way, String>,
    numbers: impl FnOnce() -> Result<Way, String>,
) -> Result<(&'static str, u32, Way), String> {
    let first = match window().and_then(answers) {
        Ok((version, local)) => return Ok(("xAPIC", version, local)),
        Err(first) => first,
    };
    match numbers().and_then(answers) {
        Ok((version, local)) => Ok(("x2APIC", version, local)),
        Err(second) => Err(format!("{first}; {second}")),
    }
}

/// Where no local APIC is, every bit is set or none.
fn answers(local: Way) -> Result<(u32, Way), String> {
    match local.read(VERSION)? {
        version @ (0 | u32::MAX) => Err(format!("no local APIC has the version {version:#x}")),
        version => Ok((version, local)),
    }
}

fn end_all(local: &dyn Registers, mut found: Found) -> Found {
    // One that waited may take the place of one that was ended, so it is looked again after each.
    loop {
        match served(local) {
            Ok(None) => return found,
            Ok(stuck) if found.ended.len() == MOST => {
                // They were all for the same one.
                found.ended.retain(|number| Some(*number) != stuck);
                found.stuck = stuck;
                return found;
            }
            Ok(Some(highest)) => match local.end() {
                Ok(()) => found.ended.push(highest),
                Err(wrong) => found.wrong = Some(wrong),
            },
            Err(wrong) => found.wrong = Some(wrong),
        }
        if found.wrong.is_some() {
            return found;
        }
    }
}

/// The highest number of those that the local APIC holds for served.
fn served(local: &dyn Registers) -> Result<Option<u32>, String> {
    for eighth in (0..8u32).rev() {
        let bits = local.read(SERVED + eighth as usize * 0x10)?;
        if bits != 0 {
            return Ok(Some(eighth * 32 + bits.ilog2()));
        }
    }
    Ok(None)
}

struct Window(*mut u8);

impl Window {
    fn open() -> Result<Self, String> {
        let failed = |error: io::Error| format!("the local APIC at {PLACE:#x}: {error}");
        // With that flag nothing of it stays in a cache.
        let file = OpenOptions::new().read(true).write(true).custom_flags(libc::O_SYNC).open("/dev/mem");
        let file = file.map_err(failed)?;
        let rights = libc::PROT_READ | libc::PROT_WRITE;
        // SAFETY: a new mapping of one page; the kernel refuses a place that may not be mapped.
        let map = unsafe { libc::mmap(std::ptr::null_mut(), PAGE, rights, libc::MAP_SHARED, file.as_raw_fd(), PLACE) };
        if map == libc::MAP_FAILED { Err(failed(io::Error::last_os_error())) } else { Ok(Self(map.cast())) }
    }
}

impl Registers for Window {
    fn read(&self, register: usize) -> Result<u32, String> {
        // SAFETY: every register asked for here lies within the page, on a border of 16 bytes.
        Ok(unsafe { self.0.add(register).cast::<u32>().read_volatile() })
    }

    fn end(&self) -> Result<(), String> {
        // SAFETY: as above.
        unsafe { self.0.add(END).cast::<u32>().write_volatile(0) };
        Ok(())
    }
}

impl Drop for Window {
    fn drop(&mut self) {
        // SAFETY: the mapping made in `open`, of which nothing is used any more.
        unsafe { libc::munmap(self.0.cast(), PAGE) };
    }
}

/// The registers by their numbers, as a processor in the newer way has them.
struct Numbered(File);

impl Numbered {
    fn open(path: &str) -> Result<Self, String> {
        let file = OpenOptions::new().read(true).write(true).open(path);
        // Without the number in that path, so that many processors with the same reason have the same words.
        file.map(Self).map_err(|error| format!("the registers by their numbers: {error}"))
    }

    fn number(register: usize) -> u64 {
        NEWER + (register >> 4) as u64
    }
}

impl Registers for Numbered {
    fn read(&self, register: usize) -> Result<u32, String> {
        let mut bytes = [0; 8];
        let read = self.0.read_exact_at(&mut bytes, Self::number(register));
        read.map_err(|error| format!("register {register:#x} of the local APIC: {error}"))?;
        // The higher half is empty in all of these.
        Ok(u64::from_ne_bytes(bytes) as u32)
    }

    fn end(&self) -> Result<(), String> {
        let written = self.0.write_all_at(&[0; 8], Self::number(END));
        written.map_err(|error| format!("the end of an interrupt: {error}"))
    }
}

#[cfg(test)]
mod tests {
    use std::cell::{Cell, RefCell};
    use std::collections::BTreeSet;

    use super::*;

    /// As a local APIC works: it serves a waiting interrupt only when that one's first digit is higher than that of all
    /// it serves already. Those in `kept` are never ended by the Linux that gets them.
    #[derive(Default)]
    struct Made {
        version: u32,
        served: RefCell<BTreeSet<u32>>,
        waits: RefCell<BTreeSet<u32>>,
        kept: Vec<u32>,
        ends: Cell<usize>,
        stuck: Option<u32>,
        /// The end that fails, and after it no more registers are read.
        fails: Option<usize>,
    }

    impl Made {
        fn next(&self) {
            loop {
                let highest = self.waits.borrow().last().copied();
                let Some(highest) = highest else { return };
                if self.served.borrow().last().is_some_and(|served| served >> 4 >= highest >> 4) {
                    return;
                }
                self.waits.borrow_mut().remove(&highest);
                if self.kept.contains(&highest) {
                    self.served.borrow_mut().insert(highest);
                }
            }
        }
    }

    impl Registers for Made {
        fn read(&self, register: usize) -> Result<u32, String> {
            if register == VERSION {
                return Ok(self.version);
            }
            let eighth = (register - SERVED) as u32 / 0x10;
            Ok(self
                .served
                .borrow()
                .iter()
                .filter(|number| **number / 32 == eighth)
                .map(|number| 1 << (number % 32))
                .sum())
        }

        fn end(&self) -> Result<(), String> {
            if self.fails == Some(self.ends.get()) {
                return Err("no end".into());
            }
            self.ends.set(self.ends.get() + 1);
            if self.served.borrow().last().copied() != self.stuck || self.stuck.is_none() {
                self.served.borrow_mut().pop_last();
                self.next();
            }
            Ok(())
        }
    }

    fn all(made: &Made) -> Found {
        end_all(made, Found { way: "xAPIC", version: 0x8105_0010, ..Found::default() })
    }

    fn serves(numbers: &[u32]) -> Made {
        Made { served: numbers.iter().copied().collect::<BTreeSet<_>>().into(), ..Made::default() }
    }

    #[test]
    fn what_was_left_on_another_processor_than_the_one_this_program_runs_on_is_ended_too() {
        // The program begins on processor 6. On two others something was left, and to one it cannot go.
        let server = [(0, serves(&[0x31])), (1, serves(&[])), (6, serves(&[])), (7, serves(&[0x33, 0x25]))];
        let here = Cell::new(6);
        let go = |processor| {
            if processor == 1 {
                return Err("not there".into());
            }
            here.set(processor);
            Ok(())
        };
        let look = |_| all(&server.iter().find(|(processor, _)| *processor == here.get()).expect("a processor").1);
        let back = || {
            assert_eq!(here.replace(6), 7, "after the last look");
            Err("it stays there".into())
        };
        let (found, stays) = each(&[0, 1, 6, 7], go, look, back);
        assert_eq!((here.get(), stays), (6, Err("it stays there".into())));
        assert!(server.iter().all(|(_, made)| made.served.borrow().is_empty()), "{found:?}");
        let said = "the local APIC of processors 0,6-7 (xAPIC, version 0x81050010): interrupts of the dead Linux were left in it \
                    and are ended now: 0x31 on processor 0, 0x33 0x25 on processor 7; whether one is left on processor 1 is \
                    not known: not there";
        assert_eq!(text(&found), said);
    }

    #[test]
    fn this_program_goes_to_each_processor_that_runs_and_then_has_them_all_again()
    -> Result<(), Box<dyn std::error::Error>> {
        let allowed = || {
            let status = std::fs::read_to_string("/proc/thread-self/status").unwrap_or_default();
            status.lines().find(|line| line.starts_with("Cpus_allowed_list:")).unwrap_or_default().to_owned()
        };
        let before = allowed();
        let online = std::fs::read_to_string("/sys/devices/system/cpu/online")?;
        // A look that only notes where it is made. In `version`, because that is a number that nobody else sets here.
        let look = |processor| {
            assert_eq!(allowed(), format!("Cpus_allowed_list:\t{processor}"));
            // SAFETY: a call that takes nothing and gives a number.
            Found { version: unsafe { libc::sched_getcpu() } as u32, ..Found::default() }
        };
        let (found, wrong) = on_each(&online, look);
        let seen: Vec<(u32, u32)> = found.iter().map(|found| (found.processor, found.version)).collect();
        assert_eq!(seen, listed(&online).ok_or("no list")?.into_iter().map(|one| (one, one)).collect::<Vec<_>>());
        assert_eq!((allowed(), wrong), (before.clone(), Vec::new()));

        let (found, wrong) = on_each("no list\n", look);
        assert_eq!(found, [Found::default()], "processor 0, seen on processor 0");
        assert_eq!(wrong, ["which processors run is not known (\"no list\"), so only processor 0 is looked at"]);
        assert_eq!(allowed(), before);
        assert!(on(PROCESSORS as u32 - 1).is_err());
        Ok(())
    }

    #[test]
    fn many_processors_with_the_same_reason_make_no_line_that_the_kernel_refuses() {
        let one = |processor| {
            let wrong = match processor {
                12 => Some("another reason".into()),
                _ => Some(format!("{}; {}", "x".repeat(80), "y".repeat(80))),
            };
            Found { processor, wrong, ..Found::default() }
        };
        let said = text(&[1, 2, 3, 4, 6, 7, 8, 9, 12].map(one));
        assert!(
            said.starts_with("no local APIC was reached; whether one is left on processors 1-4,6-9 is not known: xxx"),
            "{said}"
        );
        assert!(said.ends_with("; whether one is left on processor 12 is not known: another reason"), "{said}");
        assert!("<6>raise-first: ".len() + said.len() < 1024, "{}", said.len());
    }

    #[test]
    fn a_list_of_processors_is_read_and_written_as_the_kernel_does() {
        assert_eq!(listed("0-1,6-10\n"), Some(vec![0, 1, 6, 7, 8, 9, 10]));
        assert_eq!((listed("0\n"), named(&[0])), (Some(vec![0]), "processor 0".into()));
        assert_eq!(named(&[0, 1, 6, 7, 8, 9, 10]), "processors 0-1,6-10");
        for wrong in ["", "\n", "0-", "a", "0-8192", "3-1", "3-1,5"] {
            assert_eq!(listed(wrong), None, "{wrong:?}");
        }
    }

    #[test]
    fn a_second_one_that_waited_behind_the_first_is_ended_too() {
        let made = Made {
            waits: BTreeSet::from([0x31, 0x35, 0x38, 0x25]).into(),
            kept: vec![0x31, 0x35, 0x38],
            ..Made::default()
        };
        made.next();
        assert_eq!(made.served.borrow().iter().copied().collect::<Vec<_>>(), [0x38]);
        let found = all(&made);
        assert_eq!(found.ended, [0x38, 0x35, 0x31]);
        let said = "the local APIC of processor 0 (xAPIC, version 0x81050010): interrupts of the dead Linux were left in it and \
                    are ended now: 0x38 0x35 0x31 on processor 0";
        assert_eq!(text(&[found]), said);
        assert!(made.served.borrow().is_empty() && made.waits.borrow().is_empty(), "the card's 0x25 came through");
    }

    #[test]
    fn the_highest_of_several_is_the_one_that_an_end_is_for() {
        assert_eq!(all(&serves(&[0x31, 0xec])).ended, [0xec, 0x31]);
    }

    #[test]
    fn a_look_that_found_nothing_ends_nothing_and_says_so() {
        let none = Made::default();
        let found = all(&none);
        assert_eq!(none.ends.get(), 0);
        let line = r#"{"processor":0,"way":"xAPIC","version":2164588560,"ended":[],"stuck":null,"wrong":null}"#;
        assert_eq!(serde_json::to_string(&found).ok().as_deref(), Some(line));
        let said = "the local APIC of processors 0-1 (xAPIC, version 0x81050010): no interrupt of the dead Linux was left in it";
        assert_eq!(text(&[found, Found { processor: 1, ..all(&none) }]), said);
    }

    #[test]
    fn one_that_never_ends_is_named_and_does_not_hold_up_the_comeback() {
        let made = Made { stuck: Some(0x33), ..serves(&[0x33, 0x45]) };
        let found = all(&made);
        assert_eq!(
            (made.ends.get(), &found.ended[..], found.stuck, &found.wrong),
            (MOST, &[0x45][..], Some(0x33), &None)
        );
        let said = text(&[found]);
        assert!(
            said.ends_with("ended now: 0x45 on processor 0; 0x33 on processor 0 is still served after 256 ends"),
            "{said}"
        );
        let alone = Made { stuck: Some(0x33), ..serves(&[0x33]) };
        let said = "the local APIC of processor 0 (xAPIC, version 0x81050010); 0x33 on processor 0 is still served after 256 ends";
        assert_eq!(text(&[all(&alone)]), said);
    }

    #[test]
    fn what_was_ended_before_something_went_wrong_is_named() {
        let said = text(&[all(&Made { fails: Some(1), ..serves(&[0x31, 0x45]) })]);
        let end = "ended now: 0x45 on processor 0; whether one is left on processor 0 is not known: no end";
        assert!(said.ends_with(end), "{said}");
    }

    #[test]
    fn the_newer_way_is_tried_whatever_is_wrong_with_the_older_one() {
        let made = |version| move || Ok(Box::new(Made { version, ..Made::default() }) as Way);
        let refused = || Err("refused".to_owned());
        let way = |found: Result<(&'static str, u32, Way), String>| found.map(|(way, version, _)| (way, version));
        assert_eq!(way(reach(made(0x8105_0010), || panic!("not asked"))), Ok(("xAPIC", 0x8105_0010)));
        for nothing in [0, u32::MAX] {
            assert_eq!(way(reach(made(nothing), made(0x5_0014))), Ok(("x2APIC", 0x5_0014)));
        }
        assert_eq!(way(reach(refused, made(0x5_0014))), Ok(("x2APIC", 0x5_0014)));
        assert_eq!(way(reach(refused, made(0))), Err("refused; no local APIC has the version 0x0".into()));
        let found = Found { wrong: Some("refused; refused".into()), ..Found::default() };
        let said = "no local APIC was reached; whether one is left on processor 0 is not known: refused; refused";
        assert_eq!(text(&[found]), said);
    }

    #[test]
    fn a_register_has_its_number_in_the_newer_way() {
        assert_eq!([VERSION, END, SERVED + 0x70].map(Numbered::number), [0x803, 0x80b, 0x817]);
    }
}
