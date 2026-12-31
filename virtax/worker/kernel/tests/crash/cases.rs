use std::any::Any;
use std::io::Read;
use std::os::fd::AsRawFd;

use virtax_host_module::{Control, CreateFailure, KeepStatus, PAGE, RegionName, Storage};
use virtax_machine::Bytes;

use crate::harm::{Kept, memory_fails_at_each_request, room_is_left, start_fails_at_each_step};
use crate::machine::{Machine, bytes, handed_in, layer, memory};

/// One case: `made` makes what is there at the crash and gives back what must
/// stay open until then; `before` does what must happen before the module of the
/// next kernel is loaded; `found` looks at it afterwards and says what it saw.
pub(crate) struct Case {
    pub(crate) name: &'static str,
    pub(crate) made: fn() -> Box<dyn Any>,
    pub(crate) before: fn(),
    pub(crate) found: fn() -> String,
}

pub(crate) fn all() -> Vec<Case> {
    let mut all = vec![
        Case {
            name: "held-past-the-module",
            made: held_past_the_module,
            before: || {},
            found: held_past_the_module_found,
        },
        Case {
            name: "one-machine",
            made: one_machine,
            before: || {},
            found: one_machine_found,
        },
        Case {
            name: "names",
            made: names,
            before: || {},
            found: names_found,
        },
        Case {
            name: "ten",
            made: crate::ten::made,
            before: || {},
            found: crate::ten::found,
        },
        Case {
            name: "full",
            made: crate::full::made,
            before: || {},
            found: crate::full::found,
        },
        Case {
            name: "full-scattered",
            made: crate::full::made_scattered,
            before: || {},
            found: crate::full::found,
        },
        Case {
            name: "busy",
            made: crate::busy::made,
            before: || {
                let doubled = Kept::open().doubled();
                assert_eq!(doubled, [], "notes that two pages have");
            },
            found: crate::busy::found,
        },
        Case {
            // Machines write and points are taken up to the change itself.
            name: "change-busy",
            made: crate::busy::made,
            before: || {},
            found: crate::busy::found,
        },
        Case {
            name: "merges",
            made: crate::merges::made,
            before: || {},
            found: crate::merges::found,
        },
        Case {
            name: "load",
            made: load_again,
            before: || Kept::open().write_room(),
            found: used_as_it_must,
        },
        Case {
            name: "unload",
            made: unload_when_empty,
            before: || Kept::open().write_room(),
            found: used_as_it_must,
        },
        Case {
            name: "steps",
            made: crate::steps::made,
            before: || {},
            found: crate::steps::found,
        },
        Case {
            name: "steps-laid-twice",
            made: laid_twice,
            before: || {},
            found: crate::steps::found,
        },
        Case {
            name: "steps-without-memory",
            made: crate::steps::made,
            before: memory_fails_at_each_request,
            found: crate::steps::found,
        },
        Case {
            name: "steps-without-start",
            made: crate::steps::made,
            before: start_fails_at_each_step,
            found: crate::steps::found,
        },
    ];
    all.extend(crate::batch::cases());
    all.extend(crate::harm::cases());
    all
}

pub(crate) fn status(control: &Control) -> KeepStatus {
    control
        .keep_status()
        .expect("the module says what it keeps")
}

pub(crate) fn control() -> Control {
    Control::open().expect("the host module is loaded")
}

fn parameter(name: &str) -> String {
    format!("/sys/module/virtax_host/parameters/{name}")
}

/// The module crashes the kernel at the step that VIRTAX_CRASH_AT names,
/// counted from now on; without one it only counts.
pub(crate) fn armed() {
    let step = std::env::var("VIRTAX_CRASH_AT").unwrap_or_default();
    let step = if step.is_empty() { "0" } else { &step };
    std::fs::write(parameter("crash_at"), step).expect("the module has its test hooks");
}

/// Each page that a kept layer takes is noted, taken out again for want of
/// memory and noted a second time.
fn laid_twice() -> Box<dyn Any> {
    std::fs::write(parameter("lay_twice"), "1").expect("the module has its test hooks");
    let made = crate::steps::made();
    agrees();
    made
}

/// How many steps the module passed since `armed`.
pub(crate) fn passed() -> u64 {
    std::fs::read_to_string(parameter("crash_at"))
        .expect("the module has its test hooks")
        .trim()
        .parse()
        .expect("a number")
}

/// Fails unless the region's notes, counts and tables say what its layers
/// have. The module as it is delivered has no such check: try/crash says when
/// that one runs.
pub(crate) fn agrees() {
    if std::env::var("VIRTAX_CRASH_DELIVERED").as_deref() == Ok("1") {
        let there = std::fs::exists(parameter("keep_check")).expect("the module is loaded");
        assert!(
            !there,
            "this module has test hooks and is not the delivered one"
        );
        return;
    }
    let differences =
        std::fs::read_to_string(parameter("keep_check")).expect("the module has its test hooks");
    assert_eq!(differences.trim(), "0", "places in the kept region differ");
}

/// Takes every page that no layer has, also one that was on its way into a
/// layer at the crash, and fails unless each comes as zeros.
pub(crate) fn free_pages_come_as_zeros() {
    let control = control();
    let before = status(&control);
    let pages = before.free.0 / PAGE;
    let machine = Machine::made(&control, "all-that-is-free", pages, &[]);
    let old = (0..pages).filter(|index| !machine.is_new(*index)).count();
    assert_eq!(status(&control).free.0, 0, "all of them were taken");
    machine.gone(&control);
    assert_eq!(status(&control).free, before.free);
    assert_eq!(old, 0, "of {pages} free pages came with old bytes");
}

/// What became of the region the module was given.
pub(crate) fn state() -> String {
    std::fs::read_to_string(parameter("keep_state"))
        .expect("the host module is loaded")
        .trim()
        .to_owned()
}

/// How often memory was asked for while the machines were found again.
pub(crate) fn asked_for_memory() -> u32 {
    count("keep_asked")
}

/// How many steps the module's start has after they were found.
pub(crate) fn start_steps() -> u32 {
    count("start_steps")
}

fn count(name: &str) -> u32 {
    std::fs::read_to_string(parameter(name))
        .expect("the module has its test hooks")
        .trim()
        .parse()
        .expect("a number")
}

pub(crate) fn unload() {
    // SAFETY: a name that ends in a zero byte and no flags.
    let answer = unsafe { libc::syscall(libc::SYS_delete_module, c"virtax_host".as_ptr(), 0) };
    assert_eq!(answer, 0, "{}", std::io::Error::last_os_error());
}

/// Loads the module as try/crash loaded it before.
pub(crate) fn load() {
    load_with("");
}

pub(crate) fn load_with(more: &str) {
    try_load_with(more).expect("the module loads");
}

pub(crate) fn try_load_with(more: &str) -> std::io::Result<()> {
    let module = std::fs::File::open("/virtax_host.ko").expect("try/crash put it there");
    let mut parameters = std::fs::read("/parameters").expect("try/crash put them there");
    parameters.retain(|byte| *byte != b'\n');
    parameters.extend(more.as_bytes());
    parameters.push(0);
    // SAFETY: an open file and a text that ends in a zero byte.
    let answer = unsafe {
        libc::syscall(
            libc::SYS_finit_module,
            module.as_raw_fd(),
            parameters.as_ptr(),
            0,
        )
    };
    match answer {
        0 => Ok(()),
        _ => Err(std::io::Error::last_os_error()),
    }
}

fn crash_at() -> String {
    std::env::var("VIRTAX_CRASH_AT").expect("this case crashes at a step")
}

/// The kernel crashes as the module comes, on either side of the write that
/// says that the region is in use.
fn load_again() -> Box<dyn Any> {
    unload();
    load_with(&format!(" crash_at={}", crash_at()));
    panic!("the module passed {} and did not crash", crash_at());
}

/// The kernel crashes as the module goes, on either side of the write that
/// says that the region is not in use any more.
fn unload_when_empty() -> Box<dyn Any> {
    let machine = Machine::made(&control(), "gone", HELD, &[]);
    for index in 0..HELD {
        machine.write(index, "gone", 1);
    }
    machine.gone(&control());
    armed();
    unload();
    panic!("the module passed {} and did not crash", crash_at());
}

fn used_as_it_must() -> String {
    let step = crash_at();
    let in_use = match step.as_str() {
        "in-use:1" | "before-no-use:1" => true,
        "before-use:1" | "not-in-use:1" => false,
        other => panic!("nothing is known of a crash at {other}"),
    };
    let status = status(&control());
    assert_eq!(status.found, in_use);
    assert_eq!((status.layers, status.regions), (0, 0));
    assert_eq!(status.free, status.pages);
    agrees();
    room_is_left();
    let said = if in_use {
        "in use, with nothing in it"
    } else {
        "not in use"
    };
    format!("the region {said}")
}

const HELD: u64 = 64;

/// The module goes while a pipe holds pages of the region: the region stays
/// mapped, and in use for a second kernel too. Nothing that the kernel still
/// has of it may lie in the module's own memory.
fn held_past_the_module() -> Box<dyn Any> {
    let machine = Machine::made(&control(), "held", HELD, &[]);
    for index in 0..HELD {
        machine.write(index, "held", 1);
    }
    let mut pipe = machine.through_a_pipe(HELD);
    machine.gone(&control());
    unload();
    let named = std::fs::read_to_string("/proc/iomem").expect("the kernel lists its memory");
    assert!(
        named.lines().any(|line| {
            line.trim_start().starts_with("100000000-") && line.ends_with(" : virtax kept region")
        }),
        "the region is still there, by its name: {named}"
    );
    for index in 0..HELD / 2 {
        let mut page = vec![0; PAGE as usize];
        pipe.read_exact(&mut page).expect("the pipe has it");
        assert!(page == bytes("held", index, 1), "page {index} in the pipe");
    }
    load();
    let again = state();
    assert!(
        again.ends_with("something else has it"),
        "it is not used again while a page of it is held: {again}"
    );
    unload();
    Box::new(pipe)
}

fn held_past_the_module_found() -> String {
    let status = status(&control());
    assert!(
        status.found,
        "a region that something held pages of was not in use for the next kernel"
    );
    assert_eq!((status.layers, status.regions), (0, 0));
    assert_eq!(status.free, status.pages);
    format!("the region still in use after its module went with {HELD} of its pages in a pipe")
}

/// 64 MiB and three pages more, so that the last word of bits is not full.
const PAGES: u64 = (64 << 20) / PAGE + 3;

fn is_written(index: u64) -> bool {
    index % 3 != 1
}

fn one_machine() -> Box<dyn Any> {
    let machine = Machine::made(&control(), "alone", PAGES, &[]);
    for index in (0..PAGES).filter(|index| is_written(*index)) {
        machine.write(index, "alone", 1);
    }
    Box::new(machine)
}

fn one_machine_found() -> String {
    let control = &control();
    let empty = status(control).pages;
    let written = (0..PAGES).filter(|index| is_written(*index)).count() as u64;
    assert_eq!(
        empty.0 - status(control).free.0,
        written * PAGE,
        "every page that nothing wrote is free"
    );
    let machine = Machine::found(control, "alone", "alone-own", PAGES);
    let changed = control
        .written(&machine.region, Bytes(PAGES * PAGE))
        .expect("the module answers")
        .expect("the region is there");
    assert_eq!(
        changed.iter().map(|run| run.size.0).sum::<u64>(),
        PAGES * PAGE,
        "which pages were written since is not known: all count as written"
    );
    for index in 0..PAGES {
        if is_written(index) {
            machine.holds(index, "alone", 1);
        } else {
            machine.holds_zeros(index);
        }
    }
    // It runs on: old pages and new ones take writes.
    for index in 0..PAGES {
        machine.write(index, "alone", 2);
    }
    for index in 0..PAGES {
        machine.holds(index, "alone", 2);
    }
    machine.gone(control);
    assert_eq!(status(control).free, empty, "every page went back");
    format!("{PAGES} pages as they were, {written} of them written")
}

const NAMED: u64 = 32;

/// Every region that `names` leaves, as the module lists it: its name, its
/// own layer, its memory, its size and the bytes its own layer has.
const LISTED: [&str; 4] = [
    "region-1 first-own first 32 2",
    "region-3 unmapped-own none 32 0",
    "region-4 low-own both 8 0",
    "region-5 high-own both 16 0",
];
/// The name that was given last; its machine was gone before the crash.
const LAST_NAME: u64 = 6;

fn listed(control: &Control) -> Vec<String> {
    let regions = control.regions().expect("the module answers");
    let mut listed: Vec<String> = regions
        .expect("the module lists its regions")
        .iter()
        .map(|region| {
            format!(
                "{} {} {} {} {}",
                region.region,
                region.own,
                region.memory.as_ref().map_or("none", |name| name.as_str()),
                region.size.0 / PAGE,
                region.held.0 / PAGE
            )
        })
        .collect();
    listed.sort();
    listed
}

fn over_base(control: &Control, own: &str, pages: u64) -> RegionName {
    control
        .create(Bytes(pages * PAGE), &[layer("base")], &layer(own))
        .expect("the module answers")
        .expect("the region is made")
        .name
}

fn mapped(control: &Control, region: &RegionName, into: &str, at: u64) {
    control
        .map(region, &memory(into), Bytes(at * PAGE))
        .expect("the module answers")
        .expect("the region is mapped");
}

/// Regions with a memory of their own, with none and two in one, over a layer
/// that was handed in, and one layer that was handed in by half.
fn names() -> Box<dyn Any> {
    let control = control();
    handed_in(&control, "base", NAMED, NAMED / 2)
        .finish()
        .expect("the layer is whole");
    let first = Machine::made(&control, "first", NAMED, &[layer("base")]);
    first.write(1, "first", 1);
    first.write(NAMED - 1, "first", 1);
    Machine::made(&control, "second", NAMED, &[]).gone(&control);
    over_base(&control, "unmapped-own", NAMED);
    let low = over_base(&control, "low-own", 8);
    mapped(&control, &low, "both", 0);
    let high = over_base(&control, "high-own", 16);
    mapped(&control, &high, "both", 8);
    Machine::made(&control, "last", NAMED, &[]).gone(&control);
    let half = handed_in(&control, "half", NAMED, 3);
    assert_eq!(listed(&control), LISTED);
    Box::new((first, half))
}

fn names_found() -> String {
    let control = control();
    assert_eq!(listed(&control), LISTED);
    let first = Machine::found(&control, "first", "first-own", NAMED);
    for index in 0..NAMED {
        match index {
            1 | 31 => first.holds(index, "first", 1),
            _ if index < NAMED / 2 => first.holds(index, "base", 1),
            _ => first.holds_zeros(index),
        }
    }
    let both = Machine::of(
        "both",
        RegionName::try_from("region-5").expect("a name"),
        24,
    );
    for index in 0..8 {
        both.holds(index, "base", 1);
        both.holds_as(8 + index, "base", index, 1);
    }
    drop(both);
    // What was not handed in whole is not taken for whole, and can still be.
    let over_half = || {
        control
            .create(Bytes(NAMED * PAGE), &[layer("half")], &layer("over-half"))
            .expect("the module answers")
    };
    assert!(matches!(
        over_half(),
        Err(CreateFailure::LayerIncomplete(_))
    ));
    Storage::open()
        .expect("the host module is loaded")
        .incoming(&layer("half"))
        .expect("the layer takes the rest")
        .expect("the layer is there")
        .finish()
        .expect("the layer is whole");
    let fresh = over_half().expect("the region is made").name;
    assert_eq!(
        fresh.as_str(),
        format!("region-{}", LAST_NAME + 1),
        "a name that was given before the crash is not given again"
    );
    format!(
        "the {} regions by their names, sizes, own layers and memories, and gave a new one the name {fresh}",
        LISTED.len()
    )
}
