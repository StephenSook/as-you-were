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

/// The layers and regions of the kernel that crashed, made again from the
/// kept region's tables and its pages' notes. A region whose layers are not
/// all there with every page they had is not made: a machine never gets
/// memory that is not what it was.
const Finding = struct {
    /// By number, null where there is none that can be used.
    layers: [*]?*Layer,
    /// By number too, why there is none.
    why: [*]abi.Why,
    regions: u32 = 0,
    pages: u64 = 0,

    /// The entries, but for the numbers of merged layers' parts.
    fn makeLayers(finding: *Finding) error{OutOfMemory}!void {
        for (1..tables.most_layers) |at| {
            const number: u32 = @intCast(at);
            var damaged = false;
            const entry = tables.readLayer(number, &damaged);
            finding.why[number] = if (damaged) .damaged else .no_layer;
            if (damaged) table.wipe(table.layers, number);
            const found = entry orelse continue;
            if (!table.again(table.layers, number)) return error.OutOfMemory;
            if (kernel.keep.lost(number)) {
                finding.why[number] = .lost_page;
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

    /// Every page to the layer that its note names.
    fn takePages(finding: *Finding) error{OutOfMemory}!void {
        var at: u64 = 0;
        var number: u32 = 0;
        var index: u64 = 0;
        while (kernel.keep.had(&at, &number, &index)) |page| {
            const layer = finding.layers[number] orelse {
                kernel.page.put(page);
                continue;
            };
            _ = layer.keep(index, page) catch return error.OutOfMemory;
            finding.pages += 1;
            if (finding.pages % 4096 == 0) kernel.page.resched();
        }
    }

    /// A merged layer has the pages of its own number and then those of its
    /// parts, the highest first. One that has a part no more is not made.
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
                const part = (if (of < tables.most_layers) finding.layers[of] else null) orelse {
                    finding.why[number] = if (of < tables.most_layers) finding.why[of] else .damaged;
                    finding.layers[number] = null;
                    layer.unlistLater();
                    break;
                };
                layer.addPart(of) catch break;
                merge.gather(layer, part) catch return error.OutOfMemory;
            }
        }
    }

    fn makeRegions(finding: *Finding) error{OutOfMemory}!void {
        for (1..tables.most_regions) |at| {
            const number: u32 = @intCast(at);
            var damaged = false;
            const entry = tables.readRegion(number, &damaged);
            if (damaged) {
                table.wipe(table.regions, number);
                try refuse(null, .damaged);
            }
            const found = entry orelse continue;
            if (!table.again(table.regions, number)) return error.OutOfMemory;
            const made = finding.makeRegion(found, number) catch |failure| {
                if (failure == error.Lost) try refuse(found, finding.whyLost(found));
                table.put(table.regions, number);
                if (failure == error.OutOfMemory) return error.OutOfMemory;
                continue;
            };
            finding.regions += 1;
            // What a crash cut off after the write that counted: these are
            // no longer a machine's own, or one that was being made.
            for (made.chain.layers[0 .. made.chain.depth - 1]) |layer| {
                if (layer.is != .own) continue;
                layer.is = .shared;
                tables.writeLayer(layer, .listed);
            }
        }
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

    /// The numbers of the layers that lost a page are free again: their
    /// entries go, so that no later kernel takes them for whole.
    fn dropLost(finding: *Finding) void {
        for (1..tables.most_layers) |at| {
            const number: u32 = @intCast(at);
            var damaged = false;
            if (finding.layers[number] == null and kernel.keep.lost(number) and tables.readLayer(number, &damaged) != null) table.put(table.layers, number);
        }
    }

    fn whyLost(finding: *const Finding, entry: *const tables.RegionEntry) abi.Why {
        for (entry.chain[0..entry.depth]) |of| {
            if (of >= tables.most_layers) return .damaged;
            if (finding.layers[of] == null) return finding.why[of];
        }
        return .damaged;
    }

    fn makeRegion(finding: *Finding, entry: *const tables.RegionEntry, number: u32) error{ OutOfMemory, Lost }!*Region {
        var chain: [abi.most_layers]*Layer = undefined;
        for (entry.chain[0..entry.depth], chain[0..entry.depth]) |of, *layer| {
            layer.* = if (of < tables.most_layers) finding.layers[of] orelse return error.Lost else return error.Lost;
        }
        const own = chain[entry.depth - 1];
        if (own.pages != entry.pages) return error.Lost;
        const existing = if (entry.memory[0] == 0) null else Memory.find(&entry.memory);
        const region = try Region.make(chain[0 .. entry.depth - 1], own, entry.name, number);
        // Which pages were written since is not known: all of them count.
        region.markAllWritten();
        if (entry.memory[0] != 0) {
            const memory = existing orelse Memory.create(entry.memory) orelse {
                region.unlist();
                region.destroy();
                return error.OutOfMemory;
            };
            memory.add(region, entry.at);
        }
        return region;
    }

    /// A machine's own layer whose region is not there, a merged one that was
    /// being made, and those that only merged layers had pages of.
    fn dropLoose(finding: *Finding) void {
        for (finding.layers[0..tables.most_layers]) |found| {
            const layer = found orelse continue;
            if (!layer.isListed()) {
                // Its pages are the merged layers' now.
                layer.putLater();
            } else if (layer.is == .own and layer.under == 0) {
                layer.unlistLater();
            }
        }
    }
};

/// Before the module's devices are there: nothing else runs. False when there
/// is too little memory; what was made until then stays for `virtax_host_forget`.
export fn virtax_keep_find(layers: *u32, regions: *u32, pages: *u64, refusals: *u32) callconv(.c) bool {
    const made = kernel.heap.many(?*Layer, tables.most_layers) orelse return false;
    defer kernel.heap.free(@ptrCast(made));
    const why = kernel.heap.many(abi.Why, tables.most_layers) orelse return false;
    defer kernel.heap.free(@ptrCast(why));
    var finding: Finding = .{ .layers = made, .why = why };
    kernel.lock.hold();
    names.made = table.named();
    const found = found: {
        finding.makeLayers() catch break :found false;
        finding.takePages() catch break :found false;
        finding.makeUnions() catch break :found false;
        finding.makeRegions() catch break :found false;
        finding.dropLost();
        finding.dropLoose();
        break :found true;
    };
    const gone = Layer.takeGone();
    var count: u32 = 0;
    var listed = Layer.all;
    while (listed) |layer| : (listed = layer.next) count += 1;
    kernel.lock.release();
    Layer.freeGone(gone);
    layers.* = count;
    regions.* = finding.regions;
    pages.* = finding.pages;
    refusals.* = refused_count;
    return found;
}
