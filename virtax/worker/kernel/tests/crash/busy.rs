//! A crash at any moment while sixteen threads write the same thousand pages,
//! points of them are made, merged and forgotten, a fork comes and goes over
//! them, and other machines are made, give pages back, leave some in a pipe and
//! go. Each thread notes how far it got after each write: what it noted is there
//! afterwards, what it had not written yet is not, and nothing is refused.

use std::any::Any;
use std::io::Read as _;
use std::sync::atomic::Ordering;
use std::time::Duration;

use virtax_host_module::{Control, MemoryLayerName, PAGE};

use crate::cases::{agrees, control, status};
use crate::machine::{Machine, layer, memory};

const THREADS: u64 = 16;
const PAGES: u64 = 1000;
/// Points that are made before the layers under them become one.
const POINTS: u64 = 3;
const CHURNING: u64 = 2;
/// The word of the ledger that counts writes which were lost before the crash.
const LOST: u64 = 100;

/// What thread `thread` writes into its word of page `index` in its round `round`.
fn value(round: u64, index: u64, thread: u64) -> u64 {
    round << 32 | index << 8 | thread
}

/// The page that a thread writes as the `nth` of a round. Half of the threads
/// go through them in one order, to come to a page together.
fn page_of(nth: u64, thread: u64) -> u64 {
    if thread.is_multiple_of(2) {
        nth
    } else {
        (nth * 7 + thread) % PAGES
    }
}

fn writes(busy: &Machine, ledger: &Machine, thread: u64) {
    for round in 1..=u64::MAX {
        for nth in 0..PAGES {
            let index = page_of(nth, thread);
            let word = busy.word(index, thread);
            // What it wrote the round before is there while the kernel runs, too.
            if round > 1 && word.load(Ordering::Acquire) != value(round - 1, index, thread) {
                ledger.word(0, LOST).fetch_add(1, Ordering::AcqRel);
            }
            word.store(value(round, index, thread), Ordering::Release);
            ledger
                .word(0, thread)
                .store(round << 32 | (nth + 1), Ordering::Release);
        }
    }
}

fn makes_points(control: &Control, busy: &Machine) {
    let mut under: Vec<MemoryLayerName> = Vec::new();
    let mut own = layer("busy-own");
    let mut fork: Option<Machine> = None;
    for turn in 1..=u64::MAX {
        let next = layer(&format!("own-{turn}"));
        control
            .freeze(&busy.region, &next)
            .expect("the module answers")
            .expect("the region is frozen");
        under.push(std::mem::replace(&mut own, next));
        if under.len() as u64 == POINTS {
            let merged = layer(&format!("merged-{turn}"));
            control
                .merge(&busy.region, &under, &merged)
                .expect("the module answers")
                .expect("the layers are merged");
            for name in std::mem::replace(&mut under, vec![merged]) {
                // One that the fork lies over keeps its name.
                let _ = control.forget(&name).expect("the module answers");
            }
        } else {
            if let Some(gone) = fork.take() {
                gone.gone(control);
            }
            let made = Machine::made(control, "fork", PAGES, &under);
            made.word(turn % PAGES, THREADS)
                .store(turn, Ordering::Release);
            fork = Some(made);
        }
    }
}

fn churns(control: &Control, thread: u64) {
    let name = format!("churn-{thread}");
    for time in 1..=u64::MAX {
        let machine = Machine::made(control, &name, 64, &[]);
        for index in 0..64 {
            machine.write(index, &name, time);
        }
        let mut pipe = machine.through_a_pipe(8);
        machine.give_back(4, 30);
        for index in 0..40 {
            machine.write(index, &name, time + 1);
        }
        machine.gone(control);
        let mut page = vec![0; PAGE as usize];
        pipe.read_exact(&mut page).expect("the pipe has it");
    }
}

pub(crate) fn made() -> Box<dyn Any> {
    let busy: &Machine = Box::leak(Box::new(Machine::made(&control(), "busy", PAGES, &[])));
    let ledger: &Machine = Box::leak(Box::new(Machine::made(&control(), "ledger", 1, &[])));
    for thread in 0..THREADS {
        std::thread::spawn(move || writes(busy, ledger, thread));
    }
    std::thread::spawn(move || makes_points(&control(), busy));
    for thread in 0..CHURNING {
        std::thread::spawn(move || churns(&control(), thread));
    }
    // Any moment of the first half second, another one for each number.
    let number: u64 = std::env::var("VIRTAX_CRASH_NUMBER")
        .expect("this case has a number")
        .parse()
        .expect("a number");
    let hash = (number ^ (number >> 3)).wrapping_mul(0x9e37_79b9_7f4a_7c15);
    std::thread::sleep(Duration::from_nanos((hash >> 20) % 500_000_000));
    Box::new(())
}

pub(crate) fn found() -> String {
    let control = &control();
    agrees();
    assert_eq!(control.refused().expect("the module answers"), []);
    let regions = control
        .regions()
        .expect("the module answers")
        .expect("the module lists its regions");
    let own = |name: &str| {
        regions
            .iter()
            .find(|region| region.memory.as_ref() == Some(&memory(name)))
            .map(|region| region.own.as_str().to_owned())
    };
    let ledger = Machine::found(control, "ledger", "ledger-own", 1);
    let busy = Machine::found(control, "busy", &own("busy").expect("it is there"), PAGES);
    let fork = own("fork").map(|own| Machine::found(control, "fork", &own, PAGES));
    let mut noted = 0;
    let mut wrong = Vec::new();
    let lost = ledger.word(0, LOST).load(Ordering::Acquire);
    assert_eq!(lost, 0, "writes were lost while the kernel ran");
    for thread in 0..THREADS {
        let at = ledger.word(0, thread).load(Ordering::Acquire);
        let (round, done) = (at >> 32, at & u64::from(u32::MAX));
        noted += round.saturating_sub(1) * PAGES + done;
        for nth in 0..PAGES {
            let index = page_of(nth, thread);
            let has = |machine: &Machine| machine.word(index, thread).load(Ordering::Acquire);
            let was = |round: u64| {
                if round == 0 {
                    0
                } else {
                    value(round, index, thread)
                }
            };
            let now = has(&busy);
            // The one after the last that it noted may be written or not, in
            // the next round too.
            let right = if nth < done {
                now == was(round) || (done == PAGES && nth == 0 && now == was(round + 1))
            } else {
                now == was(round.saturating_sub(1)) || (nth == done && now == was(round.max(1)))
            };
            if !right {
                wrong.push(format!(
                    "thread {thread}, page {index}: {now:#x} at {at:#x}"
                ));
            }
            if let Some(fork) = &fork {
                let then = has(fork);
                if then != 0 && (then > now || then != was(then >> 32)) {
                    wrong.push(format!("fork, thread {thread}, page {index}: {then:#x}"));
                }
            }
        }
    }
    assert!(
        wrong.is_empty(),
        "{} words are wrong: {:?}",
        wrong.len(),
        &wrong[..wrong.len().min(8)]
    );
    // It runs on.
    for index in 0..PAGES {
        for thread in 0..THREADS {
            busy.word(index, thread).store(thread, Ordering::Release);
        }
    }
    let layers = status(control).layers;
    drop((busy, ledger, fork));
    for region in &regions {
        control
            .remove(&region.region)
            .expect("the module answers")
            .expect("the region goes");
    }
    agrees();
    format!(
        "{noted} writes that were noted, {} machines and {layers} layers",
        regions.len()
    )
}
