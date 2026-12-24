//! Holds what a record says of a machine against what virtax's own save says of it, field by field and byte by byte.
//! The machine's processors stand still for it. It runs where the crash path is loaded, on a computer that may crash.
//!
//! against_virtax <rounds> <seed> [--spoil]    with --spoil one byte of each record is changed first: it has to be seen

mod guest;
mod virtax;
mod way;

/// The names that virtax's code knows its neighbours by.
mod proto {
    pub use raise_state::saved;
}
mod vm {
    pub mod hotplug {
        pub const SIZE: u64 = 0x10;
    }
    pub mod processors {
        pub const SIZE: u64 = 0x400;
    }
}

use anyhow::{Context, ensure};
use guest::Orders;
use kvm_bindings::*;
use kvm_ioctls::{Kvm, VcpuFd, VmFd};
use raise_state::record::Record;
use raise_state::{device, saved, state};
use std::collections::BTreeMap;
use std::fs::File;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc;
use std::time::{Duration, Instant};
use virtax::{Irqchip, cpu};
use vm_memory::{Address, Bytes, GuestAddress, GuestMemoryBackend, GuestMemoryMmap, GuestMemoryRegion};
use way::way;
use zerocopy::{FromBytes, IntoBytes};

const MACHINE: u64 = 0x54_5249_414c;
const MEMORY: usize = 16 << 20;
const IDT: u64 = 0x10_0000;
const CODE: u64 = 0x10_1000;
/// Of each processor, 64 KiB from here on: its orders, its registers' first values and its stack.
const OWN: u64 = 0x20_0000;
const VALUES: u64 = 0x1000;
const STACK: u64 = 0xf000;
/// What KVM and the machine share: 64 bytes for each thing.
const SHARED: u64 = 0x3000;

fn main() -> anyhow::Result<()> {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    let (rounds, seed) = match &arguments[..] {
        [rounds, seed, ..] => (rounds.parse()?, seed.parse()?),
        _ => anyhow::bail!("against_virtax <rounds> <seed> [--spoil]"),
    };
    let spoil = arguments.iter().any(|argument| argument == "--spoil");
    let places = device::places().map_err(anyhow::Error::msg)?;
    let crash = File::options().read(true).write(true).open(device::PATH)?;
    device::arm(&crash, &places).map_err(anyhow::Error::msg)?;
    // SAFETY: the handler does nothing; that a signal comes is what ends a KVM_RUN.
    unsafe { libc::signal(libc::SIGUSR1, nothing as *const () as libc::sighandler_t) };

    let mut random = Random(seed);
    let shortest = std::fs::read_to_string("/sys/module/kvm/parameters/min_timer_period_us")?;
    let mut seen = Seen { shortest: 1000 * shortest.trim().parse::<u64>()?, ..Default::default() };
    for round in 0..rounds {
        let processors = 1 + (round % 3) as u32;
        one(&mut random, &mut seen, processors, spoil).with_context(|| format!("round {round}, seed {seed}"))?;
    }
    for (field, count) in &seen.fields {
        println!("{field}: {} bytes compared, {} of them not 0, {} differ", count.bytes, count.set, count.differ);
    }
    println!("msr 0x40000010: not compared, {} times", seen.not_compared);
    println!("a timer that started again between the two saves: only its way compared, {} times", seen.started_again);
    println!("a timer that had fired and that virtax's save does not have: {} times", seen.kept_timers);
    println!("{} records, {} bytes compared, {} differ", seen.records, seen.total().bytes, seen.total().differ);
    ensure!(seen.total().differ == 0, "the two do not say the same");
    Ok(())
}

extern "C" fn nothing(_: libc::c_int) {}

struct Random(u64);

impl Random {
    fn next(&mut self) -> u64 {
        // SplitMix64.
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut mixed = self.0;
        mixed = (mixed ^ (mixed >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        mixed = (mixed ^ (mixed >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        mixed ^ (mixed >> 31)
    }

    fn below(&mut self, most: u64) -> u64 {
        self.next() % most
    }

    fn fill(&mut self, bytes: &mut [u8]) {
        for chunk in bytes.chunks_mut(8) {
            let next = self.next().to_le_bytes();
            chunk.copy_from_slice(&next[..chunk.len()]);
        }
    }

    /// An address as a processor takes it: the upper bits are those of the last one it uses.
    fn address(&mut self) -> u64 {
        ((self.next() << 16) as i64 >> 16) as u64
    }
}

#[derive(Default, Clone, Copy)]
struct Count {
    bytes: u64,
    set: u64,
    differ: u64,
}

#[derive(Default)]
struct Seen {
    fields: BTreeMap<String, Count>,
    records: u64,
    kept_timers: u64,
    not_compared: u64,
    started_again: u64,
    /// The shortest time in ns that KVM lets a timer go round in.
    shortest: u64,
}

impl Seen {
    fn total(&self) -> Count {
        self.fields.values().fold(Count::default(), |sum, count| Count {
            bytes: sum.bytes + count.bytes,
            set: sum.set + count.set,
            differ: sum.differ + count.differ,
        })
    }

    fn compare(&mut self, field: &str, right: &[u8], ours: &[u8]) {
        let count = self.fields.entry(field.to_owned()).or_default();
        count.bytes += right.len() as u64;
        count.set += right.iter().filter(|byte| **byte != 0).count() as u64;
        let differ: Vec<_> = (0..right.len().max(ours.len())).filter(|at| right.get(*at) != ours.get(*at)).collect();
        if let Some(first) = differ.first() {
            if count.differ == 0 {
                let from = first & !7;
                let some = |bytes: &[u8]| raise_state::hex(&bytes[from.min(bytes.len())..(from + 16).min(bytes.len())]);
                println!("DIFFERENT {field} from byte {first}: virtax {} ours {}", some(right), some(ours));
            }
            count.differ += differ.len() as u64;
        }
    }

    /// A value that moves on: ours was read between virtax's two.
    fn between(&mut self, field: &str, right: [u64; 2], ours: u64) {
        let count = self.fields.entry(field.to_owned()).or_default();
        count.bytes += 8;
        count.set += u64::from(ours != 0);
        if ours < right[0] || ours > right[1] {
            if count.differ == 0 {
                println!("DIFFERENT {field}: virtax from {} to {}, ours {ours}", right[0], right[1]);
            }
            count.differ += 8;
        }
    }
}

struct Machine {
    vcpus: Vec<VcpuFd>,
    vm: VmFd,
    /// KVM has only its address.
    _memory: GuestMemoryMmap,
}

fn one(random: &mut Random, seen: &mut Seen, count: u32, spoil: bool) -> anyhow::Result<()> {
    let kvm = Kvm::new()?;
    let host = virtax::state::Host::new(&kvm)?;
    let mut machine = Machine::new(&kvm, random, count)?;
    let crash = File::options().read(true).write(true).open(device::PATH)?;
    for vcpu in &machine.vcpus {
        device::keep(&crash, MACHINE, vcpu).map_err(anyhow::Error::msg)?;
    }
    for _ in 0..3 {
        machine.run(random)?;
        seen.hold(&machine, &host, &crash, spoil).context("after it ran")?;
    }
    machine.scatter(random, &host)?;
    seen.hold(&machine, &host, &crash, spoil).context("with other values")
}

impl Seen {
    fn hold(&mut self, machine: &Machine, host: &virtax::state::Host, crash: &File, spoil: bool) -> anyhow::Result<()> {
        let first = device::look(crash)?;
        let began = Instant::now();
        let before = machine.save(host)?;
        let mut second = device::look(crash)?;
        let after = machine.save(host)?;
        let took = began.elapsed();
        if spoil {
            // Somewhere in the first processor's page of its interrupt controller, in a register that is compared.
            let record = Record::any(&second).map_err(anyhow::Error::msg)?;
            let (at, entry) = record.processors(0).next().context("a processor")?;
            let page = record.bytes(at, &entry, raise_state::record::APIC).map_err(anyhow::Error::msg)?;
            let place = page.as_ptr().addr() - second.as_ptr().addr() + 0x120;
            second[place] ^= 1;
        }
        // The first look comes before virtax asks KVM anything, which settles some of what KVM had left open.
        let unasked = read(&first)?;
        self.records += 1;
        for (id, (right, ours)) in before.processors.iter().zip(&unasked.state.processors).enumerate() {
            self.compare("regs, before virtax asked", &right.regs, &ours.regs);
            self.compare("events, before virtax asked", &right.events, &ours.events);
            self.compare("mp_state, before virtax asked", &right.mp_state, &ours.mp_state);
            ensure!(unasked.exits[id].processor == id as u32, "the processors are out of order");
        }
        let ours = read(&second)?;
        self.records += 1;
        ensure!(ours.state.processors.len() == machine.vcpus.len(), "a processor is missing");
        for at in 0..machine.vcpus.len() {
            let note = format!("processor {at}: its timer had fired (interrupt ");
            let fired = ours.notes.iter().any(|line| line.starts_with(&note));
            self.processor([&before.processors[at], &after.processors[at]], &ours.state.processors[at], fired, took)?;
        }
        let chips = ours.state.chips.as_ref().context("no interrupt controllers")?;
        let (before, after) = (&before.chips, &after.chips);
        self.compare("irqchips", &before.irqchips.concat(), &chips.irqchips.concat());
        let clock = |bytes: &[u8]| kvm_clock_data::read_from_bytes(bytes).map_err(|_| anyhow::anyhow!("a clock"));
        let (before, after, ours) = (clock(&before.clock)?, clock(&after.clock)?, clock(&chips.clock)?);
        self.compare("clock.flags", before.flags.as_bytes(), ours.flags.as_bytes());
        self.between("clock.clock", [before.clock, after.clock], ours.clock);
        self.between("clock.realtime", [before.realtime, after.realtime], ours.realtime);
        self.between("clock.host_tsc", [before.host_tsc, after.host_tsc], ours.host_tsc);
        Ok(())
    }

    fn processor(
        &mut self,
        right: [&saved::Processor; 2],
        ours: &saved::Processor,
        fired: bool,
        took: Duration,
    ) -> anyhow::Result<()> {
        let [before, after] = right;
        self.compare("cpuid", &before.cpuid.concat(), &ours.cpuid.concat());
        self.compare("mp_state", &before.mp_state, &ours.mp_state);
        self.compare("regs", &before.regs, &ours.regs);
        self.compare("sregs", &before.sregs, &ours.sregs);
        self.compare("xsave", &before.xsave, &ours.xsave);
        self.compare("xcrs", &before.xcrs, &ours.xcrs);
        self.compare("debug_regs", &before.debug_regs, &ours.debug_regs);
        self.compare("events", &before.events, &ours.events);
        self.compare("tsc_khz", before.tsc_khz.as_bytes(), ours.tsc_khz.as_bytes());
        const LEFT: usize = 0x390;
        let word = |page: &[u8], at: usize| u32::read_from_bytes(&page[at..at + 4]).unwrap_or(0);
        // The timer's entry has its interrupt, 1 << 16 when it is masked, and at 17 whether it starts again by itself.
        let (table, start) = (word(&before.lapic, 0x320), word(&before.lapic, 0x380));
        let mode = table >> 17 & 3;
        let split = |page: &[u8]| (page[..LEFT].to_vec(), page[LEFT + 4..].to_vec());
        // A timer that has fired, and KVM has not made an interrupt of it: virtax's save loses it, ours keeps it. Which
        // interrupt it is, and whether it can have fired, is taken from what virtax says of the timer.
        let mut page = before.lapic.clone();
        if fired {
            let vector = (table & 0xff) as usize;
            page[0x200 + 16 * (vector / 32) + vector / 8 % 4] |= 1 << (vector % 8);
            self.kept_timers += 1;
            // One that does not start again has nothing left. It may have fired after virtax's first save.
            let runs = mode == 0 && word(&after.lapic, LEFT) != 0;
            self.compare("a timer that had fired", &[0; 2], &[u8::from(table >> 16 & 1 != 0), u8::from(runs)]);
        }
        let (first, second) = (split(&page), split(&ours.lapic));
        self.compare("lapic", &[first.0, first.1].concat(), &[second.0, second.1].concat());
        let left = |page: &[u8]| u64::from(word(page, LEFT));
        let (first, second, ours_left) = (left(&before.lapic), left(&after.lapic), left(&ours.lapic));
        // A tick is as many ns as it divides by, and KVM makes a round that is too short as long as it has to be.
        let divider = word(&before.lapic, 0x3e0);
        let divides = [2, 4, 8, 16, 32, 64, 128, 1][(divider & 3 | divider >> 1 & 4) as usize];
        let round = u64::from(start).max(self.shortest / divides);
        // Each count is cut off to a whole tick, which can make the way longer by one.
        let ticks = u64::try_from(took.as_nanos())? / divides + 1;
        let again = way(round, [first, ours_left, second]).is_some_and(|way| way <= ticks);
        if mode == 1 && !(second..=first).contains(&ours_left) && again {
            self.started_again += 1;
        } else {
            self.between("lapic, the timer's count", [second, first], ours_left);
        }
        let indices = |processor: &saved::Processor| processor.msrs.iter().map(|msr| msr.index).collect::<Vec<_>>();
        ensure!(indices(before) == indices(after), "KVM lists other registers the second time");
        self.compare("msrs, which", indices(before).as_bytes(), indices(ours).as_bytes());
        for (at, msr) in before.msrs.iter().enumerate() {
            let Some(ours) = ours.msrs.iter().find(|ours| ours.index == msr.index) else { continue };
            // How long the asking thread has run. virtax asks from another thread here than the one that ran the machine.
            if msr.index == 0x4000_0010 {
                self.not_compared += 1;
                continue;
            }
            // The counters of time, and of the Hyper-V clock.
            if [0x10, 0x4000_0020].contains(&msr.index) {
                self.between(&format!("msr {:#x}", msr.index), [msr.data, after.msrs[at].data], ours.data);
            } else {
                self.compare(&format!("msr {:#x}", msr.index), msr.data.as_bytes(), ours.data.as_bytes());
            }
        }
        Ok(())
    }
}

fn read(raw: &[u8]) -> anyhow::Result<state::Machine> {
    let record = Record::any(raw).map_err(anyhow::Error::msg)?;
    state::machine(&record, MACHINE).map_err(|why| anyhow::anyhow!("{why}"))
}

struct Saved {
    processors: Vec<saved::Processor>,
    chips: saved::Chips,
}

impl Machine {
    fn new(kvm: &Kvm, random: &mut Random, count: u32) -> anyhow::Result<Self> {
        let vm = kvm.create_vm()?;
        vm.set_tss_address(0xfffb_d000)?;
        vm.create_irq_chip()?;
        let memory = GuestMemoryMmap::from_ranges(&[(GuestAddress(0), MEMORY)])?;
        for (slot, region) in memory.iter().enumerate() {
            let region = kvm_userspace_memory_region {
                slot: slot as u32,
                guest_phys_addr: region.start_addr().raw_value(),
                memory_size: region.len(),
                userspace_addr: memory.get_host_address(region.start_addr())?.addr() as u64,
                flags: 0,
            };
            // SAFETY: the memory lives as long as the machine, beside it.
            unsafe { vm.set_user_memory_region(region)? };
        }
        cpu::long_mode(&memory)?;
        let (code, interrupt) = guest::program();
        memory.write_slice(code, GuestAddress(CODE))?;
        for vector in 0..256u64 {
            let to = CODE + interrupt;
            let gate = [(to & 0xffff) | 8 << 16 | 0x8e00 << 32 | (to >> 16 & 0xffff) << 48, to >> 32];
            memory.write_slice(gate.as_bytes(), GuestAddress(IDT + 16 * vector))?;
        }
        let mut vcpus = Vec::new();
        for id in 0..count {
            let vcpu = vm.create_vcpu(id.into())?;
            let cpuid = cpu::cpuid(kvm, id, count)?;
            vcpu.set_cpuid2(&cpuid)?;
            cpu::msrs(&vcpu)?;
            cpu::registers(&vcpu, CODE)?;
            cpu::local_interrupts(&vcpu)?;
            vcpu.set_mp_state(kvm_mp_state { mp_state: KVM_MP_STATE_RUNNABLE })?;
            Self::prepare(&vcpu, &memory, random, &cpuid, id, count)?;
            vcpus.push(vcpu);
        }
        Ok(Self { vcpus, vm, _memory: memory })
    }

    fn prepare(
        vcpu: &VcpuFd,
        memory: &GuestMemoryMmap,
        random: &mut Random,
        cpuid: &CpuId,
        id: u32,
        count: u32,
    ) -> anyhow::Result<()> {
        let leaf = |function, index| {
            cpuid.as_slice().iter().find(|leaf| leaf.function == function && leaf.index == index).copied()
        };
        let own = OWN + 0x1_0000 * u64::from(id);
        let has_pkru = leaf(7, 0).is_some_and(|leaf| leaf.ecx >> 3 & 1 != 0);
        // What this program may use of the matrix registers has to be asked for first, and is not.
        let parts = leaf(0xd, 0).map_or(3, |leaf| u64::from(leaf.eax) & !(3 << 17));
        let mut sregs = vcpu.get_sregs()?;
        sregs.idt.base = IDT;
        sregs.idt.limit = 0xfff;
        sregs.cr4 |= 1 << 9 | 1 << 10 | 1 << 18 | u64::from(has_pkru) << 22;
        vcpu.set_sregs(&sregs)?;
        let mut xcrs = kvm_xcrs { nr_xcrs: 1, ..Default::default() };
        xcrs.xcrs[0].value = parts;
        vcpu.set_xcrs(&xcrs)?;
        let mut regs = vcpu.get_regs()?;
        for register in [&mut regs.rbx, &mut regs.rbp, &mut regs.r8, &mut regs.r9, &mut regs.r10, &mut regs.r11] {
            *register = random.next();
        }
        for register in [&mut regs.r12, &mut regs.r13, &mut regs.r14, &mut regs.r15] {
            *register = random.next();
        }
        (regs.rdi, regs.rsi, regs.rsp) = (own, own + VALUES, own + STACK);
        vcpu.set_regs(&regs)?;
        let mode = [0u32, 1 << 17, 2 << 17][random.below(3) as usize];
        let orders = Orders {
            timer: mode | 0x51,
            count: 20_000 + random.below(3_000_000) as u32,
            has_pkru: has_pkru.into(),
            pkru: random.next() as u32,
            other: (id + 1) % count,
            debug: std::array::from_fn(|_| random.below(1 << 47)),
            ..Default::default()
        };
        // SAFETY: Orders is numbers without a gap between them.
        let orders = unsafe { std::slice::from_raw_parts((&raw const orders).cast::<u8>(), size_of::<Orders>()) };
        memory.write_slice(orders, GuestAddress(own))?;
        memory.write_slice(&values(random, parts), GuestAddress(own + VALUES))?;
        // Three of four use what KVM offers a machine beside the hardware: the wall clock, the clock, the time that was
        // taken from it, the end of an interrupt without an exit, and word of a page that is not there yet.
        let mut msrs = Vec::new();
        if random.below(4) != 0 {
            let shared = |at: u32, bits| (own + SHARED + 64 * u64::from(at)) | bits;
            for (at, value) in [
                (0, shared(0, 0)),
                (1, shared(1, 1)),
                (3, shared(3, 1)),
                (4, shared(4, 1)),
                (6, 0x60 + random.below(0x80)),
                (2, shared(2, 1 | 1 << 3)),
            ] {
                msrs.push(kvm_msr_entry { index: 0x4b56_4d00 + at, data: value, ..Default::default() });
            }
        }
        // Whether it has the register that restrains guesses of the processor (IBRS): AMD's say it in one place and
        // Intel's in another.
        let restrains = leaf(0x8000_0008, 0).is_some_and(|leaf| leaf.ebx >> 14 & 1 != 0)
            || leaf(7, 0).is_some_and(|leaf| leaf.edx >> 26 & 1 != 0);
        if restrains && random.below(2) == 0 {
            msrs.push(kvm_msr_entry { index: 0x48, data: 1, ..Default::default() });
        }
        // Where a system call goes, as Linux has it. KVM gives it to the processor as it is, and a hypervisor under this
        // one may refuse the 0 that a machine starts with.
        msrs.push(kvm_msr_entry { index: 0xc000_0081, data: 0x0023_0010 << 32, ..Default::default() });
        let set = vcpu.set_msrs(&Msrs::from_entries(&msrs)?)?;
        ensure!(set == msrs.len(), "KVM does not take the register {:#x}", msrs[set].index);
        Ok(())
    }

    /// Lets the machine run for a moment, and stops each processor wherever it is.
    fn run(&mut self, random: &mut Random) -> anyhow::Result<()> {
        let stop = AtomicBool::new(false);
        let time = Duration::from_micros(300 + random.below(9_000));
        let (tell, told) = mpsc::channel();
        std::thread::scope(|scope| {
            let threads: Vec<_> = self
                .vcpus
                .iter_mut()
                .map(|vcpu| {
                    let (stop, tell) = (&stop, tell.clone());
                    scope.spawn(move || -> anyhow::Result<()> {
                        // SAFETY: it always works, and says which thread this is.
                        tell.send(unsafe { libc::gettid() })?;
                        while !stop.load(Ordering::Acquire) {
                            match vcpu.run() {
                                Ok(kvm_ioctls::VcpuExit::IoOut(0x80, _)) => {}
                                Ok(other) => anyhow::bail!("the machine did what it was not told to: {other:?}"),
                                Err(error) if error.errno() == libc::EINTR => {}
                                Err(error) => return Err(error.into()),
                            }
                        }
                        // An access that KVM has open is finished before anything is read, as virtax's monitor does it.
                        vcpu.set_kvm_immediate_exit(1);
                        let left = vcpu.run().map(|exit| format!("{exit:?}"));
                        vcpu.set_kvm_immediate_exit(0);
                        ensure!(left.as_ref().is_err_and(|error| error.errno() == libc::EINTR), "it ran on: {left:?}");
                        Ok(())
                    })
                })
                .collect();
            std::thread::sleep(time);
            stop.store(true, Ordering::Release);
            let numbers: Vec<_> = threads.iter().map(|_| told.recv()).collect::<Result<_, _>>()?;
            while !threads.iter().all(|thread| thread.is_finished()) {
                for number in &numbers {
                    // SAFETY: at worst that thread has just ended, and then there is nothing to tell.
                    unsafe { libc::syscall(libc::SYS_tgkill, libc::getpid(), *number, libc::SIGUSR1) };
                }
                std::thread::sleep(Duration::from_micros(50));
            }
            for thread in threads {
                thread.join().map_err(|_| anyhow::anyhow!("a processor's thread panicked"))??;
            }
            Ok(())
        })
    }

    fn save(&self, host: &virtax::state::Host) -> anyhow::Result<Saved> {
        let processors = self.vcpus.iter().map(|vcpu| virtax::state::save_processor(vcpu, host));
        Ok(Saved {
            processors: processors.collect::<anyhow::Result<_>>()?,
            chips: virtax::state::save_chips(&self.vm, &Irqchip)?,
        })
    }

    /// Gives the machine values that its own program does not make, through virtax's own restore. It does not run again.
    fn scatter(&mut self, random: &mut Random, host: &virtax::state::Host) -> anyhow::Result<()> {
        let mut saved = self.save(host)?;
        for (vcpu, processor) in self.vcpus.iter().zip(&mut saved.processors) {
            // An Intel processor says how many counters of events it has, of any event and of one each.
            let leaves = vcpu.get_cpuid2(kvm_bindings::KVM_MAX_CPUID_ENTRIES)?;
            let counters = leaves.as_slice().iter().find(|leaf| leaf.function == 0xa && leaf.eax & 0xff != 0);
            let counters = counters.map_or([0; 2], |leaf| [leaf.eax >> 8 & 0xff, leaf.edx & 0x1f]);
            scatter(random, processor, counters)?;
            virtax::state::restore_processor(vcpu, processor, host, None)?;
        }
        for chip in &mut saved.chips.irqchips {
            let mut whole = kvm_irqchip::read_from_bytes(chip).map_err(|_| anyhow::anyhow!("a controller"))?;
            if whole.chip_id == KVM_IRQCHIP_IOAPIC {
                // Lines that are masked, so that nothing goes from here to a processor.
                // SAFETY: the controller with this number is an IOAPIC, and every value is one of its entries.
                for line in unsafe { &mut whole.chip.ioapic.redirtbl } {
                    line.bits = random.next() & 0xff00_0000_0000_a0ff | 1 << 16;
                }
            } else {
                let mut state = kvm_pic_state::default();
                state.imr = random.next() as u8;
                state.irr = random.next() as u8 & state.imr;
                state.last_irr = state.irr;
                state.irq_base = random.next() as u8 & 0xf8;
                state.priority_add = random.below(8) as u8;
                state.special_mask = random.below(2) as u8;
                state.elcr = random.next() as u8 & 0xf8;
                state.elcr_mask = if whole.chip_id == 0 { 0xf8 } else { 0xde };
                state.elcr &= state.elcr_mask;
                state.init4 = 1;
                whole.chip.pic = state;
            }
            *chip = whole.as_bytes().to_vec();
        }
        virtax::state::restore_chips(&self.vm, &Irqchip, &saved.chips, None)?;
        Ok(())
    }
}

/// First values of all registers that XRSTOR loads, in the form it reads.
fn values(random: &mut Random, parts: u64) -> Vec<u8> {
    let mut area = vec![0; 4096];
    random.fill(&mut area[..512]);
    area[..32].fill(0);
    area[..2].copy_from_slice(&0x27fu16.to_le_bytes());
    area[24..28].copy_from_slice(&0x1f80u32.to_le_bytes());
    // The upper six bytes of each x87 register are not one's own.
    for register in 0..8 {
        area[32 + 16 * register + 10..48 + 16 * register].fill(0);
    }
    area[416..512].fill(0);
    random.fill(&mut area[576..]);
    // Some parts stay as they are at the start of a processor: the area then says that they are not in it.
    let some = parts & (random.next() | 7);
    area[512..520].copy_from_slice(&some.to_le_bytes());
    area
}

/// What a counter of events counts, and how far it is.
fn events_of(counter: u32) -> (u64, u64) {
    (0x3_0070 + u64::from(counter), 0x1234_5678_9a00 + u64::from(counter))
}

fn scatter(random: &mut Random, processor: &mut saved::Processor, counters: [u32; 2]) -> anyhow::Result<()> {
    let mut regs = kvm_regs::read_from_bytes(&processor.regs[..]).map_err(|_| anyhow::anyhow!("regs"))?;
    for value in [&mut regs.rax, &mut regs.rcx, &mut regs.rdx, &mut regs.rsi, &mut regs.rdi, &mut regs.r15] {
        *value = random.next();
    }
    regs.rflags = 2 | random.next() & 0x24_0ed5;
    processor.regs = regs.as_bytes().to_vec();

    let mut sregs = kvm_sregs::read_from_bytes(&processor.sregs[..]).map_err(|_| anyhow::anyhow!("sregs"))?;
    sregs.cr2 = random.next();
    sregs.fs.base = random.address();
    sregs.gs.base = random.address();
    sregs.gs.selector = random.next() as u16;
    if random.below(2) == 0 {
        sregs.ds.unusable = 1;
        sregs.ds.present = 0;
    }
    sregs.cr8 = random.below(16);
    sregs.efer |= random.below(2);
    processor.sregs = sregs.as_bytes().to_vec();

    let mut debug = kvm_debugregs::read_from_bytes(&processor.debug_regs[..]).map_err(|_| anyhow::anyhow!("debug"))?;
    debug.db = std::array::from_fn(|_| random.address());
    debug.dr6 = 0xffff_0ff0 | random.next() & 0xe00f;
    debug.dr7 = 0x400 | random.next() & 0xff | (random.next() & 0xffff) << 16;
    processor.debug_regs = debug.as_bytes().to_vec();

    let set = |page: &mut [u8], at: usize, value: u32| page[at..at + 4].copy_from_slice(&value.to_le_bytes());
    let page = &mut processor.lapic;
    // The upper half of the priority is CR8; the lower exists too.
    set(page, 0x80, (sregs.cr8 as u32) << 4 | random.below(16) as u32);
    for row in 1..8 {
        // An interrupt that is in service is not one that waits for sure, but may be.
        set(page, 0x100 + 16 * row, random.next() as u32 & random.next() as u32);
        set(page, 0x200 + 16 * row, random.next() as u32 & random.next() as u32);
        set(page, 0x180 + 16 * row, random.next() as u32);
    }
    set(page, 0x350, 0x10700 | random.below(256) as u32);
    set(page, 0x360, 0x10400);

    for msr in &mut processor.msrs {
        match msr.index {
            0x174 => msr.data = random.next() & 0xffff,
            0x175 | 0x176 => msr.data = random.next() & 0xffff_ffff,
            // Only on this branch: what Linux has in it. Some computers below refuse a random one.
            0xc000_0081 => msr.data = 0x0023_0010 << 32,
            0xc000_0084 => msr.data = random.next() & 0xffff_ffff,
            0xc000_0082 | 0xc000_0083 | 0xc000_0102 => msr.data = random.address(),
            0xc000_0103 => msr.data = random.next() & 0xffff_ffff,
            0x277 => msr.data = 0x0007_0406_0007_0406,
            // What a Windows machine tells of itself, and of its end.
            0x4000_0000 | 0x4000_0100..=0x4000_0104 => msr.data = random.next(),
            0xc001_0015 => msr.data = 1 << 18 | 1 << 24,
            // Counters of events that stand still. The first four have two numbers each.
            0xc001_0000..=0xc001_0003 => msr.data = events_of(msr.index & 3).0,
            0xc001_0004..=0xc001_0007 => msr.data = events_of(msr.index & 3).1,
            0xc001_0200..=0xc001_020b if msr.index & 1 == 0 => msr.data = events_of((msr.index & 15) / 2).0,
            0xc001_0200..=0xc001_020b => msr.data = events_of((msr.index & 15) / 2).1,
            0x186..=0x18d if msr.index - 0x186 < counters[0] => msr.data = 0x1_00c0 + u64::from(msr.index - 0x186),
            0xc1..=0xc8 if msr.index - 0xc1 < counters[0] => msr.data = 0x1234_5678 + u64::from(msr.index),
            0x309..=0x30b if msr.index - 0x309 < counters[1] => msr.data = 0x1234_5678 + u64::from(msr.index),
            0x3b => msr.data = random.next() & 0xffff,
            _ => {}
        }
    }

    let mut events = kvm_vcpu_events::read_from_bytes(&processor.events[..]).map_err(|_| anyhow::anyhow!("events"))?;
    events.flags |= KVM_VCPUEVENT_VALID_NMI_PENDING | KVM_VCPUEVENT_VALID_SHADOW;
    events.interrupt.shadow = [0, (KVM_X86_SHADOW_INT_STI | KVM_X86_SHADOW_INT_MOV_SS) as u8][random.below(2) as usize];
    match random.below(4) {
        0 => {
            events.interrupt.injected = 1;
            events.interrupt.nr = 32 + random.below(224) as u8;
        }
        1 => events.nmi.injected = 1,
        2 => {
            // A page fault, a general protection fault or an invalid instruction, on its way.
            let (vector, has_error) = [(14, 1), (13, 1), (6, 0)][random.below(3) as usize];
            events.exception.injected = 1;
            events.exception.nr = vector;
            events.exception.has_error_code = has_error;
            events.exception.error_code = if has_error != 0 { random.below(32) as u32 } else { 0 };
        }
        _ => {}
    }
    events.nmi.pending = random.below(2) as u8;
    events.nmi.masked = random.below(2) as u8;
    processor.events = events.as_bytes().to_vec();
    Ok(())
}
