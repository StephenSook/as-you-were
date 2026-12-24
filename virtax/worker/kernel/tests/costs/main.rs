//! What a machine's memory costs with the host module as it is loaded: with
//! pages from the kernel, or from a kept region. try/costs runs it on a
//! module loaded each way in turn, so that one is held against the other.

#[cfg(target_arch = "x86_64")]
mod asked;
#[cfg(target_arch = "x86_64")]
mod guest;

use std::os::fd::AsRawFd;
use std::time::{Duration, Instant};

use virtax_host_module::{Control, Memory, MemoryLayerName, MemoryName, PAGE, Region, Under};
use virtax_machine::Bytes;

/// 256 MiB, which a kernel started after a crash has too.
pub(crate) const PAGES: u64 = 1 << 16;

fn layer(name: &str) -> MemoryLayerName {
    MemoryLayerName::try_from(format!("costs-{name}-{}", std::process::id()).as_str())
        .expect("a layer's name")
}

/// A machine's memory of its own, mapped as a vmm maps it.
pub(crate) struct Machine {
    pub(crate) region: Region,
    memory: Option<Memory>,
    at: *mut u8,
}

// SAFETY: threads write to pages of their own, through volatile writes, while the mapping lives.
unsafe impl Sync for Machine {}

impl Machine {
    pub(crate) fn made(control: &Control, name: &str) -> Self {
        let region = control
            .create(Bytes(PAGES * PAGE), &[], &layer(name))
            .expect("the module answers")
            .expect("the region is made");
        let memory = MemoryName::try_from(format!("costs-{name}").as_str()).expect("a name");
        control
            .map(&region.name, &memory, Bytes(0))
            .expect("the module answers")
            .expect("the region is mapped");
        let memory = Memory::take(&memory)
            .expect("the module answers")
            .expect("the memory is there");
        // SAFETY: a shared mapping of the memory's descriptor, which this keeps open.
        let at = unsafe {
            libc::mmap(
                std::ptr::null_mut(),
                (PAGES * PAGE) as usize,
                libc::PROT_READ | libc::PROT_WRITE,
                libc::MAP_SHARED,
                memory.file().as_raw_fd(),
                0,
            )
        };
        assert_ne!(at, libc::MAP_FAILED, "{}", std::io::Error::last_os_error());
        Self {
            region,
            memory: Some(memory),
            at: at.cast(),
        }
    }

    pub(crate) fn bytes(&self) -> *mut u8 {
        self.at
    }

    pub(crate) fn word(&self, offset: u64) -> u32 {
        assert!(offset + 4 <= PAGES * PAGE);
        // SAFETY: the word lies inside the live mapping.
        unsafe { self.at.add(offset as usize).cast::<u32>().read_volatile() }
    }

    fn write(&self, pages: std::ops::Range<u64>, byte: u8) {
        assert!(pages.end <= PAGES);
        for page in pages {
            // SAFETY: the byte lies inside the live mapping.
            unsafe { self.at.add((page * PAGE) as usize).write_volatile(byte) };
        }
    }

    fn holds(&self, byte: u8) {
        for page in 0..PAGES {
            // SAFETY: the byte lies inside the live mapping.
            let found = unsafe { self.at.add((page * PAGE) as usize).read_volatile() };
            assert_eq!(found, byte, "page {page}");
        }
    }

    /// Takes the machine out, and the layers it was frozen into; says how long that took.
    pub(crate) fn gone(mut self, control: &Control) -> Duration {
        let layers = shared(&self.region);
        // SAFETY: the address and size are those mmap returned.
        unsafe { libc::munmap(self.at.cast(), (PAGES * PAGE) as usize) };
        drop(self.memory.take());
        let began = Instant::now();
        control
            .remove(&self.region.name)
            .expect("the module answers")
            .expect("the region goes");
        for layer in layers.iter().rev() {
            control
                .forget(layer)
                .expect("the module answers")
                .expect("the layer goes");
        }
        began.elapsed()
    }
}

fn shared(region: &Region) -> Vec<MemoryLayerName> {
    region
        .chain
        .under
        .iter()
        .map(|under| match under {
            Under::Shared(layer) | Under::Provided(layer) => layer.clone(),
        })
        .collect()
}

fn took(work: impl FnOnce()) -> Duration {
    let began = Instant::now();
    work();
    began.elapsed()
}

/// One figure of this load of the module, for try/costs to gather.
pub(crate) fn said(what: &str, value: f64, unit: &str) {
    println!("\nvirtax-costs: {what} {value:.1} {unit}");
}

pub(crate) fn middle(mut of: Vec<f64>) -> f64 {
    of.sort_by(f64::total_cmp);
    of[of.len() / 2]
}

/// How often each figure is taken in one load of the module; the middle one is said.
const TIMES: usize = 5;

/// What each piece of work took, a page, each time it was done.
#[derive(Default)]
struct Took(std::collections::BTreeMap<&'static str, Vec<f64>>);

impl Took {
    fn a_page(&mut self, what: &'static str, took: Duration) {
        let each = took.as_nanos() as f64 / PAGES as f64;
        self.0.entry(what).or_default().push(each);
    }

    fn said(self) {
        for (what, each) in self.0 {
            assert_eq!(each.len(), TIMES);
            said(what, middle(each), "ns/page");
        }
    }
}

#[test]
#[ignore = "a measurement: needs root and the host module loaded (try/costs)"]
fn a_machines_pages() {
    let control = Control::open().expect("the host module is loaded");
    let mut costs = Took::default();
    for _ in 0..TIMES {
        a_machines_life(&control, &mut costs);
    }
    costs.said();
}

fn a_machines_life(control: &Control, costs: &mut Took) {
    let mut machine = Machine::made(control, "alone");
    costs.a_page("first-touch", took(|| machine.write(0..PAGES, 1)));
    for (byte, name) in [(2, "once"), (3, "twice")] {
        let mut frozen = None;
        let freezing = took(|| {
            frozen = Some(
                control
                    .freeze(&machine.region.name, &layer(name))
                    .expect("the module answers")
                    .expect("the region is frozen"),
            );
        });
        machine.region = frozen.expect("it was frozen");
        if byte == 2 {
            costs.a_page("freeze", freezing);
            costs.a_page("copy-up", took(|| machine.write(0..PAGES, byte)));
        }
    }
    let layers = shared(&machine.region);
    assert_eq!(layers.len(), 2);
    let mut merged = None;
    let merging = took(|| {
        merged = Some(
            control
                .merge(&machine.region.name, &layers, &layer("merged"))
                .expect("the module answers")
                .expect("the layers are merged"),
        );
    });
    costs.a_page("merge", merging);
    machine.region = merged.expect("they were merged");
    machine.holds(2);
    let given = took(|| {
        for layer in layers.iter().rev() {
            control
                .forget(layer)
                .expect("the module answers")
                .expect("the layer goes");
        }
    });
    costs.a_page("give-back", given + machine.gone(control));
}

#[test]
#[ignore = "a measurement: needs root and the host module loaded (try/costs)"]
fn a_machines_pages_from_four_threads() {
    const THREADS: u64 = 4;
    let control = Control::open().expect("the host module is loaded");
    let mut costs = Took::default();
    for _ in 0..TIMES {
        let machine = Machine::made(&control, "four");
        let touching = took(|| {
            std::thread::scope(|scope| {
                for thread in 0..THREADS {
                    let machine = &machine;
                    let each = PAGES / THREADS;
                    scope.spawn(move || machine.write(thread * each..(thread + 1) * each, 1));
                }
            });
        });
        costs.a_page("first-touch-by-four", touching);
        machine.holds(1);
        machine.gone(&control);
    }
    costs.said();
}
