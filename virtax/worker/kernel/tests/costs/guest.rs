use std::time::{Duration, Instant};

use kvm_bindings::{kvm_regs, kvm_segment, kvm_userspace_memory_region};
use kvm_ioctls::{Kvm, VcpuExit, VcpuFd, VmFd};
use virtax_host_module::{Control, PAGE};

use crate::{Machine, PAGES, middle, said};

const CODE: u64 = 0x1000;
/// Where the guest writes, and where it copies the first half of that to.
const FROM: u32 = 16 << 20;
const TO: u32 = 144 << 20;
const BYTES: u32 = 96 << 20;
const PATTERN: u32 = 0x5a17_c0de;

/// Fills [`BYTES`] at [`FROM`], halts, copies them to [`TO`], halts, and
/// again: 32-bit code with no paging, so that only the type its pages have in
/// the host's own tables says how fast its memory is.
fn code() -> Vec<u8> {
    let words = (BYTES / 4).to_le_bytes();
    let mut code = vec![0xfc]; // cld
    code.push(0xbf); // mov edi, FROM
    code.extend(FROM.to_le_bytes());
    code.push(0xb9); // mov ecx, words
    code.extend(words);
    code.push(0xb8); // mov eax, PATTERN
    code.extend(PATTERN.to_le_bytes());
    code.extend([0xf3, 0xab, 0xf4]); // rep stosd; hlt
    code.push(0xbe); // mov esi, FROM
    code.extend(FROM.to_le_bytes());
    code.push(0xbf); // mov edi, TO
    code.extend(TO.to_le_bytes());
    code.push(0xb9); // mov ecx, words
    code.extend(words);
    code.extend([0xf3, 0xa5, 0xf4]); // rep movsd; hlt
    let back = i8::try_from(-(code.len() as i32 + 2)).expect("a short jump");
    code.extend([0xeb, back as u8]); // jmp to the start
    code
}

fn flat(kind: u8) -> kvm_segment {
    kvm_segment {
        base: 0,
        limit: 0xffff_ffff,
        selector: 8,
        type_: kind,
        present: 1,
        dpl: 0,
        db: 1,
        s: 1,
        l: 0,
        g: 1,
        ..Default::default()
    }
}

/// A guest of one processor with nothing but a program in its memory.
pub(crate) struct Guest {
    processor: VcpuFd,
    // Kept open as long as its processor runs.
    _vm: VmFd,
}

impl Guest {
    /// 32-bit code with no paging, which starts at [`CODE`].
    pub(crate) fn made(machine: &Machine, code: &[u8]) -> Self {
        let kvm = Kvm::new().expect("the machine has KVM");
        let vm = kvm.create_vm().expect("a guest is made");
        vm.set_tss_address(0xfffb_d000).expect("KVM takes it");
        let memory = kvm_userspace_memory_region {
            slot: 0,
            flags: 0,
            guest_phys_addr: 0,
            memory_size: PAGES * PAGE,
            userspace_addr: machine.bytes() as u64,
        };
        // SAFETY: every machine outlives its guest: each test ends the guest first.
        unsafe { vm.set_user_memory_region(memory) }.expect("KVM takes the memory");
        // SAFETY: the code lies inside the live mapping, which nothing runs in yet.
        unsafe {
            std::ptr::copy_nonoverlapping(
                code.as_ptr(),
                machine.bytes().add(CODE as usize),
                code.len(),
            );
        }
        let processor = vm.create_vcpu(0).expect("a processor is made");
        let mut special = processor.get_sregs().expect("KVM answers");
        special.cr0 = 0x11; // protected mode, caches on, no paging
        special.cs = flat(0xb);
        for segment in [
            &mut special.ds,
            &mut special.es,
            &mut special.ss,
            &mut special.fs,
            &mut special.gs,
        ] {
            *segment = flat(0x3);
        }
        processor.set_sregs(&special).expect("KVM takes them");
        processor
            .set_regs(&kvm_regs {
                rip: CODE,
                rflags: 2,
                ..Default::default()
            })
            .expect("KVM takes them");
        Self { processor, _vm: vm }
    }

    pub(crate) fn runs_to_its_halt(&mut self) -> Duration {
        let began = Instant::now();
        match self.processor.run().expect("the guest runs") {
            VcpuExit::Hlt => began.elapsed(),
            other => panic!("the guest ended with {other:?}"),
        }
    }
}

fn mib_a_second(took: Duration) -> f64 {
    f64::from(BYTES >> 20) / took.as_secs_f64()
}

/// How fast a guest fills and copies its own memory. With pages that its
/// processor may not keep in its caches (the wrong memory type for memory
/// that the kernel does not count as its own) this is a small part of what it
/// should be.
#[test]
#[ignore = "a measurement: needs root, KVM and the host module loaded (try/costs)"]
fn a_guests_memory() {
    let control = Control::open().expect("the host module is loaded");
    let machine = Machine::made(&control, "guest");
    let mut guest = Guest::made(&machine, &code());
    let touching = guest.runs_to_its_halt();
    said(
        "guest-first-touch",
        touching.as_nanos() as f64 / f64::from(BYTES / PAGE as u32),
        "ns/page",
    );
    guest.runs_to_its_halt();
    let (mut fills, mut copies) = (Vec::new(), Vec::new());
    for _ in 0..9 {
        fills.push(mib_a_second(guest.runs_to_its_halt()));
        copies.push(mib_a_second(guest.runs_to_its_halt()));
    }
    said("guest-fill", middle(fills), "MiB/s");
    said("guest-copy", middle(copies), "MiB/s");
    for offset in (0..BYTES).step_by(PAGE as usize) {
        assert_eq!(machine.word(u64::from(TO + offset)), PATTERN, "{offset:#x}");
    }
    drop(guest);
    machine.gone(&control);
}
