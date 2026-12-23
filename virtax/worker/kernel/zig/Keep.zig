const kernel = @import("kernel.zig");

/// Whether machines' pages come from a kept region (c/keep.h): memory that a
/// second kernel finds as it was when the first one crashed.
pub const armed = kernel.keep.armed;
