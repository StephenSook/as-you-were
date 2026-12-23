#include <linux/bitmap.h>
#include <linux/cacheflush.h>
#include <linux/crash_dump.h>
#include <linux/crc32c.h>
#include <linux/delay.h>
#include <linux/fs.h>
#include <linux/highmem.h>
#include <linux/idr.h>
#include <linux/io.h>
#include <linux/ioport.h>
#include <linux/memremap.h>
#include <linux/percpu.h>
#include <linux/sizes.h>
#include <linux/slab.h>
#include <linux/utsname.h>

#include "keep.h"
#include "virtax.h"

DEFINE_STATIC_KEY_FALSE(virtax_keep_on);

/* Room for every layer, region and memory by name, each written twice. */
#define VIRTAX_KEEP_TABLES (12ULL << 20)

static unsigned long long keep_at;
module_param(keep_at, ullong, 0400);
MODULE_PARM_DESC(keep_at, "the physical address of the kept region, which the kernel's command line leaves alone (memmap=SIZE$START)");
static unsigned long long keep_size;
module_param(keep_size, ullong, 0400);
MODULE_PARM_DESC(keep_size, "the bytes of the kept region, from which every page of a machine then comes; 0 keeps nothing");
static unsigned long long keep_room = 16ULL << 20;
module_param(keep_room, ullong, 0400);
MODULE_PARM_DESC(keep_room, "the bytes of the kept region set aside for what the crash path writes down");

static bool keep_anew;
module_param(keep_anew, bool, 0400);
MODULE_PARM_DESC(keep_anew, "after a crash: lay the kept region out anew, although the machines of the kernel that crashed are in it and are gone then");

/* What became of the parameters, for whoever tells people whether their machines are kept. */
static char keep_state[160] = "off";
module_param_string(keep_state, keep_state, sizeof(keep_state), 0444);
MODULE_PARM_DESC(keep_state, "off, armed, or why the region asked for is not used (read only)");

#if defined(CONFIG_X86_64) && defined(CONFIG_ZONE_DEVICE) && VIRTAX_CAN_INSERT

static struct {
	/*
	 * What the kernel keeps pointing at while the region is mapped. Of their own,
	 * not the module's: they stay when a page is still held as the module goes.
	 */
	struct dev_pagemap *map;
	char *name;
	struct virtax_keep_head *head;
	u64 *notes;
	struct page *structs;
	/* How many pages the region has, and the first of them that is given out. */
	unsigned long count;
	unsigned long first;
	/*
	 * A bit for each page that no layer has. The bit is a hint, the page's
	 * own count is the truth: a page is given out only when nothing but the
	 * region holds it, and one that a pipe, the network or a page table
	 * still shows keeps its bit until then.
	 */
	unsigned long *idle;
	/*
	 * A bit for each idle page that something else held when its layer let go of
	 * it. It stays until the page is given out: whether it is held still, the
	 * page's own count says.
	 */
	unsigned long *held;
} keep;

/* Where each processor looks for its next page, so that no two look in one place. */
static DEFINE_PER_CPU(unsigned long, virtax_keep_next);
static DEFINE_IDA(virtax_keep_layers);

#ifdef VIRTAX_TEST_HOOKS
static bool give_held;
module_param(give_held, bool, 0600);
MODULE_PARM_DESC(give_held, "for tests: a page of the kept region is given out while something else still holds it, which breaks it");
#else
#define give_held false
#endif

static bool virtax_keep_has(const struct page *page)
{
	return (unsigned long)(page - keep.structs) < keep.count;
}

/* How many layers have the page. */
static atomic_long_t *virtax_keep_count(struct page *page)
{
	return (atomic_long_t *)&page->zone_device_data;
}

#ifdef VIRTAX_TEST_HOOKS
struct virtax_keep_look {
	unsigned long pages;
	unsigned long wrong;
	unsigned long notes;
};

/* What the first look found, before any page was given out. */
static struct virtax_keep_look virtax_keep_made;
/* The parts that something written to the end of another one changed. */
static unsigned int virtax_keep_overrun;

/* Writes tables, notes and room full, each with a byte of its own, before the first look. */
static void virtax_keep_fill(void)
{
	const struct virtax_keep_head head = *keep.head;
	const struct {
		u64 at;
		u64 size;
	} parts[] = {
		{ head.tables, head.tables_size },
		{ head.notes, keep.count * sizeof(*keep.notes) },
		{ head.room, head.room_size },
	};
	unsigned int part;

	for (part = 0; part < ARRAY_SIZE(parts); part++)
		memset((void *)keep.head + parts[part].at, part + 1, parts[part].size);
	for (part = 0; part < ARRAY_SIZE(parts); part++)
		if (memchr_inv((void *)keep.head + parts[part].at, part + 1, parts[part].size))
			virtax_keep_overrun++;
	if (memcmp(keep.head, &head, sizeof(head)))
		virtax_keep_overrun++;
	for (part = 0; part < ARRAY_SIZE(parts); part++)
		memset((void *)keep.head + parts[part].at, 0, parts[part].size);
}

static void virtax_keep_differs(unsigned long at, const struct page *page, const struct page *model)
{
	const unsigned long *is = (const unsigned long *)page;
	const unsigned long *was = (const unsigned long *)model;
	unsigned int word;

	for (word = 0; word < sizeof(*page) / sizeof(*is) - 1 && is[word] == was[word]; word++)
		;
	pr_err("virtax_host: the struct page of page %lu of the kept region is not as the kernel made it: word %u is %#lx, not %#lx\n",
	       at, word, is[word], was[word]);
}

/*
 * Every struct page that the kernel made, all its bytes, against the last one
 * of its kind: it makes them all alike, so a stray write to any of them shows.
 * Two kinds, those of what is given out and those of the pages the struct
 * pages lie in; the pages before these have none that anything made. `used`
 * once layers have had pages: `private` then says the last note still, and
 * the flags that a page was read or written. And the notes that are set, by
 * all pages of the region.
 */
static struct virtax_keep_look virtax_keep_look(bool used)
{
	const struct page *given = keep.structs + keep.count - 1;
	const struct page *structs = keep.structs + keep.first - 1;
	unsigned long first = PHYS_PFN(keep.head->structs);
	struct virtax_keep_look look = { .pages = keep.count - first };
	bool right = page_ref_count(given) == 1 && is_zone_device_page(given) &&
		     page_pgmap(given) == keep.map && !given->zone_device_data &&
		     page_ref_count(structs) == 1 && PageReserved(structs);
	unsigned long at;

	for (at = 0; at < keep.count; at++) {
		const struct page *model = at < keep.first ? structs : given;
		struct page page = keep.structs[at];

		if (keep.notes[at])
			look.notes++;
		if (at < first)
			continue;
		if (used) {
			set_page_private(&page, page_private(model));
			if (PageReserved(keep.structs + at) &&
			    is_zone_device_page(keep.structs + at) == is_zone_device_page(model))
				page.flags = model->flags;
		}
		/* These have an empty list, which is one that names itself. */
		if (at < keep.first && list_empty(&keep.structs[at].lru))
			page.lru = model->lru;
		if (!right || memcmp(&page, model, sizeof(page)))
			if (!look.wrong++)
				virtax_keep_differs(at, &page, model);
		if (!(at % SZ_64K))
			cond_resched();
	}
	return look;
}

static int virtax_keep_look_get(char *text, const struct kernel_param *parameter)
{
	struct virtax_keep_look now;

	if (!virtax_keeps())
		return -ENXIO;
	now = virtax_keep_look(true);
	return sysfs_emit(text, "%lu %lu %lu %lu %lu %u\n", now.pages, virtax_keep_made.wrong,
			  virtax_keep_made.notes, now.wrong, now.notes, virtax_keep_overrun);
}

static const struct kernel_param_ops virtax_keep_look_ops = { .get = virtax_keep_look_get };
module_param_cb(keep_look, &virtax_keep_look_ops, NULL, 0400);
MODULE_PARM_DESC(keep_look, "for tests: how many struct pages the kernel made for the region, how many of them were not as it makes them and how many notes were set when the region was made, the same two now, which is to be asked while no layer has a page, and how many parts of the region another part reaches into (read only)");
#endif

static bool virtax_keep_take(struct page *page)
{
	if (page_ref_freeze(page, 1)) {
		page_ref_unfreeze(page, 2);
		return true;
	}
	if (unlikely(give_held) && !atomic_long_read(virtax_keep_count(page))) {
		get_page(page);
		return true;
	}
	return false;
}

/*
 * A page of zeros that nothing else holds, with a reference for the caller
 * beside the region's own; NULL when there is none.
 */
struct page *virtax_keep_new(void)
{
	unsigned long *next = raw_cpu_ptr(&virtax_keep_next);
	unsigned long from = clamp(READ_ONCE(*next), keep.first, keep.count - 1);
	unsigned long end = keep.count;
	unsigned long at = from;
	struct page *page;

	for (;;) {
		at = find_next_bit(keep.idle, end, at);
		if (at >= end) {
			if (end == from || from == keep.first)
				return NULL;
			end = from;
			at = keep.first;
			continue;
		}
		if (test_and_clear_bit(at, keep.idle)) {
			page = keep.structs + at;
			/* A page the hardware gave up on is never given out again. */
			if (likely(!PageHWPoison(page))) {
				if (virtax_keep_take(page))
					break;
				set_bit(at, keep.idle);
			}
		}
		at++;
	}
	WRITE_ONCE(*next, at + 1);
	if (unlikely(test_bit(at, keep.held)))
		clear_bit(at, keep.held);
	clear_highpage(page);
	return page;
}

void virtax_keep_note(struct page *page, u32 layer, u64 index)
{
	u64 note = VIRTAX_KEEP_NOTE(layer, index);

	/* The bytes before the note: no note ever names a page whose bytes are not there yet. */
	smp_wmb();
	set_page_private(page, note);
	smp_store_release(&keep.notes[page - keep.structs], note);
}

/*
 * The layer takes the page for its page `index`: before the page can be found
 * there. A page that another layer has keeps that one's note.
 */
void virtax_keep_place(struct page *page, u32 layer, u64 index)
{
	if (WARN_ON_ONCE(!virtax_keep_has(page)))
		return;
	if (!atomic_long_read(virtax_keep_count(page)))
		virtax_keep_note(page, layer, index);
	smp_wmb();
	atomic_long_inc(virtax_keep_count(page));
}

/* A layer no longer has the page; the last one that goes clears the note. */
void virtax_keep_unplace(struct page *page)
{
	if (!virtax_keep_has(page))
		return;
	if (atomic_long_dec_and_test(virtax_keep_count(page)))
		smp_store_release(&keep.notes[page - keep.structs], 0);
}

/*
 * The caller is about to drop a reference: a page that no layer has may be
 * given out once that and every other one is gone. Before the reference goes,
 * since the page may be another's right after.
 */
void virtax_keep_let_go(struct page *page)
{
	unsigned long at = page - keep.structs;

	if (!virtax_keep_has(page) || atomic_long_read(virtax_keep_count(page)))
		return;
	/* More than the region's reference and the caller's. */
	if (unlikely(page_ref_count(page) > 2))
		set_bit(at, keep.held);
	set_bit(at, keep.idle);
}

/* The bytes of the pages that can be given out: no layer has them and nothing else holds them. */
u64 virtax_keep_free(void)
{
	unsigned long at, pages;

	if (!virtax_keeps())
		return 0;
	pages = bitmap_weight(keep.idle, keep.count);
	for_each_set_bit(at, keep.held, keep.count)
		if (pages && test_bit(at, keep.idle) && page_ref_count(keep.structs + at) > 1)
			pages--;
	return (u64)pages << PAGE_SHIFT;
}

u64 virtax_keep_size(void)
{
	return virtax_keeps() ? keep.head->size : 0;
}

/* The bytes of all the pages it gives out: what machines can have. */
u64 virtax_keep_pages(void)
{
	return virtax_keeps() ? (u64)(keep.count - keep.first) << PAGE_SHIFT : 0;
}

bool virtax_keep_armed(void)
{
	return virtax_keeps();
}

/* A number for a new layer's notes: 0 without a region, negative when none is left. */
int virtax_keep_number(void)
{
	return virtax_keeps() ? ida_alloc_range(&virtax_keep_layers, 1, VIRTAX_KEEP_MOST_LAYERS, GFP_KERNEL) : 0;
}

/* The number may be another layer's: no page has a note with it any more. */
void virtax_keep_number_free(u32 layer)
{
	if (layer)
		ida_free(&virtax_keep_layers, layer);
}

/* Whether the page's note names the layer. */
bool virtax_keep_names(struct page *page, u32 layer)
{
	return virtax_keep_has(page) &&
	       READ_ONCE(keep.notes[page - keep.structs]) >> VIRTAX_KEEP_INDEX_BITS == layer;
}

/* The part of the region that the crash path writes to; NULL without a region. */
void *virtax_keep_room(u64 *size)
{
	if (!virtax_keeps())
		return NULL;
	*size = keep.head->room_size;
	return (void *)keep.head + keep.head->room;
}

static u32 virtax_keep_kernel(void)
{
	const struct new_utsname *name = init_utsname();

	return crc32c(crc32c(~0U, name->release, strlen(name->release)), name->version, strlen(name->version));
}

static u32 virtax_keep_head_check(const struct virtax_keep_head *head)
{
	struct virtax_keep_head whole = *head;

	whole.check = 0;
	whole.used = 0;
	return crc32c(~0U, &whole, sizeof(whole));
}

static void virtax_keep_lay_out(struct virtax_keep_head *head)
{
	*head = (struct virtax_keep_head){
		.magic = VIRTAX_KEEP_MAGIC,
		.version = VIRTAX_KEEP_VERSION,
		.start = keep_at,
		.size = keep_size,
		.tables = PAGE_SIZE,
		.tables_size = VIRTAX_KEEP_TABLES,
		.notes_size = PAGE_ALIGN((keep_size >> PAGE_SHIFT) * sizeof(u64)),
		.room_size = keep_room,
		/* The kernel lays struct pages out in pieces of 2 MiB. */
		.structs_size = ALIGN((keep_size >> PAGE_SHIFT) * sizeof(struct page), SZ_2M),
		.kernel = virtax_keep_kernel(),
		.page_struct = sizeof(struct page),
		.count_at = offsetof(struct page, _refcount),
		.private_at = offsetof(struct page, private),
		.layers_at = offsetof(struct page, zone_device_data),
	};
	head->notes = head->tables + head->tables_size;
	head->room = ALIGN(head->notes + head->notes_size, SZ_2M);
	head->structs = ALIGN(head->room + head->room_size, SZ_2M);
	head->pages = head->structs + head->structs_size;
	head->check = virtax_keep_head_check(head);
}

/* What the kernel tells of one entry of the firmware's list of memory: false when there is no such entry. */
static bool virtax_keep_told(unsigned int entry, const char *what, char *text, size_t size)
{
	char path[48];
	struct file *file;
	loff_t from = 0;
	ssize_t length;

	scnprintf(path, sizeof(path), "/sys/firmware/memmap/%u/%s", entry, what);
	file = filp_open(path, O_RDONLY, 0);
	if (IS_ERR(file))
		return false;
	length = kernel_read(file, text, size - 1, &from);
	filp_close(file, NULL);
	if (length < 0)
		return false;
	text[length] = '\0';
	return true;
}

/*
 * Why the region is not all memory, or NULL, by the firmware's own list, which
 * the command line does not change: a hole for the firmware's own use may be a
 * few pages long. Nothing is written to find out, since what the region has in
 * it may be all that is left of a kernel's machines. The list is read where
 * programs read it: the kernel's own question (e820__mapped_raw_any) is for
 * KVM alone.
 */
static const char *virtax_keep_not_memory(void)
{
	u64 at = keep_at, start, end;
	unsigned int entry;
	char text[32];

	for (entry = 0; at < keep_at + keep_size; entry++) {
		if (!virtax_keep_told(entry, "start", text, sizeof(text)) || kstrtou64(text, 0, &start) ||
		    !virtax_keep_told(entry, "end", text, sizeof(text)) || kstrtou64(text, 0, &end) ||
		    !virtax_keep_told(entry, "type", text, sizeof(text)))
			return entry ? "it is not all memory" : "/sys/firmware/memmap does not say what is memory";
		/* The list goes upwards. */
		if (start <= at && at <= end && !strcmp(text, "System RAM\n"))
			at = end + 1;
	}
	return NULL;
}

/*
 * A kernel that started after a crash is told of no memory but its own. That
 * the region is memory it knows from the head: only a kernel that had asked
 * the firmware's list wrote one. And it does not lay out anew what the crashed one
 * had in use, unless it is told to.
 */
static const char *virtax_keep_after_crash(void)
{
	struct virtax_keep_head *head = memremap(keep_at, sizeof(*head), MEMREMAP_WB);
	struct virtax_keep_head found;

	if (!head)
		return "the kernel does not map it";
	found = *head;
	memunmap(head);
	if (found.magic != VIRTAX_KEEP_MAGIC || found.check != virtax_keep_head_check(&found) ||
	    found.start != keep_at || found.size != keep_size)
		return "the kernel that crashed had no such region";
	if (found.used && !keep_anew)
		return "the kernel that crashed had machines' pages in it";
	return NULL;
}

/* Why the parameters name no region that can be used, or NULL. */
static const char *virtax_keep_refused(const struct virtax_keep_head *head)
{
	if (!IS_ALIGNED(keep_at, VIRTAX_KEEP_BORDER) || !IS_ALIGNED(keep_size, VIRTAX_KEEP_BORDER))
		return "it does not start and end on borders of 128 MiB";
	if (keep_at + keep_size < keep_at || keep_size >> PAGE_SHIFT > 1ULL << 32 || keep_room > keep_size)
		return "it is too large";
	if (head->pages >= keep_size)
		return "it has no room for pages beside what tells them apart";
	if (region_intersects(keep_at, keep_size, IORESOURCE_SYSTEM_RAM, IORES_DESC_NONE) != REGION_DISJOINT)
		return "the kernel uses it: its command line does not leave it alone";
	return is_kdump_kernel() ? virtax_keep_after_crash() : virtax_keep_not_memory();
}

/* Whether the kernel put the struct pages where the head says they are, each page of them. */
static bool virtax_keep_structs_lie(const struct virtax_keep_head *head)
{
	unsigned long at;

	for (at = 0; at < keep_size >> PAGE_SHIFT; at += PAGE_SIZE / sizeof(struct page))
		if (slow_virt_to_phys(pfn_to_page(PHYS_PFN(keep_at) + at)) !=
		    keep_at + head->structs + at * sizeof(struct page))
			return false;
	return true;
}

static const char *virtax_keep_map(const struct virtax_keep_head *head)
{
	/* Its struct pages lie in the region: a second kernel reads what this one knew of each page. */
	struct vmem_altmap structs = {
		.base_pfn = PHYS_PFN(keep_at),
		.end_pfn = PHYS_PFN(keep_at + keep_size) - 1,
		.reserve = PHYS_PFN(head->structs),
		.free = PHYS_PFN(head->structs_size),
	};
	void *region;

	keep.map = kzalloc(sizeof(*keep.map), GFP_KERNEL);
	keep.idle = kvcalloc(BITS_TO_LONGS(keep_size >> PAGE_SHIFT), sizeof(long), GFP_KERNEL);
	keep.held = kvcalloc(BITS_TO_LONGS(keep_size >> PAGE_SHIFT), sizeof(long), GFP_KERNEL);
	keep.name = kstrdup("virtax kept region", GFP_KERNEL);
	if (!keep.map || !keep.idle || !keep.held || !keep.name)
		return "there is no memory for its map";
	if (!request_mem_region(keep_at, keep_size, keep.name))
		return "something else has it";
	keep.map->type = MEMORY_DEVICE_GENERIC;
	keep.map->range = (struct range){ .start = keep_at, .end = keep_at + keep_size - 1 };
	keep.map->nr_range = 1;
	keep.map->flags = PGMAP_ALTMAP_VALID;
	memcpy(&keep.map->altmap, &structs, sizeof(structs));
	region = memremap_pages(keep.map, NUMA_NO_NODE);
	if (IS_ERR(region)) {
		release_mem_region(keep_at, keep_size);
		return "the kernel does not map it";
	}
	keep.head = region;
	return NULL;
}

static void virtax_keep_unmap(void)
{
	if (keep.head) {
		memunmap_pages(keep.map);
		release_mem_region(keep_at, keep_size);
	}
	kvfree(keep.idle);
	kvfree(keep.held);
	kfree(keep.map);
	kfree(keep.name);
	memset(&keep, 0, sizeof(keep));
}

/* The region with nothing in it. The head goes in last: without it, a second kernel finds nothing here. */
static void virtax_keep_clear(const struct virtax_keep_head *head)
{
	struct virtax_keep_head unfinished = *head;

	unfinished.magic = 0;
	WRITE_ONCE(keep.head->magic, 0);
	smp_wmb();
	memset((void *)keep.head + sizeof(*head), 0, head->structs - sizeof(*head));
	*keep.head = unfinished;
	smp_store_release(&keep.head->magic, head->magic);
}

static const char *virtax_keep_begin(void)
{
	struct virtax_keep_head head;
	const char *refused;
	int cpu;

	virtax_keep_lay_out(&head);
	refused = virtax_keep_refused(&head) ?: virtax_keep_map(&head);
	if (refused)
		return refused;
	if (!virtax_keep_structs_lie(&head))
		return "the kernel lays its struct pages out in another order";
	virtax_keep_clear(&head);
	keep.notes = (void *)keep.head + head.notes;
	keep.structs = pfn_to_page(PHYS_PFN(keep_at));
	keep.count = keep_size >> PAGE_SHIFT;
	keep.first = PHYS_PFN(head.pages);
	bitmap_set(keep.idle, keep.first, keep.count - keep.first);
	for_each_possible_cpu(cpu)
		per_cpu(virtax_keep_next, cpu) =
			keep.first + ALIGN_DOWN((keep.count - keep.first) / nr_cpu_ids * cpu, BITS_PER_LONG);
#ifdef VIRTAX_TEST_HOOKS
	virtax_keep_fill();
	virtax_keep_made = virtax_keep_look(false);
#endif
	/* The last write of the layout, before anything can ask for a page. */
	smp_store_release(&keep.head->used, 1);
	return NULL;
}

/*
 * Without a region, or with one that cannot be used, machines' pages come from
 * the kernel as ever, and `keep_state` says why.
 */
void virtax_keep_init(void)
{
	const char *refused;

	if (!keep_size)
		return;
	refused = virtax_keep_begin();
	if (refused) {
		virtax_keep_unmap();
		scnprintf(keep_state, sizeof(keep_state), "%llu bytes at %#llx are not used: %s", keep_size, keep_at, refused);
		pr_err("virtax_host: the kept region: %s\n", keep_state);
		return;
	}
	static_branch_enable(&virtax_keep_on);
	strscpy(keep_state, "armed", sizeof(keep_state));
	pr_info("virtax_host: machines' pages come from the kept region, %llu MiB at %#llx, %lu MiB of them for pages\n",
		keep_size >> 20, keep_at, (keep.count - keep.first) >> (20 - PAGE_SHIFT));
}

/* Whether nothing but the region holds any of its pages. */
static bool virtax_keep_unheld(void)
{
	unsigned long at;

	for (at = keep.first; at < keep.count; at++)
		if (page_ref_count(keep.structs + at) != 1)
			return false;
	return true;
}

/*
 * The last layer is gone. What still holds a page (a pipe a machine's memory
 * was sent through) is waited for a second; after that the region stays
 * mapped, and is not used again before the machine starts anew, rather than
 * taking a page away from under its holder. Then, and when a note is left all
 * the same, it stays in use for a second kernel too.
 */
void virtax_keep_exit(void)
{
	int tries;

	if (!virtax_keeps())
		return;
	static_branch_disable(&virtax_keep_on);
	ida_destroy(&virtax_keep_layers);
	for (tries = 0; !virtax_keep_unheld(); tries++) {
		if (tries == 100) {
			pr_err("virtax_host: the kept region stays mapped: something still holds a page of it\n");
			kvfree(keep.idle);
			kvfree(keep.held);
			return;
		}
		msleep(10);
	}
	if (memchr_inv(keep.notes, 0, keep.count * sizeof(*keep.notes)))
		pr_err("virtax_host: the kept region stays in use: a note still names a layer\n");
	else
		smp_store_release(&keep.head->used, 0);
	virtax_keep_unmap();
}

#else

/* Another processor, or a kernel that cannot map such a region: every page comes from the kernel. */
void virtax_keep_init(void)
{
	if (keep_size) {
		strscpy(keep_state, "this kernel cannot map a kept region", sizeof(keep_state));
		pr_err("virtax_host: %s\n", keep_state);
	}
}

void virtax_keep_exit(void)
{
}

struct page *virtax_keep_new(void)
{
	return NULL;
}

void virtax_keep_note(struct page *page, u32 layer, u64 index)
{
}

void virtax_keep_place(struct page *page, u32 layer, u64 index)
{
}

void virtax_keep_unplace(struct page *page)
{
}

void virtax_keep_let_go(struct page *page)
{
}

u64 virtax_keep_free(void)
{
	return 0;
}

u64 virtax_keep_size(void)
{
	return 0;
}

u64 virtax_keep_pages(void)
{
	return 0;
}

bool virtax_keep_armed(void)
{
	return false;
}

int virtax_keep_number(void)
{
	return 0;
}

void virtax_keep_number_free(u32 layer)
{
}

bool virtax_keep_names(struct page *page, u32 layer)
{
	return false;
}

void *virtax_keep_room(u64 *size)
{
	return NULL;
}

#endif
