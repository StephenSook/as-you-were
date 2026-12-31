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
 *	tables	the layers and the regions, by number and with their names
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
 * there. A page that only a merged layer has any more gets that one's note:
 * `private` first, with VIRTAX_KEEP_RENAMED, then the note, then `private`
 * without it.
 */
#define VIRTAX_KEEP_MAGIC 0x3150454b58545256ULL /* "VRTXKEP1" */
#define VIRTAX_KEEP_VERSION 4
/* The region starts and ends on the borders of the kernel's memory sections. */
#define VIRTAX_KEEP_BORDER (128ULL << 20)

#define VIRTAX_KEEP_INDEX_BITS 40
#define VIRTAX_KEEP_NOTE(layer, index) ((u64)(layer) << VIRTAX_KEEP_INDEX_BITS | (index))
/* In `private` alone, beside the note that the page is about to have: until that is written, the old one counts. */
#define VIRTAX_KEEP_RENAMED (1ULL << 63)

struct virtax_keep_head {
	u64 magic;
	u32 version;
	/* crc32c of the head with this field, `used` and `settled` 0. */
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
	/*
	 * The kernel that made `structs`: what another one must match to read them.
	 * While the notes count alone nobody reads them, and any kernel may take the
	 * region over. It then writes `check` first, for a head that has all of
	 * these as its own, and then these.
	 */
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
	 *
	 * VIRTAX_KEEP_NOTES_ALONE while a kernel that started after a crash finds
	 * them again: from before it makes its own struct pages over those of the
	 * one that crashed until its own say which page has a layer. Before that
	 * it writes into the tables which layers lost a page, and takes out each
	 * note that says nothing; that of a lost page stays, since it may be all
	 * that says whose it was. So where it stops, too, the notes alone say all,
	 * and the next kernel finds the same.
	 *
	 * And from the last moment of a kernel that goes over to the next one on
	 * purpose (virtax_keep_hand_over): then that one may be of another build.
	 */
	u32 used;
	/*
	 * crc32c of the notes as they are while they count alone: nothing else
	 * would tell a note that was lost since then from an idle page.
	 */
	u32 settled;
	u32 unused;
};

#define VIRTAX_KEEP_NOTES_ALONE 2

/*
 * The tables: what a second kernel must know beside the pages. A layer's
 * number is the one in its pages' notes; regions have numbers of their own; 0
 * is none. An entry is two slots, each written whole: the write that makes it
 * the entry's nth goes to slot n & 1, so what the entry said before stays
 * until the write is done, and the slot with the higher `sequence` counts. A
 * write that a crash cut off left VIRTAX_KEEP_WRITING: then the other slot
 * counts. Any pair but two writes in a row, the first write alone, or one of
 * these with one cut off, is damage: what needs the entry is not brought back.
 *
 * Each change of a layer or a region is one write of one entry, before the
 * module goes by the change itself and before whoever asked for it is told: a
 * crash finds all of it or none. What such a write leaves to be tidied up,
 * whoever reads the tables after a crash tidies up.
 */
#define VIRTAX_KEEP_WRITING (~0ULL)

struct virtax_keep_slot {
	u64 sequence;
	/* crc32c of the slot with this field 0. */
	u32 check;
	u32 state;
};

/* `state` of a slot. */
enum {
	/* Nothing has the number, or its layer is on its way out: a note that names it says nothing. */
	VIRTAX_KEEP_NONE = 0,
	/*
	 * A layer that is there only as long as a region's chain names it: a
	 * region's own, which goes with it, or one that is being made for it.
	 */
	VIRTAX_KEEP_TIED = 1,
	/* A layer until it is forgotten, a region until it is removed. */
	VIRTAX_KEEP_LISTED = 2,
	/* A forgotten layer whose pages merged layers have: the notes of these still name it. */
	VIRTAX_KEEP_HIDDEN = 3,
	/* A layer that a kernel which looked for it found without one of its pages. */
	VIRTAX_KEEP_LOST = 4,
};

#define VIRTAX_KEEP_LAYERS 4096
#define VIRTAX_KEEP_LAYER_SIZE 1024
#define VIRTAX_KEEP_MOST_PARTS 228

struct virtax_keep_layer {
	struct virtax_keep_slot slot;
	char name[64];
	u64 pages;
	/* 0 from a file, 1 received, 2 made by the module. */
	u32 origin;
	/* 1 for one that was handed in, 0 for one that was a machine's own. */
	u32 provided;
	/* 1 once all that was to be received is there. */
	u32 whole;
	/* The number of its file's path, 0 for none, and the crc32c of that path's bytes. */
	u32 path;
	u32 path_check;
	/*
	 * Of a layer that others were merged into: how many, and their numbers, the
	 * highest first. At each index it has the page whose note has its own
	 * number, or else that of the first part with a page there.
	 */
	u32 parts;
	u32 part[VIRTAX_KEEP_MOST_PARTS];
};

#define VIRTAX_KEEP_REGIONS 1024
#define VIRTAX_KEEP_REGION_SIZE 512

struct virtax_keep_region {
	struct virtax_keep_slot slot;
	char name[64];
	/* The memory it lies in, no name for none, and where in it, in bytes. */
	char memory[64];
	u64 at;
	u64 pages;
	/* Its layers' numbers, the lowest first; the last is its own layer. */
	u32 depth;
	u32 reserved;
	u32 chain[64];
	/*
	 * The highest number that any region was named with when this was written.
	 * The highest in the table, in slots that count no more too, is that of
	 * all: a region's name is never given to another one after a crash.
	 */
	u64 named;
	u32 unused[20];
};

/* The path of a layer's file, written before the layer's entry names it. */
#define VIRTAX_KEEP_PATHS 512
#define VIRTAX_KEEP_PATH_SIZE 4096

/* Where each table starts, in bytes from the start of all, and how long all are. */
#define VIRTAX_KEEP_LAYERS_AT 0
#define VIRTAX_KEEP_REGIONS_AT (VIRTAX_KEEP_LAYERS_AT + VIRTAX_KEEP_LAYERS * 2ULL * VIRTAX_KEEP_LAYER_SIZE)
#define VIRTAX_KEEP_PATHS_AT (VIRTAX_KEEP_REGIONS_AT + VIRTAX_KEEP_REGIONS * 2ULL * VIRTAX_KEEP_REGION_SIZE)
#define VIRTAX_KEEP_BROKEN_AT (VIRTAX_KEEP_PATHS_AT + VIRTAX_KEEP_PATHS * (u64)VIRTAX_KEEP_PATH_SIZE)
#define VIRTAX_KEEP_TABLES (12ULL << 20)

/*
 * The last part of the tables names the pages that the hardware gave up on, one
 * u64 for each: the page's place in the region in the low half, and in the high
 * one the crc32c of the region's address and that place. An entry is written
 * whole and not taken back. It says enough by itself: whoever lays the region
 * out anew leaves these entries, since a new start does not mend the memory.
 *
 * It is a list, and no mark in the notes, for a kernel whose module does not
 * know of it: such a mark would make a lost page of an idle one, while of these
 * entries it sees nothing and does what it did before there were any. So they
 * are no change of VIRTAX_KEEP_VERSION.
 */
#define VIRTAX_KEEP_BROKEN ((VIRTAX_KEEP_TABLES - VIRTAX_KEEP_BROKEN_AT) / sizeof(u64))

enum { VIRTAX_KEEP_TABLE_LAYERS = 0, VIRTAX_KEEP_TABLE_REGIONS = 1 };

DECLARE_STATIC_KEY_FALSE(virtax_keep_on);

/* Whether machines' pages come from a kept region. */
static inline bool virtax_keeps(void)
{
	return static_branch_unlikely(&virtax_keep_on);
}

/*
 * Notes and tables are only read: no write to them goes through. So it is from
 * the begin of finding what a kernel that crashed had until all of that is
 * found and all of the module has started (virtax_keep_take_over), and to the
 * end when one of the two fails: this kernel can stop, or lack memory, wherever
 * it likes, and the next one finds what this one found.
 */
extern bool virtax_keep_leave;

void virtax_keep_init(void);
void virtax_keep_take_over(void);
const char *virtax_keep_hand_over(void);
void virtax_keep_hand_back(void);
void virtax_keep_exit(void);
struct page *virtax_keep_new(void);
void virtax_keep_place(struct page *page, u32 layer, u64 index);
void virtax_keep_unplace(struct page *page);
u32 virtax_keep_own(struct page *page, u32 layer, u64 index);
void virtax_keep_let_go(struct page *page);
void *virtax_keep_room(u64 *size);
void virtax_keep_tables_begin(void *at);
void virtax_keep_tables_end(void);
void virtax_keep_lose(u32 layer);

/* Between two writes that a second kernel tells apart: where the module's tests stop this one. */
#ifdef VIRTAX_TEST_HOOKS
#define VIRTAX_STEP(name) virtax_step(name)
#else
#define VIRTAX_STEP(name) ((void)0)
#endif

#endif
