#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The tables of results/three-disks/README.md, from the files of its rounds.  disks_page.py <run>..."""
import json
import sys

from disks_judge import DISKS, Run, down, one_crash, report, through

NAMES = dict(boot="first", data="second", more="third")
HEADS = ("Round", "Disk", "Lines before the crash", "Lines after it", "Confirmed lines on the disk", "A line in the middle, ms",
         "The line that was open, ms"), ("Round", "Judge", "No word of any writer, ms", "Silence of machine A, ms", "Silence of machine B, ms")


def table(heads, lines):
    return "\n".join("| " + " | ".join(line) + " |" for line in [heads, *lines]).replace("|\n", "|\n" + "|---" * len(heads) + "|\n", 1)


def rows(root, n):
    run = Run(root)
    said = report(root)
    one_crash(run)
    begin, end = down(run)
    longest = through(run)
    disks = []
    for disk in DISKS:
        mine = [w for w in run.writers() if w.disk == disk]
        took = sorted(took for w in mine for _, _, took in w.between(0, run.asked))
        before, after = (sum(len(w.between(*part)) for w in mine) for part in ((0, run.asked), (run.back, float("inf"))))
        files = run.saved(f"disk-{disk}.json")["files"]
        kept = sum(len(w.heard) for w in mine if files.get(f"lines-{disk}-{w.writer}") == w.wanted())
        disks.append([str(n), NAMES[disk], f"{before:,}", f"{after:,}", f"{kept:,} of {sum(len(w.heard) for w in mine):,}",
                      f"{took[len(took) // 2] / 1000:.1f}", f"{longest[disk]:,}"])
    silences = [json.loads(line)["silence_ms"] for line in (run.root / "rounds.jsonl").read_text().splitlines()][-2:]
    return disks, [str(n), said["verdict"], *(f"{one:,}" for one in (end - begin, *silences))]


def page(runs):
    both = [rows(root, n) for n, root in enumerate(runs, 1)]
    return table(HEADS[0], [row for disks, _ in both for row in disks]) + "\n\n" + table(HEADS[1], [row for _, row in both])


if __name__ == "__main__":
    print(page(sys.argv[1:]))
