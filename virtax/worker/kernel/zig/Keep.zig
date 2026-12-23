const abi = @import("abi.zig");
const kernel = @import("kernel.zig");
const Layer = @import("Layer.zig");
const Region = @import("Region.zig");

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
    argument.* = .{ .size = kernel.keep.size(), .free = kernel.keep.free(), .layers = 0, .regions = 0, .pages = kernel.keep.pages(), .armed = @intFromBool(armed()), .reserved = 0 };
    if (!armed()) return 0;
    var layer = Layer.all;
    while (layer) |found| : (layer = found.next) argument.layers += 1;
    var region = Region.all;
    while (region) |found| : (region = found.next) argument.regions += 1;
    return 0;
}
