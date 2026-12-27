const std = @import("std");
const abi = @import("abi.zig");
const kernel = @import("kernel.zig");
const names = @import("names.zig");
const merge = @import("merge.zig");
const tables = @import("tables.zig");
const Layer = @import("Layer.zig");
const Memory = @import("Memory.zig");
const Region = @import("Region.zig");

const table = kernel.keep.table;

/// Whether machines' pages come from a kept region (c/keep.h): memory that a
/// second kernel finds as it was when the first one crashed.
pub const armed = kernel.keep.armed;

/// The bytes that are left for pages, when `size` bytes are more than that:
/// null when they fit, or when nothing is kept. A machine's memory is taken
/// page by page as it is touched, so this says no to one that could never be
/// given all of its memory, not that the memory is set aside for it.
pub fn tooSmallFor(size: u64) ?u64 {
    if (!armed()) return null;
    const free = kernel.keep.free();
    return if (size > free) free else null;
}

/// Under the module's lock.
pub fn status(argument: *abi.KeepStatus) c_int {
    argument.* = .{ .size = kernel.keep.size(), .free = kernel.keep.free(), .layers = 0, .regions = 0, .pages = kernel.keep.pages(), .armed = @intFromBool(armed()), .found = @intFromBool(kernel.keep.found()) };
    if (!armed()) return 0;
    var layer = Layer.all;
    while (layer) |found| : (layer = found.next) argument.layers += 1;
    var region = Region.all;
    while (region) |found| : (region = found.next) argument.regions += 1;
    return 0;
}

/// The regions that were not made again. Written before the module's devices
/// are there and not changed after that.
var refused: ?[*]abi.Refused = null;
var refused_count: u32 = 0;

/// Tells them as `listRegions` does those that are there.
pub fn listRefused(argument: *abi.Regions) c_int {
    const from = @min(argument.from, refused_count);
    const count = @min(argument.capacity, refused_count - from);
    if (count != 0 and kernel.heap.copyToUser(argument.entries, refused.? + from, count * @sizeOf(abi.Refused)) != 0) return -kernel.E.FAULT;
    argument.count = count;
    argument.total = refused_count;
    return 0;
}

pub fn forgetRefused() void {
    if (refused) |made| kernel.heap.free(@ptrCast(made));
    refused = null;
    refused_count = 0;
}

/// Pages that come one after the other in the region and are near each other in
/// one layer: machines mostly take them so, and together they cost the layer
/// one lock and one way down its tree.
const Batch = struct {
    const most = 64;
    number: u32,
    count: u32,
    first: u64,
    /// Where each belongs, from `first` on.
    at: [most]u8,
    pages: [most]*kernel.Page,
};

/// The layers and regions of the kernel that crashed, made again from the
/// kept region's tables and its pages' notes. A region whose layers are not
/// all there with every page they had is not made: a machine never gets
/// memory that is not what it was.
///
/// Until all are made, and all of the module besides, the notes and the tables
/// are only read (`virtax_keep_leave` in c/keep.h): where this kernel stops,
/// finds too little memory or cannot start the module, another one begins
/// again. Only then are they changed, by `virtax_keep_take_over` and `finish`,
/// which cannot fail.
const Finding = struct {
    /// By number, null where there is none.
    layers: [*]?*Layer,
    /// By number too: why nothing may lie over it.
    why: [*]abi.Why,
    regions: u32 = 0,
    pages: u64 = 0,

    /// The entries, but for the numbers of merged layers' parts.
    fn makeLayers(finding: *Finding) error{OutOfMemory}!void {
        for (1..tables.most_layers) |at| {
            const number: u32 = @intCast(at);
            var damaged = false;
            const found = tables.readLayer(number, &damaged) orelse {
                finding.why[number] = if (damaged) .damaged else .no_layer;
                continue;
            };
            if (!table.again(table.layers, number)) return error.OutOfMemory;
            if (found.slot.state == .lost) {
                finding.why[number] = .lost_page;
                continue;
            }
            if (found.origin == @backingInt(Layer.Origin.file)) {
                finding.why[number] = .no_file;
                continue;
            }
            const is: abi.Is = if (found.provided != 0) .provided else if (found.slot.state == .tied) .own else .shared;
            const layer = Layer.make(found.name, is, @fromBackingInt(@intCast(found.origin)), found.pages, number) orelse {
                table.put(table.layers, number);
                return error.OutOfMemory;
            };
            if (found.whole != 0) layer.markWhole();
            if (found.slot.state == .hidden) layer.delist();
            finding.layers[number] = layer;
        }
    }

    /// Every page to the layer that its note names, a batch at a time.
    fn takePages(finding: *Finding) error{OutOfMemory}!void {
        var batch: Batch = undefined;
        batch.count = 0;
        var at: u64 = 0;
        var number: u32 = 0;
        var index: u64 = 0;
        while (kernel.keep.had(&at, &number, &index)) |page| {
            const first = index - index % Batch.most;
            if (batch.count == Batch.most or (batch.count != 0 and (number != batch.number or first != batch.first))) {
                errdefer kernel.page.put(page);
                try finding.take(&batch);
            }
            batch.number = number;
            batch.first = first;
            batch.at[batch.count] = @intCast(index - first);
            batch.pages[batch.count] = page;
            batch.count += 1;
        }
        try finding.take(&batch);
    }

    /// Of two pages with one note, one was to take the other's place: whoever
    /// wrote it was not told yet. The layer keeps the one that comes first.
    fn take(finding: *Finding, batch: *Batch) error{OutOfMemory}!void {
        const pages = batch.pages[0..batch.count];
        batch.count = 0;
        var done: usize = 0;
        while (done < pages.len) : (done += 1) {
            if (finding.layers[batch.number]) |layer| {
                var failed: c_int = 0;
                const taken = kernel.store.again(layer.store, batch.first, batch.at[done..].ptr, pages[done..].ptr, pages.len - done, &failed);
                for (batch.at[done..][0..taken]) |at| layer.touch(batch.first + at);
                finding.pages += taken;
                done += taken;
                if (failed != 0) {
                    for (pages[done..]) |page| kernel.page.put(page);
                    return error.OutOfMemory;
                }
                if (done == pages.len) break;
            }
            kernel.keep.unnote(pages[done]);
            kernel.page.put(pages[done]);
        }
        kernel.page.resched();
    }

    /// A merged layer has the pages of its own number and then those of its
    /// parts, the highest first.
    fn makeUnions(finding: *Finding) error{OutOfMemory}!void {
        for (1..tables.most_layers) |at| {
            const number: u32 = @intCast(at);
            const layer = finding.layers[number] orelse continue;
            var damaged = false;
            const entry = tables.readLayer(number, &damaged) orelse continue;
            if (entry.parts == 0) continue;
            var index: u64 = 0;
            layer.noted = kernel.store.next(layer.store, &index);
            layer.parts = kernel.heap.many(u32, tables.most_parts) orelse return error.OutOfMemory;
            for (entry.part[0..entry.parts]) |of| {
                finding.why[number] = if (of < tables.most_layers) finding.why[of] else .damaged;
                if (finding.why[number] != .none) break;
                layer.addPart(of, tables.most_parts) catch break;
                merge.gather(layer, finding.layers[of].?) catch return error.OutOfMemory;
            }
        }
    }

    fn makeRegions(finding: *Finding) error{OutOfMemory}!void {
        for (1..tables.most_regions) |at| {
            const number: u32 = @intCast(at);
            var damaged = false;
            const found = tables.readRegion(number, &damaged) orelse {
                if (damaged) try refuse(null, .damaged);
                continue;
            };
            if (!table.again(table.regions, number)) return error.OutOfMemory;
            const why = finding.whyNot(found);
            if (why != .none) {
                try refuse(found, why);
                continue;
            }
            const made = finding.makeRegion(found, number) catch {
                table.put(table.regions, number);
                return error.OutOfMemory;
            };
            finding.regions += 1;
            // What a crash cut off after the write that counted: these are
            // no longer a machine's own, or one that was being made.
            for (made.chain.layers[0 .. made.chain.depth - 1]) |layer| {
                if (layer.is == .own) layer.is = .shared;
            }
        }
    }

    /// Why the region is not to be made again, or none.
    fn whyNot(finding: *const Finding, entry: *const tables.RegionEntry) abi.Why {
        for (entry.chain[0..entry.depth]) |of| {
            if (of >= tables.most_layers) return .damaged;
            if (finding.why[of] != .none) return finding.why[of];
        }
        return if (finding.layers[entry.chain[entry.depth - 1]].?.pages == entry.pages) .none else .damaged;
    }

    fn refuse(entry: ?*const tables.RegionEntry, why: abi.Why) error{OutOfMemory}!void {
        if (refused == null) refused = kernel.heap.many(abi.Refused, tables.most_regions) orelse return error.OutOfMemory;
        const told = &refused.?[refused_count];
        @memset(std.mem.asBytes(told), 0);
        told.why = why;
        if (entry) |found| {
            told.region = found.name;
            told.memory = found.memory;
            told.size = found.pages * kernel.page_size;
            var damaged = false;
            const own = found.chain[found.depth - 1];
            if (own < tables.most_layers) {
                if (tables.readLayer(own, &damaged)) |layer| told.own = layer.name;
            }
        }
        refused_count += 1;
        kernel.keep.sayRefused(&told.region, &told.own, @backingInt(why));
    }

    fn makeRegion(finding: *Finding, entry: *const tables.RegionEntry, number: u32) error{OutOfMemory}!*Region {
        var chain: [abi.most_layers]*Layer = undefined;
        for (entry.chain[0..entry.depth], chain[0..entry.depth]) |of, *layer| layer.* = finding.layers[of].?;
        // Before the region: where the region cannot be made, a memory without one is no harm.
        const memory = if (entry.memory[0] == 0) null else Memory.find(&entry.memory) orelse Memory.create(entry.memory) orelse return error.OutOfMemory;
        const region = try Region.make(chain[0 .. entry.depth - 1], chain[entry.depth - 1], entry.name, number);
        // Which pages were written since is not known: all of them count.
        region.markAllWritten();
        if (memory) |of| of.add(region, entry.at);
        return region;
    }

    fn end(finding: *Finding) void {
        kernel.heap.free(@ptrCast(finding.layers));
        kernel.heap.free(@ptrCast(finding.why));
    }

    /// Once this kernel's own struct pages say which page has a layer: takes
    /// out what was refused, a machine's own layer whose region is not there,
    /// a merged one that was being made or that has a part no more, and those
    /// that only merged layers had pages of. What a crash left tied to a
    /// region that has another own layer by now is listed.
    fn finish(finding: *Finding) void {
        for (1..tables.most_regions) |at| {
            const number: u32 = @intCast(at);
            var damaged = false;
            const entry = tables.readRegion(number, &damaged);
            if (damaged) table.wipe(table.regions, number);
            const found = entry orelse continue;
            if (finding.whyNot(found) != .none) table.put(table.regions, number);
        }
        for (1..tables.most_layers) |at| {
            const number: u32 = @intCast(at);
            if (finding.layers[number]) |layer| {
                if (!layer.isListed()) {
                    // Its pages are the merged layers' now.
                    layer.putLater();
                } else if (finding.why[number] != .none or (layer.is == .own and layer.under == 0)) {
                    layer.unlistLater();
                } else if (layer.is != .own) {
                    var damaged = false;
                    const entry = tables.readLayer(number, &damaged) orelse continue;
                    if (entry.slot.state == .tied) tables.writeLayer(layer, .listed);
                }
                continue;
            }
            switch (finding.why[number]) {
                .damaged => table.wipe(table.layers, number),
                .lost_page, .no_file => table.put(table.layers, number),
                else => {},
            }
        }
    }
};

/// What was found and does not count yet.
var provisional: ?Finding = null;

/// Before the module's devices are there: nothing else runs. False when there
/// is too little memory. What was made until then stays for `virtax_host_forget`,
/// and so does all of it when the module cannot start.
export fn virtax_keep_find() callconv(.c) bool {
    const made = kernel.heap.many(?*Layer, tables.most_layers) orelse return false;
    const why = kernel.heap.many(abi.Why, tables.most_layers) orelse {
        kernel.heap.free(@ptrCast(made));
        return false;
    };
    provisional = .{ .layers = made, .why = why };
    const all = &provisional.?;
    kernel.lock.hold();
    defer kernel.lock.release();
    names.made = table.named();
    all.makeLayers() catch return false;
    all.takePages() catch return false;
    all.makeUnions() catch return false;
    all.makeRegions() catch return false;
    return true;
}

/// What was found counts from now on. Under the module's lock.
export fn virtax_keep_finish(layers: *u32, regions: *u32, pages: *u64, refusals: *u32) callconv(.c) void {
    const all = &provisional.?;
    all.finish();
    Layer.freeGone(Layer.takeGone());
    layers.* = 0;
    var listed = Layer.all;
    while (listed) |layer| : (listed = layer.next) layers.* += 1;
    regions.* = all.regions;
    pages.* = all.pages;
    refusals.* = refused_count;
    all.end();
    provisional = null;
}

/// What was found and never counted goes, as far as it is on no list.
pub fn giveUp() void {
    const all = if (provisional) |*found| found else return;
    for (all.layers[0..tables.most_layers]) |made| {
        const layer = made orelse continue;
        if (!layer.isListed()) layer.putLater();
    }
    all.end();
    provisional = null;
}
