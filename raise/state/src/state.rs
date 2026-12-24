//! A machine's processors, interrupt controllers and clock at the moment its server crashed, as virtax restores them.
//! They are worked out from the copies of KVM's own structs, and from what the server's processors held.
//!
//! KVM keeps a processor's state in three places in turn: in its fields while it is at work, in the control block and
//! the processor while the guest runs. A stop may fall between any two instructions, so each value is taken from the
//! place that had it last. Where that cannot be told, the machine is refused with the reason.
//!
//! What follows was made for AMD's processors, and vmx.rs has what is different on Intel's.

use crate::names::*;
use crate::record::{self, Host, Object, Record, long, word};
use crate::vmx::{Vmx, field};
use crate::{msrs, saved, xsave};
use kvm_bindings as kvm;
use std::fmt;
use std::mem::offset_of;
use zerocopy::{Immutable, IntoBytes};

/// Why a machine cannot go on from the record.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NotWhole {
    pub processor: Option<u32>,
    pub why: String,
}

impl fmt::Display for NotWhole {
    fn fmt(&self, to: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self.processor {
            Some(processor) => write!(to, "processor {processor}: {}", self.why),
            None => to.write_str(&self.why),
        }
    }
}

impl From<String> for NotWhole {
    fn from(why: String) -> Self {
        Self { processor: None, why }
    }
}

/// How a processor left KVM last: virtax/worker/vmm/proto/virtax/vmm/kept.proto says what each of these is.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Exit {
    pub processor: u32,
    pub reason: u32,
    pub port: bool,
    pub write: bool,
    pub place: u64,
    pub size: u32,
    pub count: u32,
    pub data: Vec<u8>,
    pub part: u32,
    pub parts: u32,
    pub open: bool,
    pub instruction: u64,
    pub inside: bool,
}

/// A machine as the crash left it. Its devices are not known here.
#[derive(Debug, Clone, PartialEq)]
pub struct Machine {
    /// Holds `processors`, `present` and `chips`.
    pub state: saved::State,
    pub exits: Vec<Exit>,
    /// What was found half done and put right, in words.
    pub notes: Vec<String>,
}

/// The one machine in the record that the monitor called by this number, with its place there.
pub fn only(record: &Record<'_>, number: u64) -> Result<(u32, record::Machine), String> {
    let mut found = record.machines().filter(|(_, machine)| machine.machine == number);
    let one = found.next().ok_or_else(|| format!("the crash wrote nothing down about machine {number:#x}"))?;
    match found.next() {
        Some(_) => Err(format!("two machines are written down as {number:#x}")),
        None => Ok(one),
    }
}

/// Works out the machine that the monitor called by this number.
pub fn machine(record: &Record<'_>, number: u64) -> Result<Machine, NotWhole> {
    let (at, entry) = only(record, number)?;
    if record.head.khz == 0 {
        return Err(String::from("the record does not say how fast the server's time counter runs").into());
    }
    let machine = Shared {
        kvm: record.of_machine(at, &entry, record::KVM, KVM)?,
        ioapic: record.of_machine(at, &entry, record::IOAPIC, IOAPIC)?,
        pic: record.of_machine(at, &entry, record::PIC, PIC)?,
        clock: 0,
    };
    let clock = machine.clock(record);
    let machine = Shared { clock: clock.clock, ..machine };
    let mut processors: Vec<_> = record.processors(at).collect();
    processors.sort_by_key(|(_, processor)| processor.id);
    let has = machine.kvm.get(KVM_PROCESSORS);
    if processors.len() as u64 != has {
        return Err(format!("{} of its {has} processors are written down", processors.len()).into());
    }
    let mut whole = Machine { state: saved::State::default(), exits: Vec::new(), notes: Vec::new() };
    for (at, entry) in processors {
        let processor = entry.id;
        let read = Processor::find(record, &machine, at, entry).and_then(|mut read| {
            let state = read.state()?;
            Ok((state, read.exit(), read.notes))
        });
        let (state, exit, notes) = read.map_err(|why| NotWhole { processor: Some(processor), why })?;
        whole.state.processors.push(state);
        whole.state.present.push(processor);
        whole.exits.push(exit);
        whole.notes.extend(notes.into_iter().map(|note| format!("processor {processor}: {note}")));
    }
    whole.state.cpus = whole.state.present.len() as u32;
    whole.state.chips = Some(saved::Chips {
        clock: bytes(&clock),
        irqchips: vec![machine.old_chip(0)?, machine.old_chip(1)?, machine.io_chip()],
        crashed_at: record.head.counter,
        ..Default::default()
    });
    record.names.all_found()?;
    Ok(whole)
}

pub fn bytes<T: IntoBytes + Immutable>(value: &T) -> Vec<u8> {
    value.as_bytes().to_vec()
}

/// What a machine's processors share.
pub struct Shared<'a> {
    pub kvm: Object<'a>,
    ioapic: Object<'a>,
    pic: Object<'a>,
    /// The machine's clock at the stop, in ns.
    pub clock: u64,
}

/// `count` ticks of a counter of `khz` in ns, rounded as KVM does it (kvm_get_time_scale, pvclock_scale_delta).
fn nanoseconds(count: u64, khz: u64) -> u64 {
    let (mut from, mut to, mut shift) = (khz * 1000, 1_000_000_000u64, 0i32);
    while from > to * 2 || from >> 32 != 0 {
        from >>= 1;
        shift -= 1;
    }
    while from <= to || to >> 32 != 0 {
        if to >> 32 != 0 || from >> 31 != 0 {
            to >>= 1;
        } else {
            from <<= 1;
        }
        shift += 1;
    }
    let factor = (to << 32) / from;
    let count = if shift < 0 { count >> -shift } else { count << shift };
    ((u128::from(count) * u128::from(factor as u32)) >> 32) as u64
}

impl Shared<'_> {
    /// As KVM_GET_CLOCK would have answered at the stop.
    fn clock(&self, record: &Record<'_>) -> kvm::kvm_clock_data {
        let head = &record.head;
        let offset = self.kvm.get(KVM_CLOCK_OFFSET);
        let mut clock = kvm::kvm_clock_data::default();
        if self.kvm.get(KVM_MASTER_CLOCK) != 0 {
            let since = nanoseconds(head.counter.wrapping_sub(self.kvm.get(KVM_MASTER_TSC)), u64::from(head.khz));
            clock.clock = since.wrapping_add(self.kvm.get(KVM_MASTER_NS)).wrapping_add(offset);
            clock.flags = kvm::KVM_CLOCK_TSC_STABLE | kvm::KVM_CLOCK_REALTIME | kvm::KVM_CLOCK_HOST_TSC;
            clock.realtime = head.realtime;
            clock.host_tsc = head.counter;
        } else {
            clock.clock = head.base.wrapping_add(offset);
        }
        clock
    }

    fn old_chip(&self, at: usize) -> Result<Vec<u8>, String> {
        let chip = self.pic.element(PIC_CHIPS, CHIP, at).ok_or("the old interrupt controller has no second half")?;
        let mut state = kvm::kvm_irqchip { chip_id: at as u32, ..Default::default() };
        state.chip.pic = kvm::kvm_pic_state {
            last_irr: chip.get(CHIP_LAST_WAITING) as u8,
            irr: chip.get(CHIP_WAITING) as u8,
            imr: chip.get(CHIP_MASK) as u8,
            isr: chip.get(CHIP_SERVICE) as u8,
            priority_add: chip.get(CHIP_PRIORITY) as u8,
            irq_base: chip.get(CHIP_BASE) as u8,
            read_reg_select: chip.get(CHIP_READ) as u8,
            poll: chip.get(CHIP_POLL) as u8,
            special_mask: chip.get(CHIP_SPECIAL_MASK) as u8,
            init_state: chip.get(CHIP_INIT) as u8,
            auto_eoi: chip.get(CHIP_AUTO_END) as u8,
            rotate_on_auto_eoi: chip.get(CHIP_ROTATE) as u8,
            special_fully_nested_mode: chip.get(CHIP_NESTED) as u8,
            init4: chip.get(CHIP_INIT4) as u8,
            elcr: chip.get(CHIP_LEVEL) as u8,
            elcr_mask: chip.get(CHIP_LEVEL_MASK) as u8,
        };
        Ok(bytes(&state))
    }

    fn io_chip(&self) -> Vec<u8> {
        let chip = &self.ioapic;
        let mut state = kvm::kvm_ioapic_state {
            base_address: chip.get(IOAPIC_BASE),
            ioregsel: chip.get(IOAPIC_SELECT) as u32,
            id: chip.get(IOAPIC_ID) as u32,
            // What was handed to a processor and not taken yet does not wait here any more.
            irr: (chip.get(IOAPIC_WAITING) & !chip.get(IOAPIC_DELIVERED)) as u32,
            ..Default::default()
        };
        for (at, line) in state.redirtbl.iter_mut().enumerate() {
            line.bits = chip.long(IOAPIC_TABLE, at);
        }
        let mut whole = kvm::kvm_irqchip { chip_id: kvm::KVM_IRQCHIP_IOAPIC, ..Default::default() };
        whole.chip.ioapic = state;
        bytes(&whole)
    }
}

/// Where the newest of a processor's state is.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Phase {
    /// KVM is at work, or the processor's thread is in the monitor: in KVM's fields.
    Away,
    /// On the way into the guest, which has not run yet: in KVM's fields, and what is loaded for it in the processor.
    Entering,
    /// The guest has run, or runs: in the control block and in the processor.
    Inside,
    /// KVM has noted the exit and has not finished with it: in the control block and in the notes.
    Leaving,
}

/// Registers of the local interrupt controller, by their place in its page.
mod apic {
    pub const ID: usize = 0x20;
    pub const PRIORITY: usize = 0x80;
    pub const SERVICE: usize = 0x100;
    pub const WAITING: usize = 0x200;
    pub const COMMAND: usize = 0x300;
    pub const TO: usize = 0x310;
    pub const TIMER: usize = 0x320;
    pub const COUNT: usize = 0x380;
    pub const LEFT: usize = 0x390;

    /// Where the bit of a vector is, in one of the two rows of 256.
    pub fn bit(row: usize, vector: u32) -> (usize, u32) {
        (row + 16 * (vector as usize / 32), 1 << (vector % 32))
    }
}

/// Exits of the guest that this has to know, from the processor's manual.
const SHADOW_STACKS: &str = "it uses shadow stacks, and virtax's state has no place for their pointer";
const EXIT_DEBUG: u32 = 0x41;
const EXIT_SHUTDOWN: u32 = 0x7f;
/// Bits of KVM that its type information does not have: hflags, apic_attention, pending_events (asm/kvm_host.h, lapic.h).
const IN_SMM: u64 = 1 << 1;
const IN_SMM_IN_NMI: u64 = 1 << 2;
const OFFERED: u64 = 1 << 1;
/// EFER.SVME.
const MACHINES: u64 = 1 << 12;
const INIT_WAITS: u64 = 1;
const START_WAITS: u64 = 1 << 1;
/// The bits of DR6 that are 1 when nothing happened, and those that a trap may clear (asm/kvm_host.h, asm/debugreg.h).
const DR6_QUIET: u64 = 0xffff_0ff0;
const DR6_POINTS: u64 = 0xf;

const EVENT_IS: u32 = 1 << 31;
const EVENT_HAS_ERROR: u32 = 1 << 11;

pub struct Processor<'a> {
    pub record: &'a Record<'a>,
    pub machine: &'a Shared<'a>,
    entry: record::Processor,
    pub host: Option<Host>,
    phase: Phase,
    /// The struct of the maker's module. Its members on AMD have no place on an Intel processor, nor have those of
    /// the control block: whoever reads one there has the machine refused (`Places::all_found`).
    pub svm: Object<'a>,
    pub vcpu: Object<'a>,
    pub vmcb: Object<'a>,
    /// Only on an Intel processor.
    pub vmx: Option<Vmx<'a>>,
    lapic: Object<'a>,
    pub fpstate: Object<'a>,
    pub hyperv: Option<Object<'a>>,
    apic: Vec<u8>,
    pub cpuid: Vec<kvm::kvm_cpuid_entry2>,
    run: &'a [u8],
    port: &'a [u8],
    notes: Vec<String>,
}

impl<'a> Processor<'a> {
    fn find(
        record: &'a Record<'a>,
        machine: &'a Shared<'a>,
        at: u32,
        entry: record::Processor,
    ) -> Result<Self, String> {
        let piece = |piece, whole| record.of_processor(at, &entry, piece, whole);
        let host = record.host(entry.host).filter(|host| host.processor == at);
        let (svm, vcpu, vmcb, vmx) = match record.names.build.maker {
            Maker::Amd => {
                let svm = piece(record::SVM, SVM)?;
                (svm, svm.inner(SVM_VCPU), piece(record::VMCB, VMCB)?, None)
            }
            Maker::Intel => {
                let own = piece(record::SVM, VMX)?;
                let place = host.as_ref().map_or("".into(), |host| String::from_utf8_lossy(&host.r#where));
                let place = place.trim_end_matches('\0');
                let vmx = Vmx::find(own, record.bytes(at, &entry, record::VMCB)?, place, entry.inside != 0)?;
                (own, own.inner(VMX_VCPU), Object { names: &record.names, bytes: &[] }, Some(vmx))
            }
        };
        let not_run = match &vmx {
            Some(vmx) => vmx.not_run(),
            None => vmcb.get(VMCB_EXIT) as u32 == record::NOT_RUN,
        };
        // KVM's own word for it says "leaving" as soon as something waits for the processor. What it writes down last of
        // an exit is the time of it.
        let phase = match (entry.inside != 0, not_run) {
            (_, true) => Phase::Entering,
            (true, false) => Phase::Inside,
            (false, false) if vcpu.get(VCPU_LEFT) == entry.left => Phase::Leaving,
            (false, false) => Phase::Away,
        };
        let count = vcpu.get(VCPU_CPUID_COUNT) as usize;
        let cpuid = record.bytes(at, &entry, record::CPUID)?;
        if cpuid.len() != count * size_of::<kvm::kvm_cpuid_entry2>() {
            return Err("the list of its features was not copied whole".into());
        }
        let (leaves, _) = cpuid.as_chunks::<{ size_of::<kvm::kvm_cpuid_entry2>() }>();
        let cpuid = leaves.iter().map(|leaf| kvm::kvm_cpuid_entry2 {
            function: word(leaf, 0),
            index: word(leaf, 4),
            flags: word(leaf, 8),
            eax: word(leaf, 12),
            ebx: word(leaf, 16),
            ecx: word(leaf, 20),
            edx: word(leaf, 24),
            padding: [word(leaf, 28), word(leaf, 32), word(leaf, 36)],
        });
        let apic = record.bytes(at, &entry, record::APIC)?.to_vec();
        let (run, port) = (record.bytes(at, &entry, record::RUN)?, record.bytes(at, &entry, record::PORT)?);
        if entry.whole == 0 || apic.len() != 1024 || run.len() < offset_of!(kvm::kvm_run, __bindgen_anon_1) + 256 {
            return Err("a piece of its state could not be copied".into());
        }
        let fpstate = Object { names: &record.names, bytes: record.bytes(at, &entry, record::FPSTATE)? };
        // Its registers come last in it, and only as many bytes of them as it has are copied.
        let registers = record.names.at(FPSTATE_REGS).at;
        let before = |name| record.names.at(name).at + record.names.at(name).size <= registers;
        if ![FPSTATE_SIZE, FPSTATE_USER_PARTS, FPSTATE_XFD, FPSTATE_IN_USE].into_iter().all(before)
            || record.names.at(FPSTATE_LOADED).at != registers + xsave::PACKED_AS as u32
            || fpstate.bytes.len() < registers as usize + xsave::PARTS
        {
            return Err("its vector registers are not where they are looked for".into());
        }
        let hyperv = if vcpu.get(VCPU_HYPERV) == 0 {
            None
        } else {
            Some(record.of_processor(at, &entry, record::HYPERV, HV_VCPU)?)
        };
        let read = vmx.as_ref().map(|vmx| {
            let us = vmx.ticks().saturating_mul(1000) / u64::from(record.head.khz);
            format!("its control structure was read in {us} us")
        });
        Ok(Self {
            record,
            machine,
            host,
            phase,
            svm,
            vcpu,
            vmcb,
            vmx,
            lapic: piece(record::LAPIC, LAPIC)?,
            fpstate,
            hyperv,
            apic,
            cpuid: cpuid.collect(),
            run,
            port,
            notes: read.into_iter().collect(),
            entry,
        })
    }

    /// What nothing here can carry over.
    fn refuse(&self) -> Result<(), String> {
        let (own, down, shadow) = match &self.vmx {
            Some(vmx) => {
                vmx.refuse()?;
                // The guest changes that bit without KVM, and may use another half of what it stands for.
                (true, false, false)
            }
            None => (
                self.svm.get(SVM_VMCB) == self.svm.get(SVM_VMCB_OWN),
                self.vmcb.get(VMCB_EXIT) as u32 == EXIT_SHUTDOWN,
                self.vcpu.get(VCPU_CR4) >> 23 & 1 != 0,
            ),
        };
        let old = self.entry.old_in == self.entry.entries && self.phase == Phase::Away;
        let starting = self.lapic.get(LAPIC_EVENTS) & (INIT_WAITS | START_WAITS) == INIT_WAITS | START_WAITS;
        for (is, why) in [
            (!own, "it was running a machine of its own"),
            (self.vcpu.get(VCPU_EFER) & MACHINES != 0, "it can run machines of its own, which are not in the record"),
            (self.vcpu.get(VCPU_ENCRYPTED) != 0, "its state is encrypted"),
            (down, "it was shutting down"),
            (old, "an interrupt of the old controller was on its way to it"),
            (shadow, SHADOW_STACKS),
            (starting, "another processor was starting it"),
        ] {
            if is {
                return Err(why.into());
            }
        }
        Ok(())
    }

    fn state(&mut self) -> Result<saved::Processor, String> {
        self.refuse()?;
        let mut sregs = self.sregs();
        let mut debug_regs = self.debug()?;
        let mut events = self.events(&mut sregs, &mut debug_regs);
        self.local(&mut sregs, &mut events)?;
        if events.interrupt.injected != 0 {
            sregs.interrupt_bitmap[usize::from(events.interrupt.nr) / 64] = 1 << (events.interrupt.nr % 64);
        }
        let mut mp_state = self.vcpu.get(VCPU_MP_STATE) as u32;
        let mut regs = self.regs();
        if mp_state == kvm::KVM_MP_STATE_HALTED && self.vcpu.get(VCPU_PV_UNHALTED) != 0 {
            mp_state = kvm::KVM_MP_STATE_RUNNABLE;
        }
        if mp_state == kvm::KVM_MP_STATE_INIT_RECEIVED && self.lapic.get(LAPIC_EVENTS) & START_WAITS != 0 {
            // As KVM starts it at its next run (kvm_vcpu_deliver_sipi_vector).
            let vector = self.lapic.get(LAPIC_SIPI_VECTOR) as u16;
            sregs.cs.selector = vector << 8;
            sregs.cs.base = u64::from(vector) << 12;
            regs.rip = 0;
            mp_state = kvm::KVM_MP_STATE_RUNNABLE;
            self.notes.push(format!("it was told to start at {:#x}", sregs.cs.base));
        }
        let mut xcrs = kvm::kvm_xcrs { nr_xcrs: 1, ..Default::default() };
        xcrs.xcrs[0].value = self.vcpu.get(VCPU_XCR0);
        let vectors = xsave::area(self)?;
        let deadline = self.deadline();
        let msrs = msrs::all(self, &vectors.supervisor, deadline)?;
        if let Some(vmx) = &self.vmx {
            if vmx.shadow_stacks(sregs.cr4, vectors.supervisor.user_cet) {
                return Err(SHADOW_STACKS.into());
            }
            vmx.all_read()?;
        }
        Ok(saved::Processor {
            cpuid: self.cpuid.iter().map(bytes).collect(),
            mp_state: bytes(&kvm::kvm_mp_state { mp_state }),
            regs: bytes(&regs),
            sregs: bytes(&sregs),
            xsave: vectors.area,
            xcrs: bytes(&xcrs),
            debug_regs: bytes(&debug_regs),
            lapic: self.apic.clone(),
            msrs,
            events: bytes(&events),
            tsc_khz: self.vcpu.get(VCPU_TSC_KHZ) as u32,
            registers: Vec::new(),
        })
    }

    pub fn note(&mut self, note: String) {
        self.notes.push(note);
    }

    /// The registers of this processor of the server were the guest's when it stopped.
    pub fn live(&self) -> bool {
        matches!(self.phase, Phase::Entering | Phase::Inside)
    }

    fn silent() -> String {
        "the server's processor that held its registers did not write them down".into()
    }

    /// The guest's PKRU: only while the guest may use it is it anywhere but in KVM's field.
    pub fn pkru(&self) -> Result<u32, String> {
        let used = self.vcpu.get(VCPU_XCR0) >> 9 & 1 != 0 || self.vcpu.get(VCPU_CR4) >> 22 & 1 != 0;
        let kept = self.vcpu.get(VCPU_PKRU) as u32;
        match self.phase {
            Phase::Entering | Phase::Inside if used => {
                let host = self.host.as_ref().ok_or_else(Self::silent)?;
                Ok(if host.flags & record::HAS_PKRU != 0 { host.pkru } else { kept })
            }
            Phase::Leaving if used && self.entry.pkru_in == self.entry.entries => Ok(self.entry.pkru),
            _ => Ok(kept),
        }
    }

    fn intercepts(&self, what: Name) -> bool {
        let bit = self.record.names.value(what) as usize;
        word(self.vmcb.part(VMCB_INTERCEPTS), bit / 32 * 4) >> (bit % 32) & 1 != 0
    }

    /// KVM has stored them before anything can stop its processor after an exit.
    fn regs(&self) -> kvm::kvm_regs {
        let kept = |name| self.vcpu.long(VCPU_REGS, self.record.names.value(name) as usize);
        let reg = |name| match &self.vmx {
            Some(vmx) => vmx.register(&self.vcpu, name).unwrap_or_else(|| kept(name)),
            None => kept(name),
        };
        let mut rflags = match &self.vmx {
            Some(vmx) => vmx.get(field::RFLAGS),
            None => self.vmcb.get(VMCB_RFLAGS),
        };
        if self.vmx.is_none() && self.svm.get(SVM_STEPPING) != 0 {
            // KVM steps over an instruction of the guest by itself: what it needs for that is not the guest's.
            const STEP: u64 = 1 << 8 | 1 << 16;
            rflags &= !STEP | self.svm.get(SVM_STEPPING_FLAGS);
        }
        kvm::kvm_regs {
            rax: reg(RAX),
            rbx: reg(RBX),
            rcx: reg(RCX),
            rdx: reg(RDX),
            rsi: reg(RSI),
            rdi: reg(RDI),
            rsp: reg(RSP),
            rbp: reg(RBP),
            r8: reg(R8),
            r9: reg(R9),
            r10: reg(R10),
            r11: reg(R11),
            r12: reg(R12),
            r13: reg(R13),
            r14: reg(R14),
            r15: reg(R15),
            rip: reg(RIP),
            rflags,
        }
    }

    /// As svm_get_segment puts them.
    fn segment(&self, name: Name) -> kvm::kvm_segment {
        let segment = self.vmcb.inner(name);
        let bits = segment.get(SEGMENT_ATTRIBUTES);
        let bit = |at: u32, mask: u64| (bits >> at & mask) as u8;
        let limit = segment.get(SEGMENT_LIMIT) as u32;
        let mut out = kvm::kvm_segment {
            base: segment.get(SEGMENT_BASE),
            limit,
            selector: segment.get(SEGMENT_SELECTOR) as u16,
            type_: bit(0, 15),
            s: bit(4, 1),
            dpl: bit(5, 3),
            present: bit(7, 1),
            avl: bit(8, 1),
            l: bit(9, 1),
            db: bit(10, 1),
            g: u8::from(limit > 0xf_ffff),
            unusable: bit(7, 1) ^ 1,
            padding: 0,
        };
        match name {
            VMCB_TR => out.type_ |= 2,
            VMCB_DS | VMCB_ES | VMCB_FS | VMCB_GS if out.unusable == 0 => out.type_ |= 1,
            VMCB_SS => {
                if out.unusable != 0 {
                    out.db = 0;
                }
                out.dpl = self.vmcb.get(VMCB_CPL) as u8;
            }
            _ => {}
        }
        out
    }

    fn sregs(&self) -> kvm::kvm_sregs {
        if let Some(vmx) = &self.vmx {
            return kvm::kvm_sregs {
                efer: self.vcpu.get(VCPU_EFER),
                apic_base: self.vcpu.get(VCPU_APIC_BASE),
                ..vmx.sregs(&self.vcpu)
            };
        }
        let table = |name| {
            let table = self.vmcb.inner(name);
            kvm::kvm_dtable {
                base: table.get(SEGMENT_BASE),
                limit: table.get(SEGMENT_LIMIT) as u16,
                ..Default::default()
            }
        };
        let newer = self.vcpu.get(VCPU_REGS_DIRTY) >> self.record.names.value(REGS_CR3) & 1 != 0;
        let own_cr0 = self.intercepts(INTERCEPT_CR0_WRITE);
        kvm::kvm_sregs {
            cs: self.segment(VMCB_CS),
            ds: self.segment(VMCB_DS),
            es: self.segment(VMCB_ES),
            fs: self.segment(VMCB_FS),
            gs: self.segment(VMCB_GS),
            ss: self.segment(VMCB_SS),
            tr: self.segment(VMCB_TR),
            ldt: self.segment(VMCB_LDTR),
            gdt: table(VMCB_GDTR),
            idt: table(VMCB_IDTR),
            cr0: if own_cr0 { self.vcpu.get(VCPU_CR0) } else { self.vmcb.get(VMCB_CR0) },
            cr2: self.vcpu.get(VCPU_CR2),
            cr3: if newer { self.vcpu.get(VCPU_CR3) } else { self.vmcb.get(VMCB_CR3) },
            cr4: self.vcpu.get(VCPU_CR4),
            efer: self.vcpu.get(VCPU_EFER),
            apic_base: self.vcpu.get(VCPU_APIC_BASE),
            ..Default::default()
        }
    }

    fn debug(&mut self) -> Result<kvm::kvm_debugregs, String> {
        let kept = self.vcpu.part(VCPU_DB);
        let mut out = kvm::kvm_debugregs {
            db: std::array::from_fn(|at| long(kept, 8 * at)),
            dr6: self.vcpu.get(VCPU_DR6),
            dr7: self.vcpu.get(VCPU_DR7),
            ..Default::default()
        };
        // The guest reads and writes them itself, until KVM has taken them back.
        let its_own = self.vcpu.get(VCPU_DEBUG) & u64::from(self.record.names.value(DEBUG_WONT_EXIT)) != 0;
        if !its_own || self.phase == Phase::Away {
            return Ok(out);
        }
        out.db = match self.phase {
            Phase::Leaving if self.entry.debug_in == self.entry.entries => self.entry.debug,
            Phase::Leaving => return Err("its debug registers were not noted as it left".into()),
            _ => self.host.as_ref().ok_or_else(Self::silent)?.debug,
        };
        // On the first way in KVM has them in its fields. When it goes back in at once they stay in the control block.
        if self.phase != Phase::Entering || self.vcpu.get(VCPU_LEFT) == self.entry.left {
            (out.dr6, out.dr7) = match &self.vmx {
                Some(vmx) => {
                    let left = (self.phase == Phase::Leaving).then_some(self.entry.entries);
                    (vmx.dr6(left)?, vmx.get(field::DR7))
                }
                None => (self.vmcb.get(VMCB_DR6), self.vmcb.get(VMCB_DR7)),
            };
        }
        self.notes.push("the guest had the debug registers for itself".into());
        Ok(out)
    }

    /// An event as the control block has it, both on the way in (EVENTINJ) and when it could not be delivered.
    fn event(&self, out: &mut kvm::kvm_vcpu_events, event: u32, error: u32) {
        let vector = event as u8;
        match event >> 8 & 7 {
            0 => {
                out.interrupt.injected = 1;
                out.interrupt.nr = vector;
            }
            2 => out.nmi.injected = 1,
            // Those that an instruction of the guest asked for come again when it runs again.
            3 if vector != 3 && vector != 4 => {
                out.exception.injected = 1;
                out.exception.nr = vector;
                out.exception.has_error_code = u8::from(event & EVENT_HAS_ERROR != 0);
                out.exception.error_code = if event & EVENT_HAS_ERROR != 0 { error } else { 0 };
            }
            _ => {}
        }
    }

    fn events(&mut self, sregs: &mut kvm::kvm_sregs, debug_regs: &mut kvm::kvm_debugregs) -> kvm::kvm_vcpu_events {
        let mut out = kvm::kvm_vcpu_events {
            flags: kvm::KVM_VCPUEVENT_VALID_NMI_PENDING
                | kvm::KVM_VCPUEVENT_VALID_SHADOW
                | kvm::KVM_VCPUEVENT_VALID_SMM,
            ..Default::default()
        };
        let payloads = self.machine.kvm.get(KVM_EXCEPTION_PAYLOAD) != 0;
        if payloads {
            out.flags |= kvm::KVM_VCPUEVENT_VALID_PAYLOAD;
        }
        if self.machine.kvm.get(KVM_TRIPLE_FAULT) != 0 {
            out.flags |= kvm::KVM_VCPUEVENT_VALID_TRIPLE_FAULT;
        }
        // KVM says these even when none is on its way; then they mean nothing.
        out.interrupt.nr = self.vcpu.get(VCPU_INTERRUPT_VECTOR) as u8;
        out.exception.nr = self.vcpu.get(VCPU_EXCEPTION_VECTOR) as u8;
        out.exception.has_error_code = u8::from(self.vcpu.get(VCPU_EXCEPTION_HAS_ERROR) != 0);
        out.exception.error_code = self.vcpu.get(VCPU_EXCEPTION_ERROR) as u32;
        let (left_over, left_over_error, back, mut trap) = match &self.vmx {
            Some(vmx) => {
                let (left_over, error) = vmx.event(false);
                (left_over, error, vmx.event(true), vmx.trap())
            }
            None => {
                let (left_over, error) =
                    (self.vmcb.get(VMCB_LEFT_OVER) as u32, self.vmcb.get(VMCB_LEFT_OVER_ERROR) as u32);
                let handed = self.vmcb.get(VMCB_HANDED) as u32 & EVENT_IS != 0;
                let trap = self.vmcb.get(VMCB_EXIT) as u32 == EXIT_DEBUG && self.entry.stepping == 0;
                let payload = trap.then(|| u64::from(self.vmcb.get(VMCB_DR6) as u32 ^ DR6_QUIET as u32));
                (left_over, error, if handed { (0, 0) } else { (left_over, error) }, payload)
            }
        };
        // Once a thread has left KVM_RUN all is in KVM's fields, and the monitor may have changed them.
        trap = trap.filter(|_| self.at_work());
        let mut exception = None;
        if matches!(self.phase, Phase::Inside | Phase::Leaving) {
            // KVM's fields still say what was on its way before the guest ran.
            if left_over & EVENT_IS != 0 {
                self.event(&mut out, left_over, left_over_error);
                trap = None;
            }
        } else {
            let is = |name| self.vcpu.get(name) != 0;
            if is(VCPU_INTERRUPT_INJECTED) && !is(VCPU_INTERRUPT_SOFT) {
                out.interrupt.injected = 1;
            }
            out.nmi.injected = u8::from(is(VCPU_NMI_INJECTED));
            if is(VCPU_EXCEPTION_INJECTED) || is(VCPU_EXCEPTION_PENDING) {
                trap = None;
                exception = Some(Exception {
                    injected: is(VCPU_EXCEPTION_INJECTED),
                    pending: is(VCPU_EXCEPTION_PENDING),
                    vector: self.vcpu.get(VCPU_EXCEPTION_VECTOR) as u8,
                    error: is(VCPU_EXCEPTION_HAS_ERROR).then(|| self.vcpu.get(VCPU_EXCEPTION_ERROR) as u32),
                    payload: is(VCPU_EXCEPTION_HAS_PAYLOAD).then(|| self.vcpu.get(VCPU_EXCEPTION_PAYLOAD)),
                });
            }
            // KVM was taking back what it had handed over: from there it goes to its fields, which are empty meanwhile.
            if self.at_work() && self.entry.back_in == self.entry.entries && back.0 & EVENT_IS != 0 {
                let (event, error) = back;
                let before = (out.interrupt.injected, out.nmi.injected, exception.is_some());
                let mut back = kvm::kvm_vcpu_events::default();
                self.event(&mut back, event, error);
                trap = None;
                if back.exception.injected != 0 && !before.2 {
                    out.exception = back.exception;
                }
                if back.interrupt.injected != 0 && before.0 == 0 {
                    out.interrupt = back.interrupt;
                }
                out.nmi.injected |= back.nmi.injected;
                if before
                    != (out.interrupt.injected, out.nmi.injected, exception.is_some() || out.exception.injected != 0)
                {
                    self.notes.push("KVM was taking an event back".into());
                }
            }
        }
        if let Some(payload) = trap {
            // It comes after its instruction, so it does not come again. KVM writes it down only as it handles the exit.
            exception =
                Some(Exception { injected: false, pending: true, vector: 1, error: None, payload: Some(payload) });
            self.notes.push(format!("a debug trap was not written down yet ({payload:#x})"));
        }
        if let Some(exception) = exception {
            exception.put(&mut out, payloads, sregs, debug_regs);
        }
        self.nmis(&mut out);
        let flags = self.vcpu.get(VCPU_HFLAGS);
        out.smi.smm = u8::from(flags & IN_SMM != 0);
        out.smi.smm_inside_nmi = u8::from(flags & IN_SMM_IN_NMI != 0);
        out.smi.pending = self.vcpu.get(VCPU_SMI_PENDING) as u8;
        out.smi.latched_init = u8::from(self.lapic.get(LAPIC_EVENTS) & INIT_WAITS != 0);
        if let Some(vmx) = &self.vmx {
            out.interrupt.shadow = vmx.shadow();
        } else if self.vmcb.get(VMCB_INT_STATE) & 1 != 0 {
            out.interrupt.shadow = (kvm::KVM_X86_SHADOW_INT_STI | kvm::KVM_X86_SHADOW_INT_MOV_SS) as u8;
        }
        out
    }

    fn nmis(&mut self, out: &mut kvm::kvm_vcpu_events) {
        let control = if self.vmx.is_some() { 0 } else { self.vmcb.get(VMCB_INT_CTL) };
        // Newer processors keep the one that waits and the mask themselves.
        let itself = control >> 26 & 1 != 0;
        let waits = self.vcpu.get(VCPU_NMIS_PENDING) + self.vcpu.get(VCPU_NMIS_QUEUED);
        let noted = self.at_work()
            && self.entry.nmis_in == self.entry.entries
            && matches!(self.phase, Phase::Away | Phase::Entering);
        if noted && waits + u64::from(out.nmi.injected) < u64::from(self.entry.nmis) {
            out.nmi.injected = 1;
            self.notes.push("an NMI was between waiting and on its way".into());
        }
        out.nmi.masked = match &self.vmx {
            Some(vmx) => vmx.nmi_masked(self.at_work(), matches!(self.phase, Phase::Inside | Phase::Leaving)).into(),
            None if itself => (control >> 12 & 1) as u8,
            None => self.svm.get(SVM_NMI_MASKED) as u8,
        };
        let waits = waits + if itself { control >> 11 & 1 } else { 0 };
        let most = if out.nmi.masked != 0 || out.nmi.injected != 0 { 1 } else { 2 };
        out.nmi.pending = waits.min(most) as u8;
    }

    /// Whether its thread was in a KVM_RUN. What was noted there says nothing any more once the thread is out of it:
    /// everything is in KVM's fields then, and an order may have changed them since.
    pub fn at_work(&self) -> bool {
        self.fpstate.get(FPSTATE_IN_USE) != 0
    }

    fn register(&self, at: usize) -> u32 {
        word(&self.apic, at)
    }

    fn set_register(&mut self, at: usize, value: u32) {
        self.apic[at..at + 4].copy_from_slice(&value.to_le_bytes());
    }

    fn vector(&self, noted: u32) -> Result<u32, String> {
        if noted < 256 { Ok(noted) } else { Err(format!("there is no interrupt {noted}")) }
    }

    fn highest(&self, row: usize) -> Option<u32> {
        (0..8).rev().find_map(|at| {
            let bits = self.register(row + 16 * at);
            (bits != 0).then(|| at as u32 * 32 + bits.ilog2())
        })
    }

    fn deadline(&self) -> u64 {
        if self.register(apic::TIMER) >> 17 & 3 == 2 { self.lapic.get(LAPIC_DEADLINE) } else { 0 }
    }

    /// The local interrupt controller, and an interrupt that was between it and the processor.
    fn local(&mut self, sregs: &mut kvm::kvm_sregs, events: &mut kvm::kvm_vcpu_events) -> Result<(), String> {
        // An Intel processor changes it in the controller's own page.
        if self.vmx.is_none()
            && matches!(self.phase, Phase::Inside | Phase::Leaving)
            && !self.intercepts(INTERCEPT_CR8_WRITE)
        {
            // The guest changes its priority in the control block, which has only the upper half of it.
            let (priority, newer) = (self.register(apic::PRIORITY), self.vmcb.get(VMCB_INT_CTL) as u32 & 15);
            if priority >> 4 & 15 != newer {
                self.set_register(apic::PRIORITY, priority & !0xff | newer << 4);
            }
        }
        sregs.cr8 = u64::from(self.register(apic::PRIORITY) >> 4 & 15);
        self.taken(events)?;
        self.ended()?;
        self.timer();
        if sregs.apic_base & 1 << 10 != 0 {
            // KVM shows both where the older form of the controller has them.
            if self.machine.kvm.get(KVM_X2APIC_FORMAT) == 0 {
                let number = self.register(apic::ID);
                self.set_register(apic::ID, number << 24);
            }
            // On AMD each half lies there already.
            if self.vmx.is_some() {
                let to = self.register(apic::COMMAND + 4);
                self.set_register(apic::TO, to);
            }
        }
        Ok(())
    }

    /// KVM takes an interrupt from waiting to in service, and only then writes down that it goes to the guest.
    fn taken(&mut self, events: &mut kvm::kvm_vcpu_events) -> Result<(), String> {
        if self.phase != Phase::Away || !self.at_work() || self.entry.taken_in != self.entry.entries {
            return Ok(());
        }
        let vector = self.vector(self.entry.taken)?;
        let (service, bit) = apic::bit(apic::SERVICE, vector);
        let (waiting, _) = apic::bit(apic::WAITING, vector);
        let in_service = self.register(service) & bit != 0;
        if !in_service && self.register(waiting) & bit != 0 {
            return Ok(());
        }
        if !in_service || events.interrupt.injected == 0 || u32::from(events.interrupt.nr) != vector {
            self.notes.push(format!("interrupt {vector} was between waiting and on its way"));
        }
        self.set_register(service, self.register(service) | bit);
        events.interrupt.injected = 1;
        events.interrupt.nr = vector as u8;
        Ok(())
    }

    /// The guest may end an interrupt in its own memory: it clears a byte in which KVM had offered it that. KVM looks
    /// there after most exits, and clears the byte itself before it forgets the offer. Its look is noted, and that note
    /// says more than the byte does. KVM sets the byte before it remembers the offer, so without a look a cleared one is
    /// the guest's doing, also when KVM is on its way back in from an exit that it handled at once.
    fn ended(&mut self) -> Result<(), String> {
        let offered = self.vcpu.get(VCPU_ATTENTION) & OFFERED != 0;
        let now = |note| self.at_work() && note == self.entry.entries;
        let looked = now(self.entry.ended_in);
        if looked && self.entry.ended == record::NOT_KNOWN
            || !looked && offered && self.entry.offer == record::OFFER_LOST
        {
            return Err("whether it had ended an interrupt could not be read".into());
        }
        let vector = if looked {
            // It may have come again since.
            let again = now(self.entry.taken_in) && self.entry.taken == self.entry.ended;
            (self.entry.ended != record::NOBODY && !again).then_some(self.entry.ended)
        } else if offered && self.entry.offer == record::OFFER_TAKEN {
            self.highest(apic::SERVICE)
        } else {
            None
        };
        let Some(vector) = vector else { return Ok(()) };
        let vector = self.vector(vector)?;
        let (service, bit) = apic::bit(apic::SERVICE, vector);
        let had = self.register(service);
        if had & bit != 0 {
            self.set_register(service, had & !bit);
            self.notes.push(format!("the guest had ended interrupt {vector}"));
        }
        Ok(())
    }

    fn timer(&mut self) {
        let table = self.register(apic::TIMER);
        let by_deadline = table >> 17 & 3 == 2;
        let (period, target) = (self.lapic.get(LAPIC_PERIOD), self.lapic.get(LAPIC_TARGET));
        let tick = self.machine.kvm.get(KVM_BUS_NS).saturating_mul(self.lapic.get(LAPIC_DIVIDE));
        let now = self.record.head.monotonic;
        let runs = !by_deadline && self.register(apic::COUNT) != 0 && period != 0 && tick != 0 && target > now;
        let left = if runs { (target - now) % period / tick } else { 0 };
        self.set_register(apic::LEFT, left as u32);
        // It has fired, and KVM had not made an interrupt of it. One with a deadline fires again by itself.
        let (vector, masked) = (table & 0xff, table >> 16 & 1 != 0);
        if self.lapic.get(LAPIC_FIRED) != 0 && !by_deadline && !masked && vector > 15 {
            let (waiting, bit) = apic::bit(apic::WAITING, vector);
            self.set_register(waiting, self.register(waiting) | bit);
            self.notes.push(format!("its timer had fired (interrupt {vector})"));
        }
    }

    fn exit(&self) -> Exit {
        const MARK: u32 = 0xffff_0000;
        let reason = word(self.run, offset_of!(kvm::kvm_run, exit_reason));
        let what = &self.run[offset_of!(kvm::kvm_run, __bindgen_anon_1)..];
        let mut out = Exit {
            processor: self.entry.id,
            reason,
            open: self.vcpu.get(VCPU_PORT_COUNT) != 0 || self.vcpu.get(VCPU_MMIO_NEEDED) != 0,
            instruction: self.regs().rip,
            inside: self.at_work(),
            ..Default::default()
        };
        match reason & !MARK {
            kvm::KVM_EXIT_IO => {
                out.port = true;
                out.write = u32::from(what[0]) == kvm::KVM_EXIT_IO_OUT;
                out.size = what[1].into();
                out.place = word(what, 0).wrapping_shr(16).into();
                out.count = word(what, 4);
                let length = (out.size as usize).saturating_mul(out.count as usize);
                if out.write {
                    out.data = self.port.get(..length).unwrap_or_default().to_vec();
                }
            }
            kvm::KVM_EXIT_MMIO => {
                out.place = long(what, 0);
                out.size = word(what, 16);
                out.write = what[20] != 0;
                out.count = 1;
                out.part = self.vcpu.get(VCPU_MMIO_PART) as u32;
                out.parts = self.vcpu.get(VCPU_MMIO_PARTS) as u32;
                if out.write {
                    out.data = what[8..8 + (out.size as usize).min(8)].to_vec();
                }
            }
            _ => {}
        }
        out
    }

    /// The guest's time counter at the stop.
    pub fn counter(&self) -> u64 {
        let ratio = self.vcpu.get(VCPU_TSC_RATIO);
        let point = if self.vmx.is_some() { 48 } else { 32 };
        let count = ((u128::from(self.record.head.counter) * u128::from(ratio)) >> point) as u64;
        count.wrapping_add(self.vcpu.get(VCPU_TSC_OFFSET))
    }

    /// How long its thread had run, in ns.
    pub fn runtime(&self) -> u64 {
        self.entry.runtime
    }
}

/// An exception as KVM keeps it.
struct Exception {
    injected: bool,
    pending: bool,
    vector: u8,
    error: Option<u32>,
    payload: Option<u64>,
}

impl Exception {
    /// As KVM_GET_VCPU_EVENTS shows it.
    fn put(
        mut self,
        out: &mut kvm::kvm_vcpu_events,
        payloads: bool,
        sregs: &mut kvm::kvm_sregs,
        debug_regs: &mut kvm::kvm_debugregs,
    ) {
        if self.pending && !payloads {
            match (self.vector, self.payload.take()) {
                (14, Some(address)) => sregs.cr2 = address,
                (1, Some(payload)) => {
                    // As kvm_deliver_exception_payload puts it: the quiet bits are 1 unless the payload has them.
                    let dr6 = (debug_regs.dr6 & !DR6_POINTS | DR6_QUIET | payload) ^ (payload & DR6_QUIET);
                    debug_regs.dr6 = dr6 & !(1 << 12);
                }
                _ => {}
            }
        }
        let soft = self.vector == 3 || self.vector == 4;
        (self.injected, self.pending) = (self.injected && !soft, self.pending && !soft);
        out.exception.injected = u8::from(self.injected || self.pending && !payloads);
        out.exception.pending = u8::from(self.pending && payloads);
        out.exception.nr = self.vector;
        out.exception.has_error_code = u8::from(self.error.is_some());
        out.exception.error_code = self.error.unwrap_or(0);
        out.exception_has_payload = u8::from(self.payload.is_some());
        out.exception_payload = self.payload.unwrap_or(0);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::names::{ALL, Name, Places, tests::made_up_for};
    use crate::vmx::{self, Noted, Value};
    use record::{Head, NOBODY, NOT_RUN, OFFER_TAKEN};
    use zerocopy::{FromBytes, FromZeros};

    const STANDS: u32 = 1;
    const TIMER: u32 = 236;
    const SIZE: usize = 8192;

    /// A record with one machine of one processor, whose thread is in KVM_RUN. Everything else in it is 0.
    struct Made {
        raw: Vec<u8>,
        names: Places,
        machine: [usize; 3],
        processor: [usize; 9],
    }

    impl Made {
        fn new() -> Self {
            Self::with(|_| {})
        }

        /// With some of the places changed.
        fn with(change: impl FnOnce(&mut Places)) -> Self {
            Self::of(Maker::Amd, change)
        }

        /// On an Intel processor, of whose control structure every field was read, and is 0.
        fn intel() -> Self {
            let mut made = Self::of(Maker::Intel, |_| {});
            let noted = Noted {
                read: 1,
                count: vmx::tests::ALL_FIELDS.len() as u32,
                noted: 1,
                fields: std::array::from_fn(|at| match vmx::tests::ALL_FIELDS.get(at) {
                    Some(field) => Value { field: *field, wrong: 0, value: 0 },
                    None => Value { field: 0, wrong: 0, value: 0 },
                }),
                ..Noted::new_zeroed()
            };
            let at = made.processor[record::VMCB];
            made.raw[at..at + size_of::<Noted>()].copy_from_slice(noted.as_bytes());
            made
        }

        fn field(&mut self, field: u32, value: u32) {
            let at = vmx::tests::ALL_FIELDS.iter().position(|known| *known == field).expect("a known field");
            let place = offset_of!(Noted, fields) + at * size_of::<Value>() + offset_of!(Value, value);
            self.word(self.processor[record::VMCB] + place, value);
        }

        fn noted(&mut self, member: usize, value: u32) {
            self.word(self.processor[record::VMCB] + member, value);
        }

        fn of(maker: Maker, change: impl FnOnce(&mut Places)) -> Self {
            let mut names = made_up_for(maker);
            // Two structs of the kernel lie in others, or end in what is copied behind them.
            let (own, own_vcpu) = match maker {
                Maker::Amd => (SVM, SVM_VCPU),
                Maker::Intel => (VMX, VMX_VCPU),
            };
            let (inner, outer) = (names.at(VCPU).size, names.at(own).size);
            names.put(own_vcpu, outer, inner);
            let end = names.at(FPSTATE).size;
            names.put(FPSTATE_REGS, end, 1024);
            names.put(FPSTATE_LOADED, end + xsave::PACKED_AS as u32, 8);
            let segment =
                [(SEGMENT_SELECTOR, 0, 2), (SEGMENT_ATTRIBUTES, 2, 2), (SEGMENT_LIMIT, 4, 4), (SEGMENT_BASE, 8, 8)];
            for (name, at, size) in segment.into_iter().filter(|_| maker == Maker::Amd) {
                names.put(name, at, size);
            }
            change(&mut names);
            let text = names.text();
            let machine = [KVM, IOAPIC, PIC].map(|name| names.at(name).size as usize);
            let [svm, vmcb, lapic, fpstate] = [own, VMCB, LAPIC, FPSTATE].map(|name| names.at(name).size as usize);
            let vmcb = if maker == Maker::Intel { size_of::<Noted>() } else { vmcb };
            let processor = [svm, vmcb, lapic, 1024, fpstate, 0, 4096, 8, 0];
            let from = |first: usize, sizes: &[usize]| {
                let mut at = first;
                let starts: Vec<usize> = sizes
                    .iter()
                    .map(|size| {
                        let start = at;
                        at += size.next_multiple_of(64);
                        start
                    })
                    .collect();
                (starts, at)
            };
            let ((machine_at, machine_end), (processor_at, processor_end)) =
                (from(64, &machine), from(256, &processor));
            let first = SIZE + text.len().next_multiple_of(64);
            let mut made = Self {
                raw: vec![0; first + machine_end + processor_end],
                names,
                machine: std::array::from_fn(|piece| first + machine_at[piece]),
                processor: std::array::from_fn(|piece| first + machine_end + processor_at[piece]),
            };
            made.raw[..8].copy_from_slice(b"VXCRASH1");
            made.raw[SIZE..SIZE + text.len()].copy_from_slice(text.as_bytes());
            for (at, value) in [
                (offset_of!(Head, version), record::VERSION),
                (offset_of!(Head, state), record::LOOK),
                (offset_of!(Head, names), SIZE as u32),
                (offset_of!(Head, names_size), text.len() as u32),
                (offset_of!(Head, machines), first as u32),
                (offset_of!(Head, machines_count), 1),
                (offset_of!(Head, machine_size), machine_end as u32),
                (offset_of!(Head, processors), (first + machine_end) as u32),
                (offset_of!(Head, processors_count), 1),
                (offset_of!(Head, processor_size), processor_end as u32),
            ] {
                made.word(at, value);
            }
            for (at, piece) in machine_at.iter().chain([&machine_end]).enumerate() {
                made.word(offset_of!(Head, machine_at) + 4 * at, *piece as u32);
            }
            for (at, piece) in processor_at.iter().chain([&processor_end]).enumerate() {
                made.word(offset_of!(Head, processor_at) + 4 * at, *piece as u32);
            }
            made.word(first + offset_of!(record::Machine, used), 1);
            for (piece, size) in machine.iter().enumerate() {
                made.word(first + offset_of!(record::Machine, size) + 4 * piece, *size as u32);
            }
            for (at, value) in [
                (offset_of!(record::Processor, used), 1),
                (offset_of!(record::Processor, whole), 1),
                (offset_of!(record::Processor, entries), 5),
                (offset_of!(record::Processor, ended), NOBODY),
                (offset_of!(record::Processor, left), u32::MAX),
            ] {
                made.entry(at, value);
            }
            for (piece, size) in processor.iter().enumerate() {
                made.entry(offset_of!(record::Processor, size) + 4 * piece, *size as u32);
            }
            made.set(record::FPSTATE, FPSTATE_IN_USE, 1);
            made.shared(KVM_PROCESSORS, 1);
            // What virtax's guests may use: x87, SSE, AVX.
            made.set(record::SVM, VCPU_XCR0_ALLOWED, 7);
            made.set(record::FPSTATE, FPSTATE_USER_PARTS, 7);
            made.word(offset_of!(Head, parts), 0x207);
            made.word(offset_of!(Head, khz), 2_000_000);
            made
        }

        /// A member of what the machine's processors share.
        fn shared(&mut self, name: Name, value: u32) {
            self.word(self.machine[record::KVM] + self.names.at(name).at as usize, value);
        }

        fn whole(&self) -> Result<Machine, String> {
            machine(&Record::any(&self.raw)?, 0).map_err(|why| why.to_string())
        }

        fn word(&mut self, at: usize, value: u32) {
            self.raw[at..at + 4].copy_from_slice(&value.to_le_bytes());
        }

        /// What the notes say about the processor.
        fn entry(&mut self, member: usize, value: u32) {
            let table = word(&self.raw, offset_of!(Head, processors)) as usize;
            self.word(table + member, value);
        }

        /// A member of one of the kernel's structs that belong to the processor.
        fn set(&mut self, piece: usize, name: Name, value: u32) {
            let own_vcpu = if self.names.build.maker == Maker::Intel { VMX_VCPU } else { SVM_VCPU };
            let inner = if ALL[name.index()].0.starts_with("kvm_vcpu.") { self.names.at(own_vcpu).at } else { 0 };
            self.word(self.processor[piece] + (inner + self.names.at(name).at) as usize, value);
        }

        fn in_service(&mut self, vector: u32) {
            let (at, bit) = apic::bit(apic::SERVICE, vector);
            self.word(self.processor[record::APIC] + at, bit);
        }

        /// What a restore gets: the registers, those of the system, the debug registers and what was on its way.
        fn restored(&self) -> (kvm::kvm_regs, kvm::kvm_sregs, kvm::kvm_debugregs, kvm::kvm_vcpu_events) {
            let whole = self.whole().expect("it can be told");
            let processor = &whole.state.processors[0];
            fn read<T: zerocopy::FromBytes>(bytes: &[u8]) -> T {
                T::read_from_bytes(bytes).expect("a whole struct")
            }
            (read(&processor.regs), read(&processor.sregs), read(&processor.debug_regs), read(&processor.events))
        }

        /// How far KVM and the guest had come.
        fn phase(&self) -> Phase {
            let record = Record::any(&self.raw).expect("a whole record");
            let (at, entry) = record.machines().next().expect("its machine");
            let piece = |piece, name| record.of_machine(at, &entry, piece, name).expect("a whole piece");
            let machine = Shared {
                kvm: piece(record::KVM, KVM),
                ioapic: piece(record::IOAPIC, IOAPIC),
                pic: piece(record::PIC, PIC),
                clock: 0,
            };
            let (at, entry) = record.processors(at).next().expect("its processor");
            Processor::find(&record, &machine, at, entry).expect("a whole processor").phase
        }

        /// Which interrupts are in service after the comeback, and what is on its way.
        fn local(&self) -> Result<(Vec<u32>, kvm::kvm_vcpu_events), String> {
            let record = Record::any(&self.raw).expect("a whole record");
            let (at, entry) = record.machines().next().expect("its machine");
            let piece = |piece, name| record.of_machine(at, &entry, piece, name).expect("a whole piece");
            let machine = Shared {
                kvm: piece(record::KVM, KVM),
                ioapic: piece(record::IOAPIC, IOAPIC),
                pic: piece(record::PIC, PIC),
                clock: 0,
            };
            let (at, entry) = record.processors(at).next().expect("its processor");
            let mut processor = Processor::find(&record, &machine, at, entry).expect("a whole processor");
            let (mut sregs, mut events) = Default::default();
            processor.local(&mut sregs, &mut events)?;
            let service = (0..256).filter(|vector| {
                let (at, bit) = apic::bit(apic::SERVICE, *vector);
                processor.register(at) & bit != 0
            });
            Ok((service.collect(), events))
        }

        fn service(&self) -> Vec<u32> {
            self.local().expect("it can be told").0
        }

        /// KVM offered the guest to end its interrupt in memory, and this is how that stood at the stop.
        fn offered(offer: u32, inside: bool, not_run: bool) -> Self {
            let mut made = Self::new();
            made.in_service(TIMER);
            made.set(record::SVM, VCPU_ATTENTION, OFFERED as u32);
            made.entry(offset_of!(record::Processor, offer), offer);
            made.entry(offset_of!(record::Processor, inside), inside.into());
            made.set(record::VMCB, VMCB_EXIT, if not_run { NOT_RUN } else { 0x61 });
            made
        }
    }

    #[test]
    fn an_interrupt_that_the_guest_ended_is_not_in_service() {
        assert_eq!(Made::offered(STANDS, true, false).service(), [TIMER]);
        assert_eq!(Made::offered(OFFER_TAKEN, true, false).service(), []);
        // KVM handled its last exit at once and was on the way back in, without a look at what the guest had ended.
        assert_eq!(Made::offered(OFFER_TAKEN, true, true).service(), []);
    }

    #[test]
    fn what_kvm_takes_back_was_not_ended_by_the_guest() {
        // KVM looks first and notes that nothing was ended. Then it clears the byte, and then its own mark.
        let mut made = Made::offered(OFFER_TAKEN, false, false);
        made.entry(offset_of!(record::Processor, ended_in), 5);
        assert_eq!(made.service(), [TIMER]);
        made.entry(offset_of!(record::Processor, ended), TIMER);
        assert_eq!(made.service(), []);
        made.entry(offset_of!(record::Processor, ended), record::NOT_KNOWN);
        assert!(made.local().is_err_and(|why| why.contains("could not be read")));
        // The note is of an earlier entry.
        made.entry(offset_of!(record::Processor, ended_in), 4);
        made.entry(offset_of!(record::Processor, ended), NOBODY);
        assert_eq!(made.service(), []);
    }

    #[test]
    fn one_that_comes_again_after_its_end_stays() {
        let mut made = Made::offered(STANDS, false, false);
        made.set(record::SVM, VCPU_ATTENTION, 0);
        for (member, value) in [
            (offset_of!(record::Processor, ended_in), 5),
            (offset_of!(record::Processor, ended), TIMER),
            (offset_of!(record::Processor, taken_in), 5),
            (offset_of!(record::Processor, taken), TIMER),
        ] {
            made.entry(member, value);
        }
        let (service, events) = made.local().expect("it can be told");
        assert_eq!((service, events.interrupt.injected, events.interrupt.nr), (vec![TIMER], 1, TIMER as u8));
        // Another one took its place.
        made.entry(offset_of!(record::Processor, taken), 51);
        assert_eq!(made.service(), [51]);
    }

    #[test]
    fn what_the_last_exit_left_counts_only_while_the_thread_is_at_work() {
        let events = |made: &Made| made.whole().expect("a whole machine").state.processors[0].events.clone();
        let interrupt = offset_of!(kvm::kvm_vcpu_events, interrupt.injected);
        let exception = offset_of!(kvm::kvm_vcpu_events, exception.injected);
        let trapped = |made: &Made| {
            let events = events(made);
            events[exception] | events[offset_of!(kvm::kvm_vcpu_events, exception.pending)]
        };
        // KVM is on its way from the control block, where it had handed the timer over, to its own fields.
        let mut of_amd = Made::new();
        of_amd.set(record::VMCB, VMCB_LEFT_OVER, EVENT_IS | TIMER);
        let mut of_intel = Made::intel();
        of_intel.set(record::SVM, VMX_EXIT, 1);
        of_intel.field(field::HANDED, 0x8000_0000 | TIMER);
        for mut made in [of_amd, of_intel] {
            made.entry(offset_of!(record::Processor, back_in), 5);
            assert_eq!((events(&made)[interrupt], events(&made)[interrupt + 1]), (1, TIMER as u8));
            // The thread has left KVM_RUN, and an order may have taken the interrupt away.
            made.set(record::FPSTATE, FPSTATE_IN_USE, 0);
            assert_eq!(events(&made)[interrupt], 0);
        }
        // The same for a trap of which KVM has not written anything down.
        let mut of_amd = Made::new();
        of_amd.set(record::VMCB, VMCB_EXIT, EXIT_DEBUG);
        let mut of_intel = Made::intel();
        of_intel.set(record::SVM, VMX_EXIT, 0);
        of_intel.field(field::EXIT_EVENT, 0x8000_0301);
        for mut made in [of_amd, of_intel] {
            assert_eq!(trapped(&made), 1);
            made.set(record::FPSTATE, FPSTATE_IN_USE, 0);
            assert_eq!(trapped(&made), 0);
        }
    }

    #[test]
    fn the_last_exit_is_read_from_what_kvm_left_of_it() {
        // Every number here is different, so that none can be taken for another.
        let left = |reason: u32, what: [u32; 6]| {
            let mut made = Made::new();
            let run = made.processor[record::RUN];
            made.word(run + offset_of!(kvm::kvm_run, exit_reason), reason);
            for (at, value) in what.into_iter().enumerate() {
                made.word(run + offset_of!(kvm::kvm_run, __bindgen_anon_1) + 4 * at, value);
            }
            made.word(made.processor[record::PORT], 0x0403_0201);
            made.word(made.processor[record::PORT] + 4, 0x0807_0605);
            made
        };
        let last = |made: &Made| made.whole().expect("a whole machine").exits.remove(0);
        // Three times two bytes to port 0x3f8 with one instruction, and what the guest gave for them.
        let port = |write: u32, count| left(kvm::KVM_EXIT_IO, [write | 2 << 8 | 0x3f8 << 16, count, 0, 0, 0, 0]);
        let said = Exit {
            reason: kvm::KVM_EXIT_IO,
            port: true,
            write: true,
            place: 0x3f8,
            size: 2,
            count: 3,
            data: vec![1, 2, 3, 4, 5, 6],
            ..Default::default()
        };
        let inside = |exit: &Exit, open| Exit { inside: true, open, ..exit.clone() };
        let mut made = port(kvm::KVM_EXIT_IO_OUT, 3);
        assert_eq!(last(&made), inside(&said, false));
        made.set(record::SVM, VCPU_PORT_COUNT, 3);
        assert_eq!(last(&made), inside(&said, true));
        made.set(record::FPSTATE, FPSTATE_IN_USE, 0);
        assert_eq!(last(&made), Exit { open: true, ..said.clone() });
        // What a guest wants to read is not there yet, and what is longer than the copy is not said in part.
        assert_eq!(
            last(&port(kvm::KVM_EXIT_IO_IN, 3)),
            Exit { write: false, data: vec![], inside: true, ..said.clone() }
        );
        assert_eq!(last(&port(kvm::KVM_EXIT_IO_OUT, 5)), Exit { count: 5, data: vec![], inside: true, ..said });

        // Four bytes to an address, the second part of two.
        let memory = |write| left(kvm::KVM_EXIT_MMIO, [0xd000_0010, 1, 0x0d0c_0b0a, 0x1111_1111, 4, write]);
        let said = Exit {
            reason: kvm::KVM_EXIT_MMIO,
            write: true,
            place: 0x1_d000_0010,
            size: 4,
            count: 1,
            data: vec![10, 11, 12, 13],
            ..Default::default()
        };
        assert_eq!(last(&memory(1)), inside(&said, false));
        assert_eq!(last(&memory(0)), Exit { write: false, data: vec![], inside: true, ..said.clone() });
        let mut made = memory(1);
        made.set(record::SVM, VCPU_MMIO_NEEDED, 1);
        made.set(record::SVM, VCPU_MMIO_PART, 1);
        made.set(record::SVM, VCPU_MMIO_PARTS, 2);
        assert_eq!(last(&made), Exit { part: 1, parts: 2, ..inside(&said, true) });

        // Any other reason says nothing of a place.
        let halted = Exit { reason: kvm::KVM_EXIT_HLT, inside: true, ..Default::default() };
        assert_eq!(last(&left(kvm::KVM_EXIT_HLT, [7; 6])), halted);
    }

    #[test]
    fn how_far_it_had_come_is_told_by_its_notes() {
        const KICKED: u32 = 2;
        let mut made = Made::new();
        let left = offset_of!(record::Processor, left);
        made.set(record::SVM, VCPU_LEFT, 700);
        made.entry(left, 700);
        for mode in [made.names.value(IN_GUEST_MODE), KICKED] {
            // KVM takes the mode of a processor away as soon as something waits for it, long before it has left.
            made.set(record::SVM, VCPU_MODE, mode);
            assert_eq!(made.phase(), Phase::Leaving, "{mode}");
        }
        made.set(record::SVM, VCPU_LEFT, 701);
        assert_eq!(made.phase(), Phase::Away);
        // It never left, so it is not leaving.
        made.set(record::SVM, VCPU_LEFT, 0);
        made.entry(left, u32::MAX);
        assert_eq!(made.phase(), Phase::Away);
        // The mark in the control block is the first thing on the way in, and what says so in the notes is the last.
        made.set(record::VMCB, VMCB_EXIT, NOT_RUN);
        assert_eq!(made.phase(), Phase::Entering);
        made.entry(offset_of!(record::Processor, inside), 1);
        assert_eq!(made.phase(), Phase::Entering);
        made.set(record::VMCB, VMCB_EXIT, 0x61);
        assert_eq!(made.phase(), Phase::Inside);
    }

    #[test]
    fn a_number_that_two_machines_have_is_the_one_of_none() {
        let mut raw = record::tests::empty();
        let first = raw.len();
        raw.resize(first + 3 * 4096, 0);
        raw[offset_of!(Head, machines_count)..][..4].copy_from_slice(&3u32.to_le_bytes());
        for (at, number) in [7u64, 8, 8].into_iter().enumerate() {
            let entry = &mut raw[first + at * 4096..];
            entry[offset_of!(record::Machine, machine)..][..8].copy_from_slice(&number.to_le_bytes());
            entry[offset_of!(record::Machine, used)..][..4].copy_from_slice(&1u32.to_le_bytes());
        }
        let record = Record::any(&raw).expect("a whole one");
        let place = |number| only(&record, number).map(|(at, _)| at);
        assert_eq!(place(7), Ok(0));
        assert!(place(8).is_err_and(|why| why.contains("two machines")));
        assert!(place(9).is_err_and(|why| why.contains("nothing down")));
    }

    #[test]
    fn what_cannot_be_carried_over_is_refused_by_name() {
        const CR4_SHADOW_STACKS: u32 = 1 << 23;
        const CR4_SMAP: u32 = 1 << 21;
        let old_in = offset_of!(record::Processor, old_in);
        type Set<'a> = &'a dyn Fn(&mut Made);
        let cases: [(Set, Option<&str>); 14] = [
            (&|_| {}, None),
            (&|made| made.set(record::SVM, VCPU_EFER, 1 << 12), Some("it can run machines of its own")),
            (&|made| made.set(record::SVM, VCPU_EFER, 1 << 11), None),
            (&|made| made.set(record::SVM, SVM_VMCB, 1), Some("it was running a machine of its own")),
            (&|made| made.set(record::SVM, VCPU_ENCRYPTED, 1), Some("its state is encrypted")),
            (&|made| made.set(record::VMCB, VMCB_EXIT, EXIT_SHUTDOWN), Some("it was shutting down")),
            (&|made| made.set(record::VMCB, VMCB_EXIT, 0x78), None),
            // Its last entry is the fifth one.
            (&|made| made.entry(old_in, 5), Some("an interrupt of the old controller")),
            (&|made| made.entry(old_in, 4), None),
            (&|made| made.set(record::SVM, VCPU_CR4, CR4_SHADOW_STACKS), Some("it uses shadow stacks")),
            (&|made| made.set(record::SVM, VCPU_CR4, CR4_SMAP), None),
            (&|made| made.set(record::LAPIC, LAPIC_EVENTS, 3), Some("another processor was starting it")),
            (&|made| made.set(record::LAPIC, LAPIC_EVENTS, 1), None),
            (&|made| made.set(record::LAPIC, LAPIC_EVENTS, 2), None),
        ];
        for (at, (set, why)) in cases.into_iter().enumerate() {
            let mut made = Made::new();
            set(&mut made);
            let said = made.whole().map(drop).err();
            match why {
                Some(why) => assert!(said.as_ref().is_some_and(|said| said.contains(why)), "case {at}: {said:?}"),
                None => assert_eq!(said, None, "case {at}"),
            }
        }
    }

    #[test]
    fn ticks_are_as_many_nanoseconds_as_kvm_says() {
        // From kvm_get_time_scale and pvclock_scale_delta of Linux 7.0.0-56, compiled alone.
        for (ticks, khz, wanted) in [
            (86_399_999_999_999, 2_994_372, 28_854_130_347_444),
            (1, 2_994_372, 0),
            (123_456_789_012, 800_000, 154_320_986_265),
            (999_999_999_999, 1_000_000, 999_999_999_999),
            (7_777_777_777_777, 500_000, 15_555_555_555_554),
            (3, 1_500_000, 1),
            (987_654_321_987_654, 4_500_000, 219_478_738_187_539),
            (u64::MAX, 2_600_000, 7_094_901_564_829_073_407),
        ] {
            assert_eq!(nanoseconds(ticks, khz), wanted, "{ticks} ticks of {khz} kHz");
        }
    }

    #[test]
    fn the_clock_is_what_kvm_would_have_answered_at_the_stop() {
        let clock = |common: u32| {
            let mut made = Made::new();
            made.shared(KVM_MASTER_CLOCK, common);
            for (name, value) in [(KVM_CLOCK_OFFSET, 7), (KVM_MASTER_TSC, 4_000), (KVM_MASTER_NS, 500)] {
                made.shared(name, value);
            }
            for (at, value) in [
                (offset_of!(Head, counter), 10_000),
                (offset_of!(Head, realtime), 70_000),
                (offset_of!(Head, base), 900),
            ] {
                made.word(at, value);
            }
            let chips = made.whole().expect("a whole machine").state.chips.expect("its chips");
            let clock = kvm::kvm_clock_data::read_from_bytes(&chips.clock).expect("a clock");
            (clock.clock, clock.flags, clock.realtime, clock.host_tsc)
        };
        // All processors count alike: from the last common moment on, 6000 ticks of 2 GHz.
        let known = kvm::KVM_CLOCK_TSC_STABLE | kvm::KVM_CLOCK_REALTIME | kvm::KVM_CLOCK_HOST_TSC;
        assert_eq!(clock(1), (3_000 + 500 + 7, known, 70_000, 10_000));
        // They do not: Linux's own clock, and nothing to set the guest's counters by.
        assert_eq!(clock(0), (900 + 7, 0, 0, 0));
    }

    #[test]
    fn a_damaged_record_is_refused_and_never_stops_the_reader() {
        let refused = |made: Made| made.whole().map(drop).expect_err("it must be refused");
        let far = |names: &mut Places| names.put(SEGMENT_LIMIT, 4000, 4);
        assert!(refused(Made::with(far)).contains("vmcb_seg.limit"));
        let far = |names: &mut Places| {
            names.msrs.push(0x4000_0000);
            names.put(HV_GUEST_OS, 4000, 8);
        };
        assert!(refused(Made::with(far)).contains("kvm_hv.hv_guest_os_id"));
        let mut made = Made::new();
        made.word(offset_of!(Head, khz), 0);
        made.shared(KVM_MASTER_CLOCK, 1);
        assert!(refused(made).contains("how fast"));
        for member in [offset_of!(record::Processor, taken), offset_of!(record::Processor, ended)] {
            let mut made = Made::new();
            made.entry(member, 5000);
            made.entry(offset_of!(record::Processor, taken_in), 5);
            made.entry(offset_of!(record::Processor, ended_in), 5);
            assert!(refused(made).contains("interrupt 5000"));
        }

        for whole in [Made::new(), Made::intel()] {
            anything_else(&whole);
        }
    }

    /// Any number in it may be any other. The seed is fixed, so what fails here fails again.
    fn anything_else(whole: &Made) {
        let mut random = 0x9e37_79b9_7f4a_7c15u64;
        let mut next = |below: usize| {
            random ^= random << 13;
            random ^= random >> 7;
            random ^= random << 17;
            random as usize % below
        };
        let first = whole.machine[0] - 64;
        for _ in 0..2_000 {
            let mut raw = whole.raw.clone();
            for _ in 0..1 + next(3) {
                // Mostly in the tables' heads and the notes, where a number is a place or a count.
                let at = match next(3) {
                    0 => next(size_of::<Head>()),
                    1 => first + next(64),
                    _ => first + next(raw.len() - first),
                } / 4
                    * 4;
                let value = [0, 1, 0x7fff_ffff, u32::MAX, next(5000) as u32][next(5)];
                raw[at..at + 4].copy_from_slice(&value.to_le_bytes());
            }
            // ignored: whatever it says, it comes to an end
            let _ = Record::any(&raw).map(|record| machine(&record, 0));
        }
    }

    /// The thread's last exit was a HLT, and KVM sleeps for it: as nearly every processor of an idle machine is found.
    #[test]
    fn an_idle_machine_on_an_intel_processor_goes_on() {
        let mut made = Made::intel();
        made.set(record::SVM, VMX_EXIT, 12);
        made.set(record::SVM, VCPU_MP_STATE, kvm::KVM_MP_STATE_HALTED);
        made.field(field::RIP, 0x1234);
        made.field(field::RSP, 0x5678);
        made.field(field::RFLAGS, 0x246);
        let (regs, ..) = made.restored();
        assert_eq!((regs.rip, regs.rsp, regs.rflags), (0x1234, 0x5678, 0x246));
        assert_eq!(made.phase(), Phase::Away);
        // What KVM has changed since is in its field.
        let newer = 1 << made.names.value(RIP);
        made.set(record::SVM, VCPU_REGS_DIRTY, newer);
        assert_eq!(made.restored().0.rip, 0);
    }

    #[test]
    fn how_far_an_intel_processor_had_come_is_told_by_its_mark_and_the_stop() {
        const VMEXIT: u32 = 0x7000_0000;
        let mut made = Made::intel();
        made.field(field::HOST_RIP, VMEXIT);
        made.set(record::SVM, VMX_EXIT, NOT_RUN);
        assert_eq!(made.phase(), Phase::Entering);
        made.entry(offset_of!(record::Processor, inside), 1);
        for (ip, phase) in [(VMEXIT - 0x10, Phase::Entering), (VMEXIT, Phase::Inside), (0x1000, Phase::Entering)] {
            made.noted(offset_of!(Noted, ip), ip);
            assert_eq!(made.phase(), phase, "{ip:#x}");
        }
        made.set(record::SVM, VMX_EXIT, 1);
        assert_eq!(made.phase(), Phase::Inside);
        // It crashed the server itself, and nothing says how far it was.
        made.set(record::SVM, VMX_EXIT, NOT_RUN);
        made.noted(offset_of!(Noted, ip), 0);
        assert!(made.whole().is_err_and(|why| why.contains("between KVM and the guest")));
    }

    #[test]
    fn what_an_intel_processor_could_not_deliver_comes_again() {
        const TIMER_IS: u32 = 0x8000_00ec;
        let mut made = Made::intel();
        made.entry(offset_of!(record::Processor, inside), 1);
        made.set(record::SVM, VMX_EXIT, 48);
        made.field(field::LEFT_OVER, TIMER_IS);
        // What KVM's fields say is older than the guest's last stretch.
        made.set(record::SVM, VCPU_NMI_INJECTED, 1);
        let (.., events) = made.restored();
        assert_eq!((events.interrupt.injected, events.interrupt.nr, events.nmi.injected), (1, 0xec, 0));

        // KVM takes back what it had handed over: its field is empty, and the control structure still has it.
        let mut made = Made::intel();
        made.set(record::SVM, VMX_EXIT, 1);
        made.field(field::HANDED, TIMER_IS);
        assert_eq!(made.restored().3.interrupt.injected, 0);
        made.entry(offset_of!(record::Processor, back_in), 5);
        assert_eq!((made.restored().3.interrupt.injected, made.restored().3.interrupt.nr), (1, 0xec));

        // One that waits for the next instruction, by STI or by a change of the stack: each stays what it is.
        for (state, shadow) in [(1, kvm::KVM_X86_SHADOW_INT_STI), (2, kvm::KVM_X86_SHADOW_INT_MOV_SS), (4, 0)] {
            made.field(field::INTERRUPTIBILITY, state);
            assert_eq!(u32::from(made.restored().3.interrupt.shadow), shadow);
        }
    }

    #[test]
    fn a_debug_trap_of_an_intel_processor_is_not_lost() {
        let mut made = Made::intel();
        made.entry(offset_of!(record::Processor, inside), 1);
        made.set(record::SVM, VMX_EXIT, 0);
        made.field(field::EXIT_EVENT, 0x8000_0301);
        made.field(field::EXIT_QUALIFICATION, 0x4001);
        let (_, _, debug, events) = made.restored();
        assert_eq!((events.exception.injected, events.exception.nr), (1, 1));
        assert_eq!(debug.dr6, DR6_QUIET | 0x4001);
        // Another exception is KVM's to work out again: the guest runs the same instruction again.
        made.field(field::EXIT_EVENT, 0x8000_0b0e);
        assert_eq!(made.restored().3.exception.injected, 0);
    }

    #[test]
    fn debug_registers_that_the_guest_had_for_itself_are_its_own() {
        let mut made = Made::intel();
        made.set(record::SVM, VMX_EXIT, 1);
        let its_own = made.names.value(DEBUG_WONT_EXIT);
        made.set(record::SVM, VCPU_DEBUG, its_own);
        made.set(record::SVM, VCPU_DR6, 0x11);
        made.field(field::DR7, 0x401);
        assert_eq!(made.restored().2.dr6, 0x11);
        let left = offset_of!(record::Processor, left);
        made.set(record::SVM, VCPU_LEFT, 700);
        made.entry(left, 700);
        assert!(made.whole().is_err_and(|why| why.contains("not noted as it left")));
        made.entry(offset_of!(record::Processor, debug_in), 5);
        made.entry(offset_of!(record::Processor, debug), 0x1000);
        assert!(made.whole().is_err_and(|why| why.contains("not noted as it left")));
        made.noted(offset_of!(Noted, left_dr6_in), 5);
        made.noted(offset_of!(Noted, left_dr6), 0x4002);
        let (_, _, debug, _) = made.restored();
        assert_eq!((debug.db[0], debug.dr6, debug.dr7), (0x1000, 0x4002, 0x401));
    }

    /// 48 bits of the ratio are behind the point, and not 32.
    #[test]
    fn the_time_counter_goes_on_with_the_ratio_of_its_processor() {
        for (mut made, high) in [(Made::intel(), 1 << 16), (Made::new(), 1)] {
            made.word(offset_of!(Head, counter), 5000);
            let ratio = made.names.at(VCPU_TSC_RATIO).at + 4;
            let own = made.names.build.maker;
            let vcpu = made.names.at(if own == Maker::Intel { VMX_VCPU } else { SVM_VCPU }).at;
            made.word(made.processor[record::SVM] + (vcpu + ratio) as usize, high);
            made.set(record::SVM, VCPU_TSC_OFFSET, 7);
            let whole = made.whole().expect("it can be told");
            let counter = whole.state.processors[0].msrs.iter().find(|msr| msr.index == 0x10);
            assert_eq!(counter.map(|msr| msr.data), Some(5007), "{own:?}");
        }
    }

    /// KVM keeps the command of the newer controller in one piece there, and shows it in the older one's two registers.
    #[test]
    fn who_was_sent_an_interrupt_stands_where_kvm_shows_it() {
        for (made, shown) in [(Made::intel as fn() -> Made, 3), (Made::new, 7)] {
            for (newer, shown) in [(true, shown), (false, 7)] {
                let mut made = made();
                made.set(record::SVM, VCPU_APIC_BASE, if newer { 0xc00 } else { 0x800 });
                for (at, value) in [(0x300, 0xfb), (0x304, 3), (0x310, 7)] {
                    made.word(made.processor[record::APIC] + at, value);
                }
                let whole = made.whole().expect("it can be told");
                let there = word(&whole.state.processors[0].lapic, 0x310);
                assert_eq!(there, shown, "{:?}, newer: {newer}", made.names.build.maker);
            }
        }
    }

    /// The parts of AMX: no guest of virtax may use them, and the record says only that the server has them.
    #[test]
    fn linux_says_beside_the_registers_which_parts_the_server_has() {
        let mut made = Made::intel();
        let says = |made: &Made| long(&made.whole().expect("it can be told").state.processors[0].xsave, 464);
        assert_eq!(says(&made), 0x207);
        for part in [17, 18] {
            made.word(offset_of!(Head, part_flags) + 4 * part, 1 << 31);
        }
        assert_eq!(says(&made), 0x6_0207);
    }

    #[test]
    fn shadow_stacks_are_refused_and_checked_jumps_are_not() {
        let mut made = Made::intel();
        made.set(record::SVM, VMX_EXIT, 1);
        made.set(record::SVM, VCPU_CR4_OWNED, 1 << 23);
        made.field(field::CR4, 1 << 23);
        made.field(field::S_CET, 4);
        assert_eq!(made.restored().1.cr4, 1 << 23);
        made.field(field::S_CET, 1);
        assert!(made.whole().is_err_and(|why| why.contains("shadow stacks")));
    }
}
