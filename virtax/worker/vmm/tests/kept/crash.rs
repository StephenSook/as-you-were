//! Ends a vmm as a panic of the host ends it: all its threads stop where
//! they are, at any instruction, and nothing of it runs again. What a second
//! kernel finds of its processors is read from KVM first, by calls that one
//! of the stopped threads is made to make (KVM answers no other process), and
//! from KVM's own memory (`tests/rounds/open.bt`). No processor is entered for it.

use std::collections::BTreeMap;
use std::fs::File;
use std::os::unix::fs::FileExt;
use std::process::Command;

use kvm_bindings::{
    KVM_EXIT_IO, KVM_EXIT_MMIO, kvm_clock_data, kvm_cpuid_entry2, kvm_debugregs, kvm_irqchip,
    kvm_lapic_state, kvm_mp_state, kvm_msr_entry, kvm_regs, kvm_run, kvm_sregs, kvm_vcpu_events,
    kvm_xcrs,
};
use virtax_vmm::keep::access::BEGUN;
use virtax_vmm::proto::kept::Exit;
use virtax_vmm::proto::saved;
use zerocopy::IntoBytes;

const SCRATCH: usize = 1 << 20;
pub const KVMIO: u64 = 0xae;

/// The number of an ioctl that reads (2), writes (1) or does both (3) `size`
/// bytes.
fn number(way: u64, nr: u64, size: usize) -> u64 {
    (way << 30) | ((size as u64) << 16) | (KVMIO << 8) | nr
}

/// What is left of a machine whose vmm ended.
pub struct Left {
    pub processors: Vec<saved::Processor>,
    pub chips: saved::Chips,
    pub exits: Vec<Exit>,
}

/// A vmm with threads that this test holds. It ends with this: one whose
/// threads are held yet cannot be waited for, and a test that fails would
/// stand still instead of saying why.
pub struct Traced {
    pub process: libc::pid_t,
    pub threads: Vec<libc::pid_t>,
}

impl Drop for Traced {
    fn drop(&mut self) {
        // SAFETY: the vmm is this test's own child, not waited for yet.
        unsafe { libc::kill(self.process, libc::SIGKILL) };
        // Its first thread is left to whoever started it.
        let others = self.threads.iter().filter(|it| **it != self.process);
        for thread in others {
            let mut status = 0;
            // SAFETY: `status` is a valid place for the answer.
            while unsafe { libc::waitpid(*thread, &raw mut status, libc::__WALL) } == *thread
                && libc::WIFSTOPPED(status)
            {}
        }
    }
}

pub struct Frozen {
    /// The vmm, whose first thread makes the calls.
    of: Traced,
    registers: libc::user_regs_struct,
    memory: File,
    scratch: u64,
}

/// What a processor's kvm_run says of how it left KVM last.
pub fn named(page: &[u8]) -> Exit {
    // SAFETY: a kvm_run is plain numbers, and the page is larger.
    let run: kvm_run = unsafe { std::ptr::read_unaligned(page.as_ptr().cast()) };
    let mut exit = Exit {
        reason: run.exit_reason,
        ..Default::default()
    };
    // SAFETY: each field is the one KVM fills for the reason.
    unsafe {
        match run.exit_reason & !BEGUN {
            KVM_EXIT_IO => {
                let io = run.__bindgen_anon_1.io;
                exit.port = true;
                exit.write = u32::from(io.direction) == kvm_bindings::KVM_EXIT_IO_OUT;
                exit.place = io.port.into();
                exit.size = io.size.into();
                exit.count = io.count;
                if exit.write {
                    let length = (exit.size * exit.count) as usize;
                    let at = usize::try_from(io.data_offset).unwrap();
                    exit.data = page[at..][..length].to_vec();
                }
            }
            KVM_EXIT_MMIO => {
                let mmio = run.__bindgen_anon_1.mmio;
                exit.write = mmio.is_write != 0;
                exit.place = mmio.phys_addr;
                exit.size = mmio.len;
                exit.count = 1;
                if exit.write {
                    exit.data = mmio.data[..mmio.len as usize].to_vec();
                }
            }
            _ => {}
        }
    }
    exit
}

/// What KVM holds of each processor, by its number: how many elements of a
/// port's access wait, whether one to memory does, its fragment of how many,
/// and whether the processor is inside KVM_RUN.
fn held(process: libc::pid_t) -> BTreeMap<u32, [u32; 5]> {
    let script = concat!(env!("CARGO_MANIFEST_DIR"), "/../../../tests/rounds/open.bt");
    // SAFETY: it only says who runs this.
    let root = unsafe { libc::geteuid() } == 0;
    let mut bpftrace = match root {
        true => Command::new("bpftrace"),
        false => Command::new("sudo"),
    };
    if !root {
        bpftrace.args(["-n", "bpftrace"]);
    }
    let said = bpftrace
        .args([script, &process.to_string()])
        .output()
        .expect("bpftrace runs, by sudo where this is not root");
    let text = String::from_utf8_lossy(&said.stdout);
    let why = String::from_utf8_lossy(&said.stderr);
    assert!(said.status.success(), "bpftrace: {}: {why}", said.status);
    let held: BTreeMap<_, _> = text
        .lines()
        .filter_map(|line| {
            let numbers: Result<Vec<u32>, _> = line.split(' ').map(str::parse).collect();
            let [id, held @ ..] = <[u32; 6]>::try_from(numbers.ok()?).ok()?;
            Some((id, held))
        })
        .collect();
    assert!(!held.is_empty(), "bpftrace says {text} and {why}");
    held
}

/// Where the process has the kvm_run of its processor `id`.
pub fn page_of(process: libc::pid_t, id: u32) -> u64 {
    let maps = std::fs::read_to_string(format!("/proc/{process}/maps")).unwrap();
    let name = format!("anon_inode:kvm-vcpu:{id}");
    let line = maps.lines().find(|line| line.ends_with(&name)).unwrap();
    u64::from_str_radix(line.split('-').next().unwrap(), 16).unwrap()
}

pub fn read(memory: &File, at: u64, length: usize) -> Vec<u8> {
    let mut bytes = vec![0; length];
    memory.read_exact_at(&mut bytes, at).unwrap();
    bytes
}

pub fn registers_of(thread: libc::pid_t) -> libc::user_regs_struct {
    // SAFETY: a user_regs_struct is plain numbers.
    let mut registers: libc::user_regs_struct = unsafe { std::mem::zeroed() };
    let into = (&raw mut registers).addr();
    traced(libc::PTRACE_GETREGS, thread, 0, into);
    registers
}

pub fn traced(request: libc::c_uint, thread: libc::pid_t, address: usize, data: usize) {
    // SAFETY: the requests used here take plain numbers or a pointer that the caller holds.
    let done = unsafe { libc::ptrace(request, thread, address, data) };
    assert_eq!(
        done,
        0,
        "ptrace {request}: {}",
        std::io::Error::last_os_error()
    );
}

pub fn waited(thread: libc::pid_t) -> libc::c_int {
    let mut status = 0;
    // SAFETY: `status` is a valid place for the answer.
    let of = unsafe { libc::waitpid(thread, &raw mut status, libc::__WALL) };
    assert_eq!(of, thread, "{}", std::io::Error::last_os_error());
    assert!(
        libc::WIFSTOPPED(status),
        "the vmm ended by itself: {status:#x}"
    );
    status
}

pub fn threads(process: libc::pid_t) -> Vec<libc::pid_t> {
    std::fs::read_dir(format!("/proc/{process}/task"))
        .expect("the vmm runs")
        .map(|entry| {
            entry
                .unwrap()
                .file_name()
                .to_str()
                .unwrap()
                .parse()
                .unwrap()
        })
        .collect()
}

impl Frozen {
    /// Stops every thread of the vmm where it is.
    pub fn new(process: u32) -> Self {
        Self::with(Traced {
            process: libc::pid_t::try_from(process).unwrap(),
            threads: Vec::new(),
        })
    }

    /// The same, where some of them are stopped already.
    pub fn with(mut of: Traced) -> Self {
        let process = of.process;
        loop {
            let new: Vec<_> = threads(process)
                .into_iter()
                .filter(|thread| !of.threads.contains(thread))
                .collect();
            if new.is_empty() {
                break;
            }
            for thread in &new {
                traced(libc::PTRACE_SEIZE, *thread, 0, 0);
                of.threads.push(*thread);
                traced(libc::PTRACE_INTERRUPT, *thread, 0, 0);
            }
            for thread in &new {
                waited(*thread);
            }
        }
        let memory = File::options()
            .read(true)
            .write(true)
            .open(format!("/proc/{process}/mem"))
            .unwrap();
        // The process's own first thread runs no processor.
        let mut registers = registers_of(process);
        registers.rip = syscall_in(process, &memory);
        let mut frozen = Self {
            of,
            registers,
            memory,
            scratch: 0,
        };
        let anywhere = libc::MAP_PRIVATE | libc::MAP_ANONYMOUS;
        let allowed = libc::PROT_READ | libc::PROT_WRITE;
        frozen.scratch = frozen
            .call(
                libc::SYS_mmap,
                [
                    0,
                    SCRATCH as u64,
                    allowed as u64,
                    anywhere as u64,
                    u64::MAX,
                    0,
                ],
            )
            .cast_unsigned();
        frozen
    }

    /// Has the hand make a call to the kernel.
    fn call(&self, number: libc::c_long, arguments: [u64; 6]) -> i64 {
        let mut registers = self.registers;
        registers.orig_rax = u64::MAX;
        registers.rax = number.cast_unsigned();
        [
            registers.rdi,
            registers.rsi,
            registers.rdx,
            registers.r10,
            registers.r8,
            registers.r9,
        ] = arguments;
        let hand = self.of.process;
        traced(libc::PTRACE_SETREGS, hand, 0, (&raw mut registers).addr());
        loop {
            traced(libc::PTRACE_SINGLESTEP, hand, 0, 0);
            if libc::WSTOPSIG(waited(hand)) == libc::SIGTRAP {
                break;
            }
        }
        registers_of(hand).rax.cast_signed()
    }

    fn ioctl(&self, of: u64, number: u64, argument: u64) -> i64 {
        self.call(libc::SYS_ioctl, [of, number, argument, 0, 0, 0])
    }

    /// The `size` bytes an ioctl answers with, after it was given `asked`.
    fn asked(
        &self,
        of: u64,
        way: u64,
        nr: u64,
        size: usize,
        given: &[u8],
        length: usize,
    ) -> Vec<u8> {
        self.memory.write_all_at(given, self.scratch).unwrap();
        let done = self.ioctl(of, number(way, nr, size), self.scratch);
        assert!(done >= 0, "KVM's ioctl {nr:#x} answers {done}");
        self.read(self.scratch, length)
    }

    fn get<T>(&self, of: u64, nr: u64) -> Vec<u8> {
        self.asked(of, 2, nr, size_of::<T>(), &[], size_of::<T>())
    }

    fn read(&self, at: u64, length: usize) -> Vec<u8> {
        read(&self.memory, at, length)
    }

    /// How the processor left KVM last, and whether KVM still waits.
    fn exit(&self, id: u32, registers: &[u8], held: [u32; 5]) -> Exit {
        let [port, memory, part, parts, inside] = held;
        let mut exit = named(&self.read(page_of(self.of.process, id), 0x2000));
        exit.processor = id;
        let at = std::mem::offset_of!(kvm_regs, rip);
        exit.instruction = u64::from_le_bytes(registers[at..at + 8].try_into().unwrap());
        exit.open = port != 0 || memory != 0;
        exit.inside = inside != 0;
        if exit.reason & !BEGUN == KVM_EXIT_MMIO {
            (exit.part, exit.parts) = (part, parts);
        }
        exit
    }

    fn msrs(&self, vcpu: u64, indices: &[u32]) -> Vec<saved::Msr> {
        let entry = size_of::<kvm_msr_entry>();
        let mut read = Vec::new();
        for some in indices.chunks(128) {
            let mut asked = [u32::try_from(some.len()).unwrap(), 0].as_bytes().to_vec();
            for index in some {
                let entry = kvm_msr_entry {
                    index: *index,
                    ..Default::default()
                };
                asked.extend_from_slice(entry.as_bytes());
            }
            let answer = self.asked(vcpu, 3, 0x88, 8, &asked, asked.len());
            read.extend(
                answer[8..]
                    .chunks(entry)
                    .zip(some)
                    .map(|(entry, index)| saved::Msr {
                        index: *index,
                        data: u64::from_le_bytes(entry[8..].try_into().unwrap()),
                    }),
            );
        }
        read
    }

    fn processor(&self, vcpu: u64, msrs: &[u32]) -> saved::Processor {
        let mp_state = self.get::<kvm_mp_state>(vcpu, 0x98);
        let most = kvm_bindings::KVM_MAX_CPUID_ENTRIES;
        let entry = size_of::<kvm_cpuid_entry2>();
        let count = u32::try_from(most).unwrap();
        let cpuid = self.asked(vcpu, 3, 0x91, 8, count.as_bytes(), 8 + most * entry);
        let count = u32::from_le_bytes(cpuid[..4].try_into().unwrap()) as usize;
        let khz = self.ioctl(vcpu, (KVMIO << 8) | 0xa3, 0);
        saved::Processor {
            cpuid: cpuid[8..][..count * entry]
                .chunks(entry)
                .map(<[u8]>::to_vec)
                .collect(),
            mp_state,
            regs: self.get::<kvm_regs>(vcpu, 0x81),
            sregs: self.get::<kvm_sregs>(vcpu, 0x83),
            xsave: self.get::<[u8; 4096]>(vcpu, 0xa4),
            xcrs: self.get::<kvm_xcrs>(vcpu, 0xa6),
            debug_regs: self.get::<kvm_debugregs>(vcpu, 0xa1),
            lapic: self.get::<kvm_lapic_state>(vcpu, 0x8e),
            msrs: self.msrs(vcpu, msrs),
            events: self.get::<kvm_vcpu_events>(vcpu, 0x9f),
            tsc_khz: u32::try_from(khz).unwrap_or(0),
            registers: Vec::new(),
        }
    }

    /// Reads what KVM has of the machine, and ends the vmm.
    pub fn end(self, msrs: &[u32]) -> Left {
        let mut vm = None;
        let mut vcpus = BTreeMap::new();
        for entry in std::fs::read_dir(format!("/proc/{}/fd", self.of.process)).unwrap() {
            let entry = entry.unwrap();
            let fd: u64 = entry.file_name().to_str().unwrap().parse().unwrap();
            let Ok(is) = std::fs::read_link(entry.path()) else {
                continue;
            };
            let is = is.display().to_string();
            if is == "anon_inode:kvm-vm" {
                vm = Some(fd);
            } else if let Some(id) = is.strip_prefix("anon_inode:kvm-vcpu:") {
                vcpus.insert(id.parse::<u32>().unwrap(), fd);
            }
        }
        let vm = vm.expect("the vmm has a machine");
        let chips = saved::Chips {
            clock: self.get::<kvm_clock_data>(vm, 0x7c),
            irqchips: (0u32..3)
                .map(|chip| {
                    let size = size_of::<kvm_irqchip>();
                    self.asked(vm, 3, 0x62, size, chip.as_bytes(), size)
                })
                .collect(),
            ..Default::default()
        };
        let processors: Vec<_> = vcpus
            .values()
            .map(|vcpu| self.processor(*vcpu, msrs))
            .collect();
        let held = held(self.of.process);
        let exits = vcpus
            .keys()
            .zip(&processors)
            .map(|(id, processor)| self.exit(*id, &processor.regs, held[id]))
            .collect();
        Left {
            processors,
            chips,
            exits,
        }
    }
}

/// Where the process has an instruction that calls the kernel.
fn syscall_in(process: libc::pid_t, memory: &File) -> u64 {
    let maps = std::fs::read_to_string(format!("/proc/{process}/maps")).unwrap();
    for line in maps.lines().filter(|line| line.contains(" r-xp ")) {
        let (from, rest) = line.split_once('-').unwrap();
        let from = u64::from_str_radix(from, 16).unwrap();
        let to = u64::from_str_radix(rest.split(' ').next().unwrap(), 16).unwrap();
        let mut code = vec![0; usize::try_from(to - from).unwrap()];
        if memory.read_exact_at(&mut code, from).is_ok()
            && let Some(at) = code.windows(2).position(|bytes| bytes == [0x0f, 0x05])
        {
            return from + at as u64;
        }
    }
    panic!("the vmm calls the kernel nowhere");
}
