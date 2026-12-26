#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The tables of results/three-disks/README.md, from the files of its rounds.

    disks_page.py <run>...          the tables
    disks_page.py facts <run>...    facts.txt, which tests/facts.py reads. There are none when a round did not pass.
"""
import json
from pathlib import Path
import re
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


def facts(runs):
    """How many rounds passed, how many confirmed lines are on their disk, and the longest open line of each round."""
    if not all(report(root)["verdict"] == "PASS" for root in runs):
        sys.exit("a round did not pass")
    build = re.search(r"^THE BUILD\n  ([0-9a-f]{40}),", (Path(runs[0]).parent / "orders.txt").read_text(), re.M)[1]
    disks = [line for n, root in enumerate(runs, 1) for line in rows(root, n)[0]]
    kept, heard = (sum(int(line[4].split(" of ")[at].replace(",", "")) for line in disks) for at in (0, 1))
    open_ms = [int(line[6].replace(",", "")) for line in disks]

    def fact(name, value, unit, n, worst=None):
        one = {"id": f"three-disks-{name}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": build, "run": "three-disks"}
        return f"FACT {json.dumps(one)}\n"
    return (fact("went-on", len(runs), "rounds", len(runs)) + fact("lines-kept", kept, "lines", heard)
            + fact("open-line-s", sorted(open_ms)[len(open_ms) // 2] / 1000, "seconds", len(open_ms), max(open_ms) / 1000))


if __name__ == "__main__":
    print(facts(sys.argv[2:]) if sys.argv[1:2] == ["facts"] else page(sys.argv[1:]) + "\n", end="")
