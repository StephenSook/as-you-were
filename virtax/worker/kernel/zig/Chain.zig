const abi = @import("abi.zig");
const kernel = @import("kernel.zig");
const Layer = @import("Layer.zig");
const Region = @import("Region.zig");

const Chain = @This();

depth: u32,
layers: [abi.most_layers]*Layer,

pub fn top(chain: *const Chain) *Layer {
    return chain.layers[chain.depth - 1];
}

pub fn below(chain: *const Chain, index: u64, depth: u32) Layer.Error!?*kernel.Page {
    var level = depth;
    while (level > 0) {
        level -= 1;
        if (try chain.layers[level].lookup(index)) |page| return page;
    }
    return null;
}

pub fn mayHaveBelow(chain: *const Chain, index: u64, depth: u32) bool {
    for (chain.layers[0..depth]) |layer| {
        if (layer.mayHave(index)) return true;
    }
    return false;
}

/// `displaced` is what the page took the place of and may still be mapped;
/// `unmapped` says that nothing is mapped at the index any more.
pub const Owned = struct { page: *kernel.Page, displaced: ?*kernel.Page = null, unmapped: bool = false };

/// The own layer's page at `index` of the region whose chain this is, copied
/// up when only a layer below has it. That one is unmapped before it is
/// copied: a freeze that is under way may have left it writable, and what is
/// written to it after the copy would be lost. Under the index's bucket lock,
/// so nothing maps it again meanwhile.
pub fn owned(chain: *const Chain, region: *const Region, index: u64) Layer.Error!Owned {
    const top_layer = chain.top();
    if (try top_layer.lookup(index)) |page| {
        if (page != kernel.page.zero()) return .{ .page = page };
        const fresh = kernel.page.new() orelse return error.OutOfMemory;
        const found = kernel.store.unzero(top_layer.store, index, fresh);
        if (found != fresh) kernel.page.put(fresh);
        return .{ .page = found orelse return error.OutOfMemory, .displaced = page };
    }
    const page = kernel.page.new() orelse return error.OutOfMemory;
    const from = chain.below(index, chain.depth - 1) catch |failure| {
        kernel.page.put(page);
        return failure;
    };
    const mapped = if (from) |original| kernel.page.isMapped(original) else false;
    if (mapped) region.zap(index, 1);
    if (from) |original| kernel.page.copy(page, original);
    const found = (try top_layer.keep(index, page)) orelse return error.OutOfMemory;
    if (found != page) return .{ .page = found };
    return .{ .page = found, .displaced = if (from == null) kernel.page.zero() else null, .unmapped = mapped };
}
