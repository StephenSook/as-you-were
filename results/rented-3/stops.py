#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Reads the copy of the crash path's room in a second Linux and says how long before the machines were copied each
processor of the server had stopped. It writes nothing and says no address and nothing of a machine's memory.
stops.py [<file>]   /run/raise/room when no file is named. 0: each processor that ran was read, and each had stopped
before the copying, 1: one is missing, or one stopped only when the copying had begun: its number is below 0, 2: this is no
whole record. The layout is that of virtax/worker/kernel/c/still.h and crash.h, version 1."""
import struct
import sys

WATCH, TABLE, RECORD = 0x314C4C4954535856, 4096, 128 << 10
ASKED, WHOLE, NONE = 2, 3, 0xFFFFFFFF


def no(why):
    print(f"cannot be read: {why}")
    sys.exit(2)


def main(path):
    with open(path, "rb") as room:

        def take(at, form):
            room.seek(at)
            raw = room.read(struct.calcsize(form))
            if len(raw) != struct.calcsize(form):
                no("the room ends too early")
            return struct.unpack(form, raw)

        magic, number, size, state, _, _, asked = take(0, "<QQIIIIQ")
        if magic != WATCH or state != ASKED or not 0 < size <= (RECORD - TABLE) // 8:
            no("there is no watch over a stop")
        answers = [take(TABLE + 8 * at + 4, "<I")[0] for at in range(size)]
        magic, version, state, other = take(RECORD, "<8sIIQ")
        if (magic, version, state) != (b"VXCRASH1", 1, WHOLE):
            no(f"there is no whole record of version 1, state {state}")
        if other != number:
            no("the record belongs to another watch")
        (hosts,), (count, step) = take(RECORD + 40, "<Q"), take(RECORD + 64, "<II")
        khz, crashed, copied = take(RECORD + 152, "<IIQ")
        if not khz or crashed >= size or count < size or step < 16:
            no(f"{count} places of {step} bytes, processor {crashed} crashed, {khz} kHz")
        micro = lambda ticks: ticks * 1000 / khz
        print(f"the copying began {micro(copied - asked) / 1000:.3f} ms after the order to stop, {khz} kHz")
        ran = [at for at in range(size) if answers[at]]
        before = {}
        for at in ran:
            written, machine, counter = take(RECORD + hosts + at * step, "<IIQ")
            has = "none of a machine's" if machine == NONE else f"a machine's, number {machine}"
            if not written:
                print(f"processor {at}: wrote nothing down")
                continue
            before[at] = micro(copied - counter)
            word = "ran the crash path, " if at == crashed else ""
            print(f"processor {at}: {word}stopped {before[at]:.3f} us before the copying, had {has}{', TOO LATE' if before[at] < 0 else ''}")
    others = [value for at, value in before.items() if at != crashed]
    least = f", the last one beside {crashed} stopped {min(others):.3f} us before the copying" if others else ""
    print(f"{len(before)} of {len(ran)} processors read{least}")
    return 0 if len(before) == len(ran) and min(before.values()) >= 0 else 1


if __name__ == "__main__":
    named = sys.argv[1] if len(sys.argv) > 1 else "/run/raise/room"
    try:
        sys.exit(main(named))
    except (OSError, struct.error, OverflowError) as error:
        no(error)
