//! Something in the kept region is destroyed between the crash and the kernel
//! that looks for the machines: whoever may have had it is refused by name, and
//! every other machine is there with every byte.

use std::any::Any;
use std::fs::{File, OpenOptions};
use std::os::fd::AsRawFd;

use virtax_host_module::{Control, PAGE, RegionName};
use virtax_machine::HostFile;

use crate::cases::{
    Case, agrees, asked_for_memory, control, load, load_with, start_steps, state, status,
    try_load_with, unload,
};
use crate::machine::{Machine, bytes, handed_in, layer};

const PAGES: u64 = 32;
const BASE: u64 = 16;
/// Pages that one machine has and no other: `first`, `second` and `alone`.
const FIRST: [u64; 2] = [20, 21];
const SECOND: u64 = 25;
const ALONE: u64 = 30;

pub(crate) fn cases() -> Vec<Case> {
    let case = |name, before, found| Case {
        name,
        made,
        before,
        found,
    };
    vec![
        case(
            "unharmed",
            || Kept::open().write_room(),
            || {
                let found = found(&[]);
                room_is_left();
                found
            },
        ),
        case(
            "note-gone",
            || Kept::open().note(FIRST[0], |_| 0),
            || found(&["region-1 first-own first LostPage"]),
        ),
        case(
            "note-moved",
            || Kept::open().note(FIRST[0], |note| note + 9),
            || found(&["region-1 first-own first LostPage"]),
        ),
        case(
            "note-of-another",
            || {
                let kept = Kept::open();
                let second = kept.layer_of(SECOND);
                kept.note(FIRST[0], |note| second << INDEX_BITS | (note & INDEX_MASK));
            },
            || {
                found(&[
                    "region-1 first-own first LostPage",
                    "region-2 second-own second LostPage",
                ])
            },
        ),
        case(
            "note-of-a-shared-page-gone",
            || Kept::open().note(3, |_| 0),
            || {
                found(&[
                    "region-1 first-own first LostPage",
                    "region-2 second-own second LostPage",
                ])
            },
        ),
        case(
            "struct-page-gone",
            || Kept::open().no_struct_page(FIRST[0]),
            || found(&["region-1 first-own first LostPage"]),
        ),
        case(
            "note-and-struct-page-gone",
            || {
                let kept = Kept::open();
                kept.no_struct_page(FIRST[0]);
                kept.note(FIRST[0], |_| 0);
            },
            || none_found("a page in it is lost, and nothing says whose it was"),
        ),
        case(
            // Another kernel crashed after it had begun to make its own struct pages.
            "notes-alone",
            || {
                settled().no_struct_pages();
            },
            || found(&[]),
        ),
        case(
            "note-gone-once-settled",
            || settled().note(FIRST[0], |_| 0),
            || none_found(NOTES_DIFFER),
        ),
        case(
            "note-moved-once-settled",
            || settled().note(FIRST[0], |note| note + 9),
            || none_found(NOTES_DIFFER),
        ),
        case(
            "map-fails-once",
            || refused_once("keep_fail_map=1", "the kernel does not map it"),
            || found(&[]),
        ),
        case("start-fails", start_fails_at_each_step, || {
            let found = found(&[]);
            assert_eq!(start_steps(), START_STEPS);
            found
        }),
        case(
            "memory-fails",
            || {
                Kept::open().note(FIRST[0], |_| 0);
                memory_fails_at_each_request();
            },
            || found(&["region-1 first-own first LostPage"]),
        ),
        case(
            // With a second crash after the machines were found.
            "lost-and-crashed-again",
            || Kept::open().note(3, |_| 0),
            lost_and_crashed_again,
        ),
        case(
            "struct-page-lost-and-crashed-again",
            || Kept::open().no_struct_page(3),
            lost_and_crashed_again,
        ),
        case(
            "another-build",
            || Kept::open().of_another_kernel(),
            || none_found("the kernel that crashed was not of the build of this one"),
        ),
        case("another-format", || Kept::open().of_format(5), || {
            none_found(OTHER_FORMAT)
        }),
        Case {
            name: "change",
            made: made_for_a_change,
            before: || assert_eq!(Kept::open().is_used(), NOTES_ALONE),
            found: || found(&[]),
        },
        Case {
            // What it has of its struct pages is not to be read there.
            name: "change-to-another-build",
            made: made_for_a_change,
            before: || {
                let kept = Kept::open();
                kept.no_struct_pages();
                kept.of_another_kernel();
            },
            found: || found(&[]),
        },
        Case {
            name: "change-to-another-format",
            made: made_for_a_change,
            before: || Kept::open().of_format(5),
            found: || none_found(OTHER_FORMAT),
        },
        Case {
            name: "layer-of-a-file",
            made: over_a_file,
            before: || {},
            found: over_a_file_found,
        },
        case(
            "layer-damaged",
            || Kept::open().damage_layer(FIRST[0]),
            || found(&["region-1 - first Damaged"]),
        ),
        case(
            "region-damaged",
            || Kept::open().damage_region("region-1"),
            || found(&["- - - Damaged"]),
        ),
    ]
}

fn made() -> Box<dyn Any> {
    let control = control();
    handed_in(&control, "base", PAGES, BASE)
        .finish()
        .expect("the layer is whole");
    let first = Machine::made(&control, "first", PAGES, &[layer("base")]);
    let second = Machine::made(&control, "second", PAGES, &[layer("base")]);
    let alone = Machine::made(&control, "alone", PAGES, &[]);
    for index in FIRST {
        first.write(index, "first", 1);
    }
    second.write(SECOND, "second", 1);
    alone.write(ALONE, "alone", 1);
    Box::new((first, second, alone))
}

/// As `made`, and once with no second kernel there: then nothing changes.
fn made_for_a_change() -> Box<dyn Any> {
    let made = made();
    unload_next();
    let why = change().expect("the module answers");
    assert!(why.contains("no second one"), "{why}");
    assert_eq!(state(), "armed");
    agrees();
    load_next();
    made
}

/// Goes over to the next kernel on purpose, which this comes back from only
/// with the reason why not.
pub(crate) fn change() -> std::io::Result<String> {
    /// VIRTAX_CRASH_CHANGE of c/crash.h.
    const CHANGE: libc::Ioctl = 0x8080_7843_u32 as libc::Ioctl;
    let device = OpenOptions::new()
        .read(true)
        .write(true)
        .open("/dev/virtax-crash")?;
    let mut refused = [0_u8; 128];
    // SAFETY: the request writes as many bytes as this has.
    match unsafe { libc::ioctl(device.as_raw_fd(), CHANGE, refused.as_mut_ptr()) } {
        0 => Ok(String::from_utf8_lossy(&refused)
            .trim_end_matches('\0')
            .to_owned()),
        _ => Err(std::io::Error::last_os_error()),
    }
}

/// try/crash put both there, and has loaded the next kernel already.
fn load_next() {
    kexec("/next");
}

fn unload_next() {
    kexec("/no-next");
}

fn kexec(script: &str) {
    let status = std::process::Command::new(script)
        .status()
        .expect("try/crash put it there");
    assert!(status.success(), "{script}: {status}");
}

const OTHER_FORMAT: &str = "the kernel that crashed had another version of the module";

const NOTES_DIFFER: &str = "the notes of its pages are not what they were when they were settled";

fn none_found(why: &str) -> String {
    let state = state();
    assert!(state.ends_with(why), "{state}");
    assert_eq!(status(&control()).pages.0, 0, "the region is not used");
    "none of the machines, since any could have had the page".to_owned()
}

/// The region after a kernel that stopped, or gave up, once the notes alone counted.
fn settled() -> Kept {
    assert_eq!(Kept::open().is_used(), 1);
    refused_once("keep_fail_map=1", "the kernel does not map it");
    let kept = Kept::open();
    assert_eq!(kept.is_used(), NOTES_ALONE);
    kept
}

/// A load that fails to find the machines, for a reason that may be gone at the next.
fn refused_once(fail: &str, why: &str) {
    load_with(&format!(" {fail}"));
    let state = state();
    assert!(state.ends_with(why), "{state}");
    unload();
}

/// Loads that lack memory from the first request on while the machines are
/// found again, from the second on and so on to the last, and at last one that
/// has all of it and fails after that. What says which page is whose, and what
/// counts, must be the same after each, byte for byte.
pub(crate) fn memory_fails_at_each_request() {
    // What this first one takes out is lost already.
    refused_once("keep_fail_map=1", "the kernel does not map it");
    let before = Kept::open().said();
    let mut changed = Vec::new();
    let mut fails_at = |request: u32| {
        load_with(&format!(" keep_fail_at={request}"));
        let state = state();
        assert!(
            state.ends_with("there is too little memory to find the machines in it again"),
            "request {request}: {state}"
        );
        let asked = asked_for_memory();
        // One made now has the kernel's own pages: nothing of it goes into the region.
        assert!(!status(&control()).armed, "the region is not used");
        let other = Machine::made(&control(), "other", 4, &[]);
        other.write(1, "other", 1);
        other.gone(&control());
        unload();
        let kept = Kept::open();
        let used = kept.is_used();
        if kept.said() != before || used != NOTES_ALONE {
            changed.push((request, used));
            kept.say(&before);
            kept.used(NOTES_ALONE);
        }
        asked
    };
    let requests = fails_at(u32::MAX);
    let noted = Kept::open().all_noted();
    assert!(
        requests as usize > noted && noted > 0,
        "each of {noted} pages asks once, and more is asked for beside: {requests}"
    );
    for request in 1..=requests {
        let asked = fails_at(request);
        assert!(
            asked >= request,
            "request {request} of {asked} did not fail"
        );
    }
    println!("virtax-try: memory ran out at each of {requests} requests, and after the last");
    assert_eq!(
        changed,
        [],
        "failures that changed notes, tables or what counts"
    );
}

/// Steps of the module's start that come after the machines are found: its
/// three devices and its thread.
const START_STEPS: u32 = 4;

/// The module finds the machines and cannot start all the same, for each of
/// its steps that is left then. The region must be as it was after each.
pub(crate) fn start_fails_at_each_step() {
    // As with memory: what the first load takes out is lost already.
    refused_once("keep_fail_map=1", "the kernel does not map it");
    let before = Kept::open().said();
    let mut changed = Vec::new();
    for step in 1..=START_STEPS {
        let failed = try_load_with(&format!(" fail_start={step}")).expect_err("no start");
        assert_eq!(failed.raw_os_error(), Some(libc::ENOMEM), "{failed}");
        let kept = Kept::open();
        let used = kept.is_used();
        if kept.said() != before || used != NOTES_ALONE {
            changed.push((step, used));
            kept.say(&before);
            kept.used(NOTES_ALONE);
        }
    }
    println!("virtax-try: each of {START_STEPS} steps of the start failed once");
    assert_eq!(
        changed,
        [],
        "failures that changed notes, tables or what counts"
    );
}

/// The kernel before this one refused what was over the layer that they
/// share: its name is free, and no empty layer has it.
fn lost_and_crashed_again() -> String {
    let control = &control();
    assert!(status(control).found);
    let told = told_of_refused(control);
    if std::env::var("VIRTAX_CRASH_AGAIN").as_deref() == Ok("0") {
        assert_eq!(told, [""; 0]);
    }
    // One that crashed on its way had told of them, or this one does.
    for line in &told {
        let refused = [
            "region-1 first-own first LostPage",
            "region-2 second-own second LostPage",
        ];
        assert!(refused.contains(&line.as_str()), "{line}");
    }
    let left = status(control);
    assert_eq!((left.layers, left.regions), (1, 1));
    let alone = Machine::found(control, "alone", "alone-own", PAGES);
    alone.holds(ALONE, "alone", 1);
    handed_in(control, "base", PAGES, 0);
    agrees();
    format!(
        "one machine, {} refused again, and nothing of those left",
        told.len()
    )
}

/// A machine over a layer that comes from a file, of which one page was read.
fn over_a_file() -> Box<dyn Any> {
    let control = control();
    let file: Vec<u8> = (0..BASE)
        .flat_map(|index| bytes("filed", index, 1))
        .collect();
    std::fs::write("/filed", file).expect("the file is written");
    let path = HostFile::from(std::path::PathBuf::from("/filed"));
    control
        .import(&layer("filed"), &path)
        .expect("the module answers")
        .expect("the layer is there");
    let first = Machine::made(&control, "first", PAGES, &[layer("filed")]);
    first.holds(3, "filed", 1);
    first.write(FIRST[0], "first", 1);
    let alone = Machine::made(&control, "alone", PAGES, &[]);
    alone.write(ALONE, "alone", 1);
    Box::new((first, alone))
}

fn over_a_file_found() -> String {
    let control = &control();
    assert_eq!(
        told_of_refused(control),
        ["region-1 first-own first NoFile"]
    );
    let alone = Machine::found(control, "alone", "alone-own", PAGES);
    alone.holds(ALONE, "alone", 1);
    assert_eq!((status(control).layers, status(control).regions), (1, 1));
    alone.gone(control);
    agrees();
    "the machine over a file's layer refused, and the other one whole".to_owned()
}

pub(crate) fn told_of_refused(control: &Control) -> Vec<String> {
    let text = |name: Option<String>| name.unwrap_or_else(|| "-".to_owned());
    let mut told: Vec<String> = control
        .refused()
        .expect("the module says what it refused")
        .into_iter()
        .map(|region| {
            format!(
                "{} {} {} {:?}",
                text(region.region.map(|name| name.to_string())),
                text(region.own.map(|name| name.to_string())),
                text(region.memory.map(|name| name.to_string())),
                region.why
            )
        })
        .collect();
    told.sort();
    told
}

fn found(refused: &[&str]) -> String {
    let control = &control();
    assert_eq!(told_of_refused(control), refused);
    let there = |name: &str| {
        control
            .regions()
            .expect("the module answers")
            .expect("the module lists its regions")
            .iter()
            .any(|region| {
                region
                    .memory
                    .as_ref()
                    .is_some_and(|memory| memory.as_str() == name)
            })
    };
    let mut whole = 0;
    let empty = status(control).pages;
    for (name, over_base, own) in [
        ("first", true, &FIRST[..]),
        ("second", true, &[SECOND][..]),
        ("alone", false, &[ALONE][..]),
    ] {
        if !there(name) {
            continue;
        }
        whole += 1;
        let machine = Machine::found(control, name, &format!("{name}-own"), PAGES);
        for index in 0..PAGES {
            if own.contains(&index) {
                machine.holds(index, name, 1);
            } else if over_base && index < BASE {
                machine.holds(index, "base", 1);
            } else {
                machine.holds_zeros(index);
            }
        }
        machine.gone(control);
    }
    assert_eq!(
        whole + refused.len(),
        3,
        "every machine is whole or refused"
    );
    let base_is_there = control.forget(&layer("base")).expect("the module answers");
    agrees();
    assert_eq!(status(control).free, empty, "every page went back");
    assert_eq!(
        status(control).layers,
        0,
        "no layer of a refused machine stays"
    );
    let fresh: RegionName = {
        let machine = Machine::made(control, "fresh", PAGES, &[]);
        machine.region.clone()
    };
    assert_eq!(
        fresh.as_str(),
        "region-4",
        "no refused machine's name is given again"
    );
    format!(
        "{whole} machines whole, {} refused, the layer they shared {}",
        refused.len(),
        if base_is_there.is_ok() {
            "whole"
        } else {
            "gone"
        }
    )
}

/// Fails unless loading the module left what the crash path wrote down, but for the two places that a module takes for
/// the next crash as it starts: where the processors answer the stop, and the word that says that a record is there.
/// What goes on with the machines has copied the room before it loads the module.
pub(crate) fn room_is_left() {
    unload();
    let changed = Kept::open().room_changed();
    load();
    let taken: Vec<_> = (0..STILL_STAND).step_by(8).chain([STILL_ROOM]).collect();
    let other = |from: &[usize], than: &[usize]| {
        let mut other = from
            .iter()
            .copied()
            .filter(|at| than.binary_search(at).is_err());
        (other.next(), other.count())
    };
    let (more, fewer) = (other(&changed, &taken), other(&taken, &changed));
    assert_eq!(
        (more, fewer),
        ((None, 0), (None, 0)),
        "words of the room that changed and may not, and that a module takes and has not: the first, and how many follow"
    );
}

const INDEX_BITS: u32 = 40;
const INDEX_MASK: u64 = (1 << INDEX_BITS) - 1;

/// Where c/keep.h has it in the region's head, tables and notes.
const VERSION: usize = 8;
const CHECK: usize = 12;
const KERNEL: usize = 104;
const COUNT_AT: usize = 112;
const PRIVATE_AT: usize = 116;
const SETTLED: usize = 128;
const HEAD: usize = 136;
const TABLES: usize = 32;
const NOTES: usize = 48;
const ROOM: usize = 64;
const ROOM_SIZE: usize = 72;
/// In the room, by c/still.h: where the place for stopped processors begins, which this module leaves alone when others
/// may stand there, and where the crash path's record begins.
const STILL_STAND: usize = 96 << 10;
const STILL_ROOM: usize = 128 << 10;
const STRUCTS: usize = 80;
const STRUCTS_SIZE: usize = 88;
const PAGES_AT: usize = 96;
const LAYERS_AT: usize = 120;
const PAGE_STRUCT: usize = 108;
const USED: usize = 124;
/// What the head says there while a page's note alone says whose it is.
const NOTES_ALONE: u32 = 2;
const LAYER_SLOT: usize = 1024;
const REGIONS_AT: usize = 8 << 20;
const REGION_SLOT: usize = 512;
const NAME_AT: usize = 16;

/// The kept region of the kernel that crashed, while the module is not loaded.
pub(crate) struct Kept {
    at: *mut u8,
    size: usize,
    _memory: File,
}

impl Kept {
    pub(crate) fn open() -> Self {
        let parameters = std::fs::read_to_string("/parameters").expect("try/crash put them there");
        let number = |name: &str| {
            let text = parameters
                .split_whitespace()
                .find_map(|word| word.strip_prefix(name))
                .expect("the parameter is there");
            text.strip_prefix("0x").map_or_else(
                || text.parse().expect("a number"),
                |hex| i64::from_str_radix(hex, 16).expect("a number"),
            )
        };
        let memory = OpenOptions::new()
            .read(true)
            .write(true)
            .open("/dev/mem")
            .expect("the kernel's memory opens");
        let size = usize::try_from(number("keep_size=")).expect("a size");
        // SAFETY: a shared mapping of the region, which nothing uses before the module is loaded.
        let at = unsafe {
            libc::mmap(
                std::ptr::null_mut(),
                size,
                libc::PROT_READ | libc::PROT_WRITE,
                libc::MAP_SHARED,
                memory.as_raw_fd(),
                number("keep_at="),
            )
        };
        assert_ne!(at, libc::MAP_FAILED, "{}", std::io::Error::last_os_error());
        Self {
            at: at.cast(),
            size,
            _memory: memory,
        }
    }

    fn word(&self, at: usize) -> *mut u64 {
        assert!(at + 8 <= self.size && at.is_multiple_of(8));
        // SAFETY: inside the live mapping, and aligned.
        unsafe { self.at.add(at).cast() }
    }

    fn read(&self, at: usize) -> u64 {
        // SAFETY: a word of the live mapping.
        unsafe { self.word(at).read_volatile() }
    }

    fn part(&self, named_at: usize) -> usize {
        usize::try_from(self.read(named_at)).expect("an offset")
    }

    /// Which page of the region is the only one noted as page `index` of a layer.
    fn noted(&self, index: u64) -> usize {
        let notes = self.part(NOTES);
        let found: Vec<usize> = (0..self.size / PAGE as usize)
            .filter(|at| {
                let note = self.read(notes + at * 8);
                note >> INDEX_BITS != 0 && note & INDEX_MASK == index
            })
            .collect();
        assert_eq!(found.len(), 1, "one page is noted as page {index}");
        found[0]
    }

    /// How many pages of the region are noted.
    fn all_noted(&self) -> usize {
        let notes = self.part(NOTES);
        (0..self.size / PAGE as usize)
            .filter(|at| self.read(notes + at * 8) >> INDEX_BITS != 0)
            .count()
    }

    /// The notes that two pages have which layers have, both of them.
    pub(crate) fn doubled(&self) -> Vec<u64> {
        let notes = self.part(NOTES);
        let structs = self.part(STRUCTS);
        let size = usize::try_from(self.read(PAGE_STRUCT - 4) >> 32).expect("a size");
        let layers_at =
            usize::try_from(self.read(LAYERS_AT) & u64::from(u32::MAX)).expect("a place");
        let mut had: Vec<u64> = (self.part(PAGES_AT) / PAGE as usize..self.size / PAGE as usize)
            .filter(|page| self.read(structs + page * size + layers_at) != 0)
            .map(|page| self.read(notes + page * 8))
            .collect();
        assert!(!had.is_empty(), "layers had pages");
        had.sort_unstable();
        had.windows(2)
            .filter(|two| two[0] == two[1])
            .map(|two| two[0])
            .collect()
    }

    fn said_at(&self) -> [std::ops::Range<usize>; 2] {
        let part = |at| self.part(at)..self.part(at) + self.part(at + 8);
        [part(TABLES), part(NOTES)]
    }

    /// The bytes of the tables and the notes.
    fn said(&self) -> Vec<u8> {
        let mut said = Vec::new();
        for part in self.said_at() {
            // SAFETY: inside the live mapping, which nothing writes while the module is not loaded.
            let bytes = unsafe { std::slice::from_raw_parts(self.at.add(part.start), part.len()) };
            said.extend_from_slice(bytes);
        }
        said
    }

    fn say(&self, said: &[u8]) {
        let mut from = 0;
        for part in self.said_at() {
            // SAFETY: inside the live mapping, which nothing else uses while the module is not loaded.
            unsafe {
                std::ptr::copy_nonoverlapping(
                    said[from..].as_ptr(),
                    self.at.add(part.start),
                    part.len(),
                )
            };
            from += part.len();
        }
        assert_eq!(from, said.len());
    }

    pub(crate) fn note(&self, index: u64, changed: impl Fn(u64) -> u64) {
        let at = self.part(NOTES) + self.noted(index) * 8;
        // SAFETY: a word of the live mapping.
        unsafe { self.word(at).write_volatile(changed(self.read(at))) };
    }

    /// Makes the first page that no layer has one more page `index` of the
    /// layer that has one, with these bytes: as it is when a page was to take
    /// another's place, and the kernel crashed before the other one was gone.
    pub(crate) fn twin(&self, index: u64, bytes: &[u8]) {
        let (notes, structs) = (self.part(NOTES), self.part(STRUCTS));
        let size = usize::try_from(self.read(PAGE_STRUCT - 4) >> 32).expect("a size");
        let had = self.noted(index);
        let free = (self.part(PAGES_AT) / PAGE as usize..had)
            .find(|page| self.read(notes + page * 8) == 0)
            .expect("a page before it is free");
        for word in (0..size).step_by(8) {
            // SAFETY: a word of the live mapping.
            unsafe {
                self.word(structs + free * size + word)
                    .write_volatile(self.read(structs + had * size + word))
            };
        }
        assert_eq!(bytes.len(), PAGE as usize);
        // SAFETY: a page inside the live mapping, which nothing else uses while the module is not loaded.
        unsafe {
            std::ptr::copy_nonoverlapping(
                bytes.as_ptr(),
                self.at.add(free * PAGE as usize),
                bytes.len(),
            )
        };
        // SAFETY: a word of the live mapping.
        unsafe {
            self.word(notes + free * 8)
                .write_volatile(self.read(notes + had * 8))
        };
    }

    fn layer_of(&self, index: u64) -> u64 {
        self.read(self.part(NOTES) + self.noted(index) * 8) >> INDEX_BITS
    }

    fn room(&self) -> impl Iterator<Item = usize> {
        let from = self.part(ROOM);
        (from..from + self.part(ROOM_SIZE)).step_by(8)
    }

    /// Writes the room full, as a crash path that has much to write down.
    pub(crate) fn write_room(&self) {
        for at in self.room() {
            // SAFETY: a word of the live mapping.
            unsafe { self.word(at).write_volatile(!(at as u64)) };
        }
    }

    /// Where in the room the words are that no longer have what `write_room` wrote.
    fn room_changed(&self) -> Vec<usize> {
        assert!(self.room().count() > STILL_ROOM / 8, "there is a room");
        let from = self.part(ROOM);
        self.room()
            .filter(|at| self.read(*at) != !(*at as u64))
            .map(|at| at - from)
            .collect()
    }

    fn is_used(&self) -> u32 {
        (self.read(USED - 4) >> 32) as u32
    }

    fn used(&self, used: u32) {
        let kept = self.read(USED - 4) & u64::from(u32::MAX);
        // SAFETY: a word of the live mapping.
        unsafe {
            self.word(USED - 4)
                .write_volatile(kept | u64::from(used) << 32)
        };
    }

    fn half(&self, at: usize, value: u32) {
        let (word, high) = (at / 8 * 8, at % 8 * 8);
        let kept = self.read(word) & !(u64::from(u32::MAX) << high);
        // SAFETY: a word of the live mapping.
        unsafe {
            self.word(word)
                .write_volatile(kept | u64::from(value) << high)
        };
    }

    /// The check of the head as the module makes it: without itself and the two words that change later.
    fn checked(&self) {
        let mut head = Vec::new();
        for at in (0..HEAD).step_by(8) {
            head.extend_from_slice(&self.read(at).to_le_bytes());
        }
        for at in [CHECK, USED, SETTLED] {
            head[at..at + 4].fill(0);
        }
        let check = head.iter().fold(u32::MAX, |mut check, byte| {
            check ^= u32::from(*byte);
            for _ in 0..8 {
                check = check >> 1 ^ (check & 1) * 0x82f6_3b78;
            }
            check
        });
        self.half(CHECK, check);
    }

    /// The head as a kernel of another build makes it, whose struct pages have their members elsewhere.
    fn of_another_kernel(&self) {
        let before = self.read(CHECK - 4) >> 32;
        self.checked();
        assert_eq!(self.read(CHECK - 4) >> 32, before, "the check is known here");
        self.half(KERNEL, !self.read(KERNEL) as u32);
        for at in [COUNT_AT, PRIVATE_AT, LAYERS_AT] {
            self.half(at, 60);
        }
        self.checked();
    }

    fn of_format(&self, version: u32) {
        self.half(VERSION, version);
        self.checked();
    }

    fn no_struct_page(&self, index: u64) {
        let size = usize::try_from(self.read(PAGE_STRUCT - 4) >> 32).expect("a size");
        let at = self.part(STRUCTS) + self.noted(index) * size;
        for word in (at..at + size).step_by(8) {
            // SAFETY: a word of the live mapping.
            unsafe { self.word(word).write_volatile(0) };
        }
    }

    fn no_struct_pages(&self) {
        let from = self.part(STRUCTS);
        for word in (from..from + self.part(STRUCTS_SIZE)).step_by(8) {
            // SAFETY: a word of the live mapping.
            unsafe { self.word(word).write_volatile(0) };
        }
    }

    fn damage(&self, slots: usize, slot: usize) {
        for at in [slots, slots + slot] {
            let at = at + NAME_AT + 8;
            // SAFETY: a word of the live mapping.
            unsafe { self.word(at).write_volatile(!self.read(at)) };
        }
    }

    /// The entry of the layer that has the page.
    fn damage_layer(&self, index: u64) {
        let number = usize::try_from(self.layer_of(index)).expect("a number");
        self.damage(self.part(TABLES) + number * 2 * LAYER_SLOT, LAYER_SLOT);
    }

    fn damage_region(&self, name: &str) {
        let mut wanted = [0; 8];
        wanted.copy_from_slice(name.as_bytes());
        let table = self.part(TABLES) + REGIONS_AT;
        let entry = (0..1024)
            .map(|number| table + number * 2 * REGION_SLOT)
            .find(|entry| {
                [0, REGION_SLOT]
                    .iter()
                    .any(|slot| self.read(entry + slot + NAME_AT) == u64::from_le_bytes(wanted))
            })
            .expect("the region has an entry");
        self.damage(entry, REGION_SLOT);
    }
}

impl Drop for Kept {
    fn drop(&mut self) {
        // SAFETY: the address and size are those mmap returned.
        unsafe { libc::munmap(self.at.cast(), self.size) };
    }
}
