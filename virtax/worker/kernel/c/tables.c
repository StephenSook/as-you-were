#include <linux/atomic.h>
#include <linux/build_bug.h>
#include <linux/crc32c.h>
#include <linux/idr.h>
#include <linux/string.h>

#include "keep.h"
#include "virtax.h"

/* The tables in the kept region (keep.h): who has which number, and the entries. */

static_assert(sizeof(struct virtax_keep_layer) == VIRTAX_KEEP_LAYER_SIZE);
static_assert(offsetof(struct virtax_keep_layer, part) ==
	      VIRTAX_KEEP_LAYER_SIZE - VIRTAX_KEEP_MOST_PARTS * sizeof(u32));
static_assert(sizeof(struct virtax_keep_region) == VIRTAX_KEEP_REGION_SIZE);
static_assert(offsetof(struct virtax_keep_region, chain) == 168);
static_assert(offsetof(struct virtax_keep_region, named) == 424);
static_assert(VIRTAX_KEEP_PATHS_AT + VIRTAX_KEEP_PATHS * VIRTAX_KEEP_PATH_SIZE <= VIRTAX_KEEP_TABLES);

/* Who needs a number: what it was taken for, and every merged layer that has it among its parts. */
static atomic_t virtax_keep_layer_users[VIRTAX_KEEP_LAYERS];
static atomic_t virtax_keep_region_users[VIRTAX_KEEP_REGIONS];

static struct {
	u64 at;
	u32 size;
	u32 most;
	atomic_t *users;
	struct ida numbers;
} tables[] = {
	[VIRTAX_KEEP_TABLE_LAYERS] = {
		.at = VIRTAX_KEEP_LAYERS_AT,
		.size = VIRTAX_KEEP_LAYER_SIZE,
		.most = VIRTAX_KEEP_LAYERS,
		.users = virtax_keep_layer_users,
		.numbers = IDA_INIT(tables[VIRTAX_KEEP_TABLE_LAYERS].numbers),
	},
	[VIRTAX_KEEP_TABLE_REGIONS] = {
		.at = VIRTAX_KEEP_REGIONS_AT,
		.size = VIRTAX_KEEP_REGION_SIZE,
		.most = VIRTAX_KEEP_REGIONS,
		.users = virtax_keep_region_users,
		.numbers = IDA_INIT(tables[VIRTAX_KEEP_TABLE_REGIONS].numbers),
	},
};

/* Where the tables lie; NULL while no region is used. */
static void *virtax_keep_tables;
/* From now on nothing is written there any more. */
static bool virtax_keep_tables_left;
static u64 virtax_keep_nowhere[VIRTAX_KEEP_LAYER_SIZE / sizeof(u64)];

void virtax_keep_tables_begin(void *at)
{
	virtax_keep_tables = at;
	virtax_keep_tables_left = false;
}

/* What goes from now on leaves its entry as it is: for the next kernel to find it. */
void virtax_keep_tables_leave(void)
{
	virtax_keep_tables_left = true;
}

void virtax_keep_tables_end(void)
{
	unsigned int table;

	virtax_keep_tables = NULL;
	for (table = 0; table < ARRAY_SIZE(tables); table++)
		ida_destroy(&tables[table].numbers);
}

static struct virtax_keep_slot *virtax_keep_slot(u32 table, u32 number, u32 slot)
{
	return virtax_keep_tables + tables[table].at + (number * 2 + slot) * (u64)tables[table].size;
}

static u32 virtax_keep_slot_check(const struct virtax_keep_slot *slot, u64 sequence, u32 size)
{
	const u32 check = 0;
	u32 sum = crc32c(~0U, &sequence, sizeof(sequence));

	sum = crc32c(sum, &check, sizeof(check));
	return crc32c(sum, &slot->state, size - offsetof(struct virtax_keep_slot, state));
}

enum virtax_keep_is { VIRTAX_KEEP_EMPTY, VIRTAX_KEEP_CUT_OFF, VIRTAX_KEEP_WHOLE, VIRTAX_KEEP_DAMAGED };

static enum virtax_keep_is virtax_keep_slot_is(const struct virtax_keep_slot *slot, u32 which, u32 size)
{
	u64 sequence = slot->sequence;

	if (sequence == VIRTAX_KEEP_WRITING)
		return VIRTAX_KEEP_CUT_OFF;
	if (!sequence)
		return memchr_inv(slot, 0, size) ? VIRTAX_KEEP_DAMAGED : VIRTAX_KEEP_EMPTY;
	if ((sequence & 1) != which || slot->check != virtax_keep_slot_check(slot, sequence, size))
		return VIRTAX_KEEP_DAMAGED;
	return VIRTAX_KEEP_WHOLE;
}

/*
 * The slot of the number's entry that counts, or NULL when it was never
 * written. `damaged` when the two are no pair that the module's writes leave:
 * the newer one may be the one that is lost, so the older one is not taken
 * for it.
 */
const void *virtax_keep_entry(u32 table, u32 number, bool *damaged)
{
	const struct virtax_keep_slot *slots[2];
	enum virtax_keep_is is[2];
	u32 slot, newer, older;

	for (slot = 0; slot < 2; slot++) {
		slots[slot] = virtax_keep_slot(table, number, slot);
		is[slot] = virtax_keep_slot_is(slots[slot], slot, tables[table].size);
	}
	*damaged = false;
	/* The very first write goes to slot 1. */
	if (is[0] == VIRTAX_KEEP_EMPTY && (is[1] == VIRTAX_KEEP_EMPTY || is[1] == VIRTAX_KEEP_CUT_OFF))
		return NULL;
	newer = is[1] == VIRTAX_KEEP_WHOLE &&
		(is[0] != VIRTAX_KEEP_WHOLE || slots[1]->sequence > slots[0]->sequence);
	older = !newer;
	if (is[newer] == VIRTAX_KEEP_WHOLE &&
	    (is[older] == VIRTAX_KEEP_CUT_OFF ||
	     (is[older] == VIRTAX_KEEP_EMPTY && slots[newer]->sequence == 1) ||
	     (is[older] == VIRTAX_KEEP_WHOLE && slots[older]->sequence == slots[newer]->sequence - 1)))
		return slots[newer];
	*damaged = true;
	return NULL;
}

/* The highest number that a region was named with. */
u64 virtax_keep_named(void)
{
	u32 number, slot;
	u64 named = 0;

	for (number = 0; number < VIRTAX_KEEP_REGIONS; number++)
		for (slot = 0; slot < 2; slot++) {
			const struct virtax_keep_slot *at = virtax_keep_slot(VIRTAX_KEEP_TABLE_REGIONS, number, slot);

			if (virtax_keep_slot_is(at, slot, VIRTAX_KEEP_REGION_SIZE) == VIRTAX_KEEP_WHOLE)
				named = max(named, container_of(at, struct virtax_keep_region, slot)->named);
		}
	return named;
}

/* The number of the entry's last whole write, 0 before the first. */
static u64 virtax_keep_last(u32 table, u32 number)
{
	u64 last = 0;
	u32 slot;

	for (slot = 0; slot < 2; slot++) {
		u64 sequence = virtax_keep_slot(table, number, slot)->sequence;

		if (sequence != VIRTAX_KEEP_WRITING && sequence > last)
			last = sequence;
	}
	return last;
}

/*
 * Begins a write of the number's entry: the slot it goes to, all zeros, for
 * the caller to fill. Until virtax_keep_close the entry says what it said.
 */
void *virtax_keep_open(u32 table, u32 number)
{
	struct virtax_keep_slot *slot = virtax_keep_slot(table, number, (virtax_keep_last(table, number) + 1) & 1);

	if (virtax_keep_tables_left)
		return virtax_keep_nowhere;
	WRITE_ONCE(slot->sequence, VIRTAX_KEEP_WRITING);
	smp_wmb();
	VIRTAX_STEP("entry-begun");
	memset(&slot->check, 0, tables[table].size - offsetof(struct virtax_keep_slot, check));
	return slot;
}

void virtax_keep_close(u32 table, u32 number)
{
	u64 sequence = virtax_keep_last(table, number) + 1;
	struct virtax_keep_slot *slot = virtax_keep_slot(table, number, sequence & 1);

	if (virtax_keep_tables_left)
		return;
	slot->check = virtax_keep_slot_check(slot, sequence, tables[table].size);
	VIRTAX_STEP("entry-filled");
	/* The last write: from here on the entry says the new. */
	smp_store_release(&slot->sequence, sequence);
	VIRTAX_STEP("entry-written");
}

/* The layer has not all its pages any more: its entry says so until whatever lies over it is refused. */
void virtax_keep_lose(u32 layer)
{
	const struct virtax_keep_layer *was;
	struct virtax_keep_layer *is;
	bool damaged;

	was = virtax_keep_entry(VIRTAX_KEEP_TABLE_LAYERS, layer, &damaged);
	if (!was || was->slot.state == VIRTAX_KEEP_NONE)
		return;
	/* The other slot, so `was` stays as it is. */
	is = virtax_keep_open(VIRTAX_KEEP_TABLE_LAYERS, layer);
	memcpy((void *)is + sizeof(is->slot), (const void *)was + sizeof(was->slot), sizeof(*is) - sizeof(is->slot));
	is->slot.state = VIRTAX_KEEP_LOST;
	virtax_keep_close(VIRTAX_KEEP_TABLE_LAYERS, layer);
}

/* The entry as if it was never written: a damaged one, once whoever needed it is refused. */
void virtax_keep_wipe(u32 table, u32 number)
{
	memset(virtax_keep_slot(table, number, 0), 0, 2 * tables[table].size);
}

/* A number that nothing has: 0 without a region, negative when none is left. */
int virtax_keep_number(u32 table)
{
	int number;

	if (!virtax_keep_tables)
		return 0;
	number = ida_alloc_range(&tables[table].numbers, 1, tables[table].most - 1, GFP_KERNEL);
	if (number > 0)
		atomic_set(&tables[table].users[number], 1);
	return number;
}

/* Takes the number that a layer or a region had before the crash. */
bool virtax_keep_number_again(u32 table, u32 number)
{
	if (ida_alloc_range(&tables[table].numbers, number, number, GFP_KERNEL) != number)
		return false;
	atomic_set(&tables[table].users[number], 1);
	return true;
}

void virtax_keep_number_hold(u32 table, u32 number)
{
	if (number)
		atomic_inc(&tables[table].users[number]);
}

/* Whether a merged layer needs the number too. */
bool virtax_keep_number_shared(u32 table, u32 number)
{
	return number && atomic_read(&tables[table].users[number]) > 1;
}

#ifdef VIRTAX_TEST_HOOKS
u32 virtax_keep_users(u32 table, u32 number)
{
	return atomic_read(&tables[table].users[number]);
}
#endif

/*
 * One user of the number less. After the last one no page has a note with it
 * any more: its entry says so, and it may be another's.
 */
void virtax_keep_number_put(u32 table, u32 number)
{
	const struct virtax_keep_slot *entry;
	bool damaged;

	if (!number || !atomic_dec_and_test(&tables[table].users[number]))
		return;
	entry = virtax_keep_entry(table, number, &damaged);
	if (entry && entry->state != VIRTAX_KEEP_NONE) {
		/* All zeros: VIRTAX_KEEP_NONE too. */
		virtax_keep_open(table, number);
		virtax_keep_close(table, number);
	}
	ida_free(&tables[table].numbers, number);
}
