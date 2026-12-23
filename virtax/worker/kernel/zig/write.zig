const kernel = @import("kernel.zig");
const Away = @import("Away.zig");
const Chain = @import("Chain.zig");
const Keep = @import("Keep.zig");
const Region = @import("Region.zig");

const E = kernel.E;
const page_size = kernel.page_size;

const group = 64;

/// Lays zeros at `index` where pages are kept: a second kernel finds a page by
/// its note, and the zero page has none. Over a page of a layer below they
/// are a page of their own; over nothing they are nothing, and the page the
/// own layer had there goes. Under the index's bucket lock.
fn layKeptZeros(chain: *const Chain, index: u64) c_int {
    const own = chain.top();
    const covered = chain.below(index, chain.depth - 1) catch |failure| return switch (failure) {
        error.OutOfMemory => -E.NOMEM,
        error.Unreadable => -E.IO,
    };
    if (covered == null) {
        if (kernel.store.take(own.store, index)) |page| kernel.page.put(page);
        return 0;
    }
    const page = kernel.page.new() orelse return -E.NOMEM;
    const set = kernel.store.set(own.store, index, page);
    if (set != 0) kernel.page.put(page);
    return set;
}

/// Puts the pages from `first` on, `count` of them, into the region's own
/// layer in place of whatever it had there: each one copied from `buffer`,
/// or, when `buffer` is 0, the zero page, so that the run reads as zeros
/// from then on whatever the layers below hold. Each page is marked written.
/// Each 64 pages are copied from the caller into fresh pages first, with no
/// lock held, since the copy may fault, and then laid under their bucket's
/// lock, so several writers may lay disjoint runs at once. Any mapping of the
/// pages laid is zapped under the same lock: the region is refused while its
/// memory is taken, but a take, a mapping and a fault may come after that
/// check, and its PTE would still show the page replaced. With a keep
/// ordered, each group of pages waits for room at most `Away.room_bound_ms`;
/// without it, laying stops there, `no_room` says so, and `written` says how
/// much was laid.
pub fn pages(region: *Region, first: u64, count: u64, buffer: u64, written: *u64, no_room: *bool) c_int {
    if (first > region.pages or count > region.pages - first) return -E.INVAL;
    var fresh: [group]*kernel.Page = undefined;
    var index = first;
    const end = first + count;
    var failed: c_int = 0;
    while (index < end and failed == 0) {
        const group_end = @min(end, (index | (group - 1)) + 1);
        var copied: u64 = 0;
        if (buffer != 0) {
            while (index + copied < group_end) : (copied += 1) {
                const page = kernel.page.new() orelse {
                    failed = -E.NOMEM;
                    break;
                };
                failed = kernel.page.fromUser(page, buffer + (index + copied - first) * page_size);
                if (failed != 0) {
                    kernel.page.put(page);
                    break;
                }
                fresh[copied] = page;
            }
        } else {
            copied = group_end - index;
        }
        if (buffer != 0 and copied != 0 and Away.limited() and !Away.roomWithin(copied, Away.room_bound_ms)) {
            for (fresh[0..copied]) |page| kernel.page.put(page);
            no_room.* = true;
            break;
        }
        var laid: u64 = 0;
        const bucket = Region.bucketOf(index);
        kernel.lock.holdBucket(region.table, bucket);
        const chain = @atomicLoad(*Chain, &region.chain, .acquire);
        const own = chain.top();
        while (laid < copied) : (laid += 1) {
            const page = if (buffer == 0) kernel.page.zero() else fresh[laid];
            const set = if (buffer == 0 and Keep.armed()) layKeptZeros(chain, index + laid) else kernel.store.set(own.store, index + laid, page);
            if (set != 0) {
                if (failed == 0) failed = set;
                break;
            }
            region.markWritten(index + laid);
        }
        if (laid != 0) region.zap(index, laid);
        kernel.lock.releaseBucket(region.table, bucket);
        // Pages laid past keep are put away by the away thread, which only a
        // nudge wakes once it has nothing listed.
        if (laid != 0 and Away.limited()) Away.nudge();
        if (buffer != 0) for (fresh[laid..copied]) |page| kernel.page.put(page);
        index += laid;
        kernel.page.resched();
    }
    written.* = (index - first) * page_size;
    return failed;
}
