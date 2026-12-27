//! One machine that has nearly all of the kept region: how long the second
//! kernel takes to find it again, and whether every page is where it was.

use std::any::Any;
use std::sync::atomic::Ordering;

use crate::cases::{agrees, control, status};
use crate::machine::Machine;

const THREADS: u64 = 4;
/// Pages that are left free, for what else the case makes.
const LEFT: u64 = 1024;

fn value(index: u64) -> u64 {
    (index + 1).wrapping_mul(0x9e37_79b9_7f4a_7c15)
}

/// Each page of the machine once, by several threads.
fn all_pages(pages: u64, each: impl Fn(u64) + Sync) {
    std::thread::scope(|scope| {
        for thread in 0..THREADS {
            let each = &each;
            scope.spawn(move || (thread..pages).step_by(THREADS as usize).for_each(each));
        }
    });
}

pub(crate) fn made() -> Box<dyn Any> {
    written(|index, _| index)
}

/// The machine wrote its pages in an order that puts no two that follow each
/// other in the region near each other in the machine.
pub(crate) fn made_scattered() -> Box<dyn Any> {
    // A prime that is more than any number of pages: every page comes once.
    written(|index, pages| index * 0x7fff_ffff % pages)
}

fn written(order: fn(u64, u64) -> u64) -> Box<dyn Any> {
    let control = control();
    let note = Machine::made(&control, "note", 1, &[]);
    let pages = status(&control).free.0 / virtax_host_module::PAGE - LEFT;
    note.write_number(pages);
    let machine = Machine::made(&control, "full", pages, &[]);
    all_pages(pages, |turn| {
        let index = order(turn, pages);
        machine
            .word(index, index % 512)
            .store(value(index), Ordering::Relaxed);
    });
    Box::new((note, machine))
}

pub(crate) fn found() -> String {
    let control = &control();
    let note = Machine::found(control, "note", "note-own", 1);
    let pages = note.number();
    let machine = Machine::found(control, "full", "full-own", pages);
    all_pages(pages, |index| {
        let is = machine.word(index, index % 512).load(Ordering::Relaxed);
        assert_eq!(is, value(index), "page {index}");
    });
    agrees();
    format!("a machine of {pages} pages with every page in its place")
}
