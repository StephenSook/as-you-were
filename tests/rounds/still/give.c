// SPDX-License-Identifier: GPL-2.0-only
/*
 * For the second Linux of a test: uses memory of the dead one in each of the ways that there are, one after the other,
 * so that the test sees which of them a reader of that memory notices.
 */
#include <linux/ioport.h>
#include <linux/memory.h>
#include <linux/memory_hotplug.h>
#include <linux/memremap.h>
#include <linux/module.h>
#include <linux/slab.h>

static unsigned long at;
module_param(at, ulong, 0400);
MODULE_PARM_DESC(at, "where the dead Linux' memory ends; each way takes the next block below");

static int pages(const char *name, unsigned long size)
{
	struct dev_pagemap *map;

	if (name && !request_mem_region(at, size, name))
		return -EBUSY;
	map = kzalloc(sizeof(*map), GFP_KERNEL);
	if (!map)
		return -ENOMEM;
	map->type = MEMORY_DEVICE_GENERIC;
	map->nr_range = 1;
	map->range.start = at;
	map->range.end = at + size - 1;
	return PTR_ERR_OR_ZERO(memremap_pages(map, NUMA_NO_NODE));
}

static int way_set(const char *way, const struct kernel_param *kp)
{
	unsigned long size = memory_block_size_bytes();

	at -= size;
	pr_info("give: %lu bytes at %#lx: %s", size, at, way);
	if (sysfs_streq(way, "pages"))
		return pages(NULL, size);
	if (sysfs_streq(way, "named"))
		return pages("virtax pages of a test", size);
	if (sysfs_streq(way, "crash"))
		return request_mem_region(at, size, "Crash kernel") ? 0 : -EBUSY;
	if (sysfs_streq(way, "added"))
		return add_memory(0, at, size, MHP_NONE);
	if (sysfs_streq(way, "managed"))
		return add_memory_driver_managed(0, at, size, "System RAM (still)", MHP_NONE);
	return -EINVAL;
}

static const struct kernel_param_ops way_ops = { .set = way_set };
module_param_cb(way, &way_ops, NULL, 0200);
MODULE_PARM_DESC(way, "pages, named, crash, added or managed");

/* It stays until the restart: nothing here can be taken back. */
static int __init give_init(void)
{
	return at ? 0 : -EINVAL;
}
module_init(give_init);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Uses memory of the dead Linux, for a test");
