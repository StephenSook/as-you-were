//! Ends a vmm as a panic of the host ends it: all its threads stop where
//! they are, at any instruction, and nothing of it runs again. What a second
//! kernel finds of its processors is read from KVM first, by calls that one
//! of the stopped threads is made to make: KVM answers no other process.

use std::collections::BTreeMap;
use std::fs::File;
use std::os::unix::fs::FileExt;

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
const KVMIO: u64 = 0xae;
const RUN: u64 = (KVMIO << 8) | 0x80;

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

pub struct Frozen {
    process: libc::pid_t,
    threads: Vec<libc::pid_t>,
    /// The thread that makes the calls.
    hand: libc::pid_t,
    registers: libc::user_regs_struct,
    memory: File,
    scratch: u64,
}

fn traced(request: libc::c_uint, thread: libc::pid_t, address: usize, data: usize) {
    // SAFETY: the requests used here take plain numbers or a pointer that the caller holds.
    let done = unsafe { libc::ptrace(request, thread, address, data) };
    assert_eq!(
        done,
        0,
        "ptrace {request}: {}",
        std::io::Error::last_os_error()
    );
}

fn waited(thread: libc::pid_t) -> libc::c_int {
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

fn threads(process: libc::pid_t) -> Vec<libc::pid_t> {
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
        let process = libc::pid_t::try_from(process).unwrap();
        let mut stopped = Vec::new();
        loop {
            let new: Vec<_> = threads(process)
                .into_iter()
                .filter(|thread| !stopped.contains(thread))
                .collect();
            if new.is_empty() {
                break;
            }
            for thread in &new {
                traced(libc::PTRACE_SEIZE, *thread, 0, 0);
                traced(libc::PTRACE_INTERRUPT, *thread, 0, 0);
            }
            for thread in &new {
                waited(*thread);
            }
            stopped.extend(new);
        }
        let memory = File::options()
            .read(true)
            .write(true)
            .open(format!("/proc/{process}/mem"))
            .unwrap();
        let hand = stopped[0];
        // SAFETY: a user_regs_struct is plain numbers.
        let mut registers: libc::user_regs_struct = unsafe { std::mem::zeroed() };
        traced(libc::PTRACE_GETREGS, hand, 0, (&raw mut registers).addr());
        registers.rip = syscall_in(process, &memory);
        let mut frozen = Self {
            process,
            threads: stopped,
            hand,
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
        traced(
            libc::PTRACE_SETREGS,
            self.hand,
            0,
            (&raw mut registers).addr(),
        );
        loop {
            traced(libc::PTRACE_SINGLESTEP, self.hand, 0, 0);
            if libc::WSTOPSIG(waited(self.hand)) == libc::SIGTRAP {
                break;
            }
        }
        traced(
            libc::PTRACE_GETREGS,
            self.hand,
            0,
            (&raw mut registers).addr(),
        );
        registers.rax.cast_signed()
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
        let mut bytes = vec![0; length];
        self.memory.read_exact_at(&mut bytes, at).unwrap();
        bytes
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

    /// How the processor left KVM last. Whether KVM still waits for its
    /// access is seen by letting it go on with it, without a step further:
    /// its registers are read before.
    fn exit(&self, id: u32, vcpu: u64, page: u64, registers: &[u8]) -> Exit {
        let bytes = self.read(page, 0x2000);
        // SAFETY: a kvm_run is plain numbers, and the page is larger.
        let run: kvm_run = unsafe { std::ptr::read_unaligned(bytes.as_ptr().cast()) };
        let instruction = |registers: &[u8]| {
            let at = std::mem::offset_of!(kvm_regs, rip);
            u64::from_le_bytes(registers[at..at + 8].try_into().unwrap())
        };
        let mut exit = Exit {
            processor: id,
            reason: run.exit_reason,
            instruction: instruction(registers),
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
                        exit.data =
                            bytes[usize::try_from(io.data_offset).unwrap()..][..length].to_vec();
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
                    exit.open = exit.write;
                }
                _ => return exit,
            }
        }
        self.memory
            .write_all_at(
                &[1],
                page + std::mem::offset_of!(kvm_run, immediate_exit) as u64,
            )
            .unwrap();
        let entered = self.ioctl(vcpu, RUN, 0);
        assert_eq!(entered, -i64::from(libc::EINTR), "KVM leaves at once");
        // A read by a string instruction leaves the processor on it, with
        // its counts moved on.
        if self.get::<kvm_regs>(vcpu, 0x81) != registers {
            exit.open = true;
        }
        exit
    }

    /// Reads what KVM has of the machine, and ends the vmm.
    pub fn end(self, msrs: &[u32]) -> Left {
        let mut vm = None;
        let mut vcpus = BTreeMap::new();
        for entry in std::fs::read_dir(format!("/proc/{}/fd", self.process)).unwrap() {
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
        let maps = std::fs::read_to_string(format!("/proc/{}/maps", self.process)).unwrap();
        let page = |id: u32| {
            let name = format!("anon_inode:kvm-vcpu:{id}");
            let line = maps.lines().find(|line| line.ends_with(&name)).unwrap();
            u64::from_str_radix(line.split('-').next().unwrap(), 16).unwrap()
        };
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
        let exits = vcpus
            .iter()
            .zip(&processors)
            .map(|((id, vcpu), processor)| self.exit(*id, *vcpu, page(*id), &processor.regs))
            .collect();
        // SAFETY: the vmm is this test's own child.
        unsafe { libc::kill(self.process, libc::SIGKILL) };
        // Its first thread is left to whoever started it.
        for thread in self
            .threads
            .iter()
            .filter(|thread| **thread != self.process)
        {
            let mut status = 0;
            // SAFETY: `status` is a valid place for the answer.
            while unsafe { libc::waitpid(*thread, &raw mut status, libc::__WALL) } == *thread
                && libc::WIFSTOPPED(status)
            {}
        }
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
