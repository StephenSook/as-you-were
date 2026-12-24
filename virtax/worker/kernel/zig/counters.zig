//! The registers that switch a processor's performance counters on. A counter
//! of a kernel that crashed counts on until it runs over, and then the next
//! kernel gets an interrupt that nothing in it asked for. So the crash path
//! writes 0 into all of these (c/still.c). What a counter has counted lies in
//! other registers and stays as it is.

const std = @import("std");

/// What CPUID says about the counters, as c/still.h has it.
pub const Said = extern struct {
    /// Whether AMD or Hygon has made the processor, whose first four counters no leaf names.
    amd: u32,
    /// ecx of leaf 0x80000001 and eax and ebx of 0x80000022: AMD's.
    more: u32,
    amd_version: u32,
    amd_counters: u32,
    /// eax and edx of leaf 10: Intel's.
    counters: u32,
    fixed: u32,
};

pub const most = 20;

const List = struct {
    to: *[most]u32,
    count: u32 = 0,

    fn add(list: *List, first: u32, step: u32, count: u32) void {
        for (0..count) |number| {
            if (list.count == most) return;
            list.to[list.count] = first + step * @as(u32, @intCast(number));
            list.count += 1;
        }
    }
};

/// Fills `to`, the switch for all counters at once before the ones for each,
/// and says how many there are.
export fn virtax_counters(said: *const Said, to: *[most]u32) callconv(.c) u32 {
    var list: List = .{ .to = to };
    const version = said.counters & 0xff;
    if (version >= 2) list.add(0x38f, 0, 1);
    if (version >= 2 and said.fixed & 0x1f != 0) list.add(0x38d, 0, 1);
    // The numbers behind the tenth are other registers.
    if (version >= 1) list.add(0x186, 1, @min(said.counters >> 8 & 0xff, 10));

    const second = said.amd_version & 1 != 0;
    if (second) list.add(0xc0000301, 0, 1);
    if (said.more & 1 << 23 != 0) {
        list.add(0xc0010200, 2, if (second) said.amd_counters & 0xf else 6);
    } else if (said.amd != 0) {
        list.add(0xc0010000, 1, 4);
    }
    // The two that pick single instructions and tell about them.
    if (said.more & 1 << 10 != 0) list.add(0xc0011030, 3, 2);
    return list.count;
}

fn expect(said: Said, want: []const u32) !void {
    var list: [most]u32 = @splat(0);
    const count = virtax_counters(&said, &list);
    try std.testing.expectEqualSlices(u32, want, list[0..count]);
}

const none: Said = .{ .amd = 0, .more = 0, .amd_version = 0, .amd_counters = 0, .counters = 0, .fixed = 0 };

test "an AMD processor with a switch for all counters" {
    const said: Said = .{ .amd = 1, .more = 1 << 23 | 1 << 10, .amd_version = 7, .amd_counters = 0x10406, .counters = 0, .fixed = 0 };
    try expect(said, &.{ 0xc0000301, 0xc0010200, 0xc0010202, 0xc0010204, 0xc0010206, 0xc0010208, 0xc001020a, 0xc0011030, 0xc0011033 });
}

test "older ones of AMD" {
    var said = none;
    said.amd = 1;
    try expect(said, &.{ 0xc0010000, 0xc0010001, 0xc0010002, 0xc0010003 });
    said.more = 1 << 23;
    try expect(said, &.{ 0xc0010200, 0xc0010202, 0xc0010204, 0xc0010206, 0xc0010208, 0xc001020a });
}

test "Intel's, by the version that they name" {
    var said = none;
    said.counters = 0x07300401;
    try expect(said, &.{ 0x186, 0x187, 0x188, 0x189 });
    said.counters = 0x07300802;
    try expect(said, &.{ 0x38f, 0x186, 0x187, 0x188, 0x189, 0x18a, 0x18b, 0x18c, 0x18d });
    said.fixed = 0x604;
    said.counters = 0x07300205;
    try expect(said, &.{ 0x38f, 0x38d, 0x186, 0x187 });
}

test "none are named, or more than there are numbers for" {
    try expect(none, &.{});
    var said = none;
    said.counters = 0xffffffff;
    said.fixed = 0xffffffff;
    said.more = 0xffffffff;
    said.amd_version = 1;
    said.amd_counters = 0xf;
    var list: [most]u32 = undefined;
    try std.testing.expectEqual(most, virtax_counters(&said, &list));
    try std.testing.expectEqual(0x18f, list[11]);
}
