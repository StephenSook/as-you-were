#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The two numbers of the planted fault that a text may name, from the files in module/. counted.py [<this folder>]

Written after the rows, on 29 December 2026. In each of these crashes two interrupts, 0x31 and 0x35, waited in the processor when Linux died.
Of a row in five crashes it asks for all of this: both counters say HELD, five panics and five times two waiting interrupts on the console, and
five times the first program's line that it ended 0x31. A row of the build without that is one crash, and it is lost when its page says so and
when neither caller was answered any more. The recordings of the callers are not here, so the counters are not asked again."""
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
COMMIT = "969a6ec051156c0d8bfe14d3482b19eb4f185a34"
BEFORE = "b7be05f6d0e3720483d610bb1b4a43db07d6a447"
WITH = ("969a6ec05-two", "969a6ec05-two-xapic", "969a6ec05-two-xapic-threads")
WITHOUT = tuple(f"b7be05f6d-two-{number}" for number in range(1, 6))


def main(folder):
    text = lambda row, name: (folder / "module" / row / name).read_text(encoding="utf-8")
    planted = lambda row: len(re.findall(r"two: 2 interrupts wait on processor \d+", text(row, "console.txt")))
    panics = lambda row: text(row, "console.txt").count("Kernel panic - not syncing: sysrq triggered crash")

    def fact(name, value, unit, n, commit=COMMIT):
        print("FACT " + json.dumps({"id": f"left-interrupt-{name}", "value": value, "unit": unit, "n": n, "worst": None, "commit": commit, "run": "python3 results/left-interrupt/counted.py"}))

    went_on = crashes = 0
    for row in WITH:
        crashed = len(re.findall(r"^ +\d+ +panic ", text(row, "rounds.txt"), re.M))
        ended = text(row, "console.txt").count("interrupts of the dead Linux were left in it and are ended now: 0x31 on processor 0")
        both = text(row, "second-count.txt").split()[-1] == "HELD" and [line.split(":")[1].strip() for line in text(row, "own-count.txt").splitlines()] == ["HELD", "HELD"]
        whole = both and crashed == planted(row) == panics(row) == ended == 5
        crashes, went_on = crashes + crashed, went_on + crashed * whole
        print(f"{row}: {crashed} crashes, two interrupts waited at {planted(row)}, the first program ended 0x31 after {ended}, both counters say {'HELD' if both else 'no'}")
    lost = 0
    for row in WITHOUT:
        gone = text(row, "stopped.txt").startswith("LOST in round 1 ") and text(row, "own-count.txt").count(": LOST after ") == 2 and planted(row) == panics(row) == 1
        lost += gone
        print(f"{row}: one crash, two interrupts waited, {'LOST' if gone else 'not lost'}")
    fact("planted-went-on", went_on, "crashes of a virtual server with two interrupts left waiting after which the machine and both connections went on", crashes)
    fact("planted-without-went-on", len(WITHOUT) - lost, "the same with the build b7be05f6d0e3, which does not end what is left", len(WITHOUT), BEFORE)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
