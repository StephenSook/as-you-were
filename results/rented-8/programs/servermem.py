#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Runs in the second Linux of a server that crashed, and looks whether anything else writes into its memory.

  servermem.py <MiB> <seconds> [plant]

It takes so much memory, fills it, and looks at all of it again and again. What it fills it with comes from a number, so a
changed byte can be named with what should stand there. It prints one line for each look and one at the end. With `plant` it
changes one byte by itself after the second look, to see that a look finds it. Exit code: 0 nothing was changed, 1 something
was, 2 it could not take the memory."""
import hashlib
import sys
import time

MIB = 1 << 20


def piece(number):
    return hashlib.shake_128(b"as you were, piece %d" % number).digest(MIB)


def main(mib, seconds, plant):
    free = int(next(row.split()[1] for row in open("/proc/meminfo") if row.startswith("MemAvailable:"))) >> 10
    print(f"free {free} MiB, taken {mib} MiB", flush=True)
    if free < mib + 2048:
        print("NOT LOOKED: too little memory is free")
        return 2
    began = time.monotonic()
    held = [bytearray(piece(number)) for number in range(mib)]
    sums = [hashlib.sha256(one).digest() for one in held]
    looks, wrong = 0, {}
    print(f"filled after {time.monotonic() - began:.1f} s", flush=True)
    while looks < 3 or time.monotonic() - began < seconds:
        for number, one in enumerate(held):
            if hashlib.sha256(one).digest() != sums[number] and number not in wrong:
                want = piece(number)
                at = [i for i in range(MIB) if one[i] != want[i]]
                wrong[number] = at
                print(f"WRONG piece {number}: {len(at)} bytes from {at[0]:#x} to {at[-1]:#x}, first {bytes(one[at[0]:at[0] + 16]).hex()} for {want[at[0]:at[0] + 16].hex()}", flush=True)
        looks += 1
        print(f"look {looks} after {time.monotonic() - began:.1f} s: {len(wrong)} of {mib} pieces wrong", flush=True)
        if plant and looks == 2:
            held[mib // 2][4711] ^= 1
        time.sleep(3)
    print(f"END: {looks} looks at {mib} MiB in {time.monotonic() - began:.0f} s, {len(wrong)} pieces wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2]), sys.argv[3:] == ["plant"]))
