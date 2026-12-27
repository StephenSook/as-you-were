// SPDX-License-Identifier: GPL-2.0-only
/*
 * For the second Linux of a test: takes a piece of the dead one's memory as the
 * place of the next one, so that this Linux can crash too. A Linux that itself
 * runs in such a place has none for another.
 *
 * The place has to look like the one that the kernel sets aside when a server
 * starts: online, with pages that are reserved and that no allocator has. Of
 * memory that is offline /proc/kcore shows only zeros, and then the loader
 * cannot see whether the kernel holds what it was given.
 */
#include <linux/ioport.h>
#include <linux/memory_hotplug.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/page-flags.h>

static unsigned long at, size, resource;
module_param(at, ulong, 0400);
module_param(size, ulong, 0400);
module_param(resource, ulong, 0400);
MODULE_PARM_DESC(resource, "the address of crashk_res, which no module can ask for");

static unsigned long kept;

/*
 * In the place of the kernel's own, which would give these pages to everybody.
 * Nothing of the dead Linux is left there: a processor that still ran its code
 * would show it.
 */
static void next_keep(struct page *page, unsigned int order)
{
	unsigned long number;

	for (number = 0; number < 1UL << order; number++) {
		__ClearPageOffline(page + number);
		SetPageReserved(page + number);
		memset(page_address(page + number), 0xcc, PAGE_SIZE);
	}
	kept += 1UL << order;
}

/* The memory comes online at once, so /sys/devices/system/memory/auto_online_blocks has to say so. */
static int __init next_init(void)
{
	struct resource *place = (struct resource *)resource;
	int error;

	if (!place || strcmp(place->name, "Crash kernel"))
		return -EINVAL;
	if (place->parent)
		return -EBUSY;
	error = set_online_page_callback(&next_keep);
	if (error)
		return error;
	error = add_memory(0, at, size, MHP_NONE);
	restore_online_page_callback(&next_keep);
	if (error)
		return error;
	if (kept != size >> PAGE_SHIFT) {
		pr_err("next: %lu of %lu pages came online\n", kept, size >> PAGE_SHIFT);
		return -EIO;
	}
	place->start = at;
	place->end = at + size - 1;
	/* The loader looks for it in the list of all memory. */
	return insert_resource(&iomem_resource, place);
}
module_init(next_init);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("A place for the next second Linux, for a test");
