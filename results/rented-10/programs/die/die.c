// SPDX-License-Identifier: GPL-2.0-only
/*
 * Kills the server that loads it, in one of five ways. For the rounds of results/rented-10 and nothing else: it is no part
 * of the build, and it is loaded for a crash and only then.
 *
 *   oops    the program that loads it writes to an address that is not there
 *   irq     BUG() in the hard interrupt of a timer
 *   vcpu    an interrupt takes a processor out of a machine, and in that interrupt the kernel panics, before the thread of
 *           the machine's processor goes on. pid= names that thread
 *   lockup  this processor stands still with its interrupts off. Nothing tells Linux of it
 *   write   a panic right before a write is given to a drive, while Linux counts at least least= others to the same part of
 *           that drive as under way. How many of those the drive has already is not known. Each driver of a drive calls blk_mq_start_request() for it right before
 *
 * Each says one line before it, with what was so in that moment. Without a way it does nothing and is not loaded.
 */
#include <linux/blk-mq.h>
#include <linux/delay.h>
#include <linux/hrtimer.h>
#include <linux/irqflags.h>
#include <linux/kprobes.h>
#include <linux/module.h>
#include <linux/part_stat.h>
#include <linux/pid.h>
#include <linux/sched.h>
#include <linux/smp.h>
#include <linux/string.h>

static char *way = "";
static int pid;
static unsigned int least = 8;
module_param(way, charp, 0);
module_param(pid, int, 0);
module_param(least, uint, 0);

static struct hrtimer timer;
static unsigned int most;
static atomic_t once = ATOMIC_INIT(0);

static enum hrtimer_restart in_interrupt_of_a_timer(struct hrtimer *of)
{
	pr_emerg("die: irq: in the hard interrupt of a timer: %s, over %s (%d)\n",
		 in_hardirq() ? "yes" : "NO", current->comm, current->pid);
	BUG();
	return HRTIMER_NORESTART;
}

/* In an interrupt on the processor where the thread was. PF_VCPU is set from the entry into the machine until its time is
 * counted, and the interrupt that took the processor out of the machine is handled before that. */
static void out_of_a_machine(void *of)
{
	if (current != of || !(current->flags & PF_VCPU))
		return;
	pr_emerg("die: vcpu: an interrupt took processor %d out of a machine, in its thread %s (%d)\n",
		 smp_processor_id(), current->comm, current->pid);
	panic("die: in the thread of a machine");
}

static int hit_a_machine(void)
{
	struct task_struct *thread = get_pid_task(find_vpid(pid), PIDTYPE_PID);
	unsigned long end = jiffies + 20 * HZ;

	if (!thread)
		return -ESRCH;
	while (time_before(jiffies, end)) {
		smp_call_function_single(task_cpu(thread), out_of_a_machine, thread, 1);
		usleep_range(50, 150);
	}
	put_task_struct(thread);
	pr_err("die: vcpu: the thread %d was not met in its machine in 20 s\n", pid);
	return -ETIMEDOUT;
}

/* Linux counts a request for the part of the drive that it goes to, and for nothing else. */
static unsigned int writes_on_their_way(struct block_device *drive)
{
	unsigned int all = 0;
	int cpu;

	for_each_possible_cpu(cpu)
		all += part_stat_local_read_cpu(drive, in_flight[1], cpu);
	return (int)all < 0 ? 0 : all;
}

static int handed_over(struct kprobe *at, struct pt_regs *regs)
{
	struct request *write = (void *)regs->di; /* its first and only word */
	unsigned int others;

	if (req_op(write) != REQ_OP_WRITE || !blk_rq_bytes(write) || !write->q->disk)
		return 0;
	others = writes_on_their_way(write->part ? write->part : write->q->disk->part0);
	if (others > most)
		most = others;
	if (others <= least || atomic_xchg(&once, 1))
		return 0;
	pr_emerg("die: write: %u bytes go to %s at sector %llu next, and %u other writes are under way, over %s (%d)\n",
		 blk_rq_bytes(write), write->q->disk->disk_name, (unsigned long long)blk_rq_pos(write), others - 1,
		 current->comm, current->pid);
	panic("die: right before a write");
	return 0;
}

static struct kprobe probe = { .symbol_name = "blk_mq_start_request", .pre_handler = handed_over };

static int __init die_init(void)
{
	pr_emerg("die: %s: on processor %d, in %s (%d)\n", way, raw_smp_processor_id(), current->comm, current->pid);
	if (!strcmp(way, "oops")) {
		*(volatile int *)8 = 1;
	} else if (!strcmp(way, "irq")) {
		hrtimer_setup(&timer, in_interrupt_of_a_timer, CLOCK_MONOTONIC, HRTIMER_MODE_REL_PINNED_HARD);
		hrtimer_start(&timer, ms_to_ktime(20), HRTIMER_MODE_REL_PINNED_HARD);
		msleep(5000);
	} else if (!strcmp(way, "vcpu")) {
		return hit_a_machine();
	} else if (!strcmp(way, "lockup")) {
		local_irq_disable();
		for (;;)
			cpu_relax();
	} else if (!strcmp(way, "write")) {
		int error = register_kprobe(&probe);

		if (error)
			return error;
		msleep(20000);
		unregister_kprobe(&probe);
		pr_err("die: write: no write with %u others under way in 20 s, the most were %d\n", least, (int)most - 1);
		return -ETIMEDOUT;
	} else {
		return -EINVAL;
	}
	return -EIO; /* still alive */
}

module_init(die_init);
MODULE_DESCRIPTION("As You Were: five ways to die, for a test");
MODULE_LICENSE("GPL");
