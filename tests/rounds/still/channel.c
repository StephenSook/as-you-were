// SPDX-License-Identifier: GPL-2.0-only
/*
 * For tests, inside a virtual server only. Takes one channel of the old-style
 * DMA, as the driver of an old card would, and does nothing with it.
 */
#include <linux/module.h>
#include <asm/dma.h>

static int __init channel_init(void)
{
	return request_dma(1, "planted");
}

static void __exit channel_exit(void)
{
	free_dma(1);
}

module_init(channel_init);
module_exit(channel_exit);
MODULE_DESCRIPTION("As You Were: a planted user of old-style DMA");
MODULE_LICENSE("GPL");
