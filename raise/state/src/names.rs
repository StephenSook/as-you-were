//! Every place in a struct of KVM or of the kernel that is used, by its name. No number here is a place: they come from
//! the type information of the kernel that runs, and one that is missing or has another size is refused by its name.

use crate::btf::{Btf, Place};
use crate::hex;
use std::cell::Cell;

/// A struct, a member of one, or a constant of an enumeration.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Name(usize);

impl Name {
    /// Its place in `ALL`.
    pub fn index(self) -> usize {
        self.0
    }
}

macro_rules! names {
    ($($id:ident $name:literal $size:literal)*) => {
        #[allow(clippy::upper_case_acronyms, non_camel_case_types)]
        enum At { $($id,)* }
        $(pub const $id: Name = Name(At::$id as usize);)*
        /// The name, and the size it has to have in bytes: 0 takes any.
        pub const ALL: &[(&str, u32)] = &[$(($name, $size),)*];
    };
}

names! {
    VCPU "kvm_vcpu" 0
    VCPU_KVM "kvm_vcpu.kvm" 8
    VCPU_ID "kvm_vcpu.vcpu_id" 4
    VCPU_MUTEX "kvm_vcpu.mutex" 0
    VCPU_RUN "kvm_vcpu.run" 8
    VCPU_MODE "kvm_vcpu.mode" 4
    VCPU_MMIO_NEEDED "kvm_vcpu.mmio_needed" 0
    VCPU_MMIO_PART "kvm_vcpu.mmio_cur_fragment" 0
    VCPU_MMIO_PARTS "kvm_vcpu.mmio_nr_fragments" 0
    VCPU_REGS "kvm_vcpu.arch.regs" 0
    VCPU_REGS_DIRTY "kvm_vcpu.arch.regs_dirty" 4
    VCPU_CR0 "kvm_vcpu.arch.cr0" 8
    VCPU_CR2 "kvm_vcpu.arch.cr2" 8
    VCPU_CR3 "kvm_vcpu.arch.cr3" 8
    VCPU_CR4 "kvm_vcpu.arch.cr4" 8
    VCPU_EFER "kvm_vcpu.arch.efer" 8
    VCPU_HFLAGS "kvm_vcpu.arch.hflags" 4
    VCPU_APIC_BASE "kvm_vcpu.arch.apic_base" 8
    VCPU_APIC "kvm_vcpu.arch.apic" 8
    VCPU_ATTENTION "kvm_vcpu.arch.apic_attention" 8
    VCPU_MP_STATE "kvm_vcpu.arch.mp_state" 4
    VCPU_PV_UNHALTED "kvm_vcpu.arch.pv.pv_unhalted" 1
    VCPU_STEAL "kvm_vcpu.arch.st.msr_val" 8
    VCPU_OFFER "kvm_vcpu.arch.pv_eoi.msr_val" 8
    VCPU_OFFER_AT "kvm_vcpu.arch.pv_eoi.data.hva" 8
    VCPU_OFFER_MAP "kvm_vcpu.arch.pv_eoi.data.generation" 8
    VCPU_ASYNC "kvm_vcpu.arch.apf.msr_en_val" 8
    VCPU_ASYNC_VECTOR "kvm_vcpu.arch.apf.msr_int_val" 8
    VCPU_POLL "kvm_vcpu.arch.msr_kvm_poll_control" 8
    VCPU_TIME "kvm_vcpu.arch.time" 8
    VCPU_MISC_ENABLE "kvm_vcpu.arch.ia32_misc_enable_msr" 8
    VCPU_SMBASE "kvm_vcpu.arch.smbase" 8
    VCPU_SMI_COUNT "kvm_vcpu.arch.smi_count" 8
    VCPU_SMI_PENDING "kvm_vcpu.arch.smi_pending" 1
    VCPU_TSC_OFFSET "kvm_vcpu.arch.l1_tsc_offset" 8
    VCPU_TSC_RATIO "kvm_vcpu.arch.l1_tsc_scaling_ratio" 8
    VCPU_TSC_KHZ "kvm_vcpu.arch.virtual_tsc_khz" 4
    VCPU_TSC_ADJUST "kvm_vcpu.arch.ia32_tsc_adjust_msr" 8
    VCPU_POWER_CTL "kvm_vcpu.arch.msr_ia32_power_ctl" 8
    VCPU_LEFT "kvm_vcpu.arch.last_guest_tsc" 8
    VCPU_NMIS_QUEUED "kvm_vcpu.arch.nmi_queued.counter" 4
    VCPU_NMIS_PENDING "kvm_vcpu.arch.nmi_pending" 4
    VCPU_NMI_INJECTED "kvm_vcpu.arch.nmi_injected" 1
    VCPU_DB "kvm_vcpu.arch.db" 32
    VCPU_DR6 "kvm_vcpu.arch.dr6" 8
    VCPU_DR7 "kvm_vcpu.arch.dr7" 8
    VCPU_DEBUG "kvm_vcpu.arch.switch_db_regs" 4
    VCPU_PAT "kvm_vcpu.arch.pat" 8
    VCPU_MCG_STATUS "kvm_vcpu.arch.mcg_status" 8
    VCPU_MCG_CTL "kvm_vcpu.arch.mcg_ctl" 8
    VCPU_MICROCODE "kvm_vcpu.arch.microcode_version" 8
    VCPU_ARCH_CAPABILITIES "kvm_vcpu.arch.arch_capabilities" 8
    VCPU_PERF_CAPABILITIES "kvm_vcpu.arch.perf_capabilities" 8
    VCPU_PLATFORM_INFO "kvm_vcpu.arch.msr_platform_info" 8
    VCPU_MISC_FEATURES "kvm_vcpu.arch.msr_misc_features_enables" 8
    VCPU_HWCR "kvm_vcpu.arch.msr_hwcr" 8
    VCPU_EXCEPTION_INJECTED "kvm_vcpu.arch.exception.injected" 1
    VCPU_EXCEPTION_PENDING "kvm_vcpu.arch.exception.pending" 1
    VCPU_EXCEPTION_HAS_ERROR "kvm_vcpu.arch.exception.has_error_code" 1
    VCPU_EXCEPTION_VECTOR "kvm_vcpu.arch.exception.vector" 1
    VCPU_EXCEPTION_ERROR "kvm_vcpu.arch.exception.error_code" 4
    VCPU_EXCEPTION_PAYLOAD "kvm_vcpu.arch.exception.payload" 8
    VCPU_EXCEPTION_HAS_PAYLOAD "kvm_vcpu.arch.exception.has_payload" 1
    VCPU_INTERRUPT_INJECTED "kvm_vcpu.arch.interrupt.injected" 1
    VCPU_INTERRUPT_SOFT "kvm_vcpu.arch.interrupt.soft" 1
    VCPU_INTERRUPT_VECTOR "kvm_vcpu.arch.interrupt.nr" 1
    VCPU_XCR0 "kvm_vcpu.arch.xcr0" 8
    VCPU_XCR0_ALLOWED "kvm_vcpu.arch.guest_supported_xcr0" 8
    VCPU_XSS "kvm_vcpu.arch.ia32_xss" 8
    VCPU_FPSTATE "kvm_vcpu.arch.guest_fpu.fpstate" 8
    VCPU_XFD_ERR "kvm_vcpu.arch.guest_fpu.xfd_err" 8
    VCPU_PKRU "kvm_vcpu.arch.pkru" 4
    VCPU_CPUID "kvm_vcpu.arch.cpuid_entries" 8
    VCPU_CPUID_COUNT "kvm_vcpu.arch.cpuid_nent" 4
    VCPU_PORT_COUNT "kvm_vcpu.arch.pio.count" 8
    VCPU_PORT "kvm_vcpu.arch.pio_data" 8
    VCPU_HYPERV "kvm_vcpu.arch.hyperv" 8
    VCPU_ENCRYPTED "kvm_vcpu.arch.guest_state_protected" 1
    VCPU_OSVW_LENGTH "kvm_vcpu.arch.osvw.length" 8
    VCPU_OSVW_STATUS "kvm_vcpu.arch.osvw.status" 8
    VCPU_COUNTERS "kvm_vcpu.arch.pmu.gp_counters" 0
    VCPU_COUNTERS_CONTROL "kvm_vcpu.arch.pmu.global_ctrl" 8
    VCPU_COUNTERS_STATUS "kvm_vcpu.arch.pmu.global_status" 8
    COUNTER "kvm_pmc" 0
    COUNTER_VALUE "kvm_pmc.counter" 8
    COUNTER_EMULATED "kvm_pmc.emulated_counter" 8
    COUNTER_SELECT "kvm_pmc.eventsel" 8
    COUNTER_EVENT "kvm_pmc.perf_event" 8

    SVM "vcpu_svm" 0
    SVM_VCPU "vcpu_svm.vcpu" 0
    SVM_VMCB "vcpu_svm.vmcb" 8
    SVM_VMCB_OWN "vcpu_svm.vmcb01.ptr" 8
    SVM_TSC_AUX "vcpu_svm.tsc_aux" 8
    SVM_SYSENTER_ESP_HIGH "vcpu_svm.sysenter_esp_hi" 4
    SVM_SYSENTER_EIP_HIGH "vcpu_svm.sysenter_eip_hi" 4
    SVM_TSC_RATIO "vcpu_svm.tsc_ratio_msr" 8
    SVM_SPEC_CTRL "vcpu_svm.spec_ctrl" 8
    SVM_VIRT_SPEC_CTRL "vcpu_svm.virt_spec_ctrl" 8
    SVM_DE_CFG "vcpu_svm.msr_decfg" 8
    SVM_NMI_MASKED "vcpu_svm.nmi_masked" 1
    SVM_STEPPING "vcpu_svm.nmi_singlestep" 1
    SVM_STEPPING_FLAGS "vcpu_svm.nmi_singlestep_guest_rflags" 8
    SVM_HSAVE "vcpu_svm.nested.hsave_msr" 8
    SVM_VM_CR "vcpu_svm.nested.vm_cr_msr" 8

    VMCB "vmcb" 0
    VMCB_INTERCEPTS "vmcb.control.intercepts" 0
    VMCB_EXIT "vmcb.control.exit_code" 0
    VMCB_LEFT_OVER "vmcb.control.exit_int_info" 4
    VMCB_LEFT_OVER_ERROR "vmcb.control.exit_int_info_err" 4
    VMCB_HANDED "vmcb.control.event_inj" 4
    VMCB_HANDED_ERROR "vmcb.control.event_inj_err" 4
    VMCB_INT_CTL "vmcb.control.int_ctl" 4
    VMCB_INT_STATE "vmcb.control.int_state" 4
    VMCB_ES "vmcb.save.es" 16
    VMCB_CS "vmcb.save.cs" 16
    VMCB_SS "vmcb.save.ss" 16
    VMCB_DS "vmcb.save.ds" 16
    VMCB_FS "vmcb.save.fs" 16
    VMCB_GS "vmcb.save.gs" 16
    VMCB_GDTR "vmcb.save.gdtr" 16
    VMCB_LDTR "vmcb.save.ldtr" 16
    VMCB_IDTR "vmcb.save.idtr" 16
    VMCB_TR "vmcb.save.tr" 16
    VMCB_CPL "vmcb.save.cpl" 1
    VMCB_CR0 "vmcb.save.cr0" 8
    VMCB_CR3 "vmcb.save.cr3" 8
    VMCB_DR6 "vmcb.save.dr6" 8
    VMCB_DR7 "vmcb.save.dr7" 8
    VMCB_RFLAGS "vmcb.save.rflags" 8
    VMCB_STAR "vmcb.save.star" 8
    VMCB_LSTAR "vmcb.save.lstar" 8
    VMCB_CSTAR "vmcb.save.cstar" 8
    VMCB_SFMASK "vmcb.save.sfmask" 8
    VMCB_KERNEL_GS "vmcb.save.kernel_gs_base" 8
    VMCB_SYSENTER_CS "vmcb.save.sysenter_cs" 8
    VMCB_SYSENTER_ESP "vmcb.save.sysenter_esp" 8
    VMCB_SYSENTER_EIP "vmcb.save.sysenter_eip" 8
    VMCB_DEBUGCTL "vmcb.save.dbgctl" 8
    VMCB_BRANCH_FROM "vmcb.save.br_from" 8
    VMCB_BRANCH_TO "vmcb.save.br_to" 8
    VMCB_EXCEPTION_FROM "vmcb.save.last_excp_from" 8
    VMCB_EXCEPTION_TO "vmcb.save.last_excp_to" 8
    VMCB_SPEC_CTRL "vmcb.save.spec_ctrl" 0
    VMCB_S_CET "vmcb.save.s_cet" 8
    VMCB_SSP "vmcb.save.ssp" 8
    VMCB_ISST "vmcb.save.isst_addr" 8
    SEGMENT_SELECTOR "vmcb_seg.selector" 2
    SEGMENT_ATTRIBUTES "vmcb_seg.attrib" 2
    SEGMENT_LIMIT "vmcb_seg.limit" 4
    SEGMENT_BASE "vmcb_seg.base" 8

    LAPIC "kvm_lapic" 0
    LAPIC_REGS "kvm_lapic.regs" 8
    LAPIC_DIVIDE "kvm_lapic.divide_count" 4
    LAPIC_EVENTS "kvm_lapic.pending_events" 8
    LAPIC_SIPI_VECTOR "kvm_lapic.sipi_vector" 4
    LAPIC_PERIOD "kvm_lapic.lapic_timer.period" 8
    LAPIC_TARGET "kvm_lapic.lapic_timer.target_expiration" 8
    LAPIC_DEADLINE "kvm_lapic.lapic_timer.tscdeadline" 8
    LAPIC_FIRED "kvm_lapic.lapic_timer.pending.counter" 4

    FPSTATE "fpstate" 0
    FPSTATE_SIZE "fpstate.size" 4
    FPSTATE_USER_PARTS "fpstate.user_xfeatures" 8
    FPSTATE_XFD "fpstate.xfd" 8
    FPSTATE_IN_USE "fpstate.in_use" 0
    FPSTATE_REGS "fpstate.regs" 0
    FPSTATE_LOADED "fpstate.regs.xsave.header.xcomp_bv" 8
    CET_USER "cet_user_state.user_cet" 8
    CET_USER_SSP "cet_user_state.user_ssp" 8
    CPUID "kvm_cpuid_entry2" 40
    TASK_RUNTIME "task_struct.se.sum_exec_runtime" 8

    KVM "kvm" 0
    KVM_MM "kvm.mm" 8
    KVM_MAPS "kvm.memslots" 0
    MAPS_GENERATION "kvm_memslots.generation" 8
    KVM_PROCESSORS "kvm.online_vcpus.counter" 4
    KVM_IOAPIC "kvm.arch.vioapic" 8
    KVM_PIC "kvm.arch.vpic" 8
    KVM_ENCRYPTED "kvm_svm.sev_info.active" 1
    KVM_INHIBITED "kvm.arch.apicv_inhibit_reasons" 8
    KVM_WALL_CLOCK "kvm.arch.wall_clock" 8
    KVM_MASTER_CLOCK "kvm.arch.use_master_clock" 1
    KVM_MASTER_NS "kvm.arch.master_kernel_ns" 8
    KVM_MASTER_TSC "kvm.arch.master_cycle_now" 8
    KVM_CLOCK_OFFSET "kvm.arch.kvmclock_offset" 8
    KVM_BUS_NS "kvm.arch.apic_bus_cycle_ns" 8
    KVM_X2APIC_FORMAT "kvm.arch.x2apic_format" 1
    KVM_EXCEPTION_PAYLOAD "kvm.arch.exception_payload_enabled" 1
    KVM_TRIPLE_FAULT "kvm.arch.triple_fault_event" 1
    KVM_HYPERV "kvm.arch.hyperv" 0

    HV_VCPU "kvm_vcpu_hv" 0
    HV_VCPU_INDEX "kvm_vcpu_hv.vp_index" 4
    HV_VCPU_APIC "kvm_vcpu_hv.hv_vapic" 8
    HV_VCPU_RUNTIME "kvm_vcpu_hv.runtime_offset" 8
    HV_VCPU_CONTROL "kvm_vcpu_hv.synic.control" 8
    HV_VCPU_VERSION "kvm_vcpu_hv.synic.version" 8
    HV_VCPU_EVENTS "kvm_vcpu_hv.synic.evt_page" 8
    HV_VCPU_MESSAGES "kvm_vcpu_hv.synic.msg_page" 8
    HV_VCPU_SOURCES "kvm_vcpu_hv.synic.sint" 128
    HV_VCPU_TIMERS "kvm_vcpu_hv.stimer" 0
    HV_TIMER "kvm_vcpu_hv_stimer" 0
    HV_TIMER_CONFIG "kvm_vcpu_hv_stimer.config.as_uint64" 8
    HV_TIMER_COUNT "kvm_vcpu_hv_stimer.count" 8
    HV_CRASH "kvm_hv.hv_crash_param" 40
    HV_GUEST_OS "kvm_hv.hv_guest_os_id" 8
    HV_HYPERCALL "kvm_hv.hv_hypercall" 8
    HV_TSC_PAGE "kvm_hv.hv_tsc_page" 8
    HV_CRASH_CONTROL "kvm_hv.hv_crash_ctl" 8
    HV_REENLIGHTENMENT "kvm_hv.hv_reenlightenment_control" 8
    HV_TSC_EMULATION "kvm_hv.hv_tsc_emulation_control" 8
    HV_TSC_EMULATION_STATUS "kvm_hv.hv_tsc_emulation_status" 8
    HV_INVARIANT_TSC "kvm_hv.hv_invtsc_control" 8
    HV_DEBUG_CONTROL "kvm_hv.hv_syndbg.control.control" 8
    HV_DEBUG_STATUS "kvm_hv.hv_syndbg.control.status" 8
    HV_DEBUG_SEND "kvm_hv.hv_syndbg.control.send_page" 8
    HV_DEBUG_RECEIVE "kvm_hv.hv_syndbg.control.recv_page" 8
    HV_DEBUG_PENDING "kvm_hv.hv_syndbg.control.pending_page" 8
    HV_DEBUG_OPTIONS "kvm_hv.hv_syndbg.options" 8

    IOAPIC "kvm_ioapic" 0
    IOAPIC_BASE "kvm_ioapic.base_address" 8
    IOAPIC_SELECT "kvm_ioapic.ioregsel" 4
    IOAPIC_ID "kvm_ioapic.id" 4
    IOAPIC_WAITING "kvm_ioapic.irr" 4
    IOAPIC_DELIVERED "kvm_ioapic.irr_delivered" 4
    IOAPIC_TABLE "kvm_ioapic.redirtbl" 192
    PIC "kvm_pic" 0
    PIC_CHIPS "kvm_pic.pics" 0
    CHIP "kvm_kpic_state" 0
    CHIP_LAST_WAITING "kvm_kpic_state.last_irr" 1
    CHIP_WAITING "kvm_kpic_state.irr" 1
    CHIP_MASK "kvm_kpic_state.imr" 1
    CHIP_SERVICE "kvm_kpic_state.isr" 1
    CHIP_PRIORITY "kvm_kpic_state.priority_add" 1
    CHIP_BASE "kvm_kpic_state.irq_base" 1
    CHIP_READ "kvm_kpic_state.read_reg_select" 1
    CHIP_POLL "kvm_kpic_state.poll" 1
    CHIP_SPECIAL_MASK "kvm_kpic_state.special_mask" 1
    CHIP_INIT "kvm_kpic_state.init_state" 1
    CHIP_AUTO_END "kvm_kpic_state.auto_eoi" 1
    CHIP_ROTATE "kvm_kpic_state.rotate_on_auto_eoi" 1
    CHIP_NESTED "kvm_kpic_state.special_fully_nested_mode" 1
    CHIP_INIT4 "kvm_kpic_state.init4" 1
    CHIP_LEVEL "kvm_kpic_state.elcr" 1
    CHIP_LEVEL_MASK "kvm_kpic_state.elcr_mask" 1

    RAX "VCPU_REGS_RAX" 0
    RCX "VCPU_REGS_RCX" 0
    RDX "VCPU_REGS_RDX" 0
    RBX "VCPU_REGS_RBX" 0
    RSP "VCPU_REGS_RSP" 0
    RBP "VCPU_REGS_RBP" 0
    RSI "VCPU_REGS_RSI" 0
    RDI "VCPU_REGS_RDI" 0
    R8 "VCPU_REGS_R8" 0
    R9 "VCPU_REGS_R9" 0
    R10 "VCPU_REGS_R10" 0
    R11 "VCPU_REGS_R11" 0
    R12 "VCPU_REGS_R12" 0
    R13 "VCPU_REGS_R13" 0
    R14 "VCPU_REGS_R14" 0
    R15 "VCPU_REGS_R15" 0
    RIP "VCPU_REGS_RIP" 0
    REGS_CR3 "VCPU_EXREG_CR3" 0
    IN_GUEST_MODE "IN_GUEST_MODE" 0
    DEBUG_WONT_EXIT "KVM_DEBUGREG_WONT_EXIT" 0
    INTERCEPT_CR0_WRITE "INTERCEPT_CR0_WRITE" 0
    INTERCEPT_CR8_WRITE "INTERCEPT_CR8_WRITE" 0
    APICV_DISABLED "APICV_INHIBIT_REASON_DISABLED" 0

    // From here on only where the processors are Intel's.
    VMX "vcpu_vmx" 0
    VMX_VCPU "vcpu_vmx.vcpu" 0
    VMX_EXIT "vcpu_vmx.vt.exit_reason.full" 4
    VMX_GUEST_LOADED "vcpu_vmx.vt.guest_state_loaded" 1
    VMX_EMULATES "vcpu_vmx.vt.emulation_required" 1
    VMX_HOST_KERNEL_GS "vcpu_vmx.vt.msr_host_kernel_gs_base" 8
    VMX_FAIL "vcpu_vmx.fail" 1
    VMX_SHARED "vcpu_vmx.guest_uret_msrs" 0
    VMX_KERNEL_GS "vcpu_vmx.msr_guest_kernel_gs_base" 8
    VMX_SPEC_CTRL "vcpu_vmx.spec_ctrl" 8
    VMX_UMWAIT "vcpu_vmx.msr_ia32_umwait_control" 4
    VMX_FEATURES "vcpu_vmx.msr_ia32_feature_control" 8
    VMX_REAL_MODE "vcpu_vmx.rmode.vm86_active" 4
    VMX_NESTED "vcpu_vmx.nested.vmxon" 1
    VMX_ABILITIES "vcpu_vmx.nested.msrs" 0
    VMX_LOADED "vcpu_vmx.loaded_vmcs" 8
    LOADED "loaded_vmcs" 0
    LOADED_VMCS "loaded_vmcs.vmcs" 8
    LOADED_ON "loaded_vmcs.cpu" 4
    LOADED_MSRS "loaded_vmcs.msr_bitmap" 8
    SHARED "vmx_uret_msr" 0
    SHARED_VALUE "vmx_uret_msr.data" 8
    ABILITIES "nested_vmx_msrs" 0
    ABILITIES_BASIC "nested_vmx_msrs.basic" 8
    ABILITIES_PIN_LOW "nested_vmx_msrs.pinbased_ctls_low" 4
    ABILITIES_PIN_HIGH "nested_vmx_msrs.pinbased_ctls_high" 4
    ABILITIES_FIRST_LOW "nested_vmx_msrs.procbased_ctls_low" 4
    ABILITIES_FIRST_HIGH "nested_vmx_msrs.procbased_ctls_high" 4
    ABILITIES_SECOND_LOW "nested_vmx_msrs.secondary_ctls_low" 4
    ABILITIES_SECOND_HIGH "nested_vmx_msrs.secondary_ctls_high" 4
    ABILITIES_EXIT_LOW "nested_vmx_msrs.exit_ctls_low" 4
    ABILITIES_EXIT_HIGH "nested_vmx_msrs.exit_ctls_high" 4
    ABILITIES_ENTRY_LOW "nested_vmx_msrs.entry_ctls_low" 4
    ABILITIES_ENTRY_HIGH "nested_vmx_msrs.entry_ctls_high" 4
    ABILITIES_MISC_LOW "nested_vmx_msrs.misc_low" 4
    ABILITIES_MISC_HIGH "nested_vmx_msrs.misc_high" 4
    ABILITIES_EPT "nested_vmx_msrs.ept_caps" 4
    ABILITIES_VPID "nested_vmx_msrs.vpid_caps" 4
    ABILITIES_CR0 "nested_vmx_msrs.cr0_fixed0" 8
    ABILITIES_CR4 "nested_vmx_msrs.cr4_fixed0" 8
    KVM_TYPE "kvm.arch.vm_type" 1
    ABILITIES_ENUM "nested_vmx_msrs.vmcs_enum" 8
    ABILITIES_FUNCTIONS "nested_vmx_msrs.vmfunc_controls" 8
    VCPU_SCHEDULED_OUT "kvm_vcpu.scheduled_out" 1
    VCPU_CR0_OWNED "kvm_vcpu.arch.cr0_guest_owned_bits" 8
    VCPU_CR4_OWNED "kvm_vcpu.arch.cr4_guest_owned_bits" 8
    VCPU_MCG_EXT_CTL "kvm_vcpu.arch.mcg_ext_ctl" 8
    VCPU_COUNTERS_WIDTH "kvm_vcpu.arch.pmu.counter_bitmask" 16
    VCPU_FIXED_COUNTERS "kvm_vcpu.arch.pmu.fixed_counters" 0
    VCPU_FIXED_CONTROL "kvm_vcpu.arch.pmu.fixed_ctr_ctrl" 8
    VCPU_SAMPLES "kvm_vcpu.arch.pmu.pebs_enable" 8
    VCPU_SAMPLES_AREA "kvm_vcpu.arch.pmu.ds_area" 8
    VCPU_SAMPLES_DATA "kvm_vcpu.arch.pmu.pebs_data_cfg" 8
}

/// Whose processors a server has. KVM has a module of its own for each maker.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Maker {
    #[default]
    Amd,
    Intel,
}

impl Maker {
    pub fn module(self) -> &'static str {
        match self {
            Self::Amd => "kvm_amd",
            Self::Intel => "kvm_intel",
        }
    }

    /// Where its module takes an event back that it had handed over.
    fn takes_back(self) -> &'static str {
        match self {
            Self::Amd => "svm_cancel_injection",
            Self::Intel => "vmx_cancel_injection",
        }
    }

    /// Whether there is such a name with its processors. The others have no place.
    fn has(self, at: usize) -> bool {
        const AMD: [&str; 4] = ["vcpu_svm", "vmcb", "vmcb_seg", "kvm_svm"];
        let name = ALL[at].0;
        let root = name.split('.').next().unwrap_or(name);
        match self {
            Self::Amd => at < VMX.0,
            Self::Intel => !AMD.contains(&root) && !root.starts_with("INTERCEPT_"),
        }
    }
}

/// Of a name of the other maker. Whoever reads there reads nothing, and that is remembered.
const NOWHERE: Place = Place { at: u32::MAX, size: 0, bit: 0, bits: 0 };

/// The tracepoints and the functions that the crash path's notes hang on, with what it takes each of them to be handed.
/// What follows after that may be anything.
const TRACED: &[(&str, &[&str])] = &[("kvm_entry", &["kvm_vcpu *"]), ("kvm_exit", &["kvm_vcpu *"])];
const HANDED: &[(&str, &[&str])] = &[
    ("kvm_apic_ack_interrupt", &["kvm_vcpu *", "int"]),
    ("kvm_lapic_sync_from_vapic", &["kvm_vcpu *"]),
    ("kvm_vcpu_reset", &["kvm_vcpu *"]),
    ("kvm_arch_vcpu_ioctl_run", &["kvm_vcpu *"]),
    ("kvm_check_and_inject_events", &["kvm_vcpu *"]),
    ("kvm_pic_read_irq", &["kvm *"]),
];
const TAKES_BACK: &[&str] = &["kvm_vcpu *"];

/// The kernel and its two modules, and what tells one build of them from another.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Build {
    pub release: String,
    pub maker: Maker,
    /// Each by the hash its linker gave it, and the modules also by that of their sources, which the kernel knows. The
    /// second module is the maker's.
    pub vmlinux: String,
    pub kvm: String,
    pub makers: String,
    pub kvm_source: String,
    pub makers_source: String,
}

/// Where everything is in one build, and which registers its KVM lists as those that make up a machine's state.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Places {
    pub build: Build,
    pub msrs: Vec<u32>,
    places: Vec<Place>,
    /// The last one that did not lie in what was copied.
    missed: Cell<Option<Name>>,
}

impl Places {
    /// Looks every name up in the type information of the kernel and of its two modules.
    pub fn find(build: Build, msrs: Vec<u32>, files: [&Btf<'_>; 3]) -> Result<Self, String> {
        let mut places = Vec::with_capacity(ALL.len());
        for (at, (name, size)) in ALL.iter().enumerate() {
            places.push(if build.maker.has(at) { look(name, *size, files)? } else { NOWHERE });
        }
        let traced =
            TRACED.iter().map(|(event, wanted)| (event, wanted, files.iter().find_map(|file| file.traced(event))));
        let takes_back = (build.maker.takes_back(), TAKES_BACK);
        let handed = HANDED
            .iter()
            .chain([&takes_back])
            .map(|(name, wanted)| (name, wanted, files.iter().find_map(|file| file.arguments(name))));
        for (function, wanted, handed) in traced.chain(handed) {
            let handed = handed.ok_or_else(|| format!("this kernel does not say what {function} is handed"))?;
            if handed.len() < wanted.len() || handed.iter().zip(*wanted).any(|(has, wants)| has != wants) {
                return Err(format!("{function} is handed {}, and not {}", handed.join(", "), wanted.join(", ")));
            }
        }
        let places = Self { build, msrs, places, missed: Cell::new(None) };
        places.check()?;
        Ok(places)
    }

    pub fn at(&self, name: Name) -> Place {
        self.places[name.0]
    }

    /// Of a member that is looked for past the end of a copy. What was read in its place means nothing.
    pub fn miss(&self, name: Name) {
        self.missed.set(Some(name));
    }

    /// Nothing that was read so far lay outside of its copy.
    pub fn all_found(&self) -> Result<(), String> {
        self.missed.get().map_or(Ok(()), |name| Err(format!("{} does not lie in what was copied", ALL[name.0].0)))
    }

    /// The value of a constant.
    pub fn value(&self, name: Name) -> u32 {
        self.places[name.0].at
    }

    /// Every member lies inside its struct, so that whoever has a whole struct can read each of them.
    fn check(&self) -> Result<(), String> {
        for (at, ((name, wanted), place)) in ALL.iter().zip(&self.places).enumerate() {
            if !self.build.maker.has(at) {
                continue;
            }
            let Some((root, _)) = name.split_once('.') else { continue };
            let around = ALL.iter().position(|(other, _)| *other == root).map(|at| self.places[at].size);
            if around.is_some_and(|size| u64::from(place.at) + u64::from(place.size) > size.into()) {
                return Err(format!("{name} does not lie in its struct"));
            }
            if *wanted != 0 && place.size != *wanted || place.size == 0 {
                return Err(format!("{name} has {} bytes, and not {wanted}", place.size));
            }
        }
        Ok(())
    }

    /// As the module takes it, and as it lies in the record of a crash.
    pub fn text(&self) -> String {
        let Build { release, maker, vmlinux, kvm, makers, kvm_source, makers_source } = &self.build;
        let own = maker.module();
        let mut text = format!(
            "release {release}\nbuild.vmlinux {vmlinux}\nbuild.kvm {kvm}\nbuild.{own} {makers}\n\
             source.kvm {kvm_source}\nsource.{own} {makers_source}\nmsrs"
        );
        for msr in &self.msrs {
            text.push_str(&format!(" {msr:x}"));
        }
        text.push('\n');
        for (at, ((name, _), place)) in ALL.iter().zip(&self.places).enumerate() {
            if !maker.has(at) {
                continue;
            }
            text.push_str(&format!("{name} {} {}", place.at, place.size));
            if place.bits != 0 {
                text.push_str(&format!(" {} {}", place.bit, place.bits));
            }
            text.push('\n');
        }
        text
    }

    pub fn read(text: &str) -> Result<Self, String> {
        let line = |name: &str| {
            text.lines()
                .find_map(|line| line.strip_prefix(name)?.strip_prefix(' '))
                .ok_or_else(|| format!("the places say nothing about {name}"))
        };
        // An error speaks of the maker that this was first made for.
        let maker = if line("build.kvm_intel").is_ok() { Maker::Intel } else { Maker::Amd };
        let build = Build {
            release: line("release")?.into(),
            maker,
            vmlinux: line("build.vmlinux")?.into(),
            kvm: line("build.kvm")?.into(),
            makers: line(&format!("build.{}", maker.module()))?.into(),
            kvm_source: line("source.kvm")?.into(),
            makers_source: line(&format!("source.{}", maker.module()))?.into(),
        };
        let msrs = line("msrs")?
            .split_whitespace()
            .map(|msr| u32::from_str_radix(msr, 16).map_err(|error| format!("the register {msr}: {error}")))
            .collect::<Result<_, _>>()?;
        let mut places = Vec::with_capacity(ALL.len());
        for (at, (name, _)) in ALL.iter().enumerate() {
            if !maker.has(at) {
                places.push(NOWHERE);
                continue;
            }
            let numbers = line(name)?.split(' ').map(str::parse).collect::<Result<Vec<u32>, _>>();
            places.push(match numbers.as_deref() {
                Ok([at, size]) => Place { at: *at, size: *size, bit: 0, bits: 0 },
                Ok([at, size, bit @ 0..8, bits @ 1..58]) => {
                    Place { at: *at, size: *size, bit: *bit as u8, bits: *bits as u8 }
                }
                _ => return Err(format!("the place of {name} makes no sense")),
            });
        }
        let places = Self { build, msrs, places, missed: Cell::new(None) };
        places.check()?;
        Ok(places)
    }
}

fn look(name: &str, size: u32, files: [&Btf<'_>; 3]) -> Result<Place, String> {
    let mut found = None;
    for file in files {
        let place = if name.starts_with(|first: char| first.is_ascii_uppercase()) {
            let value = file.constant(name).map(u32::try_from).transpose();
            let value = value.map_err(|_| format!("{name} is larger than anything it can be used for"))?;
            value.map(|at| Place { at, size: 0, bit: 0, bits: 0 })
        } else {
            file.place(name)?
        };
        // A module may describe a struct of another one again. Then both have to say the same.
        if let Some(place) = place
            && found.replace(place).is_some_and(|other| other != place)
        {
            return Err(format!("{name} is described in two ways"));
        }
    }
    let place = found.ok_or_else(|| format!("this kernel has no {name}"))?;
    if size != 0 && place.size != size {
        return Err(format!("{name} has {} bytes, and not {size}", place.size));
    }
    Ok(place)
}

/// The hash that a linker gave a program or module, from its notes (ELF).
pub fn build_id(notes: &[u8]) -> Option<String> {
    let mut rest = notes;
    while let Some(head) = rest.get(..12) {
        let word = |at: usize| u32::from_le_bytes([head[at], head[at + 1], head[at + 2], head[at + 3]]) as usize;
        let (name, size, kind) = (word(0), word(4), word(8));
        let from = 12 + name.next_multiple_of(4);
        let bytes = rest.get(from..from.checked_add(size)?)?;
        if kind == 3 && rest.get(12..16) == Some(b"GNU\0") {
            return Some(hex(bytes));
        }
        rest = rest.get(from + size.next_multiple_of(4)..)?;
    }
    None
}

#[cfg(test)]
pub mod tests {
    use super::*;
    use std::fs;

    /// Places that lie one after the other, for tests that need no real kernel.
    pub fn made_up() -> Places {
        made_up_for(Maker::Amd)
    }

    pub fn made_up_for(maker: Maker) -> Places {
        let mut places = Vec::new();
        let sizes = |root: &str| -> u32 {
            ALL.iter()
                .enumerate()
                .filter(|(at, (name, _))| {
                    maker.has(*at) && name.split_once('.').is_some_and(|(first, _)| first == root)
                })
                .map(|(_, (_, size))| if *size == 0 { 256 } else { size.next_multiple_of(8) })
                .sum()
        };
        let mut next = std::collections::HashMap::<&str, u32>::new();
        for (count, (name, size)) in ALL.iter().enumerate() {
            places.push(match name.split_once('.') {
                _ if !maker.has(count) => NOWHERE,
                Some((root, _)) => {
                    let at = next.entry(root).or_default();
                    let size = if *size == 0 { 256 } else { *size };
                    let place = Place { at: *at, size, bit: 0, bits: 0 };
                    *at += size.next_multiple_of(8);
                    place
                }
                None if name.starts_with(|first: char| first.is_ascii_uppercase()) => {
                    Place { at: count as u32 % 32, size: 0, bit: 0, bits: 0 }
                }
                None => Place { at: 0, size: if *size == 0 { sizes(name) } else { *size }, bit: 0, bits: 0 },
            });
        }
        let build = Build {
            release: "7.0.0-1-test".into(),
            vmlinux: "aa".into(),
            kvm: "bb".into(),
            makers: "cc".into(),
            kvm_source: "DD".into(),
            makers_source: "EE".into(),
            maker,
        };
        Places { build, msrs: vec![0x10, 0xc000_0081], places, missed: Cell::new(None) }
    }

    impl Places {
        /// Puts a member somewhere else, and lets its struct end behind it.
        pub fn put(&mut self, name: Name, at: u32, size: u32) {
            self.places[name.0] = Place { at, size, bit: 0, bits: 0 };
            if let Some((root, _)) = ALL[name.0].0.split_once('.')
                && let Some(whole) = ALL.iter().position(|(other, _)| *other == root)
            {
                self.places[whole].size = self.places[whole].size.max(at + size);
            }
        }
    }

    #[test]
    fn what_is_written_is_read_again() {
        for maker in [Maker::Amd, Maker::Intel] {
            let mut places = made_up_for(maker);
            places.places[VCPU_MMIO_NEEDED.0] = Place { at: 8, size: 4, bit: 3, bits: 1 };
            assert_eq!(Places::read(&places.text()), Ok(places));
        }
    }

    /// What the module and an older reader take for AMD's processors stays as it was: the same lines in the same order.
    #[test]
    fn each_maker_has_its_own_names_and_none_of_the_others() {
        let names = |maker| -> Vec<String> {
            let text = made_up_for(maker).text();
            text.lines().map(|line| line.split(' ').next().unwrap_or_default().to_owned()).collect()
        };
        let head = |own: &str| {
            let [build, source] = ["build", "source"].map(|word| format!("{word}.{own}"));
            ["release", "build.vmlinux", "build.kvm", &build, "source.kvm", &source, "msrs"].map(String::from)
        };
        let amd = names(Maker::Amd);
        assert_eq!(amd[..7], head("kvm_amd"));
        assert_eq!(amd[7..], *ALL[..VMX.0].iter().map(|(name, _)| (*name).to_owned()).collect::<Vec<_>>());
        assert_eq!((amd.last().map(String::as_str), amd.len()), (Some("APICV_INHIBIT_REASON_DISABLED"), 7 + 266));
        let intel = names(Maker::Intel);
        assert_eq!(intel[..7], head("kvm_intel"));
        for name in &intel {
            assert!(!["svm", "vmcb", "INTERCEPT"].iter().any(|word| name.contains(word)), "{name}");
        }
        let common = intel.iter().filter(|name| amd.contains(name)).count();
        assert_eq!(intel.len() - common, 2 + ALL.len() - VMX.0);
        assert!(common > 150, "only {common} names of both");
    }

    /// Nothing is read at the place of a name that the maker does not have, and that is not forgotten.
    #[test]
    fn a_name_of_the_other_maker_is_missed() {
        for (maker, name) in [(Maker::Amd, VMX_SPEC_CTRL), (Maker::Intel, SVM_SPEC_CTRL)] {
            let names = made_up_for(maker);
            let bytes = vec![0xff; 8192];
            assert_eq!(crate::record::Object { names: &names, bytes: &bytes }.get(name), 0);
            assert!(names.all_found().is_err_and(|why| why.contains("spec_ctrl")));
        }
    }

    #[test]
    fn a_name_that_is_missing_is_named() {
        for maker in [Maker::Amd, Maker::Intel] {
            of_one(maker);
        }
    }

    fn of_one(maker: Maker) {
        let text = made_up_for(maker).text();
        for (_, (name, _)) in ALL.iter().enumerate().filter(|(at, _)| maker.has(*at)) {
            let without: String = text
                .lines()
                .filter(|line| line.split(' ').next() != Some(name))
                .map(|line| format!("{line}\n"))
                .collect();
            assert_eq!(Places::read(&without), Err(format!("the places say nothing about {name}")));
        }
    }

    #[test]
    fn a_place_outside_of_its_struct_is_refused() {
        let mut places = made_up();
        let size = places.at(VCPU).size;
        places.places[VCPU_CR0.0].at = size - 7;
        assert_eq!(Places::read(&places.text()), Err("kvm_vcpu.arch.cr0 does not lie in its struct".into()));
        let mut places = made_up();
        places.places[VCPU_CR0.0].size = 4;
        assert_eq!(Places::read(&places.text()), Err("kvm_vcpu.arch.cr0 has 4 bytes, and not 8".into()));
    }

    /// What the module asks for by name is among what is looked up for each maker of processors that it asks it of.
    #[test]
    fn the_modules_names_are_known() {
        let source = include_str!("../../../virtax/worker/kernel/c/crash.c");
        let of_intel = include_str!("../../../virtax/worker/kernel/c/crash_vmx.c");
        let mut count = 0;
        let lines = source.lines().map(|line| (line, false)).chain(of_intel.lines().map(|line| (line, true)));
        for (line, of_intel) in lines {
            let Some((list, rest)) = line.trim().split_once('(') else { continue };
            let mut names = rest.split('"').skip(1).step_by(2);
            let asked: &[_] = match (list, of_intel) {
                ("place", true) => &[(Maker::Intel, names.next())],
                ("place", false) => {
                    let name = names.next();
                    &[(Maker::Amd, name), (Maker::Intel, name)]
                }
                ("each", false) => &[(Maker::Amd, names.next()), (Maker::Intel, names.next())],
                ("amd", false) => &[(Maker::Amd, names.next())],
                _ => continue,
            };
            for (maker, name) in asked {
                let Some(name) = name else { panic!("{line}") };
                let at = ALL.iter().position(|(known, _)| known == name);
                assert!(at.is_some_and(|at| maker.has(at)), "{name} of {maker:?}");
                count += 1;
            }
        }
        assert!(count > 80, "only {count} names");
        let taken_back = [Maker::Amd, Maker::Intel].map(Maker::takes_back);
        for function in TRACED.iter().chain(HANDED).map(|(function, _)| *function).chain(taken_back) {
            assert!(source.contains(&format!("\"{function}\"")), "{function}");
        }
    }

    #[test]
    fn a_build_is_known_by_its_notes() {
        let mut notes = vec![4, 0, 0, 0, 6, 0, 0, 0, 1, 0, 0, 0];
        notes.extend(b"Lin\0abcdef\0\0");
        notes.extend([4, 0, 0, 0, 3, 0, 0, 0, 3, 0, 0, 0]);
        notes.extend(b"GNU\0\x01\xfe\x03\0");
        assert_eq!(build_id(&notes), Some("01fe03".into()));
        assert_eq!(build_id(&notes[..24]), None);
    }

    /// With the type information of a real kernel, when there is one here: it goes once with every name as it is, and
    /// then it has to be refused for each name in turn, renamed in the information itself.
    #[test]
    fn a_real_kernel_is_read_and_a_changed_one_refused() {
        a_real_one(Maker::Amd, &["event_inj", "svm_cancel_injection"]);
    }

    #[test]
    fn a_real_kernel_is_read_for_intel_and_a_changed_one_refused() {
        a_real_one(Maker::Intel, &["msr_ia32_feature_control", "cr4_guest_owned_bits", "vmx_cancel_injection"]);
    }

    fn a_real_one(maker: Maker, own: &[&str]) {
        let folder = std::env::var("RAISE_BTF").unwrap_or_else(|_| "/sys/kernel/btf".into());
        let file = |name: &str| fs::read(format!("{folder}/{name}"));
        let (Ok(vmlinux), Ok(kvm), Ok(module)) = (file("vmlinux"), file("kvm"), file(maker.module())) else {
            println!("NOT RUN: {folder} has no type information of a kernel with kvm and {}", maker.module());
            return;
        };
        let find = |vmlinux: &[u8], kvm: &[u8], module: &[u8]| {
            let vmlinux = Btf::read(vmlinux.to_vec(), None)?;
            let kvm = Btf::read(kvm.to_vec(), Some(&vmlinux))?;
            let module = Btf::read(module.to_vec(), Some(&vmlinux))?;
            Places::find(Build { maker, ..Default::default() }, Vec::new(), [&vmlinux, &kvm, &module])
        };
        let places = find(&vmlinux, &kvm, &module).expect("this kernel");
        assert!(places.at(VCPU).size > 4096);
        // The last word of each name, as the information has it: a string between two zeros.
        let renamed = |data: &[u8], word: &str| {
            let mut data = data.to_vec();
            let text = [b"\0", word.as_bytes(), b"\0"].concat();
            let at: Vec<_> = data.windows(text.len()).enumerate().filter(|(_, part)| *part == text).collect();
            let at: Vec<_> = at.into_iter().map(|(at, _)| at).collect();
            for at in at {
                data[at + 1] = b'?';
            }
            data
        };
        let common = ["dr6", "apicv_inhibit_reasons", "VCPU_REGS_R15", "kvm_apic_ack_interrupt", "btf_trace_kvm_exit"];
        for word in common.iter().chain(own) {
            let error = find(&renamed(&vmlinux, word), &renamed(&kvm, word), &renamed(&module, word)).expect_err(word);
            assert!(error.contains(word.trim_start_matches("btf_trace_")), "{word}: {error}");
        }
    }
}
