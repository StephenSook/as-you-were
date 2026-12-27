//! The model specific registers: every one that KVM lists as part of a machine's state, from where KVM keeps it.

use crate::names::*;
use crate::record::SPEC_CTRL;
use crate::saved;
use crate::state::Processor;
use crate::xsave::Supervisor;

/// Those of KVM's own and of the Hyper-V interface have no name here but KVM's (asm/kvm_para.h, asm/hyperv.h).
pub fn all(processor: &Processor<'_>, supervisor: &Supervisor, deadline: u64) -> Result<Vec<saved::Msr>, String> {
    let list = &processor.record.names.msrs;
    list.iter()
        .map(|index| {
            let data = one(processor, supervisor, deadline, *index).ok_or_else(|| unknown(*index))?;
            Ok(saved::Msr { index: *index, data })
        })
        .collect()
}

/// What the processor notes of its last branches, and the switch that asks for it. KVM lists them as part of a machine since
/// Linux 7.0, and takes them back since then. In 6.17 it has them too, but the last four can only be read there.
const BRANCHES: [(u32, Name); 5] = [
    (0x1d9, VMCB_DEBUGCTL),
    (0x1db, VMCB_BRANCH_FROM),
    (0x1dc, VMCB_BRANCH_TO),
    (0x1dd, VMCB_EXCEPTION_FROM),
    (0x1de, VMCB_EXCEPTION_TO),
];

/// The first of those that has a value while this kernel's KVM does not list it: the machine would go on with 0 there, and
/// nothing would say so.
pub fn lost(processor: &Processor<'_>) -> Option<u32> {
    let listed = &processor.record.names.msrs;
    let of = |name| processor.vmcb.get(name);
    BRANCHES.iter().find(|(index, name)| !listed.contains(index) && of(*name) != 0).map(|(index, _)| *index)
}

fn unknown(index: u32) -> String {
    format!("KVM lists the register {index:#x} as part of a machine, and it is not known here where it keeps it")
}

/// Whether each of them can be read from a record. The first that cannot is the error.
pub fn check(list: &[u32]) -> Result<(), String> {
    list.iter().find(|index| !known(**index)).map_or(Ok(()), |index| Err(unknown(*index)))
}

/// Where KVM keeps a register.
#[derive(Clone, Copy)]
enum Kept {
    /// In the control block, where the processor itself keeps it while the guest runs.
    Vmcb(Name),
    Svm(Name),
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

fn place(index: u32) -> Option<Kept> {
    use Kept::*;
    Some(match index {
        0x10 | 0x48 | 0x175 | 0x176 | 0x6e0 => Made,
        0x11 | 0x4b56_4d00 => Kvm(KVM_WALL_CLOCK),
        0x12 | 0x4b56_4d01 => Vcpu(VCPU_TIME),
        0x34 => Vcpu(VCPU_SMI_COUNT),
        0x3b => Vcpu(VCPU_TSC_ADJUST),
        0x8b => Vcpu(VCPU_MICROCODE),
        0x9e => Vcpu(VCPU_SMBASE),
        // Intel's performance counters, which KVM lists and an AMD processor does not have.
        0xc1 | 0xc2 | 0x186 | 0x187 => Always(0),
        0xce => Vcpu(VCPU_PLATFORM_INFO),
        0x10a => Vcpu(VCPU_ARCH_CAPABILITIES),
        0x140 => Vcpu(VCPU_MISC_FEATURES),
        0x174 => Vmcb(VMCB_SYSENTER_CS),
        0x17a => Vcpu(VCPU_MCG_STATUS),
        0x17b => Vcpu(VCPU_MCG_CTL),
        0x1a0 => Vcpu(VCPU_MISC_ENABLE),
        0x1c4 => Fpstate(FPSTATE_XFD),
        0x1c5 => Vcpu(VCPU_XFD_ERR),
        0x1d9 => Vmcb(VMCB_DEBUGCTL),
        0x1db => Vmcb(VMCB_BRANCH_FROM),
        0x1dc => Vmcb(VMCB_BRANCH_TO),
        0x1dd => Vmcb(VMCB_EXCEPTION_FROM),
        0x1de => Vmcb(VMCB_EXCEPTION_TO),
        0x1fc => Vcpu(VCPU_POWER_CTL),
        0x277 => Vcpu(VCPU_PAT),
        0x345 => Vcpu(VCPU_PERF_CAPABILITIES),
        0x6a0 | 0x6a4..=0x6a7 => Made,
        0x6a2 => Vmcb(VMCB_S_CET),
        0x6a8 => Vmcb(VMCB_ISST),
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
        0xc001_0015 => Vcpu(VCPU_HWCR),
        0xc001_0114 => Svm(SVM_VM_CR),
        0xc001_0117 => Svm(SVM_HSAVE),
        0xc001_011f => Svm(SVM_VIRT_SPEC_CTRL),
        0xc001_0140 => Vcpu(VCPU_OSVW_LENGTH),
        0xc001_0141 => Vcpu(VCPU_OSVW_STATUS),
        0xc001_1029 => Svm(SVM_DE_CFG),
        _ => return None,
    })
}

pub fn known(index: u32) -> bool {
    place(index).is_some()
}

fn one(processor: &Processor<'_>, supervisor: &Supervisor, deadline: u64, index: u32) -> Option<u64> {
    let hv = processor.hyperv;
    Some(match place(index)? {
        Kept::Vmcb(name) => processor.vmcb.get(name),
        Kept::Svm(name) => processor.svm.get(name),
        Kept::Vcpu(name) => processor.vcpu.get(name),
        Kept::Fpstate(name) => processor.fpstate.get(name),
        Kept::Kvm(name) => processor.machine.kvm.get(name),
        Kept::Hv(name) => processor.machine.kvm.inner(KVM_HYPERV).get(name),
        Kept::HvVcpu(name) => hv.map_or(0, |hv| hv.get(name)),
        Kept::Always(value) => value,
        Kept::Made => made(processor, supervisor, deadline, index)?,
    })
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

    /// Every register that the KVM of this computer lists. It runs where there is one with an AMD processor.
    #[test]
    fn every_register_that_kvm_lists_is_known() {
        let Ok(kvm) = std::fs::File::open("/dev/kvm") else {
            println!("NOT RUN: there is no /dev/kvm");
            return;
        };
        let list = crate::device::msrs(&kvm).expect("KVM's list");
        assert!(list.len() > 50, "only {} registers", list.len());
        let missing: Vec<_> = list.iter().filter(|index| !known(**index)).map(|index| format!("{index:#x}")).collect();
        assert_eq!(missing, Vec::<String>::new());
        assert_eq!(size_of::<kvm_msr_list>(), 4);
        println!("{} registers", list.len());
    }

    #[test]
    fn one_that_is_not_known_is_named() {
        assert_eq!(check(&[0x10, 0xc000_0081]), Ok(()));
        assert!(check(&[0x10, 0x1234]).expect_err("0x1234 is none").contains("0x1234"));
    }
}
