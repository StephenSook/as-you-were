//! The model specific registers: every one that KVM lists as part of a machine's state, from where KVM keeps it.

use crate::names::*;
use crate::record::{Object, SPEC_CTRL};
use crate::saved;
use crate::state::Processor;
use crate::vmx::{Vmx, field};
use crate::xsave::Supervisor;
use kvm_bindings::kvm_cpuid_entry2;

/// Those of KVM's own and of the Hyper-V interface have no name here but KVM's (asm/kvm_para.h, asm/hyperv.h).
pub fn all(processor: &Processor<'_>, supervisor: &Supervisor, deadline: u64) -> Result<Vec<saved::Msr>, String> {
    let list = &processor.record.names.msrs;
    list.iter()
        .filter(|index| !left_out(processor, **index))
        .map(|index| Ok(saved::Msr { index: *index, data: one(processor, supervisor, deadline, *index)? }))
        .collect()
}

/// KVM lists the abilities of Intel's processors to run machines, and answers for none of them when the machine is not
/// shown that its processor can. Then they are not in a saved state either, and KVM would not take them back.
fn left_out(processor: &Processor<'_>, index: u32) -> bool {
    processor.vmx.is_some() && ABILITIES_OF_VMX.contains(&index) && !shown(processor, 1, |leaf| leaf.ecx >> 5)
}

const ABILITIES_OF_VMX: std::ops::RangeInclusive<u32> = 0x480..=0x491;

/// Whether the machine is shown a feature of its processor.
fn shown(processor: &Processor<'_>, function: u32, bit: impl Fn(&kvm_cpuid_entry2) -> u32) -> bool {
    processor.cpuid.iter().any(|leaf| leaf.function == function && leaf.index == 0 && bit(leaf) & 1 != 0)
}

fn unknown(index: u32) -> String {
    format!("KVM lists the register {index:#x} as part of a machine, and it is not known here where it keeps it")
}

/// Whether each of them can be read from a record. The first that cannot is the error.
pub fn check(maker: Maker, list: &[u32]) -> Result<(), String> {
    list.iter().find(|index| place(maker, **index).is_none()).map_or(Ok(()), |index| Err(unknown(*index)))
}

/// Where KVM keeps a register.
#[derive(Clone, Copy)]
enum Kept {
    /// In the control block, where the processor itself keeps it while the guest runs.
    Vmcb(Name),
    Svm(Name),
    /// The same two of an Intel processor. The first is a field's number.
    Vmcs(u32),
    Vmx(Name),
    /// Among those that KVM leaves loaded for programs of the server (vmx.rs).
    Shared,
    Vcpu(Name),
    Fpstate(Name),
    Kvm(Name),
    /// Of the Hyper-V interface: the machine's, and the processor's, with what KVM answers before it is used.
    Hv(Name),
    HvVcpu(Name),
    /// KVM answers this whatever was written.
    Always(u64),
    /// Worked out below.
    Made,
}

fn place(maker: Maker, index: u32) -> Option<Kept> {
    common(index).or_else(|| match maker {
        Maker::Amd => of_amd(index),
        Maker::Intel => of_intel(index),
    })
}

fn common(index: u32) -> Option<Kept> {
    use Kept::*;
    Some(match index {
        0x10 | 0x6e0 => Made,
        0x11 | 0x4b56_4d00 => Kvm(KVM_WALL_CLOCK),
        0x12 | 0x4b56_4d01 => Vcpu(VCPU_TIME),
        0x34 => Vcpu(VCPU_SMI_COUNT),
        0x3b => Vcpu(VCPU_TSC_ADJUST),
        0x8b => Vcpu(VCPU_MICROCODE),
        0x9e => Vcpu(VCPU_SMBASE),
        0xce => Vcpu(VCPU_PLATFORM_INFO),
        0x140 => Vcpu(VCPU_MISC_FEATURES),
        0x17a => Vcpu(VCPU_MCG_STATUS),
        0x17b => Vcpu(VCPU_MCG_CTL),
        0x1a0 => Vcpu(VCPU_MISC_ENABLE),
        0x1c4 => Fpstate(FPSTATE_XFD),
        0x1c5 => Vcpu(VCPU_XFD_ERR),
        0x1fc => Vcpu(VCPU_POWER_CTL),
        0x277 => Vcpu(VCPU_PAT),
        0x6a0 | 0x6a4..=0x6a7 => Made,
        0xda0 => Vcpu(VCPU_XSS),
        0x4000_0000 => Hv(HV_GUEST_OS),
        0x4000_0001 => Hv(HV_HYPERCALL),
        0x4000_0002 | 0x4000_0010 | 0x4000_0020 | 0x4000_0022 | 0x4000_0023 => Made,
        0x4000_0003 | 0x4000_0084 => Always(0),
        0x4000_0021 => Hv(HV_TSC_PAGE),
        0x4000_0073 => HvVcpu(HV_VCPU_APIC),
        0x4000_0080 => HvVcpu(HV_VCPU_CONTROL),
        0x4000_0081 => HvVcpu(HV_VCPU_VERSION),
        0x4000_0082 => HvVcpu(HV_VCPU_EVENTS),
        0x4000_0083 => HvVcpu(HV_VCPU_MESSAGES),
        0x4000_0090..=0x4000_009f | 0x4000_00b0..=0x4000_00b7 | 0x4000_0100..=0x4000_0104 => Made,
        0x4000_00f1 => Hv(HV_DEBUG_CONTROL),
        0x4000_00f2 => Hv(HV_DEBUG_STATUS),
        0x4000_00f3 => Hv(HV_DEBUG_SEND),
        0x4000_00f4 => Hv(HV_DEBUG_RECEIVE),
        0x4000_00f5 => Hv(HV_DEBUG_PENDING),
        0x4000_00ff => Hv(HV_DEBUG_OPTIONS),
        0x4000_0105 => Hv(HV_CRASH_CONTROL),
        0x4000_0106 => Hv(HV_REENLIGHTENMENT),
        0x4000_0107 => Hv(HV_TSC_EMULATION),
        0x4000_0108 => Hv(HV_TSC_EMULATION_STATUS),
        0x4000_0118 => Hv(HV_INVARIANT_TSC),
        0x4b56_4d02 => Vcpu(VCPU_ASYNC),
        0x4b56_4d03 => Vcpu(VCPU_STEAL),
        0x4b56_4d04 => Vcpu(VCPU_OFFER),
        0x4b56_4d05 => Vcpu(VCPU_POLL),
        0x4b56_4d06 => Vcpu(VCPU_ASYNC_VECTOR),
        0x4b56_4d07 => Always(0),
        0xc001_0015 => Vcpu(VCPU_HWCR),
        _ => return None,
    })
}

fn of_amd(index: u32) -> Option<Kept> {
    use Kept::*;
    Some(match index {
        0x48 | 0x175 | 0x176 => Made,
        // Intel's performance counters, which KVM lists and an AMD processor does not have.
        0xc1 | 0xc2 | 0x186 | 0x187 => Always(0),
        0x10a => Vcpu(VCPU_ARCH_CAPABILITIES),
        0x174 => Vmcb(VMCB_SYSENTER_CS),
        0x1d9 => Vmcb(VMCB_DEBUGCTL),
        0x1db => Vmcb(VMCB_BRANCH_FROM),
        0x1dc => Vmcb(VMCB_BRANCH_TO),
        0x1dd => Vmcb(VMCB_EXCEPTION_FROM),
        0x1de => Vmcb(VMCB_EXCEPTION_TO),
        0x345 => Vcpu(VCPU_PERF_CAPABILITIES),
        0x6a2 => Vmcb(VMCB_S_CET),
        0x6a8 => Vmcb(VMCB_ISST),
        0xc000_0081 => Vmcb(VMCB_STAR),
        0xc000_0082 => Vmcb(VMCB_LSTAR),
        0xc000_0083 => Vmcb(VMCB_CSTAR),
        0xc000_0084 => Vmcb(VMCB_SFMASK),
        0xc000_0102 => Vmcb(VMCB_KERNEL_GS),
        0xc000_0103 => Svm(SVM_TSC_AUX),
        0xc000_0104 => Svm(SVM_TSC_RATIO),
        0xc000_0300 => Vcpu(VCPU_COUNTERS_STATUS),
        0xc000_0301 => Vcpu(VCPU_COUNTERS_CONTROL),
        0xc000_0302 | 0xc000_0303 => Always(0),
        0xc001_0000..=0xc001_0007 | 0xc001_0200..=0xc001_020b => Made,
        0xc001_0114 => Svm(SVM_VM_CR),
        0xc001_0117 => Svm(SVM_HSAVE),
        0xc001_011f => Svm(SVM_VIRT_SPEC_CTRL),
        0xc001_0140 => Vcpu(VCPU_OSVW_LENGTH),
        0xc001_0141 => Vcpu(VCPU_OSVW_STATUS),
        0xc001_1029 => Svm(SVM_DE_CFG),
        _ => return None,
    })
}

fn of_intel(index: u32) -> Option<Kept> {
    use Kept::*;
    Some(match index {
        0x3a => Vmx(VMX_FEATURES),
        0x48 | 0x10a | 0x1d9 | 0x345 | 0xc000_0102 => Made,
        0xe1 => Vmx(VMX_UMWAIT),
        0xc1..=0xc8 | 0x186..=0x18d | 0x309..=0x30b => Made,
        0x122 | 0xc000_0081..=0xc000_0084 | 0xc000_0103 => Shared,
        0x174 => Vmcs(field::SYSENTER_CS),
        0x175 => Vmcs(field::SYSENTER_ESP),
        0x176 => Vmcs(field::SYSENTER_EIP),
        // The branches that a guest may have recorded are not among what KVM keeps of it.
        0x1db..=0x1de => Always(0),
        0x38d => Vcpu(VCPU_FIXED_CONTROL),
        0x38e => Vcpu(VCPU_COUNTERS_STATUS),
        0x38f => Vcpu(VCPU_COUNTERS_CONTROL),
        0x3f1 => Vcpu(VCPU_SAMPLES),
        0x3f2 => Vcpu(VCPU_SAMPLES_DATA),
        0x480 | 0x485 | 0x486 | 0x488 | 0x48a..=0x491 => Made,
        0x4d0 => Vcpu(VCPU_MCG_EXT_CTL),
        0x600 => Vcpu(VCPU_SAMPLES_AREA),
        0x6a2 => Vmcs(field::S_CET),
        0x6a8 => Vmcs(field::SSP_TABLE),
        0xd90 => Vmcs(field::BOUNDS),
        // AMD's performance counters and its place for machines, which some hypervisors let an Intel processor have.
        0xc000_0300..=0xc000_0303 | 0xc001_0000..=0xc001_0007 | 0xc001_0117 | 0xc001_0200..=0xc001_020b => Always(0),
        _ => return None,
    })
}

fn one(processor: &Processor<'_>, supervisor: &Supervisor, deadline: u64, index: u32) -> Result<u64, String> {
    let hv = processor.hyperv;
    let vmx = processor.vmx.as_ref();
    let kept = place(processor.record.names.build.maker, index).ok_or_else(|| unknown(index))?;
    Ok(match kept {
        Kept::Vmcb(name) => processor.vmcb.get(name),
        Kept::Svm(name) => processor.svm.get(name),
        Kept::Vmcs(field) => vmx.map_or(0, |vmx| vmx.get(field)),
        Kept::Vmx(name) => vmx.map_or(0, |vmx| vmx.own(name)),
        Kept::Shared => vmx.map_or(0, |vmx| vmx.shared(index)),
        Kept::Vcpu(name) => processor.vcpu.get(name),
        Kept::Fpstate(name) => processor.fpstate.get(name),
        Kept::Kvm(name) => processor.machine.kvm.get(name),
        Kept::Hv(name) => processor.machine.kvm.inner(KVM_HYPERV).get(name),
        Kept::HvVcpu(name) => hv.map_or(0, |hv| hv.get(name)),
        Kept::Always(value) => value,
        Kept::Made => match vmx.map(|vmx| made_of_intel(processor, vmx, index)) {
            Some(Some(made)) => made?,
            _ => made(processor, supervisor, deadline, index).ok_or_else(|| unknown(index))?,
        },
    })
}

/// Those that are worked out in another way than on AMD's processors.
fn made_of_intel(processor: &Processor<'_>, vmx: &Vmx<'_>, index: u32) -> Option<Result<u64, String>> {
    let vcpu = &processor.vcpu;
    let width = |fixed: usize| vcpu.long(VCPU_COUNTERS_WIDTH, fixed);
    let count =
        |counter: Object<'_>, width| counter.get(COUNTER_VALUE).wrapping_add(counter.get(COUNTER_EMULATED)) & width;
    let counter = |array, at: u32| vcpu.element(array, COUNTER, at as usize);
    Some(Ok(match index {
        0x48 => return Some(vmx.spec_ctrl()),
        // KVM keeps what these say for itself and answers 0 when the machine is not shown them.
        0x10a if !shown(processor, 7, |leaf| leaf.edx >> 29) => 0,
        0x10a => vcpu.get(VCPU_ARCH_CAPABILITIES),
        0x345 if !shown(processor, 1, |leaf| leaf.ecx >> 15) => 0,
        0x345 => vcpu.get(VCPU_PERF_CAPABILITIES),
        0xc1..=0xc8 => counter(VCPU_COUNTERS, index - 0xc1).map_or(0, |counter| count(counter, width(0))),
        0x186..=0x18d => counter(VCPU_COUNTERS, index - 0x186).map_or(0, |counter| counter.get(COUNTER_SELECT)),
        0x309..=0x30b => counter(VCPU_FIXED_COUNTERS, index - 0x309).map_or(0, |counter| count(counter, width(1))),
        // One bit of it is KVM's own.
        0x1d9 => vmx.get(field::DEBUGCTL) & !(1 << 14),
        0x480 => vmx.ability(ABILITIES_BASIC),
        0x485 => vmx.abilities(ABILITIES_MISC_LOW, ABILITIES_MISC_HIGH),
        0x486 => vmx.ability(ABILITIES_CR0),
        0x488 => vmx.ability(ABILITIES_CR4),
        0x48a => vmx.ability(ABILITIES_ENUM),
        0x48b => vmx.abilities(ABILITIES_SECOND_LOW, ABILITIES_SECOND_HIGH),
        0x48c => vmx.abilities(ABILITIES_EPT, ABILITIES_VPID),
        0x48d => vmx.abilities(ABILITIES_PIN_LOW, ABILITIES_PIN_HIGH),
        0x48e => vmx.abilities(ABILITIES_FIRST_LOW, ABILITIES_FIRST_HIGH),
        0x48f => vmx.abilities(ABILITIES_EXIT_LOW, ABILITIES_EXIT_HIGH),
        0x490 => vmx.abilities(ABILITIES_ENTRY_LOW, ABILITIES_ENTRY_HIGH),
        0x491 => vmx.ability(ABILITIES_FUNCTIONS),
        0xc000_0102 => return Some(vmx.kernel_gs(processor.at_work(), vcpu.get(VCPU_SCHEDULED_OUT) != 0)),
        _ => return None,
    }))
}

fn made(processor: &Processor<'_>, supervisor: &Supervisor, deadline: u64, index: u32) -> Option<u64> {
    let bus = processor.machine.kvm.get(KVM_BUS_NS);
    let hv = processor.hyperv;
    // An AMD guest has 32 bits of these two in use, and KVM keeps the upper half for others beside them.
    let upper = |name| if amd(processor) { 0 } else { processor.svm.get(name) << 32 };
    let counter = |at: u32| processor.vcpu.element(VCPU_COUNTERS, COUNTER, at as usize);
    let counts = |at| {
        let counter = counter(at)?;
        // Of a counter that runs, this is what it had when KVM stopped it last.
        Some(counter.get(COUNTER_VALUE).wrapping_add(counter.get(COUNTER_EMULATED)) & ((1 << 48) - 1))
    };
    let selects = |at| counter(at).map(|counter| counter.get(COUNTER_SELECT));
    Some(match index {
        0x10 => processor.counter(),
        0x48 if processor.record.head.flags & SPEC_CTRL != 0 => processor.vmcb.get(VMCB_SPEC_CTRL),
        0x48 => processor.svm.get(SVM_SPEC_CTRL),
        0x175 => processor.vmcb.get(VMCB_SYSENTER_ESP) | upper(SVM_SYSENTER_ESP_HIGH),
        0x176 => processor.vmcb.get(VMCB_SYSENTER_EIP) & 0xffff_ffff | upper(SVM_SYSENTER_EIP_HIGH),
        0x6e0 => deadline,
        0x6a0 => supervisor.user_cet,
        0x6a4..=0x6a7 => supervisor.stacks[(index - 0x6a4) as usize],
        0x4000_0002 => hv.map_or(processor.vcpu.get(VCPU_ID), |hv| hv.get(HV_VCPU_INDEX)),
        0x4000_0010 => (processor.runtime() / 100).wrapping_add(hv.map_or(0, |hv| hv.get(HV_VCPU_RUNTIME))),
        0x4000_0020 => processor.machine.clock / 100,
        0x4000_0022 => processor.vcpu.get(VCPU_TSC_KHZ) * 1000,
        0x4000_0023 => 1_000_000_000u64.checked_div(bus).unwrap_or(0),
        0x4000_0090..=0x4000_009f => hv.map_or(1 << 16, |hv| hv.long(HV_VCPU_SOURCES, (index & 15) as usize)),
        0x4000_00b0..=0x4000_00b7 => match hv {
            None => 0,
            Some(hv) => {
                let timer = hv.element(HV_VCPU_TIMERS, HV_TIMER, (index >> 1 & 3) as usize)?;
                timer.get(if index & 1 == 0 { HV_TIMER_CONFIG } else { HV_TIMER_COUNT })
            }
        },
        0x4000_0100..=0x4000_0104 => processor.machine.kvm.inner(KVM_HYPERV).long(HV_CRASH, (index & 7) as usize),
        0xc001_0000..=0xc001_0003 => selects(index & 3).unwrap_or(0),
        0xc001_0004..=0xc001_0007 => counts(index & 3).unwrap_or(0),
        0xc001_0200..=0xc001_020b if index & 1 == 0 => selects((index - 0xc001_0200) / 2).unwrap_or(0),
        0xc001_0200..=0xc001_020b => counts((index - 0xc001_0200) / 2).unwrap_or(0),
        _ => return None,
    })
}

/// Whether the machine is shown an AMD processor, or one of Hygon's.
fn amd(processor: &Processor<'_>) -> bool {
    let first = processor.cpuid.iter().find(|leaf| leaf.function == 0);
    first.is_some_and(|leaf| [u32::from_le_bytes(*b"Auth"), u32::from_le_bytes(*b"Hygo")].contains(&leaf.ebx))
}

#[cfg(test)]
mod tests {
    use super::*;
    use kvm_bindings::kvm_msr_list;

    /// Every register that the KVM of this computer lists.
    #[test]
    fn every_register_that_kvm_lists_is_known() {
        let Ok(kvm) = std::fs::File::open("/dev/kvm") else {
            println!("NOT RUN: there is no /dev/kvm");
            return;
        };
        let list = crate::device::msrs(&kvm).expect("KVM's list");
        assert!(list.len() > 50, "only {} registers", list.len());
        let maker = crate::device::maker().unwrap_or_default();
        let missing = list.iter().filter(|index| place(maker, **index).is_none());
        let missing: Vec<_> = missing.map(|index| format!("{index:#x}")).collect();
        assert_eq!(missing, Vec::<String>::new());
        assert_eq!(size_of::<kvm_msr_list>(), 4);
        println!("{} registers with {}", list.len(), maker.module());
    }

    #[test]
    fn one_that_is_not_known_is_named() {
        for maker in [Maker::Amd, Maker::Intel] {
            assert_eq!(check(maker, &[0x10, 0xc000_0081]), Ok(()));
            assert!(check(maker, &[0x10, 0x1234]).expect_err("0x1234 is none").contains("0x1234"));
        }
        // A trace of the guest's own program, which is not kept.
        assert!(check(Maker::Intel, &[0x570]).expect_err("it is not kept").contains("0x570"));
    }
}
