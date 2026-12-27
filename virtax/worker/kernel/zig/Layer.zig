const abi = @import("abi.zig");
const kernel = @import("kernel.zig");
const list = @import("list.zig");
const tables = @import("tables.zig");
const Away = @import("Away.zig");

const Layer = @This();

pub const Origin = enum { file, received, kept };
pub const Error = error{ OutOfMemory, Unreadable };

const table = kernel.keep.table;

name: abi.Name,
is: abi.Is,
origin: Origin,
/// What it is called in its pages' notes in the kept region, 0 without one.
number: u32,
/// Whether pages have that number in their notes: not of a layer that others
/// were merged into, whose pages keep the notes they had.
noted: bool,
/// Of a layer that others were merged into: the numbers its pages have in
/// their notes beside its own, the highest layer first (c/keep.h). It holds each.
parts: ?[*]u32,
parts_count: u32,
store: *kernel.Store,
file: ?*kernel.File,
pages: u64,
whole: bool,
filling: bool,
listed: bool,
touched: [*]u64,
under: u32,
refs: u32,
next: ?*Layer,
/// The next layer to be freed once the module's lock is released, while
/// this one waits for it in `gone` ([`putLater`]).
after: ?*Layer,

pub var all: ?*Layer = null;

/// The layers whose last reference was dropped under the module's lock,
/// to be freed once it is released: freeing a layer frees every page it
/// holds, which takes as long as the layer is large, and no other machine's
/// work waits on the module's lock for that. Only touched under the lock.
var gone: ?*Layer = null;

pub fn find(wanted: *const abi.Name) ?*Layer {
    return list.find(Layer, all, wanted);
}

/// A layer that no second kernel finds before `tables.writeLayer`.
pub fn create(name: abi.Name, is: abi.Is, origin: Origin, pages: u64) ?*Layer {
    const number = table.number(table.layers) orelse return null;
    return make(name, is, origin, pages, number) orelse {
        table.put(table.layers, number);
        return null;
    };
}

/// The layer that has the number, which is then its own to put.
pub fn make(name: abi.Name, is: abi.Is, origin: Origin, pages: u64, number: u32) ?*Layer {
    const layer = kernel.heap.make(Layer) orelse return null;
    const touched = kernel.heap.words(@max(1, (pages + 63) / 64)) orelse {
        kernel.heap.free(layer);
        return null;
    };
    layer.* = .{
        .name = name,
        .is = is,
        .origin = origin,
        .number = number,
        .noted = true,
        .parts = null,
        .parts_count = 0,
        .store = kernel.store.new(number) orelse {
            kernel.heap.free(touched);
            kernel.heap.free(layer);
            return null;
        },
        .file = null,
        .pages = pages,
        .whole = origin != .received,
        .filling = false,
        .listed = true,
        .touched = touched,
        .under = 0,
        .refs = 1,
        .next = all,
        .after = null,
    };
    all = layer;
    return layer;
}

/// More parts than these, and the layers that are merged take first what is
/// theirs alone: a number that notes have is no other layer's meanwhile.
const few_parts = 32;

/// Makes the layer one that `inputs`, the lowest first, are merged into: what
/// their pages have in their notes, its own will have.
pub fn takeParts(layer: *Layer, inputs: []const *Layer) error{ OutOfMemory, TooMany }!void {
    if (layer.number == 0) return;
    layer.noted = false;
    layer.parts = kernel.heap.many(u32, tables.most_parts) orelse return error.OutOfMemory;
    layer.addParts(inputs, few_parts) catch {
        layer.dropParts(0);
        for (inputs) |input| try input.own();
        try layer.addParts(inputs, tables.most_parts);
    };
}

fn addParts(layer: *Layer, inputs: []const *Layer, most: u32) error{TooMany}!void {
    var at = inputs.len;
    while (at > 0) {
        at -= 1;
        const input = inputs[at];
        if (input.noted) try layer.addPart(input.number, most);
        if (input.parts) |parts| {
            for (parts[0..input.parts_count]) |part| try layer.addPart(part, most);
        }
    }
}

/// Lets go of the parts from the one at `from` on.
fn dropParts(layer: *Layer, from: u32) void {
    const parts = layer.parts orelse return;
    for (parts[from..layer.parts_count]) |part| table.put(table.layers, part);
    layer.parts_count = from;
}

/// The pages that only this merged layer has any more get its own number, and
/// it lets go of every part that no page of it names then.
fn own(layer: *Layer) error{OutOfMemory}!void {
    const parts = layer.parts orelse return;
    const named = kernel.heap.many(u64, tables.most_layers / 64) orelse return error.OutOfMemory;
    defer kernel.heap.free(@ptrCast(named));
    kernel.store.own(layer.store, named);
    const count = layer.parts_count;
    var needed: u32 = 0;
    for (0..count) |at| {
        const part = parts[at];
        if (named[part / 64] & @as(u64, 1) << @intCast(part % 64) == 0) continue;
        parts[at] = parts[needed];
        parts[needed] = part;
        needed += 1;
    }
    layer.noted = true;
    // The entry first: until it says so, a second kernel looks for pages of
    // every part.
    layer.parts_count = needed;
    tables.writeLayerAgain(layer);
    layer.parts_count = count;
    layer.dropParts(needed);
}

/// Adds the number below those the layer has, unless it has it or has `most`, and holds it.
pub fn addPart(layer: *Layer, part: u32, most: u32) error{TooMany}!void {
    const parts = layer.parts.?;
    for (parts[0..layer.parts_count]) |has| {
        if (has == part) return;
    }
    if (layer.parts_count == most) return error.TooMany;
    table.hold(table.layers, part);
    parts[layer.parts_count] = part;
    layer.parts_count += 1;
}

pub fn hold(layer: *Layer) void {
    _ = @atomicRmw(u32, &layer.refs, .Add, 1, .monotonic);
}

pub fn put(layer: *Layer) void {
    if (@atomicRmw(u32, &layer.refs, .Sub, 1, .acq_rel) != 1) return;
    layer.free();
}

fn free(layer: *Layer) void {
    kernel.store.free(layer.store);
    // No page has its number in a note now but those that merged layers have.
    table.put(table.layers, layer.number);
    if (layer.parts) |parts| {
        layer.dropParts(0);
        kernel.heap.free(parts);
    }
    if (layer.file) |file| kernel.file.close(file);
    kernel.heap.free(layer.touched);
    kernel.heap.free(layer);
}

pub fn unlist(layer: *Layer) void {
    tables.hideLayer(layer);
    list.unlink(Layer, "next", &all, layer);
    @atomicStore(bool, &layer.listed, false, .release);
    Away.unlisted(layer);
    layer.put();
}

/// As [`unlist`], under the module's lock, its last reference dropped only
/// once the lock is released.
pub fn unlistLater(layer: *Layer) void {
    tables.hideLayer(layer);
    list.unlink(Layer, "next", &all, layer);
    @atomicStore(bool, &layer.listed, false, .release);
    Away.unlisted(layer);
    layer.putLater();
}

/// Takes a layer that was forgotten before a crash off the list again.
pub fn delist(layer: *Layer) void {
    list.unlink(Layer, "next", &all, layer);
    layer.listed = false;
}

/// Drops a reference to `layer` under the module's lock: the last one
/// leaves it in `gone`, to be freed by [`freeGone`] once the lock is
/// released ([`takeGone`]).
pub fn putLater(layer: *Layer) void {
    if (@atomicRmw(u32, &layer.refs, .Sub, 1, .acq_rel) != 1) return;
    layer.after = gone;
    gone = layer;
}

/// The layers left to be freed, taken under the lock.
pub fn takeGone() ?*Layer {
    const taken = gone;
    gone = null;
    return taken;
}

/// Frees the layers taken, with the module's lock not held.
pub fn freeGone(first: ?*Layer) void {
    var at = first;
    while (at) |layer| {
        at = layer.after;
        layer.free();
    }
}

pub fn isListed(layer: *const Layer) bool {
    return @atomicLoad(bool, &layer.listed, .acquire);
}

pub fn touch(layer: *Layer, index: u64) void {
    if (index >= layer.pages) return;
    const bit = @as(u64, 1) << @intCast(index % 64);
    if (@atomicLoad(u64, &layer.touched[index / 64], .monotonic) & bit != 0) return;
    _ = @atomicRmw(u64, &layer.touched[index / 64], .Or, bit, .monotonic);
}

pub fn isTouched(layer: *const Layer, index: u64) bool {
    if (index >= layer.pages) return false;
    const bit = @as(u64, 1) << @intCast(index % 64);
    return @atomicLoad(u64, &layer.touched[index / 64], .monotonic) & bit != 0;
}

pub fn untouch(layer: *Layer, index: u64) bool {
    if (index >= layer.pages) return false;
    const bit = @as(u64, 1) << @intCast(index % 64);
    return @atomicRmw(u64, &layer.touched[index / 64], .And, ~bit, .monotonic) & bit != 0;
}

pub fn isWhole(layer: *const Layer) bool {
    return @atomicLoad(bool, &layer.whole, .acquire);
}

pub fn markWhole(layer: *Layer) void {
    @atomicStore(bool, &layer.whole, true, .release);
}

pub fn keep(layer: *Layer, index: u64, page: *kernel.Page) Error!?*kernel.Page {
    var failed: c_int = 0;
    const found = kernel.store.offer(layer.store, index, page, &failed);
    if (found != page) kernel.page.put(page);
    if (failed != 0) return error.OutOfMemory;
    layer.touch(index);
    return found;
}

pub fn lookup(layer: *Layer, index: u64) Error!?*kernel.Page {
    const found = switch (layer.origin) {
        .file => try layer.fromFile(index),
        .received, .kept => try layer.fromStore(index),
    };
    if (found != null) layer.touch(index);
    return found;
}

/// Whether the layer may have a page at `index`, with nothing brought into
/// memory to find out: one of a file that was not read yet counts.
pub fn mayHave(layer: *Layer, index: u64) bool {
    if (kernel.store.get(layer.store, index) != null) return true;
    return switch (layer.origin) {
        .file => index < layer.pages and !kernel.store.isAbsent(layer.store, index),
        .received, .kept => kernel.store.slot(layer.store, index) != 0,
    };
}

fn fromStore(layer: *Layer, index: u64) Error!?*kernel.Page {
    if (kernel.store.get(layer.store, index)) |page| return page;
    const slot = kernel.store.slot(layer.store, index);
    if (slot == 0) return null;
    return Away.bring(layer, index, slot - 1);
}

fn fromFile(layer: *Layer, index: u64) Error!?*kernel.Page {
    if (index >= layer.pages) return null;
    if (kernel.store.get(layer.store, index)) |page| return page;
    if (kernel.store.isAbsent(layer.store, index)) return null;
    const page = kernel.page.new() orelse return error.OutOfMemory;
    const read = kernel.file.readPage(layer.file.?, index, page);
    if (read <= 0) {
        kernel.page.put(page);
        if (read < 0) return error.Unreadable;
        kernel.store.markAbsent(layer.store, index);
        return null;
    }
    return layer.keep(index, page);
}
