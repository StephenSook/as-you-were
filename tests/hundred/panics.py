#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""When which server panicked, for count.py. It looks at the files of their consoles and at nothing else, and runs beside the loop
without knowing of it.

  panics.py <new file> <name>=<file of a console>...

It looks at each file fifty times a second, from its end at the start of this program on, until it is ended or
what started it has ended. For each panic it writes
one line: <the last look that did not show it> <the look that did> <name>, both by the raw clock of this computer in ns. When the new
file is there, it has begun."""
import os
from pathlib import Path
import sys
import time

WORDS, NOT = b"Kernel panic - not syncing", b"end Kernel panic"  # A panic says both, and only the first is the moment.


def now():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def main(out, consoles):
    parent = os.getppid()
    open_ones = [[name, open(path, "rb"), b"", now()] for name, path in consoles]
    for one in open_ones:
        one[1].seek(0, 2)
    with open(out, "x", buffering=1) as file:
        while os.getppid() == parent:
            for one in open_ones:
                name, console, rest, before = one
                look = now()
                *whole, one[2] = (rest + console.read()).replace(b"\0", b"").split(b"\n")
                one[3] = look
                for line in whole:
                    if WORDS in line and NOT not in line:
                        file.write(f"{before} {now()} {name}\n")
            time.sleep(0.02)


if __name__ == "__main__":
    if len(sys.argv) < 3 or not all("=" in word for word in sys.argv[2:]):
        sys.exit(__doc__)
    main(Path(sys.argv[1]), [word.split("=", 1) for word in sys.argv[2:]])
