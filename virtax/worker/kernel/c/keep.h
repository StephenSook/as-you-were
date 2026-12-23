#ifndef VIRTAX_KEEP_H
#define VIRTAX_KEEP_H

#include <linux/jump_label.h>
#include <linux/types.h>

/*
 * The kept region: memory that Linux was told to leave alone (memmap=SIZE$START
 * on its command line) and that every page of a machine comes from. What is
 * written here is read again by a second kernel, started where the first one
 * crashed, to know which page is which. Whoever changes any of it makes
 * VIRTAX_KEEP_VERSION one more.
 *
 * The region in order, each part at the offset the head names:
 *
 *	head	struct virtax_keep_head, one page
 *	tables	the layers, regions and memories by name
 *	notes	one u64 for each page of the region, by its place in the region
 *	room	for what the crash path writes down (virtax_keep_room)
 *	structs	the kernel's struct page of each page of the region
 *	pages	what is given out, to the region's end
 *
 * A note is the layer's number in its high 24 bits and the page's index in
 * that layer in its low 40; 0 is a page that no layer has. A page's struct
 * page, in `structs`, says it a second time: `private` is the note again and
 * `zone_device_data` counts the layers that have the page. So a page whose
 * count is not 0 has a note, and it is the one in `private`: where that does
 * not hold, a note was lost.
 *
 * A page that a layer takes is written in this order: its bytes, `private`,
 * its note, the count, its place in the layer, and only then a page table. A
 * page that goes loses its count first and then its note: a note whose page
 * counts no layer is of one on its way in or out, and says nothing. Where one
 * page takes another's place in a layer, both have the note for a moment, and
 * either is right: whoever wrote the new bytes is not told yet that they are
 * there.
 */
#define VIRTAX_KEEP_MAGIC 0x3150454b58545256ULL /* "VRTXKEP1" */
#define VIRTAX_KEEP_VERSION 1
/* The region starts and ends on the borders of the kernel's memory sections. */
#define VIRTAX_KEEP_BORDER (128ULL << 20)

#define VIRTAX_KEEP_INDEX_BITS 40
#define VIRTAX_KEEP_MOST_LAYERS ((1U << 24) - 1)
#define VIRTAX_KEEP_NOTE(layer, index) ((u64)(layer) << VIRTAX_KEEP_INDEX_BITS | (index))

struct virtax_keep_head {
	u64 magic;
	u32 version;
	/* crc32c of the head with this field and `used` 0. */
	u32 check;
	/* The region's physical address and its bytes. */
	u64 start;
	u64 size;
	/* Where each part starts, in bytes from the region's start, and how long it is. */
	u64 tables;
	u64 tables_size;
	u64 notes;
	u64 notes_size;
	u64 room;
	u64 room_size;
	u64 structs;
	u64 structs_size;
	u64 pages;
	/* The kernel that made `structs`: what another one must match to read them. */
	u32 kernel;
	u32 page_struct;
	u32 count_at;
	u32 private_at;
	u32 layers_at;
	/*
	 * 1 while machines' pages may be in it: a valid head says that the region
	 * is memory and how it is laid out, this that what it has in it counts. It
	 * becomes 1 with the last write of the layout, before the module has the
	 * devices through which anyone gets a page, and 0 again as the module goes,
	 * after its devices are gone, every layer is forgotten, no note is left and
	 * nothing else holds a page of it.
	 * So a crash between any two of these finds 1 with nothing in it at worst,
	 * never 0 with a machine's page in it; and as `check` leaves it out, the
	 * head is right on both sides of the write.
	 */
	u32 used;
};

DECLARE_STATIC_KEY_FALSE(virtax_keep_on);

/* Whether machines' pages come from a kept region. */
static inline bool virtax_keeps(void)
{
	return static_branch_unlikely(&virtax_keep_on);
}

void virtax_keep_init(void);
void virtax_keep_exit(void);
struct page *virtax_keep_new(void);
void virtax_keep_place(struct page *page, u32 layer, u64 index);
void virtax_keep_unplace(struct page *page);
void virtax_keep_let_go(struct page *page);
bool virtax_keep_names(struct page *page, u32 layer);
void *virtax_keep_room(u64 *size);

#endif
