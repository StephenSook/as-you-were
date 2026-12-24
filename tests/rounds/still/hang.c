// SPDX-License-Identifier: GPL-2.0-only
/*
 * For tests, inside a virtual server only. A driver whose part in a restart
 * never ends, as one that waits for a card that does not answer: Linux calls
 * each driver's shutdown before it starts the server again, one after the
 * other.
 */
#include <linux/delay.h>
#include <linux/module.h>
#include <linux/platform_device.h>

static struct platform_device *device;

static void hang_shutdown(struct platform_device *of)
{
	pr_emerg("hang: planted: this driver's shutdown never returns\n");
	for (;;)
		msleep(1000);
}

static struct platform_driver driver = {
	.shutdown = hang_shutdown,
	.driver = { .name = "ayw-hang" },
};

static int __init hang_init(void)
{
	int error = platform_driver_register(&driver);

	if (error)
		return error;
	device = platform_device_register_simple("ayw-hang", PLATFORM_DEVID_NONE, NULL, 0);
	if (IS_ERR(device)) {
		platform_driver_unregister(&driver);
		return PTR_ERR(device);
	}
	return 0;
}

module_init(hang_init);
MODULE_DESCRIPTION("As You Were: a planted driver that hangs in a restart");
MODULE_LICENSE("GPL");
