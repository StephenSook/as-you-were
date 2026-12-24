//! Two machines and what they share, from the first layer to the last region
//! removed, in many small acts, and a crash at one step inside one of them.
//! What is found then must be what was there before that act or after it, and
//! nothing else: a run of the same acts without a crash says what that is.

use std::any::Any;
use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::fs::File;

use virtax_host_module::{Control, Incoming, MemoryLayerName, PAGE, Pages, RegionName, Storage};
use virtax_machine::Bytes;

use crate::cases::{agrees, armed, control, free_pages_come_as_zeros, passed, status};
use crate::machine::{Machine, bytes, handed_in, layer, memory};

const PAGES: u64 = 8;

struct World {
    control: Control,
    machines: BTreeMap<&'static str, Machine>,
    /// Regions that no memory has.
    loose: BTreeMap<&'static str, RegionName>,
    base: Option<Incoming>,
    pipe: Option<File>,
}

type Act = (&'static str, fn(&mut World));

/// Every name that an act gives to a layer.
const LAYERS: [&str; 17] = [
    "base", "a-own", "a-2", "a-3", "a-4", "a-5", "b-own", "b-2", "b-3", "a-low", "a-all", "b-all",
    "c-own", "d-own", "e-own", "e-2", "again",
];

/// The machine with the count of the acts that are done.
const DONE: &str = "done";

const ACTS: &[Act] = &[
    ("base is received", |world| {
        world.base = Some(handed_in(&world.control, "base", PAGES, 0));
    }),
    ("base gets page 0", |world| world.hand_in(0)),
    ("base gets page 1", |world| world.hand_in(1)),
    ("base gets page 6", |world| world.hand_in(6)),
    ("base is whole", |world| {
        let base = world.base.take().expect("base is being handed in");
        base.finish().expect("the layer is whole");
    }),
    ("a is made over base", |world| {
        world.create("a", "a-own", &["base"])
    }),
    ("a is mapped", |world| world.map("a")),
    ("a writes page 1", |world| world.write("a", 1, 1)),
    ("a writes page 2", |world| world.write("a", 2, 1)),
    ("a writes page 3", |world| world.write("a", 3, 1)),
    ("a writes page 1 again", |world| world.write("a", 1, 2)),
    ("a gives page 3 back", |world| {
        world.machines["a"].give_back(3, 1)
    }),
    ("a is frozen", |world| world.freeze("a", "a-2")),
    ("a writes page 2 over its point", |world| {
        world.write("a", 2, 3)
    }),
    ("a writes page 4", |world| world.write("a", 4, 3)),
    ("a is frozen again", |world| world.freeze("a", "a-3")),
    ("a writes page 4 over its point", |world| {
        world.write("a", 4, 4)
    }),
    ("b is made over a's points", |world| {
        world.create("b", "b-own", &["base", "a-own", "a-2"]);
    }),
    ("b is mapped", |world| world.map("b")),
    ("b writes page 0", |world| world.write("b", 0, 1)),
    ("b writes page 4", |world| world.write("b", 4, 1)),
    ("a's points are merged", |world| {
        world.merge("a", &["a-own", "a-2"], "a-low");
    }),
    ("b is frozen", |world| world.freeze("b", "b-2")),
    ("b's points are merged over base", |world| {
        world.merge("b", &["base", "a-own", "a-2", "b-own"], "b-all");
    }),
    ("a-own is forgotten", |world| world.forget("a-own")),
    ("a-2 is forgotten", |world| world.forget("a-2")),
    ("b-own is forgotten", |world| world.forget("b-own")),
    ("a is frozen a third time", |world| world.freeze("a", "a-4")),
    ("a's points are merged over base", |world| {
        world.merge("a", &["base", "a-low", "a-3"], "a-all");
    }),
    ("a-low is forgotten", |world| world.forget("a-low")),
    ("a-3 is forgotten", |world| world.forget("a-3")),
    ("base is forgotten", |world| world.forget("base")),
    ("a writes page 5", |world| world.write("a", 5, 5)),
    ("b writes page 5", |world| world.write("b", 5, 5)),
    ("a layer named base again is received", |world| {
        world.base = Some(handed_in(&world.control, "again", PAGES, 0));
    }),
    ("c is made over b's points", |world| {
        world.create("c", "c-own", &["b-all"])
    }),
    ("c is laid a page", |world| world.lay("c", 2, 1)),
    ("c is laid a page over it", |world| world.lay("c", 2, 2)),
    ("c is laid zeros over a page of the layer below", |world| {
        world.lay_zeros("c", 0)
    }),
    ("c is laid zeros over its own page", |world| {
        world.lay_zeros("c", 2)
    }),
    ("d is made", |world| world.create("d", "d-own", &[])),
    ("d is mapped", |world| world.map("d")),
    ("d writes page 0", |world| world.write("d", 0, 1)),
    ("d writes page 1", |world| world.write("d", 1, 1)),
    ("a pipe holds d's pages", |world| {
        world.pipe = Some(world.machines["d"].through_a_pipe(2));
    }),
    ("d is removed", |world| world.remove("d")),
    ("e is made over all of a's", |world| {
        world.create("e", "e-own", &["a-all"])
    }),
    ("the pipe lets go", |world| world.pipe = None),
    ("e is mapped", |world| world.map("e")),
    ("e writes page 0", |world| world.write("e", 0, 1)),
    ("a is removed", |world| world.remove("a")),
    ("e is frozen", |world| world.freeze("e", "e-2")),
    ("e writes page 0 over its point", |world| {
        world.write("e", 0, 2)
    }),
    ("e is removed", |world| world.remove("e")),
    ("e's point is forgotten", |world| world.forget("e-own")),
    ("a-all is forgotten", |world| world.forget("a-all")),
    ("b is removed", |world| world.remove("b")),
    ("c is removed", |world| world.remove("c")),
    ("b-all is forgotten", |world| world.forget("b-all")),
];

impl World {
    fn new(control: Control) -> Self {
        Self {
            control,
            machines: BTreeMap::new(),
            loose: BTreeMap::new(),
            base: None,
            pipe: None,
        }
    }

    fn hand_in(&self, index: u64) {
        let base = self.base.as_ref().expect("base is being handed in");
        base.write(index * PAGE, &bytes("base", index, 1))
            .expect("the layer takes the page");
    }

    fn create(&mut self, name: &'static str, own: &str, over: &[&str]) {
        let over: Vec<MemoryLayerName> = over.iter().map(|name| layer(name)).collect();
        let region = self
            .control
            .create(Bytes(PAGES * PAGE), &over, &layer(own))
            .expect("the module answers")
            .expect("the region is made");
        self.loose.insert(name, region.name);
    }

    /// Only the ioctl is an act of the module's; the memory is taken and mapped with it.
    fn map(&mut self, name: &'static str) {
        let region = self.loose.remove(name).expect("the region is made");
        self.control
            .map(&region, &memory(name), Bytes(0))
            .expect("the module answers")
            .expect("the region is mapped");
        self.machines.insert(name, Machine::of(name, region, PAGES));
    }

    fn write(&self, name: &str, index: u64, time: u64) {
        self.machines[name].write(index, name, time);
    }

    fn lay(&self, name: &str, index: u64, time: u64) {
        self.control
            .write(
                &self.loose[name],
                Bytes(index * PAGE),
                &bytes(name, index, time),
            )
            .expect("the module answers")
            .expect("the page is laid");
    }

    fn lay_zeros(&self, name: &str, index: u64) {
        let page = Pages {
            from: Bytes(index * PAGE),
            size: Bytes(PAGE),
        };
        self.control
            .write_zeros(&self.loose[name], page)
            .expect("the module answers")
            .expect("the zeros are laid");
    }

    fn freeze(&self, name: &str, own: &str) {
        self.control
            .freeze(&self.machines[name].region, &layer(own))
            .expect("the module answers")
            .expect("the region is frozen");
    }

    fn merge(&self, name: &str, layers: &[&str], into: &str) {
        let layers: Vec<MemoryLayerName> = layers.iter().map(|name| layer(name)).collect();
        self.control
            .merge(&self.machines[name].region, &layers, &layer(into))
            .expect("the module answers")
            .expect("the layers are merged");
    }

    fn forget(&self, name: &str) {
        self.control
            .forget(&layer(name))
            .expect("the module answers")
            .expect("the layer is forgotten");
    }

    fn remove(&mut self, name: &str) {
        if let Some(machine) = self.machines.remove(name) {
            machine.gone(&self.control);
        } else {
            let region = self.loose.remove(name).expect("the region is there");
            self.control
                .remove(&region)
                .expect("the module answers")
                .expect("the region goes");
        }
    }

    /// All that can be seen of what the module has, but for the names of the
    /// regions and how many pages a machine's own layer took so far.
    fn seen(&self) -> String {
        let mut seen = String::new();
        let mut regions = self
            .control
            .regions()
            .expect("the module answers")
            .expect("the module lists its regions");
        regions.sort_by(|one, other| one.own.as_str().cmp(other.own.as_str()));
        for region in regions {
            if region.own == layer("done-own") {
                continue;
            }
            let memory = region
                .memory
                .as_ref()
                .map_or("no memory", |name| name.as_str());
            write!(
                seen,
                "a region of {} pages with the own layer {}, in {memory}:",
                region.size.0 / PAGE,
                region.own
            )
            .expect("a string takes it");
            for index in 0..region.size.0 / PAGE {
                let mut page = vec![0; PAGE as usize];
                let place = Pages {
                    from: Bytes(index * PAGE),
                    size: Bytes(PAGE),
                };
                self.control
                    .read(&region.region, place, &mut page)
                    .expect("the module answers")
                    .expect("the region is there");
                write!(seen, " {}", short(&page)).expect("a string takes it");
            }
            seen.push('\n');
        }
        for name in LAYERS {
            if let Some(line) = self.layer_seen(name) {
                writeln!(seen, "{name}: {line}").expect("a string takes it");
            }
        }
        seen
    }

    fn layer_seen(&self, name: &str) -> Option<String> {
        let held = self
            .control
            .holds(&layer(name))
            .expect("the module answers")
            .ok()?;
        let storage = Storage::open().expect("the host module is loaded");
        match storage.outgoing(&layer(name)) {
            // A machine's own: its region says what is in it.
            Ok(Err(_)) => Some("own".to_owned()),
            Err(error) => {
                assert_eq!(error.raw_os_error(), Some(libc::EBUSY));
                Some(format!("not whole, {held:?}"))
            }
            Ok(Ok(outgoing)) => {
                let mut line = String::from("whole:");
                for run in &held {
                    for at in (run.from.0..run.from.0 + run.size.0).step_by(PAGE as usize) {
                        let mut page = vec![0; PAGE as usize];
                        outgoing.read(at, &mut page).expect("the page is read");
                        write!(line, " {}={}", at / PAGE, short(&page)).expect("a string takes it");
                    }
                }
                Some(line)
            }
        }
    }

    /// Takes out all that `ACTS` may have left.
    fn clear(&mut self) {
        self.machines.clear();
        self.loose.clear();
        self.base = None;
        self.pipe = None;
        let regions = self.control.regions().expect("the module answers");
        for region in regions.expect("the module lists its regions") {
            self.control
                .remove(&region.region)
                .expect("the module answers")
                .expect("the region goes");
        }
        for name in LAYERS {
            let _ = self
                .control
                .forget(&layer(name))
                .expect("the module answers");
        }
        let left = status(&self.control);
        assert_eq!((left.layers, left.regions), (0, 0), "everything goes");
        assert_eq!(left.free, left.pages, "every page went back");
        agrees();
    }
}

/// Eight bytes that tell a page's bytes from all others here.
fn short(page: &[u8]) -> String {
    if page.iter().all(|byte| *byte == 0) {
        return "zeros".to_owned();
    }
    let hash = page.iter().fold(0xcbf2_9ce4_8422_2325_u64, |hash, byte| {
        (hash ^ u64::from(*byte)).wrapping_mul(0x0100_0000_01b3)
    });
    format!("{hash:016x}")
}

pub(crate) fn made() -> Box<dyn Any> {
    let done = Machine::made(&control(), DONE, 1, &[]);
    done.write_number(0);
    let mut world = World::new(control());
    armed();
    for (at, (name, act)) in ACTS.iter().enumerate() {
        act(&mut world);
        done.write_number(at as u64 + 1);
        println!("virtax-try: {name}: {} steps passed", passed());
    }
    Box::new((world, done))
}

pub(crate) fn found() -> String {
    agrees();
    free_pages_come_as_zeros();
    let done = Machine::found(&control(), DONE, "done-own", 1);
    let acts = usize::try_from(done.number()).expect("a small number");
    drop(done);
    let mut world = World::new(control());
    let found = world.seen();
    world.clear();
    let mut before = world.seen();
    let mut after = None;
    for (at, (_, act)) in ACTS.iter().enumerate() {
        act(&mut world);
        agrees();
        if at + 1 == acts {
            before = world.seen();
        } else if at == acts {
            after = Some(world.seen());
            break;
        }
    }
    world.clear();
    let name = ACTS.get(acts).map_or("all acts", |act| act.0);
    if found == before {
        return format!("all as it was before \"{name}\"");
    }
    let after = after.unwrap_or_default();
    assert!(
        found == after,
        "crashed in \"{name}\". Found:\n{found}\nbefore it there was:\n{before}\nafter it:\n{after}"
    );
    format!("all as it was after \"{name}\"")
}
