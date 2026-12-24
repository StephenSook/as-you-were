#ifndef VIRTAX_CRASH_VMX_H
#define VIRTAX_CRASH_VMX_H

#include <linux/types.h>

/*
 * What the crash path writes down of a machine's processor where the server's
 * processors are Intel's. There its control structure (VMCS) is not memory
 * that could be copied: only an instruction reads it, field by field. And some
 * of the guest's registers are nowhere but in the processor until KVM has
 * stored them. This lies in the record where AMD's have their control block
 * (VIRTAX_CRASH_VMCB in crash.h).
 */
#define VIRTAX_CRASH_VMX_FIELDS 96

/* `loaded_on`: no processor of the server has it. */
#define VIRTAX_CRASH_VMX_NOWHERE (~0U)

/* `flags`: the guest writes SPEC_CTRL itself, and this kernel changes SPEC_CTRL whenever it is entered. */
#define VIRTAX_CRASH_VMX_SPEC_CTRL 1
#define VIRTAX_CRASH_VMX_IBRS 2

struct virtax_crash_vmx_field {
	/* Its number in the processor's manual. */
	u32 field;
	/* Not 0: the processor does not have it, and `value` means nothing. */
	u32 wrong;
	u64 value;
};

struct virtax_crash_vmx {
	/* 1: `fields` were read. 0: a processor of the server may still hold a part of them that is not in memory. */
	u32 read;
	/* The processor of the server that KVM had loaded the control structure on. */
	u32 loaded_on;
	/* How many of the server's processors had not given their control structures back. */
	u32 silent;
	u32 count;
	/* How long the reading took, in ticks of the time counter. */
	u64 ticks;
	u32 flags;
	/* 1: written by the server's processor that this one's thread ran on, as it stopped. */
	u32 noted;
	u64 cr2;
	u64 dr6;
	u64 kernel_gs;
	u64 spec_ctrl;
	/*
	 * What the stop broke off, the word on top of its stack, and its
	 * registers in KVM's order. All 0 on the processor that crashed.
	 */
	u64 ip;
	u64 top;
	u64 registers[16];
	/* DR6 as the guest left, if it had the debug registers for itself: as virtax_crash_processor has the others. */
	u64 left_dr6;
	u64 left_dr6_in;
	/* The registers that KVM leaves loaded for programs of the server, in the order it keeps them in. 0: no more. */
	u32 shared[8];
	struct virtax_crash_vmx_field fields[VIRTAX_CRASH_VMX_FIELDS];
};

#endif
