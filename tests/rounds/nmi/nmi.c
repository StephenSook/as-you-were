// SPDX-License-Identifier: GPL-2.0-only
/*
 * Asks the crash path's own lines (virtax/worker/kernel/c/crash_nmi.h) what a non-maskable interrupt broke off, from inside
 * one, and from where the kernel says that it is in one and is not: a breakpoint and a debug trap. For tests/rounds/nmi.sh
 * only. It crashes nothing. Loading it fails when an answer is wrong.
 */
#include <linux/hardirq.h>
#include <linux/hw_breakpoint.h>
#include <linux/kprobes.h>
#include <linux/module.h>
#include <linux/perf_event.h>
#include <asm/apic.h>

#include "crash_nmi.h"

static unsigned int heard;
static int wrong;
static u64 word;
/* Read by a debug trap, which the compiler does not see: without READ_ONCE and WRITE_ONCE it leaves the changes out. */
static bool interrupts;

/* A condition that is too weak: in a non-maskable interrupt, as the kernel counts, and none came since the noted one. */
static bool weak(void)
{
	return in_nmi() && this_cpu_ptr(&virtax_crash_nmi)->at;
}

static void look(const char *place, const struct pt_regs *want, bool wants_weak)
{
	const struct virtax_crash_nmi *noted = virtax_crash_nmi_now();
	bool right = want ? noted && !memcmp(&noted->regs, want, sizeof(*want)) : !noted;

	if (!right || weak() != wants_weak)
		wrong++;
	pr_info("nmi: %s: %s, %s; in_nmi() alone would %s\n", place, noted ? "noted" : "nothing", right ? "right" : "WRONG",
		weak() ? "take it" : "not");
}

/* Called after the one that notes. */
static int hears(unsigned int type, struct pt_regs *regs)
{
	bool below = READ_ONCE(interrupts);
	const char *place = below ? "in an interrupt that broke off a debug trap" : "in the interrupt";

	if (READ_ONCE(heard) != 1)
		return NMI_DONE;
	WRITE_ONCE(heard, 2);
	look(place, regs, true);
	if (virtax_crash_nmi_nested(regs) != below) {
		pr_info("nmi: %s: WRONG about what lay below it\n", place);
		wrong++;
	}
	return NMI_HANDLED;
}

static void interrupt_me(void)
{
	int turn;

	WRITE_ONCE(heard, 1);
	apic->send_IPI_mask(cpumask_of(raw_smp_processor_id()), NMI_VECTOR);
	for (turn = 0; READ_ONCE(heard) != 2 && turn < 100000000; turn++)
		cpu_relax();
	if (READ_ONCE(heard) != 2) {
		pr_info("nmi: the interrupt did not come\n");
		wrong++;
	}
	WRITE_ONCE(heard, 0);
}

extern kprobe_opcode_t nmi_step[];

static noinline __noclone void stepped_on(void)
{
	asm volatile(".globl nmi_step\nnmi_step: nop; nop; nop; nop; nop; nop" ::: "memory");
}

static int breaks(struct kprobe *probe, struct pt_regs *regs)
{
	look("in a breakpoint of the kernel", NULL, in_nmi());
	if (!in_nmi()) {
		pr_info("nmi: the breakpoint was none that counts\n");
		wrong++;
	}
	return 0;
}

/* With this one it stays a breakpoint, and is not made a jump. */
static void broke(struct kprobe *probe, struct pt_regs *regs, unsigned long flags)
{
}

static struct kprobe probe = { .addr = nmi_step, .pre_handler = breaks, .post_handler = broke };

static void traps(struct perf_event *event, struct perf_sample_data *data, struct pt_regs *regs)
{
	bool interrupted = READ_ONCE(interrupts);

	look(interrupted ? "in a debug trap, before the interrupt" : "in a debug trap", NULL, true);
	if (interrupted) {
		interrupt_me();
		look("in a debug trap, after the interrupt", NULL, true);
	}
}

static int __init asks(void)
{
	struct perf_event *__percpu *watched;
	struct perf_event_attr what;
	int error;

	error = register_nmi_handler(NMI_LOCAL, virtax_crash_nmi_hears, NMI_FLAG_FIRST, "nmi_notes");
	if (error)
		return error;
	error = register_nmi_handler(NMI_LOCAL, hears, 0, "nmi_hears");
	if (error)
		goto no_second;

	preempt_disable();
	look("before any", NULL, false);
	interrupt_me();
	look("after it", NULL, false);
	preempt_enable();

	error = register_kprobe(&probe);
	if (error) {
		pr_info("nmi: no breakpoint: %d\n", error);
		goto out;
	}
	preempt_disable();
	interrupt_me();
	stepped_on();
	preempt_enable();
	unregister_kprobe(&probe);

	hw_breakpoint_init(&what);
	what.bp_addr = (unsigned long)&word;
	what.bp_len = HW_BREAKPOINT_LEN_8;
	what.bp_type = HW_BREAKPOINT_W;
	watched = register_wide_hw_breakpoint(&what, traps, NULL);
	if (IS_ERR((void __force *)watched)) {
		error = PTR_ERR((void __force *)watched);
		pr_info("nmi: no debug trap: %d\n", error);
		goto out;
	}
	preempt_disable();
	interrupt_me();
	WRITE_ONCE(word, 1);
	WRITE_ONCE(interrupts, true);
	WRITE_ONCE(word, 2);
	WRITE_ONCE(interrupts, false);
	preempt_enable();
	unregister_wide_hw_breakpoint(watched);
	pr_info("nmi: %d wrong\n", wrong);
	error = wrong ? -EINVAL : 0;
out:
	unregister_nmi_handler(NMI_LOCAL, "nmi_hears");
no_second:
	unregister_nmi_handler(NMI_LOCAL, "nmi_notes");
	return error;
}
module_init(asks);

static void __exit ends(void)
{
}
module_exit(ends);

MODULE_DESCRIPTION("Asks what a non-maskable interrupt broke off, inside one and beside one");
MODULE_LICENSE("GPL");
