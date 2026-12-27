// SPDX-License-Identifier: GPL-2.0-only
/*
 * Lets a test server crash while a processor of a machine is at one instruction of KVM. That processor stands still
 * there, as if time had stopped for it, and another one panics. Without an instruction none stands: the processor that
 * panics is at work for a machine itself. For tests/rounds/cpu.sh, and for tests/rounds/signal.sh, which lets the
 * server's network thread stand still instead.
 */
#include <linux/hrtimer.h>
#include <linux/jiffies.h>
#include <linux/kprobes.h>
#include <linux/module.h>
#include <linux/smp.h>
#include <linux/string.h>
#include <asm/irq_regs.h>

static char *place = "";
module_param(place, charp, 0444);
MODULE_PARM_DESC(place, "What the test calls it");
static char *function = "";
module_param(function, charp, 0444);
MODULE_PARM_DESC(function, "The function of KVM, or nothing");
static unsigned int offset;
module_param(offset, uint, 0444);
MODULE_PARM_DESC(offset, "Where in it the instruction begins");
static unsigned int vector;
module_param(vector, uint, 0444);
MODULE_PARM_DESC(vector, "Only with this interrupt, whose number KVM has in R12 there; 0 for each time");
static char *who = "virtax-cpu-";
module_param(who, charp, 0444);
MODULE_PARM_DESC(who, "How the name of the program begins that stands still, or is at work");
static int after = 1;
module_param(after, int, 0444);
MODULE_PARM_DESC(after, "At which time that it comes there");
static unsigned int later;
module_param(later, uint, 0444);
MODULE_PARM_DESC(later, "For so many ms nothing that comes there is counted");
static unsigned int on;
module_param(on, uint, 0444);
MODULE_PARM_DESC(on, "The server's processor that panics");

static atomic_t came = ATOMIC_INIT(0);
static int stands = -1;
static unsigned long begin;

static bool stand_is_it(void)
{
	return !strncmp(current->comm, who, strlen(who));
}

/* Nothing is written here: what KVM wrote last has to be what the crash finds. */
static int stand_still(struct kprobe *probe, struct pt_regs *regs)
{
	if (!stand_is_it() || raw_smp_processor_id() == on ||
	    time_before(jiffies, begin) || (vector && regs->r12 != vector) || atomic_inc_return(&came) != after)
		return 0;
	WRITE_ONCE(stands, raw_smp_processor_id());
	for (;;)
		cpu_relax();
}

static struct kprobe probe = { .pre_handler = stand_still };

/*
 * The panic comes from an interrupt. A thread gets no turn when the kernel waits, on this same processor, for an answer
 * from the one that stands, as it does when it changes what a page may be used for.
 */
static struct hrtimer looks;
static unsigned long end;

/* Does this interrupt come while KVM, or the machine itself, is at work here in one of its processors' threads? */
static bool stand_is_at_work(void)
{
	return stand_is_it() && get_irq_regs() && !user_mode(get_irq_regs());
}

static enum hrtimer_restart stand_panics(struct hrtimer *timer)
{
	if (!*function && stand_is_at_work() && atomic_inc_return(&came) == after)
		panic("planted: processor %d has a machine's at \"%s\", %pS, for the %dth time", raw_smp_processor_id(), place,
		      (void *)get_irq_regs()->ip, after);
	if (READ_ONCE(stands) >= 0)
		panic("planted: processor %d has a machine's at \"%s\", %s+%#x, for the %dth time", stands, place,
		      function, offset, after);
	if (time_after(jiffies, end))
		panic("planted: a machine's processor came to \"%s\" %d times, not %d", place, atomic_read(&came), after);
	hrtimer_forward_now(timer, us_to_ktime(50));
	return HRTIMER_RESTART;
}

static void stand_looks(void *unused)
{
	hrtimer_start(&looks, us_to_ktime(50), HRTIMER_MODE_REL_PINNED_HARD);
}

static int __init stand_init(void)
{
	int error;

	probe.symbol_name = function;
	probe.offset = offset;
	begin = jiffies + msecs_to_jiffies(later);
	end = begin + 20 * HZ;
	hrtimer_setup(&looks, stand_panics, CLOCK_MONOTONIC, HRTIMER_MODE_REL_PINNED_HARD);
	error = smp_call_function_single(on, stand_looks, NULL, 1);
	if (error)
		return error;
	if (!*function)
		return 0;
	error = register_kprobe(&probe);
	if (error)
		hrtimer_cancel(&looks);
	return error;
}
module_init(stand_init);

MODULE_DESCRIPTION("Stops a test server while a machine's processor is at one instruction of KVM");
MODULE_LICENSE("GPL");
