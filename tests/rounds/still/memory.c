// SPDX-License-Identifier: GPL-2.0-only
/*
 * For the second Linux of a test that took the dead one's memory:
 *  - /dev/still-memory reads any memory by its address, also pages that Linux
 *    set aside, which neither /dev/mem nor /proc/kcore shows;
 *  - "echo <MiB> > /sys/module/memory/parameters/fill" writes 0xcc over every
 *    page that can be had but for so many MiB, and gives all of them back;
 *  - "echo <address> > /sys/module/memory/parameters/mark" writes 0xcc over
 *    that page, which has to be one that nobody has.
 * What nobody was to get has no such page afterwards.
 */
#include <linux/io.h>
#include <linux/miscdevice.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/sizes.h>
#include <linux/uaccess.h>
#include <linux/vmstat.h>

static ssize_t still_read(struct file *file, char __user *to, size_t bytes, loff_t *at)
{
	/* A page between: Linux stops itself when objects of its own are handed out as they lie. */
	void *map, *page;
	size_t done = 0;

	if (!bytes || bytes > SZ_4M || !PAGE_ALIGNED(bytes) || !PAGE_ALIGNED(*at))
		return -EINVAL;
	page = (void *)__get_free_page(GFP_KERNEL);
	if (!page)
		return -ENOMEM;
	map = memremap(*at, bytes, MEMREMAP_WB);
	while (map && done < bytes) {
		memcpy(page, map + done, PAGE_SIZE);
		if (copy_to_user(to + done, page, PAGE_SIZE))
			break;
		done += PAGE_SIZE;
	}
	if (map)
		memunmap(map);
	free_page((unsigned long)page);
	if (!map)
		return -ENXIO;
	if (done < bytes)
		return -EFAULT;
	*at += bytes;
	return bytes;
}

static const struct file_operations still_operations = {
	.owner = THIS_MODULE,
	.read = still_read,
	.llseek = noop_llseek,
};

static struct miscdevice still_device = {
	.minor = MISC_DYNAMIC_MINOR,
	.name = "still-memory",
	.fops = &still_operations,
	.mode = 0600,
};

static int fill_set(const char *text, const struct kernel_param *kp)
{
	unsigned long leave, written = 0;
	struct page *page, *next;
	int order = MAX_PAGE_ORDER, error = kstrtoul(text, 0, &leave);
	LIST_HEAD(taken);

	if (error)
		return error;
	leave <<= 20 - PAGE_SHIFT;
	while (order >= 0) {
		page = NULL;
		if (global_zone_page_state(NR_FREE_PAGES) > leave + (1UL << order))
			page = alloc_pages(GFP_HIGHUSER_MOVABLE | __GFP_NORETRY | __GFP_NOWARN | __GFP_COMP, order);
		if (!page) {
			order--;
			continue;
		}
		memset(page_address(page), 0xcc, PAGE_SIZE << order);
		list_add(&page->lru, &taken);
		written += 1UL << order;
		cond_resched();
	}
	list_for_each_entry_safe(page, next, &taken, lru) {
		list_del(&page->lru);
		__free_pages(page, compound_order(page));
	}
	pr_info("memory: %lu pages written over\n", written);
	return 0;
}

static int mark_set(const char *text, const struct kernel_param *kp)
{
	unsigned long long at;
	void *map;
	int error = kstrtoull(text, 0, &at);

	if (error)
		return error;
	map = PAGE_ALIGNED(at) ? memremap(at, PAGE_SIZE, MEMREMAP_WB) : NULL;
	if (!map)
		return -EINVAL;
	memset(map, 0xcc, PAGE_SIZE);
	memunmap(map);
	return 0;
}

static const struct kernel_param_ops mark_ops = { .set = mark_set };
module_param_cb(mark, &mark_ops, NULL, 0200);
MODULE_PARM_DESC(mark, "writes over the page at this address");

static const struct kernel_param_ops fill_ops = { .set = fill_set };
module_param_cb(fill, &fill_ops, NULL, 0200);
MODULE_PARM_DESC(fill, "writes over all free memory but for so many MiB");

module_misc_device(still_device);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Reads and fills memory, for a test");
