//! Ten machines, some over one layer that was handed in, some over points of
//! others, some alone; each wrote, was frozen and had its points merged. What
//! all of them and their layers have is written into an eleventh one before the
//! crash, and must be the same after it.

use std::any::Any;
use std::fmt::Write as _;

use virtax_host_module::{Control, MemoryLayerName, PAGE, Pages, Storage};
use virtax_machine::Bytes;

use crate::cases::{agrees, control, status};
use crate::machine::{Machine, handed_in, layer};

const MACHINES: usize = 10;
const PAGES: u64 = 1024;
const TURNS: u64 = 7;
const WRITES: u64 = 90;
/// Points that are made before the layers under them become one.
const POINTS: usize = 3;
const NOTE: u64 = 16;

struct Made {
    machine: Machine,
    name: String,
    own: MemoryLayerName,
    under: Vec<MemoryLayerName>,
    /// How many of `under` are another's: its own points lie above them.
    others: usize,
    state: u64,
}

impl Made {
    fn new(control: &Control, at: usize, under: &[MemoryLayerName]) -> Self {
        let name = format!("ten-{at}");
        Self {
            machine: Machine::made(control, &name, PAGES, under),
            own: layer(&format!("{name}-own")),
            name,
            under: under.to_vec(),
            others: under.len(),
            state: at as u64 + 1,
        }
    }

    fn next(&mut self) -> u64 {
        self.state = self.state.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mixed = (self.state ^ (self.state >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        mixed ^ (mixed >> 27)
    }

    fn turn(&mut self, control: &Control, turn: u64, names: &mut Vec<MemoryLayerName>) {
        for _ in 0..WRITES {
            let page = self.next() % PAGES;
            self.machine.write(page, &self.name, turn);
        }
        if self.next().is_multiple_of(3) {
            let from = self.next() % (PAGES - 8);
            self.machine.give_back(from, 8);
        }
        let point = layer(&format!("{}-point-{turn}", self.name));
        control
            .freeze(&self.machine.region, &point)
            .expect("the module answers")
            .expect("the region is frozen");
        names.push(self.own.clone());
        self.under.push(std::mem::replace(&mut self.own, point));
        if self.under.len() - self.others < POINTS {
            return;
        }
        let merged = layer(&format!("{}-merged-{turn}", self.name));
        control
            .merge(&self.machine.region, &self.under[self.others..], &merged)
            .expect("the module answers")
            .expect("the layers are merged");
        for gone in self.under.split_off(self.others) {
            // One that another machine lies over keeps its name.
            let _ = control.forget(&gone).expect("the module answers");
        }
        names.push(merged.clone());
        self.under.push(merged);
    }
}

fn checksum(sum: u64, page: &[u8]) -> u64 {
    page.chunks_exact(8).fold(sum, |sum, word| {
        let word = u64::from_le_bytes(word.try_into().expect("eight bytes"));
        (sum ^ word).wrapping_mul(0x0100_0000_01b3).rotate_left(29)
    })
}

/// Every machine and every layer, one line each, with its names and a checksum of all its bytes.
fn seen(control: &Control, names: &[MemoryLayerName]) -> String {
    let mut seen = String::new();
    let mut regions = control
        .regions()
        .expect("the module answers")
        .expect("the module lists its regions");
    regions.sort_by(|one, other| one.region.as_str().cmp(other.region.as_str()));
    let mut page = vec![0; PAGE as usize];
    for region in regions {
        let memory = region
            .memory
            .as_ref()
            .map_or("no memory", |name| name.as_str());
        if memory == "note" {
            continue;
        }
        let mut sum = 0;
        for from in (0..region.size.0).step_by(PAGE as usize) {
            let place = Pages {
                from: Bytes(from),
                size: Bytes(PAGE),
            };
            control
                .read(&region.region, place, &mut page)
                .expect("the module answers")
                .expect("the region is there");
            sum = checksum(sum, &page);
        }
        writeln!(
            seen,
            "{} own {} in {memory}, {} bytes: {sum:016x}",
            region.region, region.own, region.size.0
        )
        .expect("a string takes it");
    }
    let storage = Storage::open().expect("the host module is loaded");
    for name in names {
        let Ok(Ok(outgoing)) = storage.outgoing(name) else {
            continue;
        };
        let held = control
            .holds(name)
            .expect("the module answers")
            .expect("the layer is there");
        let mut sum = 0;
        let mut pages = 0;
        for run in &held {
            for at in (run.from.0..run.from.0 + run.size.0).step_by(PAGE as usize) {
                outgoing.read(at, &mut page).expect("the page is read");
                sum = checksum(sum ^ at, &page);
                pages += 1;
            }
        }
        writeln!(seen, "layer {name}, {pages} pages: {sum:016x}").expect("a string takes it");
    }
    seen
}

pub(crate) fn made() -> Box<dyn Any> {
    let control = control();
    let note = Machine::made(&control, "note", NOTE, &[]);
    let base = layer("base");
    handed_in(&control, "base", PAGES, PAGES / 2)
        .finish()
        .expect("the layer is whole");
    let mut names = vec![base.clone()];
    let mut all: Vec<Made> = Vec::new();
    for at in 0..MACHINES {
        let made = match at {
            0..=3 => Made::new(&control, at, std::slice::from_ref(&base)),
            4 | 5 => Made::new(&control, at, &[]),
            // Over the points of one of the first six, which goes on meanwhile.
            _ => {
                let under = all[at - 6].under.clone();
                Made::new(&control, at, &under)
            }
        };
        all.push(made);
        // The ones that are there go on, so that the next lies over what they are now.
        for turn in 0..TURNS {
            for (index, made) in all.iter_mut().enumerate() {
                if (index as u64 + turn).is_multiple_of(4) || index == at {
                    made.turn(&control, at as u64 * TURNS + turn, &mut names);
                }
            }
        }
    }
    // Written since the last point: in their own layers.
    for made in &all {
        made.machine.write(5, &made.name, 1000);
    }
    let mut text = names
        .iter()
        .map(MemoryLayerName::as_str)
        .collect::<Vec<_>>()
        .join(" ");
    text.push('\n');
    text.push_str(&seen(&control, &names));
    note.write_text(&text);
    println!("virtax-try: {text}");
    Box::new((
        note,
        all.into_iter().map(|made| made.machine).collect::<Vec<_>>(),
    ))
}

pub(crate) fn found() -> String {
    let control = &control();
    agrees();
    assert_eq!(control.refused().expect("the module answers"), []);
    let note = Machine::found(control, "note", "note-own", NOTE);
    let text = note.text();
    let (names, before) = text.split_once('\n').expect("the first line has the names");
    let names: Vec<MemoryLayerName> = names.split(' ').map(layer).collect();
    let after = seen(control, &names);
    assert_eq!(after, before, "every name and every byte is as it was");
    let regions = control
        .regions()
        .expect("the module answers")
        .expect("the module lists its regions");
    // Each memory is taken and goes on.
    for at in 0..MACHINES {
        let name = format!("ten-{at}");
        let own = regions
            .iter()
            .find(|region| {
                region.memory.as_ref().map(|memory| memory.as_str()) == Some(name.as_str())
            })
            .map(|region| region.own.as_str().to_owned())
            .expect("the machine is there");
        let machine = Machine::found(control, &name, &own, PAGES);
        machine.holds(5, &name, 1000);
        machine.write(5, &name, 1001);
        machine.write(700, &name, 1001);
        machine.holds(5, &name, 1001);
        machine.holds(700, &name, 1001);
    }
    agrees();
    let layers = status(control).layers;
    format!(
        "{MACHINES} machines and {layers} layers with the names and the bytes that they had, {} lines alike",
        before.lines().count()
    )
}
