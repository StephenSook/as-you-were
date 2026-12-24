const std = @import("std");
const abi = @import("abi.zig");
const kernel = @import("kernel.zig");
const names = @import("names.zig");
const Chain = @import("Chain.zig");
const Layer = @import("Layer.zig");
const Region = @import("Region.zig");

/// What a second kernel reads about layers and regions (c/keep.h says how an
/// entry is written and what counts). All of it does nothing without a kept
/// region: then nothing has a number.
pub const State = enum(u32) { none = 0, tied = 1, listed = 2, hidden = 3, lost = 4, _ };

pub const most_layers = 4096;
pub const most_regions = 1024;
pub const most_parts = 228;

const Slot = extern struct {
    sequence: u64,
    check: u32,
    state: State,
};

pub const LayerEntry = extern struct {
    slot: Slot,
    name: abi.Name,
    pages: u64,
    origin: u32,
    provided: u32,
    whole: u32,
    path: u32,
    path_check: u32,
    parts: u32,
    part: [most_parts]u32,
};

pub const RegionEntry = extern struct {
    slot: Slot,
    name: abi.Name,
    memory: abi.Name,
    at: u64,
    pages: u64,
    depth: u32,
    reserved: u32,
    chain: [abi.most_layers]u32,
    named: u64,
    unused: [20]u32,
};

comptime {
    if (@sizeOf(LayerEntry) != 1024 or @offsetOf(LayerEntry, "part") != 112) @compileError("a layer's entry is not as c/keep.h has it");
    if (@sizeOf(RegionEntry) != 512 or @offsetOf(RegionEntry, "chain") != 168 or @offsetOf(RegionEntry, "named") != 424) @compileError("a region's entry is not as c/keep.h has it");
}

const table = kernel.keep.table;

/// Writes what the layer is now. Under the module's lock.
pub fn writeLayer(layer: *const Layer, state: State) void {
    if (layer.number == 0) return;
    const entry: *LayerEntry = @ptrCast(@alignCast(table.open(table.layers, layer.number)));
    entry.slot.state = state;
    entry.name = layer.name;
    entry.pages = layer.pages;
    entry.origin = @backingInt(layer.origin);
    entry.provided = @intFromBool(layer.is == .provided);
    entry.whole = @intFromBool(layer.isWhole());
    entry.parts = layer.parts_count;
    if (layer.parts) |parts| @memcpy(entry.part[0..layer.parts_count], parts[0..layer.parts_count]);
    table.close(table.layers, layer.number);
}

/// As [`writeLayer`], for one that stays in the state it is in.
pub fn writeLayerAgain(layer: *const Layer) void {
    var damaged = false;
    const entry: *const LayerEntry = @ptrCast(@alignCast(table.entry(table.layers, layer.number, &damaged) orelse return));
    writeLayer(layer, entry.slot.state);
}

/// Writes what the region is, with `chain` for its layers. Under the module's lock.
pub fn writeRegion(region: *const Region, chain: *const Chain) void {
    if (region.number == 0) return;
    const entry: *RegionEntry = @ptrCast(@alignCast(table.open(table.regions, region.number)));
    entry.slot.state = .listed;
    entry.name = region.name;
    if (region.memory) |memory| entry.memory = memory.name;
    entry.at = region.at;
    entry.pages = region.pages;
    entry.depth = chain.depth;
    for (chain.layers[0..chain.depth], entry.chain[0..chain.depth]) |layer, *number| number.* = layer.number;
    entry.named = names.made;
    table.close(table.regions, region.number);
}

/// The layer is no longer to be found by its name: its entry goes, or stays
/// for the merged layers that have pages of it.
pub fn hideLayer(layer: *const Layer) void {
    if (layer.number == 0) return;
    writeLayer(layer, if (table.isShared(table.layers, layer.number)) .hidden else .none);
}

fn agreeLayer(layer: *const Layer) bool {
    var damaged = false;
    const entry = readLayer(layer.number, &damaged) orelse return false;
    return names.same(&entry.name, &layer.name) and entry.pages == layer.pages and
        entry.origin == @backingInt(layer.origin) and entry.whole == @intFromBool(layer.isWhole()) and
        entry.provided == @intFromBool(layer.is == .provided) and entry.parts == layer.parts_count;
}

fn agreeRegion(region: *const Region) bool {
    var damaged = false;
    const entry = readRegion(region.number, &damaged) orelse return false;
    const memory = if (region.memory) |of| of.name else std.mem.zeroes(abi.Name);
    if (!names.same(&entry.name, &region.name) or !names.same(&entry.memory, &memory) or entry.at != region.at or
        entry.pages != region.pages or entry.depth != region.chain.depth) return false;
    for (region.chain.layers[0..entry.depth], entry.chain[0..entry.depth]) |layer, number| {
        if (layer.number != number) return false;
    }
    return true;
}

/// For keep_check: how many regions there are, and how many regions and
/// layers are not what their entries say. Under the module's lock.
export fn virtax_tables_differ(regions: *u32) callconv(.c) u32 {
    var differ: u32 = 0;
    regions.* = 0;
    var region = Region.all;
    while (region) |found| : (region = found.next) {
        regions.* += 1;
        differ += @intFromBool(!agreeRegion(found));
    }
    var layer = Layer.all;
    while (layer) |found| : (layer = found.next) differ += @intFromBool(!agreeLayer(found));
    return differ;
}

/// The layer's entry as a kernel that crashed left it; null when nothing has
/// the number.
pub fn readLayer(number: u32, damaged: *bool) ?*const LayerEntry {
    const entry: *const LayerEntry = @ptrCast(@alignCast(table.entry(table.layers, number, damaged) orelse return null));
    if (entry.slot.state == .none) return null;
    damaged.* = entry.parts > most_parts or entry.origin > @backingInt(Layer.Origin.kept) or entry.pages == 0;
    return if (damaged.*) null else entry;
}

pub fn readRegion(number: u32, damaged: *bool) ?*const RegionEntry {
    const entry: *const RegionEntry = @ptrCast(@alignCast(table.entry(table.regions, number, damaged) orelse return null));
    if (entry.slot.state == .none) return null;
    damaged.* = entry.depth == 0 or entry.depth > abi.most_layers or entry.pages == 0;
    return if (damaged.*) null else entry;
}
