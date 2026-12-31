#include <linux/bitmap.h>
#include <linux/cacheflush.h>
#include <linux/crash_dump.h>
#include <linux/crc32c.h>
#include <linux/delay.h>
#include <linux/fs.h>
#include <linux/highmem.h>
#include <linux/io.h>
#include <linux/ioport.h>
#include <linux/ktime.h>
#include <linux/memremap.h>
#include <linux/percpu.h>
#include <linux/percpu-refcount.h>
#include <linux/rcupdate.h>
#include <linux/sizes.h>
#include <linux/slab.h>
#include <linux/utsname.h>

#include "keep.h"
#include "virtax.h"

DEFINE_STATIC_KEY_FALSE(virtax_keep_on);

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
module_param_string(keep_state, keep_state, sizeof(keep_state), 0400);
MODULE_PARM_DESC(keep_state, "off, armed, or why the region asked for is not used (read only)");

/*
 * Which kept memory this module can take over: its version, and the bytes of a
 * struct page, by which it is laid out. Twice, because the kernel that is to
 * change to another one in good order has that one's module only as a file
 * (modinfo -F virtax_keep_format). In digits: the preprocessor knows no size.
 */
#define VIRTAX_KEEP_DIGITS(number) '0' + (number) / 100 % 10, '0' + (number) / 10 % 10, '0' + (number) % 10
static const char keep_format_said[] __used __section(".modinfo") __aligned(1) = {
	'v', 'i', 'r', 't', 'a', 'x', '_', 'k', 'e', 'e', 'p', '_', 'f', 'o', 'r', 'm', 'a', 't', '=',
	VIRTAX_KEEP_DIGITS(VIRTAX_KEEP_VERSION), ' ', VIRTAX_KEEP_DIGITS(sizeof(struct page)), '\0',
};

static int virtax_keep_format_get(char *text, const struct kernel_param *parameter)
{
	return sysfs_emit(text, "%03u %03zu\n", VIRTAX_KEEP_VERSION, sizeof(struct page));
}

static const struct kernel_param_ops virtax_keep_format_ops = { .get = virtax_keep_format_get };
module_param_cb(keep_format, &virtax_keep_format_ops, NULL, 0444);
MODULE_PARM_DESC(keep_format, "the version of the kept memory that this module makes and reads, and the bytes of a struct page (read only)");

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
	/*
	 * The entries of the pages that the hardware gave up on, and up to which of
	 * them there are any. They have a map of their own, because they are read
	 * before the region's pages have one: from then on the kernel can tell of
	 * another such page, and only virtax_keep_broke writes here.
	 */
	u64 *broken;
	unsigned long broken_end;
	/* What the kernel that crashed had in it is to be found again. */
	bool find;
	/* When this kernel began to look for it. */
	ktime_t began;
	/* How many notes say nothing any more, and go once all is found. */
	unsigned long stale;
} keep;

/* Where each processor looks for its next page, so that no two look in one place. */
static DEFINE_PER_CPU(unsigned long, virtax_keep_next);
/* The layers that a page was lost of when the kernel crashed: its note, or its struct page, says no longer what it did. */
static DECLARE_BITMAP(virtax_keep_lost_of, VIRTAX_KEEP_LAYERS);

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
static atomic_long_t *virtax_keep_count(const struct page *page)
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
		{ head.tables, VIRTAX_KEEP_BROKEN_AT },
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

/* The last page given out that the hardware did not give up on. */
static const struct page *virtax_keep_last_whole(void)
{
	unsigned long at = keep.count - 1;

	while (at > keep.first && PageHWPoison(keep.structs + at))
		at--;
	return keep.structs + at;
}

/*
 * Every struct page that the kernel made, all its bytes, against the last one
 * of its kind: it makes them all alike, so a stray write to any of them shows.
 * Two kinds, those of what is given out and those of the pages the struct
 * pages lie in; the pages before these have none that anything made. `used`
 * once layers have had pages: `private` then says the last note still, and
 * the flags that a page was read or written. And the notes that are set, by
 * all pages of the region. A page that breaks while this runs, and is the one
 * that the others are held against, can make it wrong for that one time.
 */
static struct virtax_keep_look virtax_keep_look(bool used)
{
	const struct page *given = virtax_keep_last_whole();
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
		/* One that broke has a flag more. */
		if (at < first || PageHWPoison(keep.structs + at))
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

/*
 * In one step: a count that is 0 in between, as page_ref_freeze leaves it, is
 * that of a page whose struct page is lost to a kernel that starts then.
 */
static bool virtax_keep_take(struct page *page)
{
	if (atomic_cmpxchg(&page->_refcount, 1, 2) == 1) {
		VIRTAX_STEP("page-taken");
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
			/*
			 * One that the hardware gave up on is not given out again. Looked at
			 * once the page is taken: what breaks after that breaks in a layer.
			 */
			if (virtax_keep_take(page)) {
				if (likely(!PageHWPoison(page)))
					break;
				put_page(page);
			} else if (!PageHWPoison(page)) {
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

/* Its entry among the broken ones. */
static u64 virtax_keep_broken_entry(u32 at)
{
	const u64 start = keep_at;

	return (u64)crc32c(crc32c(~0U, &start, sizeof(start)), &at, sizeof(at)) << 32 | at;
}

/* Writes the page down, unless it is there already; false when there is no room. */
static bool virtax_keep_list(u32 at)
{
	const u64 wanted = virtax_keep_broken_entry(at);
	unsigned long entry, room = VIRTAX_KEEP_BROKEN;

	for (entry = 0; entry < VIRTAX_KEEP_BROKEN && (entry < keep.broken_end || room == VIRTAX_KEEP_BROKEN); entry++) {
		if (keep.broken[entry] == wanted)
			return true;
		if (!keep.broken[entry] && room == VIRTAX_KEEP_BROKEN)
			room = entry;
	}
	if (room == VIRTAX_KEEP_BROKEN)
		return false;
	WRITE_ONCE(keep.broken[room], wanted);
	if (room >= keep.broken_end)
		smp_store_release(&keep.broken_end, room + 1);
	return true;
}

/*
 * The hardware gave up on pages of the region. The kernel says so here alone,
 * since the region is a device's memory to it, and for one page after the other
 * (mf_mutex in mm/memory-failure.c). The entry comes first, so that a kernel
 * which starts after a crash knows of the page wherever this one stopped, and
 * then the mark that virtax_keep_new looks at. A layer that has the page keeps
 * it. The answer is the one that the kernel gives itself where no driver does:
 * a program that was reading the page is ended for it. If this said that all is
 * well, it would read the page again and again. Nothing here may sleep, see
 * virtax_keep_exit.
 */
static int virtax_keep_broke(struct dev_pagemap *map, unsigned long first, unsigned long pages, int flags)
{
	unsigned long pfn;

	for (pfn = first; pfn < first + pages; pfn++) {
		struct page *page = pfn_to_page(pfn);
		unsigned long at = pfn - PHYS_PFN(keep_at);
		bool listed;

		if (PageHWPoison(page))
			continue;
		listed = virtax_keep_list(at);
		VIRTAX_STEP("broken-listed");
		SetPageHWPoison(page);
		VIRTAX_STEP("broken-marked");
		pr_err("virtax_host: the hardware gave up on page %lu of the kept region (%#llx): it is not given out again%s\n",
		       at, (u64)PFN_PHYS(pfn),
		       listed ? "" : " by this kernel, but by one that starts after it: the list of such pages has no room for it");
	}
	return -EBUSY;
}

static const struct dev_pagemap_ops virtax_keep_ops = { .memory_failure = virtax_keep_broke };

/*
 * The next page from `*entry` on that the hardware gave up on, NULL after the
 * last. An entry from when the region was larger names none of its pages now,
 * and a word that is no entry names none at all.
 */
static struct page *virtax_keep_next_broken(unsigned long *entry, unsigned long end)
{
	while (*entry < end) {
		const u64 broken = READ_ONCE(keep.broken[(*entry)++]);
		const u32 at = broken;

		if (at >= keep.first && at < keep.count && broken == virtax_keep_broken_entry(at))
			return keep.structs + at;
	}
	return NULL;
}

/*
 * Reads which pages an earlier kernel knew of. Other words than entries are from
 * before this memory was a region: a kernel that lays it out clears them. NULL,
 * or why the region cannot be used.
 */
static const char *virtax_keep_read_broken(const struct virtax_keep_head *head)
{
	unsigned long entry;

	keep.broken = memremap(keep_at + head->tables + VIRTAX_KEEP_BROKEN_AT, VIRTAX_KEEP_BROKEN * sizeof(u64),
			       MEMREMAP_WB);
	if (!keep.broken)
		return "the kernel does not map it";
	for (entry = 0; entry < VIRTAX_KEEP_BROKEN; entry++) {
		const u64 broken = keep.broken[entry];
		const u32 at = broken;

		if (!broken)
			continue;
		/* No region, whatever its size, gives out the pages of the head and the tables. */
		if (broken != virtax_keep_broken_entry(at) || at < PHYS_PFN(head->notes)) {
			if (!keep.find)
				keep.broken[entry] = 0;
			continue;
		}
		/* A smaller region gave it to machines. In this one it would have notes or struct pages in it. */
		if (at < keep.first)
			return "the hardware gave up on a page that its own lists would be in";
		/* One that is beyond the region stays too: the region may be that large again. */
		keep.broken_end = entry + 1;
	}
	return NULL;
}

/* Marks the pages that an earlier kernel knew of, before anything asks for one. */
static void virtax_keep_mark_broken(void)
{
	unsigned long entry = 0, pages = 0;
	struct page *page;

	while ((page = virtax_keep_next_broken(&entry, smp_load_acquire(&keep.broken_end)))) {
		SetPageHWPoison(page);
		pages++;
	}
	if (pages)
		pr_warn("virtax_host: the hardware had given up on %lu pages of the kept region: they are not given out\n", pages);
}

/* Whether an idle page is held by something else, a pipe as an example. */
static bool virtax_keep_is_held(unsigned long at)
{
	return test_bit(at, keep.held) && page_ref_count(keep.structs + at) > 1;
}

/* How many pages are broken: those that would count as free, or all that no layer has. */
static unsigned long virtax_keep_broken_pages(bool idle)
{
	unsigned long entry = 0, end = smp_load_acquire(&keep.broken_end), pages = 0;
	struct page *page;

	while ((page = virtax_keep_next_broken(&entry, end)))
		if (idle ? test_bit(page - keep.structs, keep.idle) && !virtax_keep_is_held(page - keep.structs) :
			   !atomic_long_read(virtax_keep_count(page)))
			pages++;
	return pages;
}

static int virtax_keep_broken_get(char *text, const struct kernel_param *parameter)
{
	unsigned long entry = 0;
	struct page *page;
	int length = 0;

	if (virtax_keeps())
		while (length < PAGE_SIZE - 32 && (page = virtax_keep_next_broken(&entry, smp_load_acquire(&keep.broken_end))))
			length += sysfs_emit_at(text, length, "%s%#llx", length ? " " : "", (u64)page_to_phys(page));
	return length + sysfs_emit_at(text, length, "\n");
}

static const struct kernel_param_ops virtax_keep_broken_ops = { .get = virtax_keep_broken_get };
module_param_cb(keep_broken, &virtax_keep_broken_ops, NULL, 0400);
MODULE_PARM_DESC(keep_broken, "the physical addresses of the pages of the kept region that the hardware gave up on, as many as fit: they are not given out (read only)");

/* The only writer of notes once the region is in use. */
static void virtax_keep_write(struct page *page, u64 note)
{
	if (likely(!virtax_keep_leave))
		smp_store_release(&keep.notes[page - keep.structs], note);
}

void virtax_keep_note(struct page *page, u32 layer, u64 index)
{
	u64 note = VIRTAX_KEEP_NOTE(layer, index);

	VIRTAX_STEP("page-filled");
	/* The bytes before the note: no note ever names a page whose bytes are not there yet. */
	smp_wmb();
	set_page_private(page, note);
	VIRTAX_STEP("struct-page-noted");
	virtax_keep_write(page, note);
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
	VIRTAX_STEP("page-noted");
	smp_wmb();
	atomic_long_inc(virtax_keep_count(page));
	VIRTAX_STEP("page-counted");
}

/*
 * The layer has the page, and nothing takes it from there meanwhile: where no
 * other one has it, its note says so from now on. Returns the layer that the
 * note names, 0 for a page that has none.
 */
u32 virtax_keep_own(struct page *page, u32 layer, u64 index)
{
	const u64 note = VIRTAX_KEEP_NOTE(layer, index);

	if (!virtax_keep_has(page))
		return 0;
	/* It does not grow meanwhile: only a merge adds to it, and there is one at a time. */
	if (page_private(page) == note || atomic_long_read(virtax_keep_count(page)) != 1)
		return page_private(page) >> VIRTAX_KEEP_INDEX_BITS;
	set_page_private(page, VIRTAX_KEEP_RENAMED | note);
	smp_wmb();
	VIRTAX_STEP("to-be-renamed");
	virtax_keep_write(page, note);
	VIRTAX_STEP("note-renamed");
	smp_wmb();
	set_page_private(page, note);
	VIRTAX_STEP("renamed");
	return layer;
}

/* A layer no longer has the page; the last one that goes clears the note. */
void virtax_keep_unplace(struct page *page)
{
	if (!virtax_keep_has(page))
		return;
	if (atomic_long_dec_and_test(virtax_keep_count(page))) {
		VIRTAX_STEP("last-count-gone");
		virtax_keep_write(page, 0);
	}
	VIRTAX_STEP("page-given-up");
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
		if (pages && test_bit(at, keep.idle) && virtax_keep_is_held(at))
			pages--;
	pages -= min(pages, virtax_keep_broken_pages(true));
	return (u64)pages << PAGE_SHIFT;
}

u64 virtax_keep_size(void)
{
	return virtax_keeps() ? keep.head->size : 0;
}

/* The bytes of all the pages it gives out: what machines can have. */
u64 virtax_keep_pages(void)
{
	return virtax_keeps() ? (u64)(keep.count - keep.first - virtax_keep_broken_pages(false)) << PAGE_SHIFT : 0;
}

bool virtax_keep_armed(void)
{
	return virtax_keeps();
}

/* Whether a kernel that crashed had used it, and this one found what was in it again. */
bool virtax_keep_found(void)
{
	return virtax_keeps() && keep.find;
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
	whole.settled = 0;
	return crc32c(~0U, &whole, sizeof(whole));
}

/* What the head says of the kernel whose struct pages lie in the region: that it is this one. */
static void virtax_keep_claim(struct virtax_keep_head *head, const struct virtax_keep_head *here)
{
	head->kernel = here->kernel;
	head->count_at = here->count_at;
	head->private_at = here->private_at;
	head->layers_at = here->layers_at;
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
 * the firmware's list wrote one. What the crashed one had in use is found
 * again, and laid out anew only when the module is told to.
 */
static const char *virtax_keep_after_crash(const struct virtax_keep_head *here)
{
	struct virtax_keep_head *head = memremap(keep_at, sizeof(*head), MEMREMAP_WB);
	struct virtax_keep_head found, mine;

	if (!head)
		return "the kernel does not map it";
	found = *head;
	memunmap(head);
	mine = found;
	/* Then nothing is read of the struct pages, and those of any kernel do. */
	if (found.used == VIRTAX_KEEP_NOTES_ALONE)
		virtax_keep_claim(&mine, here);
	if (found.magic != VIRTAX_KEEP_MAGIC ||
	    (found.check != virtax_keep_head_check(&found) && found.check != virtax_keep_head_check(&mine)) ||
	    found.start != keep_at || found.size != keep_size)
		return "the kernel that crashed had no such region";
	if (!found.used || keep_anew)
		return NULL;
	if (found.version != here->version)
		return "the kernel that crashed had another version of the module";
	if (mine.kernel != here->kernel)
		return "the kernel that crashed was not of the build of this one";
	if (virtax_keep_head_check(&mine) != here->check)
		return "the kernel that crashed had it laid out in another way";
	keep.find = true;
	return NULL;
}

/* Why the parameters name no region that can be used, or NULL. */
static const char *virtax_keep_refused(const struct virtax_keep_head *head)
{
	if (!IS_ALIGNED(keep_at, VIRTAX_KEEP_BORDER) || !IS_ALIGNED(keep_size, VIRTAX_KEEP_BORDER))
		return "it does not start and end on borders of 128 MiB";
	/* The kernel counts the bits of a bitmap, and there is one for each page, in an int. */
	if (keep_at + keep_size < keep_at || keep_size >> PAGE_SHIFT > INT_MAX || keep_room > keep_size)
		return "it is too large";
	if (head->pages >= keep_size)
		return "it has no room for pages beside what tells them apart";
	if (region_intersects(keep_at, keep_size, IORESOURCE_SYSTEM_RAM, IORES_DESC_NONE) != REGION_DISJOINT)
		return "the kernel uses it: its command line does not leave it alone";
	return is_kdump_kernel() ? virtax_keep_after_crash(head) : virtax_keep_not_memory();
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

/* The note names a layer that there can be. */
static bool virtax_keep_names(u64 note)
{
	u64 layer = note >> VIRTAX_KEEP_INDEX_BITS;

	return layer && layer < VIRTAX_KEEP_LAYERS;
}

static bool virtax_keep_lost(u64 note)
{
	note &= ~VIRTAX_KEEP_RENAMED;
	if (!virtax_keep_names(note))
		return false;
	__set_bit(note >> VIRTAX_KEEP_INDEX_BITS, virtax_keep_lost_of);
	return true;
}

/*
 * Whether the page's note and its struct page say what they can say wherever
 * the kernel stopped. One that layers have says twice whose it is, and each of
 * them holds it beside the region. One that none has has no note, or that of
 * the layer that it was just being given to or taken from. One that was just
 * getting another layer's note has the old one or the new one.
 */
static bool virtax_keep_agrees(const struct page *page, u64 note)
{
	long count = atomic_long_read(virtax_keep_count(page));
	const u64 again = page_private(page);

	if (count < 0 || page_ref_count(page) < 1 + count)
		return false;
	if (!note)
		return !count;
	if (!virtax_keep_names(note))
		return false;
	return note == again || (count == 1 && again & VIRTAX_KEEP_RENAMED &&
				 !((note ^ again) & GENMASK_ULL(VIRTAX_KEEP_INDEX_BITS - 1, 0)));
}

/*
 * Which page has a layer, by the struct pages of the kernel that crashed: the
 * others are idle. Where a page's note and its struct page do not agree it is
 * lost: neither its layer nor the one that it says now is to be trusted, and
 * where it names none, no layer is. Changes nothing in the region.
 */
static bool virtax_keep_compare(const struct page *pages, const u64 *notes)
{
	unsigned long at, lost = 0;
	bool named = true;

	bitmap_zero(virtax_keep_lost_of, VIRTAX_KEEP_LAYERS);
	for (at = keep.first; at < keep.count; at++) {
		const u64 note = notes[at], again = page_private(pages + at);
		long had = atomic_long_read(virtax_keep_count(pages + at));
		bool agrees = virtax_keep_agrees(pages + at, note), one, other;

		if (!(at % SZ_64K))
			cond_resched();
		if (agrees && had)
			continue;
		__set_bit(at, keep.idle);
		if (agrees)
			continue;
		if (!lost++)
			pr_err("virtax_host: page %lu of the kept region is lost: its note is %#llx, its struct page says %#llx, %ld layers and %d references\n",
			       at, note, again, had, page_ref_count(pages + at));
		one = virtax_keep_lost(note);
		/* What an idle page was before is in its struct page still, and says nothing. */
		other = had && virtax_keep_lost(again);
		named &= one || other;
	}
	if (lost)
		pr_err("virtax_host: %lu pages of the kept region are lost\n", lost);
	return named;
}

static u32 virtax_keep_notes_check(const u64 *notes)
{
	u32 check = ~0U;
	unsigned long at;

	for (at = 0; at < keep.count; at += SZ_64K) {
		check = crc32c(check, notes + at, min(keep.count - at, SZ_64K) * sizeof(*notes));
		cond_resched();
	}
	return check;
}

/*
 * Writes into the region what the comparison found: then the notes alone say
 * which page is which. Until the last write here a kernel that starts after
 * this one compares again and must find the same. So a lost page keeps its
 * note, whose layer is written down as one that lost a page: no layer takes
 * it, and it goes with all that say nothing.
 */
static void virtax_keep_settle(struct virtax_keep_head *region)
{
	const struct page *pages = (void *)region + region->structs;
	u64 *notes = (void *)region + region->notes;
	unsigned long at;
	unsigned int layer;

	virtax_keep_tables_begin((void *)region + region->tables);
	for_each_set_bit(layer, virtax_keep_lost_of, VIRTAX_KEEP_LAYERS)
		virtax_keep_lose(layer);
	smp_wmb();
	VIRTAX_STEP("losses-written");
	for_each_set_bit(at, keep.idle, keep.count) {
		if (!notes[at])
			continue;
		if (virtax_keep_names(notes[at]) && !virtax_keep_agrees(pages + at, notes[at]))
			__clear_bit(at, keep.idle);
		else
			notes[at] = 0;
	}
	WRITE_ONCE(region->settled, virtax_keep_notes_check(notes));
	VIRTAX_STEP("notes-settled");
	smp_store_release(&region->used, VIRTAX_KEEP_NOTES_ALONE);
	VIRTAX_STEP("notes-alone");
}

/*
 * For a change of kernels that somebody ordered: the notes are made to count
 * alone, as they do in virtax_keep_settle. So the next kernel reads nothing that
 * only one of this build understands. Only where every other processor stands
 * still. NULL, or why that cannot be now, and then nothing is changed: a page
 * that was on its way into a layer or out of it gets there as soon as they run.
 */
const char *virtax_keep_hand_over(void)
{
	unsigned long at;

	if (!virtax_keeps() || keep.head->used != 1)
		return "machines' pages do not come from a kept region";
	for (at = keep.first; at < keep.count; at++) {
		const struct page *page = keep.structs + at;
		const u64 note = keep.notes[at];

		if (atomic_long_read(virtax_keep_count(page)) ?
		    note != page_private(page) || !note || !virtax_keep_agrees(page, note) : note)
			return "a page of a machine was on its way";
	}
	keep.head->settled = virtax_keep_notes_check(keep.notes);
	smp_store_release(&keep.head->used, VIRTAX_KEEP_NOTES_ALONE);
	return NULL;
}

/* There was no such change after all. */
void virtax_keep_hand_back(void)
{
	smp_store_release(&keep.head->used, 1);
}

/*
 * What the kernel that crashed knew of each page, read before this one makes
 * its own struct pages in the same place: the pages that no layer has are
 * idle, all others are left for virtax_keep_had.
 */
static const char *virtax_keep_read(const struct virtax_keep_head *head)
{
	struct virtax_keep_head *region = memremap(keep_at, head->pages, MEMREMAP_WB);
	const char *refused = NULL;
	unsigned long at;
	u64 *notes;

	if (!region)
		return "the kernel does not map it";
	notes = (void *)region + head->notes;
	if (region->used == VIRTAX_KEEP_NOTES_ALONE && region->settled != virtax_keep_notes_check(notes)) {
		refused = "the notes of its pages are not what they were when they were settled";
	} else if (region->used == VIRTAX_KEEP_NOTES_ALONE) {
		for (at = keep.first; at < keep.count; at++)
			if (!notes[at])
				__set_bit(at, keep.idle);
	} else if (virtax_keep_compare((void *)region + head->structs, notes)) {
		virtax_keep_settle(region);
	} else {
		refused = "a page in it is lost, and nothing says whose it was";
	}
	memunmap(region);
	return refused;
}

#ifdef VIRTAX_TEST_HOOKS
static bool keep_fail_map;
module_param(keep_fail_map, bool, 0400);
MODULE_PARM_DESC(keep_fail_map, "for tests: the kernel fails to map the kept region");
static uint keep_fail_at;
module_param(keep_fail_at, uint, 0400);
MODULE_PARM_DESC(keep_fail_at, "for tests: from which request for memory on, counted from 1, all of them fail while the machines in the kept region are found again; with fewer of them the last step of finding fails; 0 none");
static uint keep_asked;
module_param(keep_asked, uint, 0400);
MODULE_PARM_DESC(keep_asked, "for tests: how many requests for memory there were while the machines in the kept region were found again (read only)");

bool virtax_refuse_memory(void)
{
	if (!virtax_keep_leave)
		return false;
	VIRTAX_STEP("memory-asked");
	return ++keep_asked >= keep_fail_at && keep_fail_at;
}

/* Whether one that is to fail is still to come. */
static bool virtax_keep_fails_yet(void)
{
	return keep_asked < keep_fail_at;
}
#else
#define keep_fail_map false
#define virtax_keep_fails_yet() false
#endif

static const char *virtax_keep_map(const struct virtax_keep_head *head)
{
	const char *refused;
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
	refused = keep.find ? virtax_keep_read(head) : NULL;
	refused = refused ?: virtax_keep_read_broken(head);
	if (refused) {
		release_mem_region(keep_at, keep_size);
		return refused;
	}
	keep.map->type = MEMORY_DEVICE_GENERIC;
	keep.map->range = (struct range){ .start = keep_at, .end = keep_at + keep_size - 1 };
	keep.map->nr_range = 1;
	keep.map->flags = PGMAP_ALTMAP_VALID;
	keep.map->ops = &virtax_keep_ops;
	memcpy(&keep.map->altmap, &structs, sizeof(structs));
	region = keep_fail_map ? ERR_PTR(-ENOMEM) : memremap_pages(keep.map, NUMA_NO_NODE);
	if (IS_ERR(region)) {
		release_mem_region(keep_at, keep_size);
		return "the kernel does not map it";
	}
	keep.head = region;
	return NULL;
}

static void virtax_keep_unmap(void)
{
	virtax_keep_tables_end();
	if (keep.head) {
		memunmap_pages(keep.map);
		release_mem_region(keep_at, keep_size);
	}
	if (keep.broken)
		memunmap(keep.broken);
	kvfree(keep.idle);
	kvfree(keep.held);
	kfree(keep.map);
	kfree(keep.name);
	memset(&keep, 0, sizeof(keep));
	virtax_keep_leave = false;
}

/*
 * The region with nothing in it but what is said of broken pages. The head goes
 * in last: without it, a second kernel finds nothing here. The room is left as
 * it is in a kernel that started after a crash: what the crash path of the one
 * before wrote down there may not have been read yet.
 */
static void virtax_keep_clear(const struct virtax_keep_head *head)
{
	struct virtax_keep_head unfinished = *head;

	unfinished.magic = 0;
	WRITE_ONCE(keep.head->magic, 0);
	smp_wmb();
	memset((void *)keep.head + sizeof(*head), 0, head->tables + VIRTAX_KEEP_BROKEN_AT - sizeof(*head));
	memset((void *)keep.head + head->notes, 0, head->room - head->notes);
	if (!is_kdump_kernel())
		memset((void *)keep.head + head->room, 0, head->structs - head->room);
	*keep.head = unfinished;
	smp_store_release(&keep.head->magic, head->magic);
}

#ifdef VIRTAX_TEST_HOOKS
/*
 * For the module's tests: whether tables and notes are, byte for byte, what
 * they were when virtax_keep_leave was set.
 */
static u32 virtax_keep_said;

static u32 virtax_keep_says(void)
{
	/* A page can break meanwhile, and its entry is written all the same. */
	return crc32c(crc32c(~0U, (void *)keep.head + keep.head->tables, VIRTAX_KEEP_BROKEN_AT),
		      (void *)keep.head + keep.head->notes, keep.head->notes_size);
}

static void virtax_keep_look_left(void)
{
	WARN(virtax_keep_says() != virtax_keep_said,
	     "virtax_host: notes or tables of the kernel that crashed were written while its machines were found\n");
}

/*
 * Finding ended without memory and gave up all that it had made. Then each page
 * has the region's reference alone: one that finding did not let go of is seen
 * nowhere else, because the struct pages go with the region right after this.
 */
static void virtax_keep_look_let_go(void)
{
	unsigned long at, held = 0;

	for (at = keep.first; at < keep.count; at++)
		held += page_ref_count(keep.structs + at) != 1;
	WARN(held, "virtax_host: finding gave up and did not let go of %lu pages\n", held);
}
#else
static void virtax_keep_look_left(void)
{
}

static void virtax_keep_look_let_go(void)
{
}
#endif

static const char *virtax_keep_begin(void)
{
	struct virtax_keep_head head;
	const char *refused;
	int cpu;

	virtax_keep_lay_out(&head);
	keep.count = keep_size >> PAGE_SHIFT;
	keep.first = PHYS_PFN(head.pages);
	refused = virtax_keep_refused(&head) ?: virtax_keep_map(&head);
	if (refused)
		return refused;
	if (!virtax_keep_structs_lie(&head))
		return "the kernel lays its struct pages out in another order";
	keep.notes = (void *)keep.head + head.notes;
	keep.structs = pfn_to_page(PHYS_PFN(keep_at));
	virtax_keep_mark_broken();
	for_each_possible_cpu(cpu)
		per_cpu(virtax_keep_next, cpu) =
			keep.first + ALIGN_DOWN((keep.count - keep.first) / nr_cpu_ids * cpu, BITS_PER_LONG);
	if (!keep.find) {
		virtax_keep_clear(&head);
		bitmap_set(keep.idle, keep.first, keep.count - keep.first);
#ifdef VIRTAX_TEST_HOOKS
		if (!is_kdump_kernel())
			virtax_keep_fill();
		virtax_keep_made = virtax_keep_look(false);
#endif
		VIRTAX_STEP("before-use");
		/* The last write of the layout, before anything can ask for a page. */
		smp_store_release(&keep.head->used, 1);
		VIRTAX_STEP("in-use");
	}
	virtax_keep_tables_begin((void *)keep.head + head.tables);
	virtax_keep_leave = keep.find;
#ifdef VIRTAX_TEST_HOOKS
	virtax_keep_said = virtax_keep_says();
#endif
	return NULL;
}

/*
 * The next page from `at` on that a layer had when the kernel crashed, which
 * one and as which of its pages, with a reference for the caller; NULL after
 * the last. A layer that takes it leaves its note as it is.
 */
struct page *virtax_keep_had(u64 *at, u32 *layer, u64 *index)
{
	unsigned long found = find_next_zero_bit(keep.idle, keep.count, max_t(unsigned long, *at, keep.first));
	struct page *page = keep.structs + found;
	u64 note;

	if (found >= keep.count)
		return NULL;
	*at = found + 1;
	note = keep.notes[found];
	*layer = note >> VIRTAX_KEEP_INDEX_BITS;
	*index = note & GENMASK_ULL(VIRTAX_KEEP_INDEX_BITS - 1, 0);
	get_page(page);
	return page;
}

/*
 * No layer takes the page: the one that its note names is another one, or its
 * layer is gone. The note stays until all is found.
 */
void virtax_keep_unnote(struct page *page)
{
	keep.stale++;
}

/* Which region is not made again: its machine is gone, and whoever looks for it finds this. */
void virtax_keep_say_refused(const char *region, const char *own, u32 why)
{
	static const char *const said[] = { "", "a page of it is lost", "what the tables say of it is damaged",
					    "a layer of it is not there",
					    "a layer of it comes from a file" };

	pr_err("virtax_host: %.64s with the layer %.64s is not made again: %s\n", *region ? region : "a region without a name",
	       *own ? own : "(none is known)", why < ARRAY_SIZE(said) ? said[why] : "");
}

/*
 * All that the kernel that crashed had is found, and nothing of the module can
 * fail to start any more: notes and tables are this kernel's from now on, and
 * its own struct pages say which page has a layer. The notes stay as they were
 * settled as long as they count alone. So what says nothing goes after that,
 * and its struct page is made to agree first: one whose layer let go of it.
 * Under the module's lock.
 */
void virtax_keep_take_over(void)
{
	struct virtax_keep_head here;
	u32 layers, regions, refused;
	unsigned long at;
	u64 pages;

	if (!virtax_keep_leave)
		return;
	virtax_keep_look_left();
	VIRTAX_STEP("before-found");
	if (keep.stale)
		for_each_set_bit(at, keep.idle, keep.count)
			set_page_private(keep.structs + at, keep.notes[at]);
	/*
	 * The struct pages are this kernel's, which may be of another build than the one before it. The check comes first:
	 * a kernel that starts in between is of this build too, and holds the head against the check as if all were written.
	 */
	virtax_keep_lay_out(&here);
	if (keep.head->check != here.check) {
		WRITE_ONCE(keep.head->check, here.check);
		smp_wmb();
		VIRTAX_STEP("head-checked");
		virtax_keep_claim(keep.head, &here);
		smp_wmb();
		VIRTAX_STEP("head-claimed");
	}
	smp_store_release(&keep.head->used, 1);
	virtax_keep_leave = false;
	VIRTAX_STEP("found");
	if (keep.stale)
		for_each_set_bit(at, keep.idle, keep.count) {
			if (!keep.notes[at])
				continue;
			WRITE_ONCE(keep.notes[at], 0);
			VIRTAX_STEP("stale-note-gone");
		}
	VIRTAX_STEP("stale-notes-gone");
	virtax_keep_finish(&layers, &regions, &pages, &refused);
	pr_info("virtax_host: found %u regions, %u layers and %llu pages of the kernel that crashed again in %lld us; %u regions are refused, %lu pages were in no layer any more\n",
		regions, layers, pages, ktime_us_delta(ktime_get(), keep.began), refused, keep.stale);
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
	keep.began = ktime_get();
	refused = virtax_keep_begin();
	if (refused) {
		virtax_keep_unmap();
	} else {
		static_branch_enable(&virtax_keep_on);
		if (keep.find && (!virtax_keep_find() || virtax_keep_fails_yet())) {
			/* Notes and tables stay: with more memory they are found another time. */
			virtax_host_forget();
			virtax_keep_look_let_go();
			virtax_keep_exit();
			refused = "there is too little memory to find the machines in it again";
		}
	}
	if (refused) {
		scnprintf(keep_state, sizeof(keep_state), "%llu bytes at %#llx are not used: %s", keep_size, keep_at, refused);
		pr_err("virtax_host: the kept region: %s\n", keep_state);
		return;
	}
	strscpy(keep_state, "armed", sizeof(keep_state));
	pr_info("virtax_host: machines' pages come from the kept region, %llu MiB at %#llx, %lu MiB of them for pages\n",
		keep_size >> 20, keep_at, (keep.count - keep.first) >> (20 - PAGE_SHIFT));
}

#ifdef VIRTAX_TEST_HOOKS
/* What the layers have, gathered for keep_check. */
struct virtax_keep_check {
	unsigned int differences;
	/* Of each page: how many layers have it. */
	u8 *had;
	/* Of each number: how many layers have it, 0 or 1, and how many merged ones as a part. */
	u8 layers[VIRTAX_KEEP_LAYERS];
	u16 parts[VIRTAX_KEEP_LAYERS];
};

#define virtax_keep_differ(check, what, ...) \
	do { \
		if ((check)->differences++ < 8) \
			pr_err("virtax_host: keep_check: " what "\n", ##__VA_ARGS__); \
	} while (0)

static const struct virtax_keep_layer *virtax_keep_layer_is(struct virtax_keep_check *check, u32 layer)
{
	bool damaged;
	const struct virtax_keep_layer *entry = virtax_keep_entry(VIRTAX_KEEP_TABLE_LAYERS, layer, &damaged);

	if (damaged)
		virtax_keep_differ(check, "the entry of layer %u is damaged", layer);
	return entry && entry->slot.state != VIRTAX_KEEP_NONE ? entry : NULL;
}

static void virtax_keep_check_store(void *context, u32 layer)
{
	struct virtax_keep_check *check = context;
	const struct virtax_keep_layer *entry;
	u32 part;

	if (!layer || layer >= VIRTAX_KEEP_LAYERS || check->layers[layer]++) {
		virtax_keep_differ(check, "a layer has the number %u, which is none or another's too", layer);
		return;
	}
	entry = virtax_keep_layer_is(check, layer);
	if (!entry || entry->slot.state == VIRTAX_KEEP_HIDDEN) {
		virtax_keep_differ(check, "layer %u is there and its entry says %u", layer, entry ? entry->slot.state : 0);
		return;
	}
	for (part = 0; part < entry->parts; part++)
		check->parts[entry->part[part]]++;
}

static void virtax_keep_check_page(void *context, u32 layer, u64 index, struct page *page)
{
	struct virtax_keep_check *check = context;
	const struct virtax_keep_layer *entry;
	unsigned long at = page - keep.structs;
	u32 noted, part = 0;

	if (!virtax_keep_has(page) || at < keep.first) {
		virtax_keep_differ(check, "page %llu of layer %u is not from the kept region", index, layer);
		return;
	}
	check->had[at]++;
	noted = keep.notes[at] >> VIRTAX_KEEP_INDEX_BITS;
	if (keep.notes[at] != VIRTAX_KEEP_NOTE(noted, index)) {
		virtax_keep_differ(check, "page %llu of layer %u has the note %#llx", index, layer, keep.notes[at]);
		return;
	}
	if (noted == layer)
		return;
	entry = virtax_keep_layer_is(check, layer);
	while (entry && part < entry->parts && entry->part[part] != noted)
		part++;
	if (!entry || part == entry->parts)
		virtax_keep_differ(check, "page %llu of layer %u is noted as layer %u's, which is no part of it", index,
				   layer, noted);
}

/* Whether the number is a region's. */
static bool virtax_keep_check_region(struct virtax_keep_check *check, u32 number)
{
	const struct virtax_keep_region *entry;
	bool damaged;
	u32 level;

	entry = virtax_keep_entry(VIRTAX_KEEP_TABLE_REGIONS, number, &damaged);
	if (damaged)
		virtax_keep_differ(check, "the entry of region %u is damaged", number);
	if (!entry || entry->slot.state == VIRTAX_KEEP_NONE)
		return false;
	for (level = 0; level < entry->depth; level++) {
		const struct virtax_keep_layer *layer = virtax_keep_layer_is(check, entry->chain[level]);

		if (!layer || !check->layers[entry->chain[level]] ||
		    layer->slot.state != (level == entry->depth - 1 ? VIRTAX_KEEP_TIED : VIRTAX_KEEP_LISTED))
			virtax_keep_differ(check, "region %u has layer %u, whose entry says %u", number, entry->chain[level],
					   layer ? layer->slot.state : 0);
	}
	return true;
}

/*
 * Whether the notes, the counts and the tables say what the layers and regions
 * have: how many places differ. Only while nothing makes or gives back a page.
 */
static int virtax_keep_check_get(char *text, const struct kernel_param *parameter)
{
	struct virtax_keep_check *check;
	unsigned int differences;
	unsigned long at;
	u32 number, live, noted = 0;

	if (!virtax_keeps())
		return -ENXIO;
	check = kvzalloc(sizeof(*check), GFP_KERNEL);
	if (!check)
		return -ENOMEM;
	check->had = kvzalloc(keep.count, GFP_KERNEL);
	if (!check->had) {
		kvfree(check);
		return -ENOMEM;
	}
	virtax_lock();
	virtax_stores_look(virtax_keep_check_store, virtax_keep_check_page, check);
	for (at = keep.first; at < keep.count; at++) {
		struct page *page = keep.structs + at;
		long count = atomic_long_read(virtax_keep_count(page));

		if (!(at % SZ_64K))
			cond_resched();
		if (count != check->had[at] || page_ref_count(page) < 1 + count ||
		    (test_bit(at, keep.idle) != !count && !PageHWPoison(page)) ||
		    (count ? keep.notes[at] != page_private(page) : keep.notes[at]))
			virtax_keep_differ(check, "page %lu: %u layers have it, its count says %ld, its note %#llx and %#lx, idle %d",
					   at, check->had[at], count, keep.notes[at], page_private(page), test_bit(at, keep.idle));
	}
	for (number = 1; number < VIRTAX_KEEP_LAYERS; number++) {
		const struct virtax_keep_layer *entry = virtax_keep_layer_is(check, number);

		if (!entry && !check->layers[number] && !check->parts[number])
			continue;
		if (!entry || (entry->slot.state == VIRTAX_KEEP_HIDDEN ? !check->parts[number] : !check->layers[number]) ||
		    virtax_keep_users(VIRTAX_KEEP_TABLE_LAYERS, number) != check->layers[number] + check->parts[number])
			virtax_keep_differ(check, "layer %u: %u have it, it is a part of %u, %u users, its entry says %u", number,
					   check->layers[number], check->parts[number],
					   virtax_keep_users(VIRTAX_KEEP_TABLE_LAYERS, number), entry ? entry->slot.state : 0);
	}
	for (number = 1; number < VIRTAX_KEEP_REGIONS; number++)
		noted += virtax_keep_check_region(check, number);
	differences = virtax_tables_differ(&live);
	virtax_unlock();
	if (differences || live != noted)
		virtax_keep_differ(check, "%u regions and layers are not as their entries say, %u regions have %u entries",
				   differences, live, noted);
	differences = check->differences;
	kvfree(check->had);
	kvfree(check);
	return sysfs_emit(text, "%u\n", differences);
}

static const struct kernel_param_ops virtax_keep_check_ops = { .get = virtax_keep_check_get };
module_param_cb(keep_check, &virtax_keep_check_ops, NULL, 0400);
MODULE_PARM_DESC(keep_check, "for tests: how many pages, layers and regions are not as the notes and tables of the kept region say (read only)");
#endif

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
	/* keep_broken is not read any more after this. */
	kernel_param_lock(THIS_MODULE);
	static_branch_disable(&virtax_keep_on);
	kernel_param_unlock(THIS_MODULE);
	/* What was found never counted, and nothing was handed out: the next one to look finds it. */
	if (virtax_keep_leave) {
		virtax_keep_look_left();
		virtax_keep_unmap();
		return;
	}
	virtax_keep_tables_end();
	for (tries = 0; !virtax_keep_unheld(); tries++) {
		if (tries == 100) {
			pr_err("virtax_host: the kept region stays mapped: something still holds a page of it\n");
			/*
			 * The kernel must not tell a module that is gone of a broken page. From
			 * now on it finds no map for the region's pages, and whoever found it
			 * before that is through with virtax_keep_broke without having slept.
			 */
			percpu_ref_kill(&keep.map->ref);
			synchronize_rcu_tasks();
			WRITE_ONCE(keep.map->ops, NULL);
			memunmap(keep.broken);
			kvfree(keep.idle);
			kvfree(keep.held);
			return;
		}
		msleep(10);
	}
	if (memchr_inv(keep.notes, 0, keep.count * sizeof(*keep.notes)))
		pr_err("virtax_host: the kept region stays in use: a note still names a layer\n");
	else {
		VIRTAX_STEP("before-no-use");
		smp_store_release(&keep.head->used, 0);
		VIRTAX_STEP("not-in-use");
	}
	virtax_keep_unmap();
}

#else

#ifdef VIRTAX_TEST_HOOKS
bool virtax_refuse_memory(void)
{
	return false;
}
#endif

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

u32 virtax_keep_own(struct page *page, u32 layer, u64 index)
{
	return 0;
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

bool virtax_keep_found(void)
{
	return false;
}

struct page *virtax_keep_had(u64 *at, u32 *layer, u64 *index)
{
	return NULL;
}

void virtax_keep_unnote(struct page *page)
{
}

void virtax_keep_take_over(void)
{
}

const char *virtax_keep_hand_over(void)
{
	return "this kernel cannot map a kept region";
}

void virtax_keep_hand_back(void)
{
}

void virtax_keep_say_refused(const char *region, const char *own, u32 why)
{
}

void *virtax_keep_room(u64 *size)
{
	return NULL;
}

#endif
