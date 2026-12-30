// SPDX-License-Identifier: GPL-2.0-only
/*
 * For tests, inside a virtual server only. Marks 1,000 pages of kept memory
 * and 1,000 pages of this Linux' own, makes a processor deaf to the stop
 * signal if it is told to, and then crashes this Linux for real. Everything it
 * does is a planted fault, and it says so.
 */
#include <linux/console.h>
#include <linux/delay.h>
#include <linux/efi.h>
#include <linux/gfp.h>
#include <linux/io.h>
#include <linux/irq_work.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/nmi.h>
#include <linux/random.h>
#include <linux/vmalloc.h>
#include <asm/apic.h>
#include <asm/nmi.h>
#include <asm/tsc.h>

#include "plant.h"

static unsigned long long at;
module_param(at, ullong, 0400);
MODULE_PARM_DESC(at, "the physical address of PLANT_SIZE bytes of kept memory that nobody uses; 0 where there is none");
static int deaf = -1;
module_param(deaf, int, 0400);
MODULE_PARM_DESC(deaf, "the processor that no longer hears the stop signal");
static uint deaf_ms;
module_param(deaf_ms, uint, 0400);
MODULE_PARM_DESC(deaf_ms, "for how long; 0 is for ever");

static uint oops;
module_param(oops, uint, 0400);
MODULE_PARM_DESC(oops, "crash through a wrong write, which never prints that it is a panic: 1 in an interrupt, 2 in this program's call. 3: wait for somebody outside who breaks a page of memory");

static unsigned long long region;
module_param(region, ullong, 0400);
MODULE_PARM_DESC(region, "the physical address of the kept memory");
static bool unused;
module_param(unused, bool, 0400);
MODULE_PARM_DESC(unused, "say there, in the place of virtax's module, that nothing is in it");

static unsigned long long tables;
module_param(tables, ullong, 0400);
MODULE_PARM_DESC(tables, "the physical address of the firmware's list of tables, on a server with UEFI");
static unsigned long long zeros;
module_param(zeros, ullong, 0400);
MODULE_PARM_DESC(zeros, "the physical address that this list names from now on as the place where the first Linux' image is written down");

static struct plant_head *head;
static bool heard;

/*
 * A processor that is inside this handler gets no second NMI, so the stop
 * signal waits. Until it returns it runs on and writes into kept memory.
 */
static int plant_deafen(unsigned int type, struct pt_regs *regs)
{
	u64 until = rdtsc() + (u64)deaf_ms * tsc_khz;

	if (raw_smp_processor_id() != deaf || READ_ONCE(heard))
		return NMI_DONE;
	WRITE_ONCE(heard, true);
	while (!deaf_ms || rdtsc() < until) {
		WRITE_ONCE(head->beats, head->beats + 1);
		cpu_relax();
	}
	return NMI_HANDLED;
}

static void plant_mark(u64 *page, unsigned long number)
{
	unsigned long word;

	for (word = 0; word < 512; word++)
		page[word] = plant_word(head->seed, number, word);
}

static void plant_oops(struct irq_work *work)
{
	static int *nowhere;

	WRITE_ONCE(*READ_ONCE(nowhere), 1);
}

/*
 * `used` of struct virtax_keep_head (virtax/worker/kernel/c/keep.h). It has to
 * be 1 or 2 before (2: the notes alone count), or this is not the place.
 */
static int plant_unused(void)
{
	u32 *head = memremap(region, PAGE_SIZE, MEMREMAP_WB);

	if (!head || (head[31] != 1 && head[31] != 2))
		return -EINVAL;
	head[31] = 0;
	pr_emerg("planted: the kept memory says that nothing is in it\n");
	return 0;
}

/*
 * Where the firmware puts that place nobody can choose, and a later Linux that
 * looks there writes 16 zeros over it, also when it is a page of a machine.
 */
static int plant_zeros(void)
{
	efi_config_table_64_t *list = memremap(tables, PAGE_SIZE, MEMREMAP_WB);
	int number;
	u64 was;

	if (!list)
		return -ENOMEM;
	for (number = 0; number < PAGE_SIZE / sizeof(*list); number++)
		if (!efi_guidcmp(list[number].guid, LINUX_EFI_INITRD_MEDIA_GUID)) {
			was = list[number].table;
			WRITE_ONCE(list[number].table, zeros);
			pr_emerg("planted: the firmware's list names 0x%llx for the first image now, and not 0x%llx\n",
				 READ_ONCE(list[number].table), was);
			return 0;
		}
	return -ENOENT;
}

static int __init plant_init(void)
{
	struct page *some[PLANT_AREA];
	u64 *lists, *marks;
	void *area;
	int number;

	if (at && region_intersects(at, PLANT_SIZE, IORESOURCE_SYSTEM_RAM, IORES_DESC_NONE) != REGION_DISJOINT)
		return -EINVAL;
	/* This runs on one processor only (taskset), so it is known here which one will crash. */
	if (deaf >= 0 && (!cpu_online(deaf) || deaf == raw_smp_processor_id()))
		return -EINVAL;
	/* Without kept memory all of it is in this Linux' own, in one piece. The program finds the head by its magic. */
	head = at ? memremap(at, PLANT_SIZE, MEMREMAP_WB) : (void *)__get_free_pages(GFP_KERNEL, get_order(PLANT_SIZE));
	if (!head)
		return -ENOMEM;
	lists = (u64 *)head + 512;
	marks = lists + 512 * PLANT_LISTS;
	head->seed = get_random_u64();
	head->beats = 0;
	for (number = 0; number < PLANT_PAGES; number++) {
		struct page *page = alloc_page(GFP_KERNEL);

		if (!page)
			return -ENOMEM;
		plant_mark(page_address(page), PLANT_PAGES + number);
		/* The other way round, so that no two of them are in one piece. */
		if (number < PLANT_AREA)
			some[PLANT_AREA - 1 - number] = page;
		lists[number] = page_to_phys(page);
		plant_mark(marks + 512 * number, number);
	}
	area = vmap(some, PLANT_AREA, VM_MAP, PAGE_KERNEL);
	if (!area)
		return -ENOMEM;
	pr_emerg("planted: an area at 0x%px of marked pages from %d down to 0, seed %llu\n",
		 area, PLANT_AREA - 1, head->seed);
	head->magic = PLANT_MAGIC;
	if (unused && plant_unused())
		return -EINVAL;
	number = zeros ? plant_zeros() : 0;
	if (number)
		return number;

	if (deaf >= 0) {
		number = register_nmi_handler(NMI_LOCAL, plant_deafen, NMI_FLAG_FIRST, "plant");
		if (number)
			return number;
		pr_emerg("planted: processor %d gets deaf to the stop signal\n", deaf);
		/*
		 * Not while it prints, which a thread of the console can do as well. Whoever prints after it would
		 * wait for it, so the crash might never come, and nothing of the crash would be on the console.
		 */
		msleep(500);
		console_lock();
		/*
		 * From here to the crash nobody else gets this processor: another program could want an
		 * answer of the deaf one, and would wait for it for ever.
		 */
		preempt_disable();
		__apic_send_IPI_mask(cpumask_of(deaf), NMI_VECTOR);
		while (!READ_ONCE(heard))
			cpu_relax();
		console_unlock();
	}
	if (oops == 2) {
		pr_emerg("planted by a test: a wrong write in a program's call, on processor %d\n", raw_smp_processor_id());
		plant_oops(NULL);
	}
	if (oops == 3) {
		struct page *page = alloc_page(GFP_KERNEL);
		int seconds;

		if (!page)
			return -ENOMEM;
		pr_emerg("planted by a test: broken memory at 0x%llx, on processor %d\n",
			 page_to_phys(page), raw_smp_processor_id());
		for (seconds = 0; seconds < 20; seconds++) {
			mdelay(1000);
			touch_nmi_watchdog();
		}
		return -ETIMEDOUT;
	}
	if (oops) {
		static struct irq_work work = IRQ_WORK_INIT_HARD(plant_oops);

		pr_emerg("planted by a test: a wrong write in an interrupt, on processor %d\n", raw_smp_processor_id());
		irq_work_queue(&work);
		mdelay(1000);
	}
	panic("planted by a test, on processor %d", raw_smp_processor_id());
}

module_init(plant_init);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("for tests: marks memory, makes a processor deaf and crashes this Linux");
