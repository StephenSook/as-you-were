#ifndef VIRTAX_CRASH_VMX_H
#define VIRTAX_CRASH_VMX_H

#include <linux/ptrace.h>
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

/*
 * `flags`: the guest writes SPEC_CTRL itself, this kernel changes SPEC_CTRL whenever it is entered, and the stop broke
 * off the handling of a trap, which had broken off something else.
 */
#define VIRTAX_CRASH_VMX_SPEC_CTRL 1
#define VIRTAX_CRASH_VMX_IBRS 2
#define VIRTAX_CRASH_VMX_NESTED 4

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
	 * registers in KVM's order. All 0 on the processor that crashed, unless
	 * a non-maskable interrupt ended this Linux there.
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

/*
 * What crash.c calls there and only there. `vmx` is KVM's own struct for the
 * processor (vcpu_vmx), `note` its place in the record.
 */

/* Of crash.c: the value of the text's line that starts with `name` and a space, up to the line's end, or NULL. */
const char *virtax_crash_line(const char *text, const char *name, size_t *length);

/* Takes the places out of the text of VIRTAX_CRASH_ARM. NULL, or the name that is missing or makes no sense. */
const char *virtax_crash_vmx_learn(const char *text);
/* Nothing is written down any more. */
void virtax_crash_vmx_end(void);
/* Where the non-maskable interrupt came that is being handled here, or 0. */
u64 virtax_crash_vmx_broke_at(void);
/* A machine's processor is kept from here on. False: this KVM has its control structure somewhere else. */
bool virtax_crash_vmx_keeps(struct virtax_crash_vmx *note, const void *vmx);
/* KVM is about to let the guest run. */
void virtax_crash_vmx_enters(void *vmx);
/* The guest, which had the debug registers for itself, has left. */
void virtax_crash_vmx_leaves(struct virtax_crash_vmx *note, u64 entries);
/* The thread of the guest's processor runs here, and this processor of the server stops. `regs`: NULL where it crashed. */
void virtax_crash_vmx_stops(struct virtax_crash_vmx *note, const void *vmx, const struct pt_regs *regs);
/* On a processor that stops, first for each that is kept and then once: nothing of a control structure stays in it. */
void virtax_crash_vmx_gives(const void *vmx, unsigned int cpu);
void virtax_crash_vmx_has_given(unsigned int cpu);
/* On the processor that crashed, after all of them. */
void virtax_crash_vmx_reads(struct virtax_crash_vmx *note, const void *vmx, unsigned int cpu);
/* No crash: the same of a processor that does not run now. False: ask again. */
bool virtax_crash_vmx_look(struct virtax_crash_vmx *note, const void *vmx);

#endif
