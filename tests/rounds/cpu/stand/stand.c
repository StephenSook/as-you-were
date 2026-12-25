// SPDX-License-Identifier: GPL-2.0-only
/*
 * Lets a test server crash while a processor of a machine is at one instruction of KVM. That processor stands still
 * there, as if time had stopped for it, and another one panics. For tests/rounds/cpu.sh, and for tests/rounds/signal.sh,
 * which lets the server's network thread stand still instead.
 */
#include <linux/delay.h>
#include <linux/jiffies.h>
#include <linux/kprobes.h>
#include <linux/kthread.h>
#include <linux/module.h>
#include <linux/string.h>

static char *place = "";
module_param(place, charp, 0444);
MODULE_PARM_DESC(place, "What the test calls it");
static char *function = "";
module_param(function, charp, 0444);
MODULE_PARM_DESC(function, "The function of KVM");
static unsigned int offset;
module_param(offset, uint, 0444);
MODULE_PARM_DESC(offset, "Where in it the instruction begins");
static char *who = "virtax-cpu-";
module_param(who, charp, 0444);
MODULE_PARM_DESC(who, "How the name of the program begins that stands still");
static int after = 1;
module_param(after, int, 0444);
MODULE_PARM_DESC(after, "At which time that it comes there");
static unsigned int on;
module_param(on, uint, 0444);
MODULE_PARM_DESC(on, "The server's processor that panics");

static atomic_t came = ATOMIC_INIT(0);
static int stands = -1;

/* Nothing is written here: what KVM wrote last has to be what the crash finds. */
static int stand_still(struct kprobe *probe, struct pt_regs *regs)
{
	if (strncmp(current->comm, who, strlen(who)) || raw_smp_processor_id() == on ||
	    atomic_inc_return(&came) != after)
		return 0;
	WRITE_ONCE(stands, raw_smp_processor_id());
	for (;;)
		cpu_relax();
}

static struct kprobe probe = { .pre_handler = stand_still };

static int stand_panics(void *unused)
{
	unsigned long end = jiffies + 20 * HZ;

	while (!kthread_should_stop()) {
		if (READ_ONCE(stands) >= 0)
			panic("planted: processor %d has a machine's at \"%s\", %s+%#x, for the %dth time", stands, place,
			      function, offset, after);
		if (time_after(jiffies, end))
			panic("planted: a machine's processor came to \"%s\" %d times, not %d", place, atomic_read(&came),
			      after);
		usleep_range(20, 50);
	}
	return 0;
}

static int __init stand_init(void)
{
	struct task_struct *task;
	int error;

	probe.symbol_name = function;
	probe.offset = offset;
	task = kthread_run_on_cpu(stand_panics, NULL, on, "stand/%u");
	if (IS_ERR(task))
		return PTR_ERR(task);
	error = register_kprobe(&probe);
	if (error)
		kthread_stop(task);
	return error;
}
module_init(stand_init);

MODULE_DESCRIPTION("Stops a test server while a machine's processor is at one instruction of KVM");
MODULE_LICENSE("GPL");
