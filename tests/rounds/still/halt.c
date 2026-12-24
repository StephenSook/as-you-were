// SPDX-License-Identifier: GPL-2.0-only
/*
 * For a test: this Linux dies as soon as it comes to a function of the kernel or of a module, at the n-th time. So a
 * crash can be planted in the middle of a step without a word about it in what is tested.
 */
#include <linux/kprobes.h>
#include <linux/module.h>

static char *at;
module_param(at, charp, 0400);
MODULE_PARM_DESC(at, "the name of the function");

static unsigned int times = 1;
module_param(times, uint, 0400);
MODULE_PARM_DESC(times, "at which call of it");

static atomic_t calls;

static int halt_here(struct kprobe *probe, struct pt_regs *regs)
{
	if (atomic_inc_return(&calls) == times)
		panic("planted by a test: in %s, call %u", at, times);
	return 0;
}

static struct kprobe probe = { .pre_handler = halt_here };

static int __init halt_init(void)
{
	probe.symbol_name = at;
	return at ? register_kprobe(&probe) : -EINVAL;
}
module_init(halt_init);

static void __exit halt_exit(void)
{
	unregister_kprobe(&probe);
}
module_exit(halt_exit);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Crashes at a function, for a test");
