//! Machines whose pages lie in the region so that many of one layer come in a
//! row: the module gives those to the layer in one batch. A crash inside one, a
//! page that is there twice in the middle of one, and one that is lost there.

use std::any::Any;

use virtax_host_module::Control;

use crate::cases::{Case, agrees, control, free_pages_come_as_zeros, status};
use crate::harm::{Kept, told_of_refused};
use crate::machine::{Machine, bytes, handed_in, layer};

const PAGES: u64 = 640;
/// What the layer below has, from its first page on.
const BASE: u64 = 100;
/// Which pages each machine wrote, none that another one did. The first and
/// the last batch of each are not full, those between are.
const FORWARDS: std::ops::Range<u64> = 100..300;
const BACKWARDS: std::ops::Range<u64> = 300..500;
const MIXED: std::ops::Range<u64> = 500..600;
/// Pages in the middle of a full batch of `forwards`.
const TWICE: u64 = 220;
const LOST: u64 = 230;

pub(crate) fn cases() -> Vec<Case> {
    let case = |name, before, found| Case {
        name,
        made,
        before,
        found,
    };
    vec![
        case("batch", || {}, || found(false)),
        case(
            "batch-with-a-twin",
            || Kept::open().twin(TWICE, &bytes("twin", TWICE, 1)),
            || found(true),
        ),
        case(
            "batch-with-a-loss",
            || Kept::open().note(LOST, |_| 0),
            found_without_one,
        ),
    ]
}

/// Every page is taken by one processor: then they lie one after the other.
fn on_one_processor() {
    // SAFETY: a set of processors is plain numbers, and the call only reads it.
    let answer = unsafe {
        let mut only: libc::cpu_set_t = std::mem::zeroed();
        libc::CPU_SET(0, &mut only);
        libc::sched_setaffinity(0, size_of::<libc::cpu_set_t>(), &raw const only)
    };
    assert_eq!(answer, 0, "{}", std::io::Error::last_os_error());
}

fn made() -> Box<dyn Any> {
    on_one_processor();
    let control = control();
    // Pages before all others, which are free at the crash.
    let before = Machine::made(&control, "before", 64, &[]);
    (0..64).for_each(|index| before.write(index, "before", 1));
    handed_in(&control, "base", PAGES, BASE)
        .finish()
        .expect("the layer is whole");
    let forwards = Machine::made(&control, "forwards", PAGES, &[layer("base")]);
    FORWARDS.for_each(|index| forwards.write(index, "forwards", 1));
    let backwards = Machine::made(&control, "backwards", PAGES, &[]);
    BACKWARDS
        .rev()
        .for_each(|index| backwards.write(index, "backwards", 1));
    let mixed = Machine::made(&control, "mixed", PAGES, &[]);
    for index in mixed_order() {
        mixed.write(index, "mixed", 1);
    }
    before.gone(&control);
    agrees();
    Box::new((forwards, backwards, mixed))
}

/// As several processors take pages of one machine: every seventh one.
fn mixed_order() -> impl Iterator<Item = u64> {
    let count = MIXED.end - MIXED.start;
    (0..7).flat_map(move |from| (from..count).step_by(7).map(|at| MIXED.start + at))
}

/// Every page of the machine, over the base when it has one.
fn whole(
    control: &Control,
    name: &str,
    own: std::ops::Range<u64>,
    over_base: bool,
    twice: Option<u64>,
) {
    let machine = Machine::found(control, name, &format!("{name}-own"), PAGES);
    for index in 0..PAGES {
        if twice == Some(index) {
            assert!(
                machine.has(index, name, 1) || machine.has(index, "twin", 1),
                "page {index} is neither what it was nor what was to take its place"
            );
        } else if own.contains(&index) {
            machine.holds(index, name, 1);
        } else if over_base && index < BASE {
            machine.holds(index, "base", 1);
        } else {
            machine.holds_zeros(index);
        }
    }
    machine.gone(control);
}

fn nothing_is_left(control: &Control) {
    agrees();
    let status = status(control);
    assert_eq!((status.layers, status.regions), (0, 0));
    assert_eq!(status.free, status.pages, "every page went back");
    free_pages_come_as_zeros();
}

fn found(twice: bool) -> String {
    let control = &control();
    assert_eq!(told_of_refused(control), [""; 0]);
    agrees();
    whole(control, "forwards", FORWARDS, true, twice.then_some(TWICE));
    whole(control, "backwards", BACKWARDS, false, None);
    whole(control, "mixed", MIXED, false, None);
    control
        .forget(&layer("base"))
        .expect("the module answers")
        .expect("the layer is there");
    nothing_is_left(control);
    "3 machines and the layer below whole".to_owned()
}

/// One machine lost a page in the middle of a batch. After a second crash its
/// refusal may have been told by the kernel before this one: not where that
/// crash was in a batch, but surely where it only came after all was found.
fn found_without_one() -> String {
    let control = &control();
    let told = told_of_refused(control);
    let again = std::env::var("VIRTAX_CRASH_AGAIN").unwrap_or_default();
    let after_all = again == "0" || again.ends_with(":0");
    if after_all {
        assert_eq!(told, [""; 0], "it was told before the second crash");
    } else if !told.is_empty() || again.is_empty() || again.starts_with("batch-") {
        assert_eq!(told, ["region-2 forwards-own forwards LostPage"]);
    }
    agrees();
    whole(control, "backwards", BACKWARDS, false, None);
    whole(control, "mixed", MIXED, false, None);
    let base = control.forget(&layer("base")).expect("the module answers");
    assert!(base.is_ok(), "the layer below lost nothing");
    nothing_is_left(control);
    format!("2 machines whole, {} refused again", told.len())
}
