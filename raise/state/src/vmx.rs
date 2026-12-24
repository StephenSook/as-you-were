//! A machine's processor where the server's processors are Intel's: virtax/worker/kernel/c/crash_vmx.h says what the
//! crash path wrote down of it, beside the copy of KVM's own struct.
//!
//! AMD's processors keep a guest's registers in a block of memory from the instant it stops. Intel's leave most of
//! them where they are, and KVM stores them one after the other in the first instructions after the exit. A stop may
//! fall between any two of these, and in a server that is itself a machine it often does.

use crate::names::*;
use crate::record::{NOBODY, NOT_RUN, Object};
use kvm_bindings as kvm;
use std::cell::Cell;
use zerocopy::{FromBytes, Immutable, IntoBytes, KnownLayout};

const FIELDS: usize = 96;
pub const NOWHERE: u32 = NOBODY;
pub const SPEC_CTRL: u32 = 1;
pub const IBRS: u32 = 2;
/// The stop broke off the handling of a trap.
const NESTED: u32 = 4;

#[derive(Debug, Clone, Copy, FromBytes, IntoBytes, KnownLayout, Immutable)]
#[repr(C)]
pub struct Value {
    pub field: u32,
    pub wrong: u32,
    pub value: u64,
}

#[derive(Debug, Clone, FromBytes, IntoBytes, KnownLayout, Immutable)]
#[repr(C)]
pub struct Noted {
    pub read: u32,
    pub loaded_on: u32,
    pub silent: u32,
    pub count: u32,
    pub ticks: u64,
    pub flags: u32,
    pub noted: u32,
    pub cr2: u64,
    pub dr6: u64,
    pub kernel_gs: u64,
    pub spec_ctrl: u64,
    pub ip: u64,
    pub top: u64,
    pub registers: [u64; 16],
    pub left_dr6: u64,
    pub left_dr6_in: u64,
    pub shared: [u32; 8],
    pub fields: [Value; FIELDS],
}

/// Fields of the control structure, by their numbers in the processor's manual.
pub mod field {
    pub const TSC_OFFSET: u32 = 0x2010;
    pub const DEBUGCTL: u32 = 0x2802;
    pub const BOUNDS: u32 = 0x2812;
    pub const HANDED: u32 = 0x4016;
    pub const HANDED_ERROR: u32 = 0x4018;
    pub const EXIT_EVENT: u32 = 0x4404;
    pub const LEFT_OVER: u32 = 0x4408;
    pub const LEFT_OVER_ERROR: u32 = 0x440a;
    /// The first of eight each, in the order ES, CS, SS, DS, FS, GS, LDTR, TR.
    pub const SELECTOR: u32 = 0x0800;
    pub const LIMIT: u32 = 0x4800;
    pub const ATTRIBUTES: u32 = 0x4814;
    pub const BASE: u32 = 0x6806;
    pub const GDT_LIMIT: u32 = 0x4810;
    pub const IDT_LIMIT: u32 = 0x4812;
    pub const INTERRUPTIBILITY: u32 = 0x4824;
    pub const ACTIVITY: u32 = 0x4826;
    pub const SYSENTER_CS: u32 = 0x482a;
    pub const EXIT_QUALIFICATION: u32 = 0x6400;
    pub const CR0: u32 = 0x6800;
    pub const CR3: u32 = 0x6802;
    pub const CR4: u32 = 0x6804;
    pub const GDT_BASE: u32 = 0x6816;
    pub const IDT_BASE: u32 = 0x6818;
    pub const DR7: u32 = 0x681a;
    pub const RSP: u32 = 0x681c;
    pub const RIP: u32 = 0x681e;
    pub const RFLAGS: u32 = 0x6820;
    pub const PENDING_TRAPS: u32 = 0x6822;
    pub const SYSENTER_ESP: u32 = 0x6824;
    pub const SYSENTER_EIP: u32 = 0x6826;
    pub const S_CET: u32 = 0x6828;
    pub const SSP: u32 = 0x682a;
    pub const SSP_TABLE: u32 = 0x682c;
    /// Where the server's processor goes on after an exit: `vmx_vmexit` of kvm_intel.
    pub const HOST_RIP: u32 = 0x6c16;
}

/// Segments, by their places in the rows above.
#[derive(Clone, Copy)]
enum Segment {
    Es,
    Cs,
    Ss,
    Ds,
    Fs,
    Gs,
    Ldtr,
    Tr,
}

/// Exits, by their numbers in the manual.
const EXIT_EVENT: u32 = 0;
const EXIT_TRIPLE_FAULT: u32 = 2;
const EXIT_EPT_VIOLATION: u32 = 48;
const EXIT_PML_FULL: u32 = 62;
const ENTRY_FAILED: u32 = 1 << 31;

const VALID: u32 = 1 << 31;
/// The guest had ended an NMI with this instruction, and it faulted: the next one must still wait.
const NMI_GOES_ON: u32 = 1 << 12;
const NMI_MASKED: u32 = 1 << 3;
const DOUBLE_FAULT: u32 = 8;
const DEBUG_TRAP: u32 = 1 | 3 << 8 | VALID;

const FAILED: &str = "the server's processor did not take it as KVM had set it up";

/// How far the first instructions after an exit had come, or those before an entry.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Reached {
    /// The guest has not run since KVM was on its way in.
    NotRun,
    /// The processor did not take the guest at all.
    Failed,
    /// Either.
    Unknown,
    /// It has run. This many of `STORED` are in KVM's fields, and whether CR2 and SPEC_CTRL are.
    Run { stored: usize, cr2: bool, spec_ctrl: bool },
}

/// kvm_intel's instructions around an entry, in the one build of it that is known here (kernels.rs), counted from
/// `vmx_vmexit`. They were read from the module itself.
mod place {
    use std::ops::Range;

    /// vmx_vcpu_enter_exit, with the return from what lets the guest run.
    pub const AROUND: Range<i64> = -0x510..-0x210;
    pub const RETURNED: i64 = -0x48a;
    /// Those of its parts that belong to the way in although they lie behind that.
    pub const WAY_IN: [Range<i64>; 3] = [-0x38f..-0x35e, -0x263..-0x24e, -0x239..-0x224];
    pub const FAILED: Range<i64> = -0x2aa..-0x29b;
    pub const CR2_STORED: i64 = -0x468;
    /// vmx_update_host_rsp, on the way in.
    pub const HOST_RSP: Range<i64> = -0x200..-0x130;
    /// vmx_spec_ctrl_restore_host, on the way out.
    pub const SPEC_CTRL: Range<i64> = -0x120..-0xc0;
    pub const SPEC_CTRL_STORED: i64 = -0xf9;
    /// __vmx_vcpu_run, and the instruction that lets the guest run, in its two forms.
    pub const RUN: Range<i64> = -0xb0..0xc7;
    pub const RESUME: i64 = -0x18;
    pub const LAUNCH: i64 = -0x10;
    pub const MOVED: u64 = 0x6;
    /// The first register is stored, and the others follow, one with each four bytes.
    pub const STORES: i64 = 0x8;
    /// From here on rbx says whether the processor took the guest, and from the next one on rax does.
    pub const CLEARS: i64 = 0x42;
    pub const RESTORES: i64 = 0xa1;
    pub const SPEC_CTRL_RETURNED: i64 = 0x99;
    pub const BRANCHES_CLEARED: i64 = 0x9e;
    /// It did not.
    pub const REFUSED: i64 = 0xb0;
}

/// The registers in the order in which KVM stores them, each with its number in the crash path's notes.
const STORED: [(Name, usize); 15] = [
    (RAX, 0),
    (RCX, 1),
    (RDX, 2),
    (RBX, 3),
    (RBP, 5),
    (RSI, 6),
    (RDI, 7),
    (R8, 8),
    (R9, 9),
    (R10, 10),
    (R11, 11),
    (R12, 12),
    (R13, 13),
    (R14, 14),
    (R15, 15),
];

fn reached(noted: &Noted, vmexit: u64, name: &str) -> Reached {
    let from = |address: u64| address.wrapping_sub(vmexit).cast_signed();
    let known = |at: &i64| {
        [place::AROUND, place::HOST_RSP, place::SPEC_CTRL, place::RUN].iter().any(|range| range.contains(at))
    };
    let at = match (from(noted.ip), name.split('+').next()) {
        (at, _) if known(&at) => at,
        // What those instructions call that is not in kvm_intel. One of these is on its way back.
        (_, Some("__x86_return_thunk" | "its_return_thunk")) => from(noted.top),
        // This kernel calls it when a program calls the kernel, and here.
        (_, Some("clear_bhb_loop")) => place::BRANCHES_CLEARED,
        // It has more on its stack.
        (_, Some("call_depth_return_thunk")) => return Reached::Unknown,
        _ => return Reached::NotRun,
    };
    if !known(&at) {
        return Reached::NotRun;
    }
    let run = |stored, cr2, spec_ctrl| Reached::Run { stored, cr2, spec_ctrl };
    let all = STORED.len();
    let (rax, rbx) = (noted.registers[0], noted.registers[3]);
    if place::HOST_RSP.contains(&at) {
        Reached::NotRun
    } else if place::SPEC_CTRL.contains(&at) {
        if rbx != 0 { Reached::Failed } else { run(all, false, at >= place::SPEC_CTRL_STORED) }
    } else if place::AROUND.contains(&at) {
        if at < place::RETURNED || place::WAY_IN.iter().any(|range| range.contains(&at)) {
            Reached::NotRun
        } else if at == place::RETURNED && rax as u8 != 0 || place::FAILED.contains(&at) {
            Reached::Failed
        } else {
            run(all, at >= place::CR2_STORED, true)
        }
    } else if at <= place::RESUME || at == place::LAUNCH {
        Reached::NotRun
    } else if !(0..place::REFUSED).contains(&at)
        || if at > place::RESTORES { rax != 0 } else { at >= place::CLEARS && rbx != 0 }
    {
        Reached::Failed
    } else {
        // The first of them takes one instruction more than the others.
        let stored = if at < place::STORES { 0 } else { ((at - place::STORES) / 4 + 1) as usize };
        run(stored.min(all), false, at >= place::SPEC_CTRL_RETURNED)
    }
}

pub struct Vmx<'a> {
    names: &'a Places,
    /// KVM's own struct for the processor.
    own: Object<'a>,
    noted: Noted,
    /// Where the stop fell, by the name of the function.
    r#where: String,
    /// Only while the mark of the last entry still stands.
    reached: Option<Reached>,
    missing: Cell<Option<u32>>,
}

impl<'a> Vmx<'a> {
    pub fn find(own: Object<'a>, noted: &[u8], r#where: &str, inside: bool) -> Result<Self, String> {
        let (noted, _) = Noted::read_from_prefix(noted).map_err(|_| "its control structure was not written down")?;
        if noted.count as usize > FIELDS {
            return Err(format!("{} fields of its control structure are written down", noted.count));
        }
        if noted.read == 0 {
            return Err(match noted.loaded_on {
                _ if noted.silent == 0 => "its control structure could not be read".into(),
                NOWHERE => {
                    format!("{} of the server's processors did not stop, and one may hold its state", noted.silent)
                }
                at => format!("the server's processor {at} holds a part of its state, and did not stop"),
            });
        }
        let mut vmx =
            Self { names: own.names, own, noted, r#where: r#where.into(), reached: None, missing: Cell::new(None) };
        if vmx.own.get(VMX_FAIL) != 0 {
            return Err(FAILED.into());
        }
        if inside && vmx.exit() == NOT_RUN {
            if vmx.noted.noted == 0 {
                return Err("the server's processor that held its registers did not write them down".into());
            }
            if vmx.noted.ip == 0 {
                return Err("the server crashed on its processor, between KVM and the guest".into());
            }
            if vmx.noted.flags & NESTED != 0 {
                return Err("whether the guest had run already cannot be told".into());
            }
            let vmexit = vmx.get(field::HOST_RIP);
            let reached = reached(&vmx.noted, vmexit, r#where);
            match reached {
                Reached::Failed => return Err(FAILED.into()),
                Reached::Unknown => return Err("whether the guest had run already cannot be told".into()),
                Reached::NotRun | Reached::Run { .. } => {}
            }
            vmx.reached = Some(reached);
        }
        Ok(vmx)
    }

    /// A field of the control structure. One that is not there is remembered.
    pub fn get(&self, field: u32) -> u64 {
        let fields = &self.noted.fields[..self.noted.count as usize];
        match fields.iter().find(|value| value.field == field && value.wrong == 0) {
            Some(value) => value.value,
            None => {
                self.missing.set(Some(field));
                0
            }
        }
    }

    pub fn all_read(&self) -> Result<(), String> {
        match self.missing.get() {
            Some(field) => Err(format!("the field {field:#x} of its control structure could not be read")),
            None => Ok(()),
        }
    }

    pub fn own(&self, name: Name) -> u64 {
        self.own.get(name)
    }

    /// The reason of its last exit, or the mark that KVM is on its way in, or was at the last sight of it.
    pub fn exit(&self) -> u32 {
        self.own(VMX_EXIT) as u32
    }

    /// The guest has not run since that mark was made.
    pub fn not_run(&self) -> bool {
        self.exit() == NOT_RUN && !matches!(self.reached, Some(Reached::Run { .. }))
    }

    pub fn refuse(&self) -> Result<(), String> {
        let exit = self.exit();
        let real_mode = self.own(VMX_REAL_MODE) != 0;
        for (is, why) in [
            (self.own(VMX_NESTED) != 0, "it can run machines of its own, which are not in the record"),
            (exit == EXIT_TRIPLE_FAULT, "it was shutting down"),
            (exit != NOT_RUN && exit & ENTRY_FAILED != 0, FAILED),
            (real_mode || self.own(VMX_EMULATES) != 0, "KVM was running its instructions in the processor's place"),
            (self.get(field::ACTIVITY) != 0, "the processor kept it asleep or shut down by itself"),
            (self.get(field::PENDING_TRAPS) != 0, "a debug trap waited in the processor"),
        ] {
            if is {
                return Err(why.into());
            }
        }
        Ok(())
    }

    /// A register that was in the control structure or still in the processor, and not in KVM's fields.
    pub fn register(&self, vcpu: &Object<'_>, name: Name) -> Option<u64> {
        if let Some(field) =
            [(RSP, field::RSP), (RIP, field::RIP)].into_iter().find_map(|(of, at)| (of == name).then_some(at))
        {
            // What KVM has changed is written there only on the way in.
            let newer = vcpu.get(VCPU_REGS_DIRTY) >> self.names.value(name) & 1 != 0;
            return (!newer).then(|| self.get(field));
        }
        let Some(Reached::Run { stored, .. }) = self.reached else { return None };
        let (_, at) = STORED[stored..].iter().find(|(held, _)| *held == name)?;
        // For one instruction RAX is on the stack, and the register has the place where it goes.
        let moved = name == RAX && self.noted.ip.wrapping_sub(self.get(field::HOST_RIP)) == place::MOVED;
        Some(if moved { self.noted.top } else { self.noted.registers[*at] })
    }

    /// As vmx_get_segment puts them.
    fn segment(&self, segment: Segment) -> kvm::kvm_segment {
        let at = 2 * segment as u32;
        let bits = self.get(field::ATTRIBUTES + at);
        let bit = |at: u32, mask: u64| (bits >> at & mask) as u8;
        kvm::kvm_segment {
            base: self.get(field::BASE + at),
            limit: self.get(field::LIMIT + at) as u32,
            selector: self.get(field::SELECTOR + at) as u16,
            type_: bit(0, 15),
            s: bit(4, 1),
            dpl: bit(5, 3),
            unusable: bit(16, 1),
            present: bit(16, 1) ^ 1,
            avl: bit(12, 1),
            l: bit(13, 1),
            db: bit(14, 1),
            g: bit(15, 1),
            padding: 0,
        }
    }

    /// All but what KVM alone keeps.
    pub fn sregs(&self, vcpu: &Object<'_>) -> kvm::kvm_sregs {
        let table =
            |base, limit| kvm::kvm_dtable { base: self.get(base), limit: self.get(limit) as u16, ..Default::default() };
        // The guest changes some of their bits without KVM.
        let control = |kept, owned, field| {
            let owned = vcpu.get(owned);
            vcpu.get(kept) & !owned | self.get(field) & owned
        };
        let newer = vcpu.get(VCPU_REGS_DIRTY) >> self.names.value(REGS_CR3) & 1 != 0;
        let kept_cr2 = vcpu.get(VCPU_CR2);
        kvm::kvm_sregs {
            cs: self.segment(Segment::Cs),
            ds: self.segment(Segment::Ds),
            es: self.segment(Segment::Es),
            fs: self.segment(Segment::Fs),
            gs: self.segment(Segment::Gs),
            ss: self.segment(Segment::Ss),
            tr: self.segment(Segment::Tr),
            ldt: self.segment(Segment::Ldtr),
            gdt: table(field::GDT_BASE, field::GDT_LIMIT),
            idt: table(field::IDT_BASE, field::IDT_LIMIT),
            cr0: control(VCPU_CR0, VCPU_CR0_OWNED, field::CR0),
            cr2: match self.reached {
                Some(Reached::Run { cr2: false, .. }) => self.noted.cr2,
                _ => kept_cr2,
            },
            cr3: if newer { vcpu.get(VCPU_CR3) } else { self.get(field::CR3) },
            cr4: control(VCPU_CR4, VCPU_CR4_OWNED, field::CR4),
            ..Default::default()
        }
    }

    /// Whether its programs or its kernel use shadow stacks. The same bit of CR4 also lets a kernel have the places of
    /// its jumps checked, and Linux does that: all that belongs to it is in the registers that KVM lists.
    pub fn shadow_stacks(&self, cr4: u64, user: u64) -> bool {
        let on = cr4 >> 23 & 1 != 0;
        on && (user & 1 != 0 || self.get(field::S_CET) & 1 != 0 || self.get(field::SSP) != 0)
    }

    /// DR6 while the guest has the debug registers for itself: in the processor, or as it was noted when the guest left.
    pub fn dr6(&self, left_in: Option<u64>) -> Result<u64, String> {
        match left_in {
            Some(entries) if self.noted.left_dr6_in == entries => Ok(self.noted.left_dr6),
            None if self.noted.noted != 0 => Ok(self.noted.dr6),
            _ => Err("its debug registers were not noted as it left".into()),
        }
    }

    /// What KVM had handed to the processor and takes back, or what the processor could not deliver.
    pub fn event(&self, taken_back: bool) -> (u32, u32) {
        let (event, error) =
            if taken_back { (field::HANDED, field::HANDED_ERROR) } else { (field::LEFT_OVER, field::LEFT_OVER_ERROR) };
        let event = self.get(event) as u32;
        // The error is only there with an event that has one.
        (event, if event & VALID != 0 { self.get(error) as u32 } else { 0 })
    }

    fn event_of_exit(&self) -> u32 {
        self.get(field::EXIT_EVENT) as u32
    }

    /// A debug trap that ended its last stretch, with what DR6 gets from it.
    pub fn trap(&self) -> Option<u64> {
        let is = self.exit() == EXIT_EVENT && self.event_of_exit() & !NMI_GOES_ON == DEBUG_TRAP;
        is.then(|| self.get(field::EXIT_QUALIFICATION))
    }

    /// Whether NMIs have to wait. KVM brings the control structure up to date in the first steps after an exit.
    pub fn nmi_masked(&self, at_work: bool, has_run: bool) -> bool {
        const EVENT_IS_NMI: u32 = VALID | 2 << 8;
        let masked = self.get(field::INTERRUPTIBILITY) as u32 & NMI_MASKED != 0;
        let (left_over, exit) = (self.get(field::LEFT_OVER) as u32, self.exit());
        if left_over & VALID != 0 && has_run {
            // One that was not delivered comes again, and does not wait for itself.
            return masked && left_over & (VALID | 7 << 8) != EVENT_IS_NMI;
        }
        let event = self.event_of_exit();
        let faulted = event & (VALID | NMI_GOES_ON) == VALID | NMI_GOES_ON && event & 0xff != DOUBLE_FAULT;
        let touched = matches!(exit, EXIT_EPT_VIOLATION | EXIT_PML_FULL)
            && self.get(field::EXIT_QUALIFICATION) as u32 & NMI_GOES_ON != 0;
        masked || has_run && faulted || at_work && touched
    }

    /// The interrupts that wait for one instruction after STI, and after a change of the stack's segment.
    pub fn shadow(&self) -> u8 {
        let bits = self.get(field::INTERRUPTIBILITY);
        let sti = if bits & 1 != 0 { kvm::KVM_X86_SHADOW_INT_STI } else { 0 };
        let stack = if bits & 2 != 0 { kvm::KVM_X86_SHADOW_INT_MOV_SS } else { 0 };
        (sti | stack) as u8
    }

    /// KERNEL_GS_BASE stays in the processor as long as KVM runs the guest, and goes to KVM's field when the thread does
    /// something else. KVM then loads the server's own, and only after that says that it did.
    pub fn kernel_gs(&self, at_work: bool, scheduled_out: bool) -> Result<u64, String> {
        const SWITCH: &str = "vmx_prepare_switch_to_host+";
        /// Where that function stores the guest's.
        const STORES: u64 = 0x60;
        let kept = self.own(VMX_KERNEL_GS);
        if self.own(VMX_GUEST_LOADED) == 0 {
            return Ok(kept);
        }
        if self.noted.noted == 0 {
            return Err("the server's processor that held its registers did not write them down".into());
        }
        let now = self.noted.kernel_gs;
        if now == kept || now != self.own(VMX_HOST_KERNEL_GS) || at_work && !scheduled_out {
            return Ok(now);
        }
        let place = self.r#where.strip_prefix(SWITCH).and_then(|rest| rest.split('/').next()?.strip_prefix("0x"));
        match place.and_then(|place| u64::from_str_radix(place, 16).ok()) {
            Some(place) => Ok(if place <= STORES { now } else { kept }),
            None => Err("whether KVM had put its KERNEL_GS_BASE away already cannot be told".into()),
        }
    }

    pub fn spec_ctrl(&self) -> Result<u64, String> {
        match self.reached {
            Some(Reached::Run { spec_ctrl: false, .. }) if self.noted.flags & SPEC_CTRL != 0 => {
                if self.noted.flags & IBRS != 0 {
                    return Err("the server's kernel had written over its SPEC_CTRL".into());
                }
                Ok(self.noted.spec_ctrl)
            }
            _ => Ok(self.own(VMX_SPEC_CTRL)),
        }
    }

    /// One of the registers that KVM leaves loaded for programs of the server. It keeps the guest's in its field at all
    /// times. A register that this server does not have reads as 0.
    pub fn shared(&self, index: u32) -> u64 {
        let at = self.noted.shared.iter().take_while(|shared| **shared != 0).position(|shared| *shared == index);
        at.and_then(|at| self.own.element(VMX_SHARED, SHARED, at)).map_or(0, |slot| slot.get(SHARED_VALUE))
    }

    /// How machines of its own may be made, as the processor says it: what a field must have below, what it may above.
    pub fn abilities(&self, low: Name, high: Name) -> u64 {
        let abilities = self.own.inner(VMX_ABILITIES);
        abilities.get(low) | abilities.get(high) << 32
    }

    pub fn ability(&self, name: Name) -> u64 {
        self.own.inner(VMX_ABILITIES).get(name)
    }

    /// How long the reading of its control structure took, in ticks of the time counter.
    pub fn ticks(&self) -> u64 {
        self.noted.ticks
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::names::{Maker, tests::made_up_for};
    use crate::record::tests::same;
    use std::mem::offset_of;

    const HEADER: &str = include_str!("../../../virtax/worker/kernel/c/crash_vmx.h");
    const VMEXIT: u64 = 0xffff_ffff_c0a1_0730;

    pub(crate) const ALL_FIELDS: [u32; 62] = {
        let mut all = [0; 62];
        let one_each = [
            field::TSC_OFFSET,
            field::DEBUGCTL,
            field::BOUNDS,
            field::HANDED,
            field::HANDED_ERROR,
            field::EXIT_EVENT,
            field::LEFT_OVER,
            field::LEFT_OVER_ERROR,
            field::GDT_LIMIT,
            field::IDT_LIMIT,
            field::INTERRUPTIBILITY,
            field::ACTIVITY,
            field::SYSENTER_CS,
            field::EXIT_QUALIFICATION,
            field::CR0,
            field::CR3,
            field::CR4,
            field::GDT_BASE,
            field::IDT_BASE,
            field::DR7,
            field::RSP,
            field::RIP,
            field::RFLAGS,
            field::PENDING_TRAPS,
            field::SYSENTER_ESP,
            field::SYSENTER_EIP,
            field::S_CET,
            field::SSP,
            field::SSP_TABLE,
            field::HOST_RIP,
        ];
        let mut at = 0;
        while at < one_each.len() {
            all[at] = one_each[at];
            at += 1;
        }
        let mut segment = 0;
        while segment < 8 {
            let of = 2 * segment as u32;
            all[at] = field::SELECTOR + of;
            all[at + 1] = field::LIMIT + of;
            all[at + 2] = field::ATTRIBUTES + of;
            all[at + 3] = field::BASE + of;
            at += 4;
            segment += 1;
        }
        all
    };

    #[test]
    fn the_layout_is_the_modules() {
        same!(HEADER, "virtax_crash_vmx_field", Value, field wrong value);
        same!(HEADER, "virtax_crash_vmx", Noted, read loaded_on silent count ticks flags noted cr2 dr6 kernel_gs
            spec_ctrl ip top registers left_dr6 left_dr6_in shared fields);
        for line in [
            format!("VIRTAX_CRASH_VMX_FIELDS {FIELDS}\n"),
            "VIRTAX_CRASH_VMX_NOWHERE (~0U)".into(),
            format!("VIRTAX_CRASH_VMX_SPEC_CTRL {SPEC_CTRL}\n"),
            format!("VIRTAX_CRASH_VMX_IBRS {IBRS}\n"),
            format!("VIRTAX_CRASH_VMX_NESTED {NESTED}\n"),
        ] {
            assert!(HEADER.contains(&line), "{line:?}");
        }
    }

    #[test]
    fn the_module_reads_each_field_that_is_used_here_and_no_other() {
        let source = include_str!("../../../virtax/worker/kernel/c/crash_vmx.c");
        let mut read: Vec<u32> = source
            .lines()
            .filter_map(|line| line.trim().strip_prefix("field(")?.split_once("0x")?.1.get(..4))
            .map(|number| u32::from_str_radix(number, 16).expect("four digits"))
            .collect();
        let mut used = ALL_FIELDS;
        read.sort_unstable();
        used.sort_unstable();
        assert_eq!(read, used);
    }

    /// Notes in which every register holds its own number, and what was read of the control structure.
    fn noted(ip: u64, fields: &[(u32, u64)]) -> Noted {
        let mut fields = fields.iter().map(|(field, value)| Value { field: *field, wrong: 0, value: *value });
        let given = fields.len() + 1;
        Noted {
            read: 1,
            loaded_on: 0,
            silent: 0,
            count: given as u32,
            ticks: 0,
            flags: SPEC_CTRL,
            noted: 1,
            cr2: 0xc2,
            dr6: 0xd6,
            kernel_gs: 0x65,
            spec_ctrl: 0x5c,
            ip,
            registers: std::array::from_fn(|at| 0x100 + at as u64),
            top: 0,
            left_dr6: 0xd66,
            left_dr6_in: 5,
            shared: [0xc000_0084, 0xc000_0082, 0xc000_0103, 0, 0, 0, 0, 0],
            fields: std::array::from_fn(|at| match at {
                0 => Value { field: field::HOST_RIP, wrong: 0, value: VMEXIT },
                _ => fields.next().unwrap_or(Value { field: 0, wrong: 1, value: 0 }),
            }),
        }
    }

    /// As far as one stop may tell, by its distance from `vmx_vmexit`. The registers in the notes are those of the stop.
    fn at(place: i64, change: impl FnOnce(&mut Noted)) -> Reached {
        let mut noted = noted(VMEXIT.wrapping_add_signed(place), &[]);
        change(&mut noted);
        reached(&noted, VMEXIT, "anything+0x10/0x20")
    }

    fn cleared(noted: &mut Noted) {
        noted.registers = [0; 16];
    }

    /// Every place where a stop can fall, in the order in which KVM passes them. The numbers are those of `objdump -d`
    /// of kvm_intel in linux-modules-7.0.0-56-generic, where vmx_vmexit is at 0x730.
    #[test]
    fn a_stop_between_two_instructions_is_told_by_its_place() {
        let run = |stored, cr2, spec_ctrl| Reached::Run { stored, cr2, spec_ctrl };
        let place = |place: i64| place - 0x730;
        for not_run in
            [0x220, 0x2a1, 0x3a1, 0x3cd, 0x4cd, 0x4dd, 0x4f7, 0x507, 0x530, 0x568, 0x680, 0x714, 0x718, 0x720]
        {
            assert_eq!(at(place(not_run), |_| {}), Reached::NotRun, "{not_run:#x}");
        }
        for failed in [0x71b, 0x723, 0x7e0, 0x7f2, 0x486] {
            assert_eq!(at(place(failed), |_| {}), Reached::Failed, "{failed:#x}");
        }
        let stores = [0x730, 0x731, 0x736].map(|at| (at, 0)).into_iter();
        for (ip, stored) in stores.chain((0..15).map(|count| (0x738 + 4 * count, count as usize + 1))) {
            assert_eq!(at(place(ip), |_| {}), run(stored, false, false), "{ip:#x}");
        }
        for (ip, spec_ctrl) in [
            (0x772, false),
            (0x791, false),
            (0x7c2, false),
            (0x7c4, false),
            (0x610, false),
            (0x630, false),
            (0x637, true),
            (0x66d, true),
            (0x7c9, true),
            (0x7ce, true),
            (0x7d1, true),
        ] {
            assert_eq!(at(place(ip), cleared), run(15, false, spec_ctrl), "{ip:#x}");
            // The processor did not take the guest, and rbx says so.
            assert_eq!(
                at(place(ip), |noted| {
                    cleared(noted);
                    noted.registers[3] = 1;
                }),
                Reached::Failed,
                "{ip:#x}"
            );
        }
        for (ip, cr2) in [
            (0x7d2, false),
            (0x7db, false),
            (0x2a6, false),
            (0x2c1, false),
            (0x2c8, true),
            (0x35c, true),
            (0x37c, true),
        ] {
            assert_eq!(at(place(ip), cleared), run(15, cr2, true), "{ip:#x}");
        }
        for ip in [0x7d2, 0x7db, 0x2a6] {
            assert_eq!(
                at(place(ip), |noted| {
                    cleared(noted);
                    noted.registers[0] = 1;
                }),
                Reached::Failed,
                "{ip:#x}"
            );
        }
        // Anywhere else in the kernel, whatever an earlier call left on the stack.
        assert_eq!(at(0x10_0000, |noted| noted.top = VMEXIT + 0x99), Reached::NotRun);
    }

    #[test]
    fn what_they_call_is_told_by_who_called_it() {
        let from = |name: &str, back: i64, change: fn(&mut Noted)| {
            let mut noted = noted(0xffff_ffff_8200_0000, &[]);
            noted.registers = [0; 16];
            noted.top = VMEXIT.wrapping_add_signed(back);
            change(&mut noted);
            reached(&noted, VMEXIT, name)
        };
        let out = Reached::Run { stored: 15, cr2: false, spec_ctrl: true };
        assert_eq!(from("clear_bhb_loop+0x40/0xa0", 0, |_| {}), out);
        assert_eq!(from("clear_bhb_loop+0x40/0xa0", 0, |noted| noted.registers[3] = 1), Reached::Failed);
        for thunk in ["__x86_return_thunk+0x0/0x10", "its_return_thunk+0x0/0x10"] {
            assert_eq!(from(thunk, 0x99, |_| {}), out);
            assert_eq!(from(thunk, 0x2a6 - 0x730, |_| {}), out);
            assert_eq!(from(thunk, 0x2a6 - 0x730, |noted| noted.registers[0] = 1), Reached::Failed);
            assert_eq!(from(thunk, 0x270 - 0x730, |_| {}), Reached::NotRun);
            assert_eq!(from(thunk, 0x10_0000, |_| {}), Reached::NotRun);
        }
        assert_eq!(from("schedule+0x0/0x10", 0x99, |_| {}), Reached::NotRun);
        assert_eq!(from("call_depth_return_thunk+0x0/0x10", 0x99, |_| {}), Reached::Unknown);
    }

    fn found<'a>(names: &'a Places, own: &'a [u8], noted: Noted, place: &str) -> Result<Vmx<'a>, String> {
        Vmx::find(Object { names, bytes: own }, noted.as_bytes(), place, true)
    }

    fn made(names: &Places, members: &[(Name, u64)]) -> Vec<u8> {
        let mut own = vec![0; names.at(VMX).size as usize];
        for (name, value) in members {
            let place = names.at(*name);
            let (at, size) = (place.at as usize, (place.size as usize).min(8));
            own[at..at + size].copy_from_slice(&value.to_le_bytes()[..size]);
        }
        own
    }

    #[test]
    fn registers_are_taken_from_where_the_stop_left_them() {
        let names = made_up_for(Maker::Intel);
        let bytes = made(&names, &[(VMX_EXIT, NOT_RUN.into()), (VMX_SPEC_CTRL, 0x99)]);
        let vcpu = vec![0; names.at(VCPU).size as usize];
        let vcpu = Object { names: &names, bytes: &vcpu };
        let fields = [(field::RSP, 0x51), (field::RIP, 0x1b)];
        let read = |ip: u64, name| {
            let mut noted = noted(VMEXIT + ip, &fields);
            noted.top = 0xa11;
            found(&names, &bytes, noted, "x").expect("it can be told").register(&vcpu, name)
        };
        assert_eq!([RAX, RCX, RBP, R15].map(|name| read(0, name)), [0x100, 0x101, 0x105, 0x10f].map(Some));
        // On its way over the stack, and then stored.
        assert_eq!([0x1, 0x6, 0x8].map(|ip| read(ip, RAX)), [Some(0x100), Some(0xa11), None]);
        assert_eq!([RCX, RDX].map(|name| read(0xc, name)), [None, Some(0x102)]);
        assert_eq!([RSP, RIP].map(|name| read(0, name)), [Some(0x51), Some(0x1b)]);
        assert_eq!([R14, R15].map(|name| read(0x3c, name)), [None, Some(0x10f)]);
        assert_eq!([RAX, R15].map(|name| read(0x40, name)), [None, None]);
        let at_exit = found(&names, &bytes, noted(VMEXIT, &fields), "x").expect("it can be told");
        assert_eq!((at_exit.spec_ctrl(), at_exit.not_run()), (Ok(0x5c), false));
        // This kernel writes over it before anything can be told.
        let mut own_ibrs = noted(VMEXIT, &fields);
        own_ibrs.flags |= IBRS;
        assert!(found(&names, &bytes, own_ibrs, "x").expect("it can be told").spec_ctrl().is_err());
        // And where the guest cannot write it, KVM has it always.
        let mut its_none = noted(VMEXIT, &fields);
        its_none.flags = 0;
        assert_eq!(found(&names, &bytes, its_none, "x").expect("it can be told").spec_ctrl(), Ok(0x99));
    }

    #[test]
    fn what_cannot_be_told_is_refused_with_its_reason() {
        let names = made_up_for(Maker::Intel);
        let marked = made(&names, &[(VMX_EXIT, NOT_RUN.into())]);
        let refused = |own: &[u8], change: fn(&mut Noted)| {
            let mut noted = noted(VMEXIT, &[]);
            change(&mut noted);
            found(&names, own, noted, "x").and_then(|vmx| vmx.refuse().and_then(|()| vmx.all_read())).expect_err("no")
        };
        let read = |own: &[u8]| refused(own, |_| {});
        assert!(refused(&marked, |noted| (noted.read, noted.silent) = (0, 1)).contains("processor 0 holds a part"));
        assert!(refused(&marked, |noted| noted.read = 0).contains("could not be read"));
        assert!(
            refused(&marked, |noted| (noted.read, noted.loaded_on, noted.silent) = (0, NOWHERE, 2)).contains("2 of")
        );
        assert!(refused(&marked, |noted| noted.noted = 0).contains("did not write them down"));
        assert!(refused(&marked, |noted| noted.ip = 0).contains("between KVM and the guest"));
        assert!(refused(&marked, |noted| noted.ip = VMEXIT - 0x15).contains("did not take it"));
        // Somewhere else, but on a stack of the processor's own: what lies below that may be between KVM and the guest.
        assert!(refused(&marked, |noted| (noted.ip, noted.flags) = (0x1000, NESTED)).contains("cannot be told"));
        assert!(refused(&marked, |noted| noted.count = 1000).contains("1000 fields"));
        for (name, value, why) in [
            (VMX_FAIL, 1, "did not take it"),
            (VMX_EXIT, 0x8000_0021, "did not take it"),
            (VMX_EXIT, 2, "shutting down"),
            (VMX_NESTED, 1, "machines of its own"),
            (VMX_REAL_MODE, 1, "in the processor's place"),
            (VMX_EMULATES, 1, "in the processor's place"),
            // Nothing is wrong with this one but that its fields are not there.
            (VMX_EXIT, 12, "0x6822 of its control structure"),
        ] {
            let error = read(&made(&names, &[(name, value)]));
            assert!(error.contains(why), "{error}");
        }
    }

    #[test]
    fn segments_are_as_kvm_shows_them() {
        let names = made_up_for(Maker::Intel);
        let own = made(&names, &[(VMX_EXIT, 12)]);
        // Read off a 64-bit Linux in its kernel: CS 0x10, TR 0x40, and an LDTR that is not used.
        let fields = [
            (field::SELECTOR + 2, 0x10),
            (field::LIMIT + 2, 0xffff_ffff),
            (field::ATTRIBUTES + 2, 0xa09b),
            (field::BASE + 2, 0),
            (field::SELECTOR + 14, 0x40),
            (field::LIMIT + 14, 0x4087),
            (field::ATTRIBUTES + 14, 0x8b),
            (field::BASE + 14, 0xfffe_0000),
            (field::SELECTOR + 12, 0),
            (field::LIMIT + 12, 0),
            (field::ATTRIBUTES + 12, 0x1_0000),
            (field::BASE + 12, 0),
        ];
        let vmx = found(&names, &own, noted(0, &fields), "x").expect("it can be told");
        let code = vmx.segment(Segment::Cs);
        assert_eq!((code.selector, code.limit, code.type_, code.s, code.dpl), (0x10, u32::MAX, 11, 1, 0));
        assert_eq!((code.present, code.l, code.db, code.g, code.unusable), (1, 1, 0, 1, 0));
        let task = vmx.segment(Segment::Tr);
        assert_eq!((task.base, task.limit, task.type_, task.s, task.present), (0xfffe_0000, 0x4087, 11, 0, 1));
        let none = vmx.segment(Segment::Ldtr);
        assert_eq!((none.unusable, none.present), (1, 0));
        assert_eq!(vmx.all_read(), Ok(()));
    }

    #[test]
    fn an_nmi_that_was_not_done_with_is_not_forgotten() {
        let names = made_up_for(Maker::Intel);
        const NMI: u64 = 0x8000_0202;
        const PAGE_FAULT: u64 = 0x8000_0b0e;
        const RETURNED: u64 = 1 << 12;
        for (reason, state, event, left_over, qualification, has_run, masked) in [
            (12, 0, 0, 0, 0, true, false),
            (12, 8, 0, 0, 0, true, true),
            // Its return faulted, which had ended the mask already.
            (0, 0, PAGE_FAULT | RETURNED, 0, 0, true, true),
            (0, 0, PAGE_FAULT | RETURNED, 0, 0, false, false),
            (0, 0, PAGE_FAULT, 0, 0, true, false),
            (0, 0, 0x8000_0b08 | RETURNED, 0, 0, true, false),
            (48, 0, 0, 0, RETURNED, true, true),
            (30, 0, 0, 0, RETURNED, true, false),
            // It was on its way in: it comes again and must not wait for itself.
            (48, 8, 0, NMI, 0, true, false),
            (48, 8, 0, 0x8000_00ec, 0, true, true),
        ] {
            let own = made(&names, &[(VMX_EXIT, reason)]);
            let fields = [
                (field::INTERRUPTIBILITY, state),
                (field::EXIT_EVENT, event),
                (field::LEFT_OVER, left_over),
                (field::EXIT_QUALIFICATION, qualification),
            ];
            let vmx = found(&names, &own, noted(0, &fields), "x").expect("it can be told");
            assert_eq!(vmx.nmi_masked(true, has_run), masked, "{reason} {state} {event:#x} {left_over:#x}");
        }
    }

    #[test]
    fn kernel_gs_is_the_guests_and_not_the_servers() {
        let names = made_up_for(Maker::Intel);
        const HOSTS: u64 = 0x7f00_0000_0000;
        let gs = |loaded, now, at_work, out, place: &str| {
            let members = [(VMX_GUEST_LOADED, loaded), (VMX_KERNEL_GS, 0x77), (VMX_HOST_KERNEL_GS, HOSTS)];
            let own = made(&names, &members);
            let mut noted = noted(0, &[]);
            noted.kernel_gs = now;
            found(&names, &own, noted, place).expect("it can be told").kernel_gs(at_work, out)
        };
        assert_eq!(gs(0, HOSTS, true, false, "x"), Ok(0x77));
        assert_eq!(gs(1, 0x65, true, false, "x"), Ok(0x65));
        assert_eq!(gs(1, 0x65, false, true, "x"), Ok(0x65));
        // The guest had the same value as the server's program. While KVM is at work that is no doubt.
        assert_eq!(gs(1, HOSTS, true, false, "x"), Ok(HOSTS));
        // KVM puts it away: until it is stored it is in the processor, and then in its field.
        let switch = |at| format!("vmx_prepare_switch_to_host+{at}/0x110");
        assert_eq!(gs(1, HOSTS, true, true, &switch("0x60")), Ok(HOSTS));
        assert_eq!(gs(1, HOSTS, true, true, &switch("0xaf")), Ok(0x77));
        assert!(gs(1, HOSTS, true, true, "schedule+0x1/0x2").is_err());
    }

    #[test]
    fn a_register_for_programs_is_found_by_its_number() {
        let names = made_up_for(Maker::Intel);
        let mut own = made(&names, &[(VMX_EXIT, 12)]);
        let size = names.at(SHARED).size;
        for (slot, value) in [(0u32, 0x47u64), (1, 0x5e), (2, 7), (3, 0xbad)] {
            let at = (names.at(VMX_SHARED).at + slot * size + names.at(SHARED_VALUE).at) as usize;
            own[at..at + 8].copy_from_slice(&value.to_le_bytes());
        }
        let vmx = found(&names, &own, noted(0, &[]), "x").expect("it can be told");
        assert_eq!([0xc000_0084, 0xc000_0082, 0xc000_0103].map(|index| vmx.shared(index)), [0x47, 0x5e, 7]);
        // This server has none of the last two.
        assert_eq!([0x122, 0].map(|index| vmx.shared(index)), [0, 0]);
    }
}
