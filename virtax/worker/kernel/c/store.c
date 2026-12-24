#include <linux/atomic.h>
#include <linux/spinlock.h>
#include <linux/refcount.h>
#include <linux/highmem.h>
#include <linux/list.h>
#include <linux/mutex.h>
#include <linux/slab.h>
#include <linux/xarray.h>

#include "keep.h"
#include "virtax.h"

static atomic64_t virtax_held = ATOMIC64_INIT(0);

/*
 * A layer's pages: the xarray first, so that a store is its xarray to every
 * caller, then how many pages it holds in memory and how many it has put
 * away, kept where those change, for the regions listing.
 */
struct virtax_store {
	struct xarray pages;
	atomic64_t held;
	atomic64_t away;
	/* What its layer is called in the notes of its pages; 0 when they have none. */
	u32 layer;
#ifdef VIRTAX_TEST_HOOKS
	/* Among all that are not emptied yet. */
	struct list_head among;
#endif
	/* Its layer's, and one for each slot of a batch not yet written back. */
	refcount_t refs;
	/* Set once the store is emptied: nothing is put back in it after. */
	spinlock_t emptying;
	bool empty;
};

static struct virtax_store *virtax_store_of(struct xarray *store)
{
	return container_of(store, struct virtax_store, pages);
}

#ifdef VIRTAX_TEST_HOOKS
static LIST_HEAD(virtax_stores);
static DEFINE_MUTEX(virtax_stores_change);

static void virtax_store_known(struct virtax_store *store, bool known)
{
	mutex_lock(&virtax_stores_change);
	if (known)
		list_add_tail(&store->among, &virtax_stores);
	else
		list_del(&store->among);
	mutex_unlock(&virtax_stores_change);
}

/* For keep_check: every store and every page in it, by the number of its layer. */
void virtax_stores_look(void (*store_is)(void *context, u32 layer),
			void (*page_is)(void *context, u32 layer, u64 index, struct page *page), void *context)
{
	struct virtax_store *store;

	mutex_lock(&virtax_stores_change);
	list_for_each_entry(store, &virtax_stores, among) {
		unsigned long index;
		void *entry;

		store_is(context, store->layer);
		xa_for_each(&store->pages, index, entry) {
			if (!xa_is_value(entry))
				page_is(context, store->layer, index, entry);
			cond_resched();
		}
	}
	mutex_unlock(&virtax_stores_change);
}
#else
static void virtax_store_known(struct virtax_store *store, bool known)
{
}
#endif

u64 virtax_held_pages(void)
{
	return atomic64_read(&virtax_held);
}

void virtax_store_counts(struct xarray *store, u64 *held, u64 *away)
{
	*held = atomic64_read(&virtax_store_of(store)->held);
	*away = atomic64_read(&virtax_store_of(store)->away);
}

static void virtax_holds(struct xarray *store, u64 pages)
{
	if (!pages)
		return;
	atomic64_add(pages, &virtax_held);
	atomic64_add(pages, &virtax_store_of(store)->held);
}

static void virtax_gone(struct xarray *store, u64 pages)
{
	if (!pages)
		return;
	atomic64_sub(pages, &virtax_held);
	atomic64_sub(pages, &virtax_store_of(store)->held);
	virtax_away_freed();
}

static void virtax_away_counted(struct xarray *store, s64 slots)
{
	atomic64_add(slots, &virtax_store_of(store)->away);
}

/* The zero page stands for a run written as zeros; it holds no memory of its own. */
static bool virtax_counted(void *entry)
{
	return entry && !xa_is_value(entry) && entry != virtax_zero_page();
}

static u64 virtax_slot_of(void *entry)
{
	return xa_is_value(entry) ? xa_to_value(entry) : 0;
}

void *virtax_store_new(u32 layer)
{
	struct virtax_store *store = virtax_refuse_memory() ? NULL : kzalloc(sizeof(*store), GFP_KERNEL);

	if (!store)
		return NULL;
	xa_init(&store->pages);
	store->layer = layer;
	refcount_set(&store->refs, 1);
	spin_lock_init(&store->emptying);
	virtax_store_known(store, true);
	return &store->pages;
}

/* Keeps the store's memory, not its pages, for a batch's slot taken from it. */
void virtax_store_hold(struct xarray *store)
{
	refcount_inc(&virtax_store_of(store)->refs);
}

void virtax_store_put(struct xarray *store)
{
	if (refcount_dec_and_test(&virtax_store_of(store)->refs))
		kfree(virtax_store_of(store));
}

#ifdef VIRTAX_TEST_HOOKS
static bool lay_twice;
module_param(lay_twice, bool, 0600);
MODULE_PARM_DESC(lay_twice, "for tests: a page finds no memory for its place in a layer until some was made ahead for it");

static bool virtax_no_node(const struct xa_state *xas)
{
	return virtax_refuse_memory() || (READ_ONCE(lay_twice) && !xas->xa_alloc);
}
#else
#define virtax_no_node(xas) false
#endif

/*
 * Puts the page into the store, at the place `xas` is at and under its lock.
 * A page of the kept region gets its note before anyone can find it there: a
 * page that a machine can write to always has one.
 */
static bool virtax_store_lay_one(struct xarray *store, struct xa_state *xas, u64 index, struct page *page)
{
	u32 layer = virtax_store_of(store)->layer;

	if (layer)
		virtax_keep_place(page, layer, index);
	if (virtax_no_node(xas))
		xas_set_err(xas, -ENOMEM);
	else
		xas_store(xas, page);
	if (!xas_error(xas))
		return true;
	if (layer)
		virtax_keep_unplace(page);
	return false;
}

/* As xa_cmpxchg, for a page that takes the place of `was`, which is no page of the store's own. */
static void *virtax_store_swap(struct xarray *store, u64 index, void *was, struct page *page)
{
	XA_STATE(xas, store, index);
	void *old;

	if (!virtax_store_of(store)->layer)
		return xa_cmpxchg(store, index, was, page, GFP_KERNEL);
	do {
		xas_lock(&xas);
		old = xas_load(&xas);
		if (old == was)
			virtax_store_lay_one(store, &xas, index, page);
		xas_unlock(&xas);
		if (xas_error(&xas) && virtax_refuse_memory())
			break;
	} while (xas_nomem(&xas, GFP_KERNEL));
	return xas_error(&xas) ? xas.xa_node : old;
}

/* As xa_erase. A page of the kept region loses its note before another can have its place. */
static void *virtax_store_erase(struct xarray *store, u64 index)
{
	void *entry;

	xa_lock(store);
	entry = __xa_erase(store, index);
	if (virtax_store_of(store)->layer && entry && !xa_is_value(entry))
		virtax_keep_unplace(entry);
	xa_unlock(store);
	return entry;
}

/*
 * Every page that no other layer has gets this one's own number in its note.
 * `named` has a bit for each number afterwards that is in a note of a page
 * here. No page comes or goes meanwhile but those of other layers.
 */
void virtax_store_own(struct xarray *store, u64 *named)
{
	u32 layer = virtax_store_of(store)->layer;
	XA_STATE(xas, store, 0);
	unsigned long seen = 0;
	void *entry;

	xas_lock(&xas);
	xas_for_each(&xas, entry, ULONG_MAX) {
		u32 is = xa_is_value(entry) ? 0 : virtax_keep_own(entry, layer, xas.xa_index);

		if (is)
			named[is / 64] |= 1ULL << is % 64;
		if (++seen % XA_CHECK_SCHED)
			continue;
		xas_pause(&xas);
		xas_unlock(&xas);
		cond_resched();
		xas_lock(&xas);
	}
	xas_unlock(&xas);
}

/* How many entries an emptying walks before it says what it gave back. */
#define VIRTAX_FREED_AT_ONCE 1024

/*
 * Counts what an emptying walk gave back so far: `held` and the keep's
 * arithmetic see the pages go as they go, not only once a large layer's
 * walk ends.
 */
static void virtax_store_freed(struct xarray *store, u64 *pages, u64 *slots)
{
	if (*pages) {
		atomic64_sub(*pages, &virtax_held);
		atomic64_sub(*pages, &virtax_store_of(store)->held);
		virtax_away_freed();
	}
	if (*slots)
		virtax_away_counted(store, -(s64)*slots);
	*pages = 0;
	*slots = 0;
}

void virtax_store_free(struct xarray *store)
{
	u32 layer = virtax_store_of(store)->layer;
	unsigned long index;
	u64 pages = 0;
	u64 slots = 0;
	u64 seen = 0;
	void *entry;

	spin_lock(&virtax_store_of(store)->emptying);
	virtax_store_of(store)->empty = true;
	spin_unlock(&virtax_store_of(store)->emptying);
	virtax_store_known(virtax_store_of(store), false);

	xa_for_each(store, index, entry) {
		u64 slot = virtax_slot_of(entry);

		if (!xa_is_value(entry)) {
			if (virtax_counted(entry))
				pages++;
			if (layer)
				virtax_keep_unplace(entry);
			virtax_page_put(entry);
		} else if (slot) {
			virtax_away_free_slot(slot - 1);
			slots++;
		}
		if (++seen % VIRTAX_FREED_AT_ONCE == 0)
			virtax_store_freed(store, &pages, &slots);
		cond_resched();
	}
	xa_destroy(store);
	virtax_store_freed(store, &pages, &slots);
	atomic64_set(&virtax_store_of(store)->held, 0);
	atomic64_set(&virtax_store_of(store)->away, 0);
	/*
	 * Empty now, every page and slot given back; a batch still writing back
	 * a page of it holds its memory until it is done, and finds nothing to
	 * put the page back in.
	 */
	virtax_store_put(store);
}

struct page *virtax_store_get(struct xarray *store, u64 index)
{
	void *entry = xa_load(store, index);

	return xa_is_value(entry) ? NULL : entry;
}

static struct page *virtax_store_get_held(struct xarray *store, u64 index, u64 *slot)
{
	struct page *page = NULL;
	void *entry;

	rcu_read_lock();
	for (;;) {
		entry = xa_load(store, index);
		*slot = virtax_slot_of(entry);
		if (!entry || xa_is_value(entry)) {
			page = NULL;
			break;
		}
		page = entry;
		if (get_page_unless_zero(page)) {
			if (xa_load(store, index) == entry)
				break;
			put_page(page);
		}
	}
	rcu_read_unlock();
	return page;
}

u64 virtax_store_slot(struct xarray *store, u64 index)
{
	return virtax_slot_of(xa_load(store, index));
}

bool virtax_store_absent(struct xarray *store, u64 index)
{
	void *entry = xa_load(store, index);

	return xa_is_value(entry) && xa_to_value(entry) == 0;
}

struct page *virtax_store_offer(struct xarray *store, u64 index, struct page *page, int *failed)
{
	void *old = virtax_store_swap(store, index, NULL, page);

	if (xa_is_err(old)) {
		*failed = xa_err(old);
		return NULL;
	}
	if (!old) {
		virtax_holds(store, virtax_counted(page));
		return page;
	}
	return xa_is_value(old) ? NULL : old;
}

/* The entry at `index`, which mostly is in the node that `xas` is at already. */
static void *virtax_store_beside(struct xa_state *xas, u64 index)
{
	/* A store whose only page is its first one has no node. */
	if (!xas_is_node(xas) || xas->xa_node->shift || (xas->xa_index ^ index) >> XA_CHUNK_SHIFT) {
		xas_set(xas, index);
		return xas_load(xas);
	}
	xas_advance(xas, index);
	return xas_reload(xas);
}

static void virtax_batch_step(u64 laid, u64 count)
{
	if (laid == 1)
		VIRTAX_STEP("batch-begun");
	else if (laid == count)
		VIRTAX_STEP("batch-laid");
	else if (laid == count / 2)
		VIRTAX_STEP("batch-half");
}

/*
 * Gives the store pages that it had when the kernel crashed: `pages[i]` at
 * `first + at[i]`, under one lock. They are near each other, so that one way
 * down the tree does for most of them. Says how many it took: at the next one
 * it has a page already, or `failed` says what is wrong.
 */
u64 virtax_store_again(struct xarray *store, u64 first, const u8 *at, struct page **pages, u64 count, int *failed)
{
	XA_STATE(xas, store, first);
	u64 laid = 0;

	do {
		xas_lock(&xas);
		while (laid < count && !virtax_store_beside(&xas, first + at[laid]) &&
		       virtax_store_lay_one(store, &xas, first + at[laid], pages[laid]))
			virtax_batch_step(++laid, count);
		xas_unlock(&xas);
		VIRTAX_STEP("batch-let-go");
		if (xas_error(&xas) && virtax_refuse_memory())
			break;
	} while (xas_nomem(&xas, GFP_KERNEL));
	virtax_holds(store, laid);
	*failed = xas_error(&xas);
	return laid;
}

/*
 * Lays the fresh pages of a write into the store in one pass under its
 * lock: `pages[i]` at `first + i` where `fresh[i]`, each already holding the
 * write's bytes. A page laid is the store's, and its `fresh` is cleared;
 * where another write laid a page meanwhile, this write's bytes, `bytes`
 * from `offset` into the first page, are copied into that page and this
 * one stays the caller's, as does every page past a failure. A page put
 * away by an earlier hand-in that was cut off holds bytes no one may read
 * (the layer is not whole): where this write covers it whole, this write's
 * page takes its place, and the slot is given back by this write, as by
 * every changer of an entry. A put-away page this write covers only in
 * part (its other bytes are in the slot), a mark or the zero page (which
 * no layer being handed in holds) fails the write there. `*laid` says how
 * many of the pages were dealt with.
 */
int virtax_store_lay(struct xarray *store, u64 first, u64 count, struct page **pages, bool *fresh,
		     u64 offset, u64 bytes, u64 *laid)
{
	XA_STATE(xas, store, first);
	u64 at = 0;
	u64 counted = 0;
	int failed = 0;

	do {
		xas_lock(&xas);
		for (; at < count; at++) {
			void *entry;

			if (!fresh[at])
				continue;
			xas_set(&xas, first + at);
			entry = xas_load(&xas);
			if (entry) {
				u64 from = at ? 0 : offset;
				u64 to = min_t(u64, PAGE_SIZE, offset + bytes - at * PAGE_SIZE);
				u64 slot = virtax_slot_of(entry);
				void *into;
				void *own;

				if (slot && from == 0 && to == PAGE_SIZE) {
					/* Replacing an entry that is there needs no node. */
					if (!virtax_store_lay_one(store, &xas, first + at, pages[at]))
						break;
					fresh[at] = false;
					counted++;
					virtax_away_counted(store, -1);
					virtax_away_free_slot(slot - 1);
					continue;
				}
				if (!virtax_counted(entry)) {
					failed = -ENOMEM;
					break;
				}
				into = kmap_local_page(entry);
				own = kmap_local_page(pages[at]);
				memcpy(into + from, own + from, to - from);
				kunmap_local(own);
				kunmap_local(into);
				continue;
			}
			if (!virtax_store_lay_one(store, &xas, first + at, pages[at]))
				break;
			fresh[at] = false;
			counted++;
		}
		xas_unlock(&xas);
		/*
		 * Called on every way out of the pass, as xarray's own users do:
		 * with no node wanted it gives back one made ahead and answers
		 * false; only a store that lacked memory for a node is tried again.
		 */
	} while (xas_nomem(&xas, GFP_KERNEL));
	if (!failed && at < count)
		failed = xas_error(&xas) ?: -ENOMEM;
	virtax_holds(store, counted);
	*laid = at;
	return failed;
}

/*
 * Puts the page in the slot's place. The store's reference to the page goes
 * to the caller, which keeps the page until the slot's batch is written
 * back, and drops it then, or puts it back with virtax_store_restore.
 */
bool virtax_store_put_away(struct xarray *store, u64 index, struct page *page, u64 slot)
{
	void *old = xa_cmpxchg(store, index, page, xa_mk_value(slot + 1), GFP_KERNEL);

	if (old != page)
		return false;
	virtax_gone(store, virtax_counted(page));
	virtax_away_counted(store, 1);
	return true;
}

/*
 * Puts a kept page back in its slot's place, its batch's write-back having
 * failed, taking the caller's reference; false when the entry is no longer
 * that slot (brought back or taken meanwhile) or the store is being emptied,
 * and the reference stays the caller's. Then whoever changed the entry, or
 * the emptying walk, gives the slot back.
 */
bool virtax_store_restore(struct xarray *store, u64 index, u64 slot, struct page *page)
{
	struct virtax_store *whole = virtax_store_of(store);
	void *old = NULL;

	/*
	 * Under `emptying`, so that a store being emptied (its layer gone) gets
	 * no page back behind its walk, and the page is counted before that
	 * walk can take it away again. The entry exists, so replacing it needs
	 * no memory; the counts are atomics, so nothing here sleeps or locks.
	 */
	spin_lock(&whole->emptying);
	if (!whole->empty)
		old = xa_cmpxchg(store, index, xa_mk_value(slot + 1), page, GFP_NOWAIT);
	if (old == xa_mk_value(slot + 1)) {
		virtax_holds(store, 1);
		virtax_away_counted(store, -1);
	}
	spin_unlock(&whole->emptying);
	return old == xa_mk_value(slot + 1);
}

struct page *virtax_store_bring(struct xarray *store, u64 index, u64 slot, struct page *page, bool *brought)
{
	void *old = xa_cmpxchg(store, index, xa_mk_value(slot + 1), page, GFP_KERNEL);

	*brought = false;
	if (xa_is_err(old))
		return NULL;
	if (old == xa_mk_value(slot + 1)) {
		virtax_holds(store, 1);
		virtax_away_counted(store, -1);
		*brought = true;
		return page;
	}
	return xa_is_value(old) ? NULL : old;
}

struct page *virtax_store_take(struct xarray *store, u64 index)
{
	void *entry = virtax_store_erase(store, index);
	u64 slot = virtax_slot_of(entry);

	if (slot) {
		virtax_away_free_slot(slot - 1);
		virtax_away_counted(store, -1);
	}
	if (!entry || xa_is_value(entry))
		return NULL;
	virtax_gone(store, virtax_counted(entry));
	return entry;
}

bool virtax_store_drop(struct xarray *store, u64 index, struct page *page)
{
	void *old;

	xa_lock(store);
	old = __xa_cmpxchg(store, index, page, NULL, GFP_KERNEL);
	if (old == page && virtax_store_of(store)->layer)
		virtax_keep_unplace(page);
	xa_unlock(store);
	if (old != page)
		return false;
	virtax_page_put(page);
	virtax_gone(store, virtax_counted(page));
	return true;
}

/*
 * As xa_store. Where a page of the kept region takes another's place, the
 * other keeps its note until this one has the place too: whenever the kernel
 * stops, the place has one of the two. With both, either is right: whoever
 * wrote is not told yet that the bytes are there.
 */
static void *virtax_store_replace(struct xarray *store, u64 index, struct page *page)
{
	u32 layer = virtax_store_of(store)->layer;
	XA_STATE(xas, store, index);
	void *old;

	if (!layer)
		return xa_store(store, index, page, GFP_KERNEL);
	do {
		xas_lock(&xas);
		old = xas_load(&xas);
		if (virtax_store_lay_one(store, &xas, index, page) && old && !xa_is_value(old))
			virtax_keep_unplace(old);
		xas_unlock(&xas);
	} while (xas_nomem(&xas, GFP_KERNEL));
	return xas_error(&xas) ? xas.xa_node : old;
}

int virtax_store_set(struct xarray *store, u64 index, struct page *page)
{
	void *old;

	if (page == virtax_zero_page())
		get_page(page);
	old = virtax_store_replace(store, index, page);
	if (xa_is_err(old)) {
		if (page == virtax_zero_page())
			put_page(page);
		return xa_err(old);
	}
	virtax_holds(store, virtax_counted(page));
	if (old && !xa_is_value(old)) {
		bool counted = virtax_counted(old);

		virtax_page_put(old);
		virtax_gone(store, counted);
	} else if (virtax_slot_of(old)) {
		virtax_away_free_slot(virtax_slot_of(old) - 1);
		virtax_away_counted(store, -1);
	}
	return 0;
}

struct page *virtax_store_unzero(struct xarray *store, u64 index, struct page *page)
{
	void *old = virtax_store_swap(store, index, virtax_zero_page(), page);

	if (old != virtax_zero_page())
		return xa_is_err(old) || xa_is_value(old) ? NULL : old;
	put_page(old);
	virtax_holds(store, 1);
	return page;
}

void virtax_store_mark_absent(struct xarray *store, u64 index)
{
	xa_cmpxchg(store, index, NULL, xa_mk_value(0), GFP_KERNEL);
}

bool virtax_store_next(struct xarray *store, u64 *index)
{
	unsigned long found;
	void *entry;

	cond_resched();
	xa_for_each_start(store, found, entry, *index) {
		if (!xa_is_value(entry) || xa_to_value(entry)) {
			*index = found;
			return true;
		}
	}
	return false;
}

bool virtax_store_next_page(struct xarray *store, u64 *index)
{
	unsigned long found;
	void *entry;

	xa_for_each_start(store, found, entry, *index) {
		if (!xa_is_value(entry)) {
			*index = found;
			return true;
		}
	}
	return false;
}

struct page *virtax_store_read(struct xarray *store, u64 index, struct page *bounce)
{
	for (;;) {
		u64 slot;
		struct page *page = virtax_store_get_held(store, index, &slot);

		if (page) {
			copy_highpage(bounce, page);
			put_page(page);
			return bounce;
		}
		if (!slot)
			return NULL;
		if (virtax_away_read(slot - 1, bounce) < 0)
			return NULL;
		if (virtax_store_slot(store, index) == slot)
			return bounce;
	}
}

int virtax_store_export(struct xarray *store, struct file *file)
{
	struct page *bounce = alloc_page(GFP_KERNEL);
	unsigned long index;
	void *entry;
	int error;

	if (!bounce)
		return -ENOMEM;
	error = vfs_truncate(&file->f_path, 0);
	if (error)
		goto out;
	xa_for_each(store, index, entry) {
		loff_t position = (loff_t)index << PAGE_SHIFT;
		struct page *page;
		void *address;
		ssize_t written;

		if (xa_is_value(entry) && !xa_to_value(entry))
			continue;
		page = virtax_store_read(store, index, bounce);
		if (!page)
			continue;
		address = kmap_local_page(page);
		written = kernel_write(file, address, PAGE_SIZE, &position);
		kunmap_local(address);
		if (written != PAGE_SIZE) {
			error = written < 0 ? written : -EIO;
			goto out;
		}
		cond_resched();
	}
	error = vfs_fsync(file, 0);
out:
	__free_page(bounce);
	return error;
}
