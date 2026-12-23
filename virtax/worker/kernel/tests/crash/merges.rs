//! A machine whose points are made and merged many times over, with a fork that
//! keeps an early one: the merged layer then takes the pages of the layers it
//! was made of as its own. A crash at any step of that changes no page.

use std::any::Any;

use virtax_host_module::MemoryLayerName;

use crate::cases::{agrees, armed, control, passed, status};
use crate::machine::{Machine, layer};

const PAGES: u64 = 16;
const MERGES: u64 = 80;
/// Points that are made before the layers under them become one.
const POINTS: u64 = 3;
/// When the fork is made, in points.
const FORKED: u64 = 30;

/// Which write of the page was its last, of `writes` that went through all pages in turn from the 1st on.
fn last(page: u64, writes: u64) -> u64 {
    (1..=writes)
        .rev()
        .find(|write| write % PAGES == page)
        .unwrap_or(0)
}

pub(crate) fn made() -> Box<dyn Any> {
    let control = control();
    let done = Machine::made(&control, "done", 1, &[]);
    let machine = Machine::made(&control, "merged", PAGES, &[]);
    let mut own = layer("merged-own");
    let mut under: Vec<MemoryLayerName> = Vec::new();
    let mut fork = None;
    armed();
    for point in 1..=MERGES * POINTS {
        machine.write(point % PAGES, "merged", point);
        done.write_number(point);
        let next = layer(&format!("own-{point}"));
        control
            .freeze(&machine.region, &next)
            .expect("the module answers")
            .expect("the region is frozen");
        under.push(std::mem::replace(&mut own, next));
        if point == FORKED {
            fork = Some(Machine::made(&control, "fork", PAGES, &under));
        }
        if point.is_multiple_of(POINTS) {
            let merged = layer(&format!("merged-{point}"));
            control
                .merge(&machine.region, &under, &merged)
                .expect("the module answers")
                .expect("the layers are merged");
            for name in std::mem::replace(&mut under, vec![merged]) {
                // What the fork lies over stays until it goes.
                let _ = control.forget(&name).expect("the module answers");
            }
        }
    }
    println!("virtax-try: {} steps passed", passed());
    Box::new((done, machine, fork))
}

pub(crate) fn found() -> String {
    let control = &control();
    agrees();
    assert_eq!(control.refused().expect("the module answers"), []);
    let done = Machine::found(control, "done", "done-own", 1);
    let writes = done.number();
    let regions = control
        .regions()
        .expect("the module answers")
        .expect("the module lists its regions");
    let mut machines = 0;
    for region in &regions {
        let name = region.memory.as_ref().map_or("", |name| name.as_str());
        let written = match name {
            "merged" => writes,
            "fork" => FORKED,
            _ => continue,
        };
        let machine = Machine::found(control, name, region.own.as_str(), PAGES);
        for page in 0..PAGES {
            match last(page, written) {
                0 => machine.holds_zeros(page),
                // The machine wrote the page once more and was not told so yet.
                _ if name == "merged"
                    && page == (writes + 1) % PAGES
                    && machine.has(page, "merged", writes + 1) => {}
                write => machine.holds(page, "merged", write),
            }
        }
        machines += 1;
    }
    assert!(
        machines == 2 || (machines == 1 && writes <= FORKED),
        "{machines} machines after {writes} points"
    );
    let layers = status(control).layers;
    format!("{machines} machines as they were after {writes} points, over {layers} layers")
}
