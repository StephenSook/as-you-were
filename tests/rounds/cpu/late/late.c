// SPDX-License-Identifier: GPL-2.0-only
/*
 * Lets a test server crash while one of its processors gets no time from the computer under it, and lets that one come
 * back while the machines are being written down. For tests/rounds/cpu.sh. cpu/hold.py takes the time away from outside:
 * nothing in the server can stop a processor that runs a machine and leave it there.
 */
#include <linux/bits.h>
#include <linux/delay.h>
#include <linux/jiffies.h>
#include <linux/kprobes.h>
#include <linux/kthread.h>
#include <linux/module.h>
#include <linux/smp.h>

static unsigned int on;
module_param(on, uint, 0444);
MODULE_PARM_DESC(on, "The server's processor that panics");
static unsigned int late = 3;
module_param(late, uint, 0444);
MODULE_PARM_DESC(late, "The one that gets no time");
static bool waits = true;
module_param(waits, bool, 0444);
MODULE_PARM_DESC(waits, "Whether the look at the stopped processors waits for that one, so that it stops before the look is over");

static atomic_t answers = ATOMIC_INIT(0);
/* A bit for each processor that was told to stop and has done what virtax's module does then. */
static atomic_t stopped = ATOMIC_INIT(0);

static int late_stopped(struct kprobe *probe, struct pt_regs *regs)
{
	atomic_or(BIT(raw_smp_processor_id()), &stopped);
	return 0;
}

/*
 * The module asks for the name of the place where each processor stood, after
 * everything is copied and one processor after the other. So the first name is
 * between the copy and the look at a processor with a higher number.
 */
static int late_waits(struct kprobe *probe, struct pt_regs *regs)
{
	int ms;

	/* The panic itself writes names too, but then nothing has stopped yet. */
	if (!waits || raw_smp_processor_id() != on || !atomic_read(&stopped))
		return 0;
	for (ms = 0; ms < 5000 && !(atomic_read(&stopped) & BIT(late)); ms++)
		mdelay(1);
	return 0;
}

/* Behind the five bytes for ftrace, so that this probe is none of ftrace's: a hook of ftrace asks for the name. */
static struct kprobe naming = { .symbol_name = "sprint_symbol", .offset = 5, .pre_handler = late_waits };
static struct kprobe stopping = { .symbol_name = "crash_save_cpu", .pre_handler = late_stopped };

static void late_answers(void *unused)
{
	atomic_inc(&answers);
}

static call_single_data_t question = CSD_INIT(late_answers, NULL);

static int late_panics(void *unused)
{
	unsigned long end = jiffies + 20 * HZ, asked = jiffies;
	int before = atomic_read(&answers);

	smp_call_function_single_async(late, &question);
	while (!kthread_should_stop()) {
		if (atomic_read(&answers) != before) {
			before = atomic_read(&answers);
			asked = jiffies;
			smp_call_function_single_async(late, &question);
		} else if (time_after(jiffies, asked + HZ / 5)) {
			panic("planted: processor %u gets no time", late);
		}
		if (time_after(jiffies, end))
			panic("planted: processor %u had time all along", late);
		usleep_range(1000, 2000);
	}
	return 0;
}

static int __init late_init(void)
{
	struct kprobe *probes[] = { &naming, &stopping };
	struct task_struct *task;
	int error = register_kprobes(probes, ARRAY_SIZE(probes));

	if (error)
		return error;
	task = kthread_run_on_cpu(late_panics, NULL, on, "late/%u");
	if (IS_ERR(task))
		unregister_kprobes(probes, ARRAY_SIZE(probes));
	return PTR_ERR_OR_ZERO(task);
}
module_init(late_init);

MODULE_DESCRIPTION("Crashes a test server while one of its processors gets no time");
MODULE_LICENSE("GPL");
