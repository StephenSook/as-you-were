#include <linux/cpu.h>
#include <linux/cpuhotplug.h>
#include <linux/ftrace.h>
#include <linux/io.h>
#include <linux/ioport.h>
#include <linux/module.h>
#include <linux/random.h>
#include <asm/msr.h>
#include <asm/smp.h>
#include <asm/tsc.h>

#include "still.h"

static unsigned long long still_at;
module_param(still_at, ullong, 0400);
MODULE_PARM_DESC(still_at, "without a kept region: the physical address of the kept memory that says which processors stopped in a crash");

static struct virtax_still_head *head;
static struct virtax_still *table;
static void *mapped;
static int hotplug;

/*
 * Where the crash path may write: the kept region's own room when the module
 * has a kept region, and else the place it is told.
 */
void *__weak virtax_keep_room(u64 *size)
{
	*size = 0;
	if (!still_at)
		return NULL;
	if (!PAGE_ALIGNED(still_at) ||
	    region_intersects(still_at, VIRTAX_STILL_ROOM, IORESOURCE_SYSTEM_RAM, IORES_DESC_NONE) !=
		    REGION_DISJOINT) {
		pr_err("virtax_host: %#llx is this kernel's own memory: the stop of the processors is not watched\n",
		       still_at);
		return NULL;
	}
	mapped = memremap(still_at, VIRTAX_STILL_ROOM, MEMREMAP_WB);
	if (mapped)
		*size = VIRTAX_STILL_ROOM;
	return mapped;
}

void notrace __weak virtax_crash_save(unsigned int cpu, struct pt_regs *regs)
{
}

/* From here on this processor does nothing for anybody any more. */
static __always_inline void virtax_still_answer(unsigned int cpu, struct pt_regs *regs)
{
	virtax_crash_save(cpu, regs);
	smp_wmb();
	WRITE_ONCE(table[cpu].answered, (u32)head->number);
}

/*
 * The two places are in the crash path itself. A panic notifier would come too
 * late: the second kernel starts before any of them. Both run where the
 * processor's work is over for good, so nothing here may wait or fail.
 */

/* On the processor that crashed, before it tells the others to stop. */
static void notrace virtax_still_ask(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
				     struct ftrace_regs *regs)
{
	unsigned int cpu = raw_smp_processor_id();

	head->crashed = cpu;
	head->asked = rdtsc_ordered();
	virtax_still_answer(cpu, NULL);
	smp_wmb();
	WRITE_ONCE(head->state, VIRTAX_STILL_ASKED);
}

/* On each other processor, in the interrupt that tells it to stop and that it never leaves. */
static void notrace virtax_still_stop(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
				      struct ftrace_regs *regs)
{
	virtax_still_answer(raw_smp_processor_id(), (struct pt_regs *)ftrace_regs_get_argument(regs, 1));
}

/*
 * Permanent: they must not go quiet when somebody switches function tracing
 * off. No protection against recursion, which could swallow the one call that
 * counts: neither function calls anything that is traced.
 */
static struct ftrace_ops asking = { .func = virtax_still_ask, .flags = FTRACE_OPS_FL_PERMANENT };
static struct ftrace_ops stopping = { .func = virtax_still_stop, .flags = FTRACE_OPS_FL_PERMANENT };

static int virtax_still_hook(struct ftrace_ops *ops, const char *function)
{
	char name[40];
	int length = strscpy(name, function, sizeof(name));
	int error = ftrace_set_filter(ops, name, length, 1);

	return error ?: register_ftrace_function(ops);
}

/*
 * A processor counts from before it is started until after it is gone, not only
 * while it is online: in between it runs code of this kernel too.
 */
static int virtax_still_started(unsigned int cpu)
{
	table[cpu].cpu = per_cpu(x86_cpu_to_apicid, cpu);
	WRITE_ONCE(table[cpu].answered, ~(u32)head->number);
	return 0;
}

static int virtax_still_gone(unsigned int cpu)
{
	WRITE_ONCE(table[cpu].answered, 0);
	return 0;
}

/* The number of this watch and where its answers lie, for whoever loads the second kernel. Empty: nothing is watched. */
static int virtax_still_say(char *buffer, const struct kernel_param *param)
{
	if (!head)
		return 0;
	return sysfs_emit(buffer, "%016llx %#llx\n", head->number, (u64)slow_virt_to_phys(head));
}

static const struct kernel_param_ops still_ops = { .get = virtax_still_say };
module_param_cb(still, &still_ops, NULL, 0444);
MODULE_PARM_DESC(still, "the number of this watch over the stop of the processors and the physical address of its answers (read only)");

static void virtax_still_forget(void)
{
	if (head)
		head->magic = 0;
	head = NULL;
	if (mapped)
		memunmap(mapped);
	mapped = NULL;
}

/*
 * A module that cannot watch still works as virtax's own: then `still` is
 * empty, and nobody calls the server protected.
 */
void virtax_still_start(void)
{
	const char *what;
	u64 size;
	void *room = virtax_keep_room(&size);
	int error;

	if (!room)
		return;
	if (size < VIRTAX_STILL_ROOM ||
	    VIRTAX_STILL_TABLE + nr_cpu_ids * sizeof(struct virtax_still) > VIRTAX_STILL_ROOM) {
		pr_err("virtax_host: no room for the answers of %u processors: their stop is not watched\n", nr_cpu_ids);
		virtax_still_forget();
		return;
	}
	memset(room, 0, VIRTAX_STILL_ROOM);
	table = room + VIRTAX_STILL_TABLE;
	head = room;
	/* Neither half of the pair may look like a processor that was never started. */
	do
		head->number = get_random_u64();
	while (!(u32)head->number || !~(u32)head->number);
	head->size = nr_cpu_ids;
	head->crashed = ~0U;
	head->khz = tsc_khz;
	head->state = VIRTAX_STILL_WATCHES;

	what = "count the processors";
	hotplug = cpuhp_setup_state(CPUHP_BP_PREPARE_DYN, "virtax:still", virtax_still_started, virtax_still_gone);
	error = hotplug;
	if (error < 0)
		goto forget;
	what = "follow the stop of the others";
	error = virtax_still_hook(&stopping, "kdump_nmi_callback");
	if (error)
		goto uncount;
	what = "follow the crash path";
	error = virtax_still_hook(&asking, "kdump_nmi_shootdown_cpus");
	if (error)
		goto unhook;
	smp_wmb();
	head->magic = VIRTAX_STILL_MAGIC;
	return;
unhook:
	unregister_ftrace_function(&stopping);
uncount:
	cpuhp_remove_state_nocalls(hotplug);
forget:
	virtax_still_forget();
	pr_err("virtax_host: cannot %s (%d): the stop of the processors is not watched\n", what, error);
}

void virtax_still_end(void)
{
	if (!head)
		return;
	unregister_ftrace_function(&asking);
	unregister_ftrace_function(&stopping);
	cpuhp_remove_state_nocalls(hotplug);
	virtax_still_forget();
}
