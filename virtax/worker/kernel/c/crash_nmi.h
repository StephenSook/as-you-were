/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef VIRTAX_CRASH_NMI_H
#define VIRTAX_CRASH_NMI_H

#include <linux/percpu.h>
#include <linux/sched/task_stack.h>
#include <linux/smp.h>
#include <linux/string.h>
#include <linux/uaccess.h>
#include <asm/asm.h>
#include <asm/cpu_entry_area.h>
#include <asm/nmi.h>
#include <asm/ptrace.h>
#include <asm/special_insns.h>

/*
 * A Linux that ends in a non-maskable interrupt does not say what that broke
 * off, and on Intel it can come between KVM and the guest: AMD's processors
 * hold it back there. So the last one of each processor is noted as it comes.
 * It is a file of its own so that tests/rounds/nmi tests these very lines.
 */
struct virtax_crash_nmi {
	/* Where the processor had put them, and what they were. */
	const struct pt_regs *at;
	struct pt_regs regs;
	u64 cr2;
};

static DEFINE_PER_CPU(struct virtax_crash_nmi, virtax_crash_nmi);

static int virtax_crash_nmi_hears(unsigned int type, struct pt_regs *regs)
{
	struct virtax_crash_nmi *noted = this_cpu_ptr(&virtax_crash_nmi);

	noted->cr2 = read_cr2();
	noted->regs = *regs;
	noted->at = regs;
	return NMI_DONE;
}

/*
 * What is noted, if this processor is still in the interrupt that it was noted
 * in, or NULL. in_nmi() does not say so: a machine check, a debug trap, a
 * double fault and a breakpoint of the kernel count there too, and what the
 * last interrupt broke off is long over then. But the interrupt has a stack of
 * its own, which nothing else runs on, and its registers lie on it as long as
 * it lasts. One that came to a program runs on that program's stack instead:
 * it broke off nothing of KVM's, and is not told apart.
 */
static const struct virtax_crash_nmi *notrace virtax_crash_nmi_now(void)
{
	const struct virtax_crash_nmi *noted = this_cpu_ptr(&virtax_crash_nmi);
	const struct cea_exception_stacks *stacks = &get_cpu_entry_area(raw_smp_processor_id())->estacks;
	struct pt_regs now;

	if (current_stack_pointer - CEA_ESTACK_BOT(stacks, NMI) >= CEA_ESTACK_SIZE(NMI))
		return NULL;
	if (copy_from_kernel_nofault(&now, noted->at, sizeof(now)) || memcmp(&now, &noted->regs, sizeof(now)))
		return NULL;
	return noted;
}

/*
 * Whether what was broken off had itself broken something off, on a stack of
 * the processor's own: a machine check or a debug trap. Where KVM was then,
 * these registers do not say.
 */
static bool notrace virtax_crash_nmi_nested(const struct pt_regs *regs)
{
	return !user_mode(regs) && regs->sp - (unsigned long)task_stack_page(current) >= THREAD_SIZE;
}

#endif
