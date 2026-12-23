//! A line for each region that the module has: its names, its size and a
//! checksum of all its bytes. For machines that virtax's worker made, whose
//! bytes no test knows: what a kernel says before it crashes, the next one must say.

use std::io::Write as _;
use std::os::fd::AsRawFd as _;
use std::process::{Child, Command, Stdio};

use virtax_host_module::{Memory, MemoryName, PAGE, Pages};
use virtax_machine::Bytes;

use crate::cases::{control, status};

/// How much is read at once.
const PART: u64 = 1 << 20;

/// SHA-256, by the system's own program.
struct Sum(Child);

impl Sum {
    fn begun() -> Self {
        Self(
            Command::new("sha256sum")
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .spawn()
                .expect("sha256sum is there"),
        )
    }

    fn add(&mut self, bytes: &[u8]) {
        let into = self.0.stdin.as_mut().expect("it takes bytes");
        into.write_all(bytes).expect("it takes all of them");
    }

    fn done(self) -> String {
        let said = self.0.wait_with_output().expect("it says the sum");
        let said = String::from_utf8(said.stdout).expect("text");
        let sum = said.split_whitespace().next().unwrap_or_default();
        assert_eq!(sum.len(), 64, "a whole sum: {said}");
        sum.to_owned()
    }
}

/// A machine's memory, taken as a vmm takes it.
struct Taken {
    at: *mut u8,
    size: usize,
    _memory: Memory,
}

impl Taken {
    fn new(memory: &MemoryName) -> Self {
        let taken = Memory::take(memory)
            .expect("the module answers")
            .expect("the memory is there");
        let size = usize::try_from(taken.size().0).expect("a size");
        // SAFETY: a shared mapping of the memory's descriptor, which this keeps open.
        let at = unsafe {
            libc::mmap(
                std::ptr::null_mut(),
                size,
                libc::PROT_READ | libc::PROT_WRITE,
                libc::MAP_SHARED,
                taken.file().as_raw_fd(),
                0,
            )
        };
        assert_ne!(at, libc::MAP_FAILED, "{}", std::io::Error::last_os_error());
        Self {
            at: at.cast(),
            size,
            _memory: taken,
        }
    }

    fn sum(&self) -> String {
        let mut sum = Sum::begun();
        for from in (0..self.size).step_by(PART as usize) {
            let length = (self.size - from).min(PART as usize);
            // SAFETY: inside the live mapping; the machine whose memory it is does not run.
            sum.add(unsafe { std::slice::from_raw_parts(self.at.add(from), length) });
        }
        sum.done()
    }
}

impl Drop for Taken {
    fn drop(&mut self) {
        // SAFETY: the address and size are those mmap returned.
        unsafe { libc::munmap(self.at.cast(), self.size) };
    }
}

/// VIRTAX_SUMS says what is done beside: `taken` takes each memory too and
/// reads the same bytes through it, `changed` changes one byte of the last
/// region first, for a comparison that must fail then.
pub(crate) fn print() {
    let control = control();
    let also = std::env::var("VIRTAX_SUMS").unwrap_or_default();
    let mut regions = control
        .regions()
        .expect("the module answers")
        .expect("the module lists its regions");
    regions.sort_by(|one, other| one.region.as_str().cmp(other.region.as_str()));
    if also == "changed" {
        let last = regions
            .iter()
            .rfind(|region| region.memory.is_some())
            .expect("a region is in a memory");
        let memory = last.memory.as_ref().expect("it is in one");
        let taken = Taken::new(memory);
        // SAFETY: a byte of the live mapping; the machine whose memory it is does not run.
        unsafe { taken.at.write_volatile(!taken.at.read_volatile()) };
        println!(
            "virtax-sums: a byte of {} is changed on purpose",
            last.region
        );
    }
    for region in &regions {
        let mut sum = Sum::begun();
        let mut pages = 0_u64;
        for from in (0..region.size.0).step_by(PART as usize) {
            let part = Pages {
                from: Bytes(from),
                size: Bytes((region.size.0 - from).min(PART)),
            };
            let mut bytes = vec![0; part.size.0 as usize];
            let zeros = control
                .read(&region.region, part, &mut bytes)
                .expect("the module answers")
                .expect("the region is there");
            let empty: u64 = zeros.iter().map(|run| run.size.0).sum();
            pages += (part.size.0 - empty) / PAGE;
            sum.add(&bytes);
        }
        let sum = sum.done();
        let memory = region.memory.as_ref().map_or("-", |name| name.as_str());
        println!(
            "\nvirtax-sum: {} {} {memory} {} {pages} {sum}",
            region.region, region.own, region.size.0
        );
        if also == "taken"
            && let Some(memory) = &region.memory
        {
            let taken = Taken::new(memory);
            assert_eq!(taken.size as u64, region.size.0, "it lies there alone");
            assert_eq!(taken.sum(), sum, "{memory} has what its region has");
        }
    }
    let there = status(&control);
    println!(
        "\nvirtax-sums: {} regions, {} layers, {} pages, armed {}, found {}",
        there.regions,
        there.layers,
        (there.pages.0 - there.free.0) / PAGE,
        there.armed,
        there.found
    );
    if also == "taken" {
        let refused = control.refused().expect("the module answers");
        assert!(refused.is_empty(), "every region came back: {refused:?}");
    }
}
