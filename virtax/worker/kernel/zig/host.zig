const std = @import("std");
const kernel = @import("kernel.zig");
const Away = @import("Away.zig");
const Keep = @import("Keep.zig");
const Layer = @import("Layer.zig");
const Memory = @import("Memory.zig");
const Region = @import("Region.zig");

pub const panic = std.debug.no_panic;

comptime {
    _ = @import("control.zig");
    // Linux counts so on x86-64 only, and c/still.c is for that alone.
    if (@import("builtin").cpu.arch == .x86_64) _ = @import("counters.zig");
    _ = @import("fault.zig");
    _ = Keep;
    _ = @import("release.zig");
    _ = @import("storage.zig");
    _ = Memory;
}

export fn virtax_host_ready() callconv(.c) c_int {
    return 1;
}

export fn virtax_host_forget() callconv(.c) void {
    kernel.lock.hold();
    // Before the regions: a layer that one of them takes off the list is put with it.
    Keep.giveUp();
    while (Memory.all) |memory| {
        Memory.all = memory.next;
        memory.destroy();
    }
    while (Region.all) |region| {
        Region.all = region.next;
        region.destroy();
    }
    while (Layer.all) |layer| layer.unlist();
    // At unload nothing else runs: what the regions gave up is freed here,
    // before put-away closes, since freeing a page put away gives its slot
    // back.
    Layer.freeGone(Layer.takeGone());
    Away.close();
    Keep.forgetRefused();
    kernel.lock.release();
}
