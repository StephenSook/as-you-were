// SPDX-License-Identifier: GPL-2.0-only
/*
 * For tests, inside a virtual server only. Ends its Linux in the way that it
 * is told (died.py). Everything it does is a planted fault, and it says so on
 * the console before.
 */
#include <linux/crash_core.h>
#include <linux/delay.h>
#include <linux/irq_work.h>
#include <linux/irqflags.h>
#include <linux/kexec.h>
#include <linux/kprobes.h>
#include <linux/module.h>
#include <linux/netdevice.h>
#include <linux/skbuff.h>
#include <linux/string.h>
#include <net/net_namespace.h>
#include <asm/desc_defs.h>
#include <asm/ptrace.h>

static char *way = "";
module_param(way, charp, 0400);
MODULE_PARM_DESC(way, "interrupt, program, receive, stack, triple, firmware or swap");

static int wait = 200;
module_param(wait, int, 0400);
MODULE_PARM_DESC(wait, "ms between the words on the console and the fault");

static void wrong_write(struct irq_work *work)
{
	static int *nowhere;

	WRITE_ONCE(*READ_ONCE(nowhere), 1);
}

static struct irq_work work = IRQ_WORK_INIT_HARD(wrong_write);

/*
 * Linux calls this for each packet while it empties a network card. A card has
 * a device behind it, and a machine's end of the network has none.
 */
static int receive(struct sk_buff *skb, struct net_device *dev, struct packet_type *type, struct net_device *first)
{
	if (skb->pkt_type != PACKET_OUTGOING && dev->dev.parent && in_serving_softirq())
		wrong_write(NULL);
	kfree_skb(skb);
	return NET_RX_SUCCESS;
}

static struct packet_type every_packet = {
	.type = cpu_to_be16(ETH_P_ALL),
	.func = receive,
	.af_packet_net = &init_net,
};

/* Each call takes a piece of the stack, until none is left. */
static noinline int deeper(int calls)
{
	volatile char piece[256];

	piece[0] = calls;
	return (READ_ONCE(way) ? deeper(calls + 1) : 0) + piece[0];
}

/*
 * A processor that has no place for its exceptions gives up, and the computer
 * starts again. No line of Linux runs after that.
 */
static void triple(void)
{
	static const struct desc_ptr none;

	local_irq_disable();
	asm volatile("lidt %0; int3" : : "m" (none));
}

/*
 * raise arm takes the second Linux out and then puts another one in, in two
 * calls. This ends the server as the second call begins. The kernel gets the
 * caller's registers in one argument, and the fifth of them has the flags.
 */
static int between(struct kprobe *probe, struct pt_regs *regs)
{
	unsigned long flags = ((struct pt_regs *)regs->di)->r8;

	if ((flags & KEXEC_FILE_ON_CRASH) && !(flags & KEXEC_FILE_UNLOAD))
		panic("planted by a test: swap, %s second Linux is loaded", kexec_crash_loaded() ? "a" : "no");
	return 0;
}

static struct kprobe swap = {
	.symbol_name = "__x64_sys_kexec_file_load",
	.pre_handler = between,
};

static int __init die(void)
{
	pr_emerg("die: planted by a test: %s\n", way);
	/* After some of these ways nothing is printed any more. */
	msleep(wait);
	if (!strcmp(way, "interrupt")) {
		irq_work_queue(&work);
		mdelay(1000);
	} else if (!strcmp(way, "program")) {
		wrong_write(NULL);
	} else if (!strcmp(way, "receive")) {
		dev_add_pack(&every_packet);
		return 0;
	} else if (!strcmp(way, "stack")) {
		return deeper(0);
	} else if (!strcmp(way, "triple")) {
		triple();
	} else if (!strcmp(way, "firmware")) {
		/* As __ghes_panic() does, without the error itself. */
		panic("GHES: Fatal hardware error");
	} else if (!strcmp(way, "swap")) {
		return register_kprobe(&swap);
	}
	return -EINVAL;
}

module_init(die);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("for tests: ends this Linux in one of several ways");
