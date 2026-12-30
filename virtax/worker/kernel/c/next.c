/*
 * The memory of the Linux that died, for the one that came after it (next.h).
 *
 * The kernel can add memory while it runs, a block at a time, and has an
 * official place for whoever wants to keep some pages of it back
 * (set_online_page_callback). Both are used here as they are meant. Only the
 * place for the next second Linux has no door: the kernel looks for it in
 * crashk_res, which it fills as a server starts and never again.
 */
#include <linux/capability.h>
#include <linux/crash_dump.h>
#include <linux/ioport.h>
#include <linux/memory.h>
#include <linux/memory_hotplug.h>
#include <linux/miscdevice.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/numa.h>
#include <linux/page-flags.h>
#include <linux/slab.h>
#include <linux/uaccess.h>

#include "next.h"

#if IS_ENABLED(CONFIG_MEMORY_HOTPLUG) && IS_ENABLED(CONFIG_CRASH_DUMP)

static DEFINE_MUTEX(virtax_next_lock);

/* What virtax_next_page goes by while a piece comes online. */
static struct {
	unsigned long first;
	unsigned long end;
	const struct virtax_next_hole *holes;
	u32 holes_count;
	/* The first hole that does not lie before the pages that came so far: they come in order. */
	u32 hole;
	bool place;
	unsigned long given;
} virtax_next;

/*
 * A page of a place looks as the pages do that the kernel sets aside when a
 * server starts: it is online and reserved, so that no allocator has it. The
 * loader reads the place through /proc/kcore to see whether the kernel holds
 * what it was given, and that shows zeros for memory that is offline or whose
 * pages say so (fs/proc/kcore.c, KCORE_RAM).
 *
 * A page in a hole stays as it came: PageOffline with its one reference. Then
 * nobody gets it, reads it or takes its block away again.
 */
static void virtax_next_one(struct page *page, unsigned int order)
{
	unsigned long pfn = page_to_pfn(page), number, start, end;

	if (virtax_next.place) {
		for (number = 0; number < 1UL << order; number++) {
			__ClearPageOffline(page + number);
			SetPageReserved(page + number);
		}
		virtax_next.given += 1UL << order;
		return;
	}
	while (virtax_next.hole < virtax_next.holes_count) {
		start = PHYS_PFN(virtax_next.holes[virtax_next.hole].at);
		end = start + PHYS_PFN(virtax_next.holes[virtax_next.hole].size);
		if (end <= pfn) {
			virtax_next.hole++;
			continue;
		}
		if (start >= pfn + (1UL << order))
			break;
		if (start <= pfn && end >= pfn + (1UL << order))
			return;
		/* Some of it: each half for itself, down to a single page, which a hole has or has not. */
		virtax_next_one(page, order - 1);
		virtax_next_one(page + (1UL << (order - 1)), order - 1);
		return;
	}
	generic_online_page(page, order);
	virtax_next.given += 1UL << order;
}

/* In the place of the kernel's own, which gives all pages to everybody. Memory of anybody else goes there as ever. */
static void virtax_next_page(struct page *page, unsigned int order)
{
	unsigned long pfn = page_to_pfn(page);

	if (pfn < virtax_next.first || pfn >= virtax_next.end)
		generic_online_page(page, order);
	else
		virtax_next_one(page, order);
}

static const char *virtax_next_holes_wrong(const struct virtax_next_give *give, const struct virtax_next_hole *holes)
{
	u64 at = give->at;
	u32 number;

	for (number = 0; number < give->holes_count; number++) {
		const struct virtax_next_hole *hole = holes + number;

		if (!hole->size || !PAGE_ALIGNED(hole->at) || !PAGE_ALIGNED(hole->size))
			return "a hole is not in whole pages";
		if (hole->at < at || hole->at - give->at >= give->size || hole->size > give->at + give->size - hole->at)
			return "the holes are not in order, or not in the piece";
		at = hole->at + hole->size;
	}
	return NULL;
}

/* An address that a program names is looked at before it is written to: it must be one of the two empty places. */
static const char *virtax_next_resource_wrong(u64 address)
{
	struct resource place;
	char name[sizeof("Crash kernel")];

	if (copy_from_kernel_nofault(&place, (void *)address, sizeof(place)) ||
	    copy_from_kernel_nofault(name, place.name, sizeof(name)) || memcmp(name, "Crash kernel", sizeof(name)) ||
	    place.desc != IORES_DESC_CRASH_KERNEL)
		return "this is not where the kernel looks for the place of a second Linux";
	if (place.start || place.end || place.parent)
		return "this Linux has a place for a second one already";
	return NULL;
}

static const char *virtax_next_wrong(const struct virtax_next_give *give, const struct virtax_next_hole *holes)
{
	bool low = give->use == VIRTAX_NEXT_LOW;
	unsigned long step = low ? VIRTAX_NEXT_LOW_ALIGN : memory_block_size_bytes();

	if (give->use > VIRTAX_NEXT_LOW)
		return "it does not say what the piece is for";
	if (!give->size || !IS_ALIGNED(give->at, step) || !IS_ALIGNED(give->size, step) ||
	    give->at + give->size < give->at)
		return low ? "the low part is not in whole steps of 16 MiB" :
			     "the piece is not in whole blocks of memory";
	/*
	 * Whatever the kernel has a name for is no memory to take: the kept region
	 * and the kept disk, what the firmware holds, cards, and this Linux' own.
	 */
	if (region_intersects(give->at, give->size, 0, IORES_DESC_NONE) != REGION_DISJOINT)
		return "something that the kernel knows lies in the piece (/proc/iomem)";
	/*
	 * The kernel takes away its own right to write to both parts of the place
	 * (kexec_mark_crashkres). It passes over memory that it has no entry for,
	 * but only below the end of all that it has.
	 */
	if (low && give->at + give->size > __pa(high_memory - 1) + 1)
		return "the low part ends above all memory that this Linux has";
	if (give->use != VIRTAX_NEXT_MEMORY) {
		if (give->holes_count)
			return "a place for a second Linux has no holes";
		return virtax_next_resource_wrong(give->resource);
	}
	return virtax_next_holes_wrong(give, holes);
}

/*
 * The node of the server that this memory belongs to. The usual question
 * (memory_add_physaddr_to_nid) knows only the memory that this Linux woke with,
 * and names the first node for all other.
 */
static int virtax_next_node(u64 address)
{
	int node = phys_to_target_node(address);

	return node == NUMA_NO_NODE ? memory_add_physaddr_to_nid(address) : node;
}

/* From here on the loader finds the place, and the next second Linux gets it as its memory. */
static const char *virtax_next_set(const struct virtax_next_give *give, int *error)
{
	struct resource *place = (struct resource *)give->resource;

	place->start = give->at;
	place->end = give->at + give->size - 1;
	/* The loader looks for it in the list of all memory. */
	*error = insert_resource(&iomem_resource, place);
	if (*error) {
		place->start = 0;
		place->end = 0;
		return "the place does not go into the list of all memory";
	}
	return NULL;
}

static const char *virtax_next_take(struct virtax_next_give *give, const struct virtax_next_hole *holes, int *error)
{
	const char *wrong = virtax_next_wrong(give, holes);
	unsigned long missing = 0;
	u32 number;

	*error = -EINVAL;
	if (wrong)
		return wrong;
	/*
	 * This Linux puts nothing into the low part: the loader goes by crashk_res
	 * alone. So it is only written down, and this memory never becomes our own.
	 * It could not on a large server, where a block has 2 GiB and each one below
	 * 4 GiB holds something of the firmware's.
	 */
	if (give->use == VIRTAX_NEXT_LOW) {
		/*
		 * Nor is it this Linux' memory in that list. Whoever walks over all
		 * memory there would come to pages that do not exist, and the kernel
		 * then never makes the list behind /proc/kcore anew.
		 */
		((struct resource *)give->resource)->flags &= ~IORESOURCE_SYSRAM;
		wrong = virtax_next_set(give, error);
		give->given = wrong ? 0 : give->size;
		return wrong;
	}
	for (number = 0; number < give->holes_count; number++)
		missing += PHYS_PFN(holes[number].size);
	virtax_next.first = PHYS_PFN(give->at);
	virtax_next.end = virtax_next.first + PHYS_PFN(give->size);
	virtax_next.holes = holes;
	virtax_next.holes_count = give->holes_count;
	virtax_next.hole = 0;
	virtax_next.place = give->use != VIRTAX_NEXT_MEMORY;
	virtax_next.given = 0;
	*error = set_online_page_callback(&virtax_next_page);
	if (*error)
		return "somebody else decides here what becomes of new memory";
	/* Pieces beside each other become one entry: the list for the next second Linux has room for so many only. */
	*error = add_memory(virtax_next_node(give->at), give->at, give->size,
			    virtax_next.place ? MHP_NONE : MHP_MERGE_RESOURCE);
	/* It fails only where the callback is not ours, and that was looked at above. */
	WARN_ON(restore_online_page_callback(&virtax_next_page));
	give->given = (u64)virtax_next.given << PAGE_SHIFT;
	if (*error)
		return "the kernel does not take this memory";
	if (virtax_next.given + missing != PHYS_PFN(give->size)) {
		*error = -EIO;
		return "not all of it came online (/sys/devices/system/memory/auto_online_blocks has to say online)";
	}
	return virtax_next.place ? virtax_next_set(give, error) : NULL;
}

static long virtax_next_give(struct virtax_next_give __user *user)
{
	struct virtax_next_hole *holes = NULL;
	struct virtax_next_give give;
	const char *refused;
	int error;

	if (copy_from_user(&give, user, sizeof(give)))
		return -EFAULT;
	if (give.holes_count) {
		/* More than a hole at every second page of the largest block there is cannot be. */
		if (give.holes_count > SZ_2G / PAGE_SIZE / 2)
			return -EINVAL;
		holes = vmemdup_array_user((void __user *)give.holes, give.holes_count, sizeof(*holes));
		if (IS_ERR(holes))
			return PTR_ERR(holes);
	}
	give.given = 0;
	memset(give.refused, 0, sizeof(give.refused));
	mutex_lock(&virtax_next_lock);
	refused = virtax_next_take(&give, holes, &error);
	mutex_unlock(&virtax_next_lock);
	kvfree(holes);
	if (refused)
		strscpy(give.refused, refused, sizeof(give.refused));
	if (copy_to_user(user, &give, sizeof(give)))
		return -EFAULT;
	return error;
}

static long virtax_next_ioctl(struct file *file, unsigned int command, unsigned long argument)
{
	if (!capable(CAP_SYS_ADMIN))
		return -EPERM;
	return command == VIRTAX_NEXT_GIVE ? virtax_next_give((void __user *)argument) : -ENOTTY;
}

static const struct file_operations virtax_next_operations = {
	.owner = THIS_MODULE,
	.unlocked_ioctl = virtax_next_ioctl,
};

static struct miscdevice virtax_next_device = {
	.minor = MISC_DYNAMIC_MINOR,
	.name = "virtax-next",
	.fops = &virtax_next_operations,
	.mode = 0600,
};

static bool started;

/* Without it this Linux stays as small as it woke, and says so: no reason to be without the machines. */
void virtax_next_start(void)
{
	int error;

	if (!is_kdump_kernel())
		return;
	error = misc_register(&virtax_next_device);
	started = !error;
	if (error)
		pr_err("virtax_host: no /dev/virtax-next (%d): this Linux cannot take the dead one's memory\n", error);
}

void virtax_next_end(void)
{
	if (started)
		misc_deregister(&virtax_next_device);
}

#endif
