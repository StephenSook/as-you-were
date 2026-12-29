// SPDX-License-Identifier: GPL-2.0-only
/* A planted fault for a test server: when this Linux dies, some interrupts still wait in the local APIC of the processor
 * on which it ends, as they do when cards were at work. The next Linux starts on that processor and inherits them.
 */
#include <linux/kprobes.h>
#include <linux/module.h>
#include <asm/apic.h>

static int vectors[8] = { 0x31, 0x35 };
static int count = 2;
module_param_array(vectors, int, &count, 0444);
MODULE_PARM_DESC(vectors, "the vectors that wait at the end");

static int at_the_end(struct kprobe *probe, struct pt_regs *regs)
{
	int i;

	/* Interrupts are off here, and nobody turns them on again. */
	for (i = 0; i < count; i++)
		apic->send_IPI_self(vectors[i]);
	pr_emerg("two: %d interrupts wait on processor %d, irqs off %d\n", count, raw_smp_processor_id(), irqs_disabled());
	return 0;
}

static struct kprobe end = { .symbol_name = "__crash_kexec", .pre_handler = at_the_end };

static int __init two_init(void) { return register_kprobe(&end); }
static void __exit two_exit(void) { unregister_kprobe(&end); }
module_init(two_init);
module_exit(two_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Interrupts that wait at the end of a Linux");
