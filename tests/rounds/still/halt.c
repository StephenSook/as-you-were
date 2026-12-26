// SPDX-License-Identifier: GPL-2.0-only
/*
 * For a test: this Linux dies as soon as it comes to a function of the kernel or of a module, at the n-th time. So a
 * crash can be planted in the middle of a step without a word about it in what is tested. With `skip` it lives, and that
 * function does nothing from then on.
 */
#include <linux/kprobes.h>
#include <linux/module.h>

static char *at;
module_param(at, charp, 0400);
MODULE_PARM_DESC(at, "the name of the function");

static unsigned int times = 1;
module_param(times, uint, 0400);
MODULE_PARM_DESC(times, "at which call of it");

static bool skip;
module_param(skip, bool, 0400);
MODULE_PARM_DESC(skip, "it does nothing instead, at that call and at each one after it");

static atomic_t calls;

/* The stack is as at the start of the function that was called, so this returns to its caller. */
static noinline notrace void nothing(void)
{
}

static int halt_here(struct kprobe *probe, struct pt_regs *regs)
{
	unsigned int call = atomic_inc_return(&calls);

	if (!skip && call == times)
		panic("planted by a test: in %s, call %u", at, times);
	if (!skip || call < times)
		return 0;
	pr_info_once("%s does nothing from call %u on\n", at, call);
	regs->ip = (unsigned long)nothing;
	return 1;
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
