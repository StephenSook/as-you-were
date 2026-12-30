// SPDX-License-Identifier: GPL-2.0-only
/*
 * A console over the network card that also speaks in a panic, for tests on real servers.
 *
 * Linux' own netconsole tells the printk core that its output in a panic is not safe, and since Linux 7.0 that core then
 * holds it back until after the point at which the second Linux is started. So a listener never hears the panic of a
 * server that has one. This console makes no such reservation: a line that is lost or a driver that hangs costs a test
 * and nothing else. It belongs on no server that is needed for anything else.
 *
 * It lets go of the card when the card's driver takes it away, which every restart does. Without that the restart waits
 * for ever for the last user of the card to go: a real server stood still twice.
 *
 *   insmod wire.ko card=<name> from=<IPv4> to=<IPv4> mac=<next one on the way> port=<UDP port>
 */
#include <linux/console.h>
#include <linux/hex.h>
#include <linux/inet.h>
#include <linux/minmax.h>
#include <linux/module.h>
#include <linux/netpoll.h>
#include <linux/rtnetlink.h>

/* A line of the log is longer than a packet at times. */
#define PART 1000

static char *card = "", *from = "", *to = "", *mac = "";
static ushort port = 6666;
module_param(card, charp, 0444);
module_param(from, charp, 0444);
module_param(to, charp, 0444);
module_param(mac, charp, 0444);
module_param(port, ushort, 0444);

static struct netpoll wire = { .name = "wire" };
static DEFINE_SPINLOCK(lock);
static bool speaks;

static void say(struct console *con, struct nbcon_write_context *context)
{
	unsigned int at, part;

	if (!READ_ONCE(speaks) || !nbcon_enter_unsafe(context))
		return;
	for (at = 0; at < context->len; at += part) {
		part = min(context->len - at, PART);
		netpoll_send_udp(&wire, context->outbuf + at, part);
	}
	nbcon_exit_unsafe(context);
}

static void hold(struct console *con, unsigned long *flags)
{
	spin_lock_irqsave(&lock, *flags);
}

static void let_go(struct console *con, unsigned long flags)
{
	spin_unlock_irqrestore(&lock, flags);
}

static struct console console = {
	.name = "wire",
	.flags = CON_ENABLED | CON_PRINTBUFFER | CON_NBCON,
	.write_atomic = say,
	.write_thread = say,
	.device_lock = hold,
	.device_unlock = let_go,
};

static int card_changes(struct notifier_block *block, unsigned long event, void *what)
{
	if (event != NETDEV_UNREGISTER || netdev_notifier_info_to_dev(what) != wire.dev || !READ_ONCE(speaks))
		return NOTIFY_DONE;
	WRITE_ONCE(speaks, false);
	/* say() runs with interrupts off: after this no processor is in it any more. The caller holds the rtnl lock. */
	synchronize_rcu();
	do_netpoll_cleanup(&wire);
	return NOTIFY_DONE;
}

static struct notifier_block notifier = { .notifier_call = card_changes };

static int __init begin(void)
{
	int err;

	if (!in4_pton(from, -1, (u8 *)&wire.local_ip.ip, -1, NULL) || !in4_pton(to, -1, (u8 *)&wire.remote_ip.ip, -1, NULL) ||
	    !mac_pton(mac, wire.remote_mac))
		return -EINVAL;
	strscpy(wire.dev_name, card);
	wire.local_port = port;
	wire.remote_port = port;
	err = netpoll_setup(&wire);
	if (err)
		return err;
	speaks = true;
	err = register_netdevice_notifier(&notifier);
	if (err) {
		netpoll_cleanup(&wire);
		return err;
	}
	register_console(&console);
	return 0;
}

static void __exit end(void)
{
	unregister_console(&console);
	unregister_netdevice_notifier(&notifier);
	/* It does nothing when the card is gone already. */
	netpoll_cleanup(&wire);
}

module_init(begin);
module_exit(end);
MODULE_DESCRIPTION("A console over the network card that also speaks in a panic");
MODULE_LICENSE("GPL");
