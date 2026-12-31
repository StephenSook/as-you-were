#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The numbers of this page that another text may name, one FACT line for each, out of the three rows.jsonl.xz and the runs of pgbench.
python3 results/rented-14/facts.py

Written after the measurements, on 30 December 2026. The rule that makes each ratio, its bounds and its word is number.py of results/rented-cost-1, which
was public before the first of them. That of pgbench is the one of results/rented-13: the middle run, and whether each of theirs is above all of mine."""
import json
import lzma
import math
from pathlib import Path
from statistics import median
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "rented-cost-1"))
sys.dont_write_bytecode = True
import number as rule  # noqa: E402

BUILD = "969a6ec051156c0d8bfe14d3482b19eb4f185a34"
RUNS = 3  # of pgbench, for each start of the server and each number of clients: before.md, "One client and then 8, three times in turn"
STARTS = {"before": "c-ours-1", "makers": "c-makers", "after": "c-ours-2"}
WORDS = {"write": "one write of 4096 bytes, synced", "exit": "one time out of the machine and in again (cpuid)", "answer": "one question and its answer",
         "start": "one start of a small program", "start-again": "the same start again, later in the turn", "loop": "counting on one processor, one count"}


def fact(name, value, unit, n, worst=None):
    print("FACT " + json.dumps(dict(id=f"rented-14-{name}", value=value, unit=unit, n=n, worst=worst, commit=BUILD, run="python3 results/rented-14/facts.py")))


def whole():
    """The runs of pgbench of each start. Ends the program with 2 when one of them has not the three of each number of clients that the plan has."""
    runs = {name: [json.loads(line) for line in (HERE / "pgbench" / folder / "runs.jsonl").read_text(encoding="utf-8").splitlines()] for name, folder in STARTS.items()}
    short = [f"{STARTS[name]} has {those} with {clients}" for clients in (1, 8) for name in STARTS
             if (those := sorted(run["run"] for run in runs[name] if run["clients"] == clients)) != list(range(1, RUNS + 1))]
    if short:
        print(f"The plan has the runs 1 to {RUNS} of pgbench for each start and each number of clients, and {', '.join(short)}. Nothing is counted.")
        sys.exit(2)
    return runs


def main():
    runs = whole()
    rows = {name: lzma.decompress((HERE / folder / "rows.jsonl.xz").read_bytes()) for name, folder in STARTS.items()}
    values = {}
    with tempfile.TemporaryDirectory() as folder:
        for name, text in rows.items():
            path = Path(folder) / f"{name}.jsonl"
            path.write_bytes(text)
            values[name] = rule.read(path)
    for thing, what in WORDS.items():
        groups = [values[name][thing] for name in STARTS]
        make = lambda before, makers, after: math.sqrt(rule.group(before) * rule.group(after)) / rule.group(makers)
        number, (low, high) = make(*groups), rule.bounds(make, groups)
        said = rule.word(number, low, high, rule.group(groups[0]) / rule.group(groups[2]))
        fact(f"{thing}-ratio", round(number, 3), f"times as long as with virtax alone, {what}, worst: the upper bound ({said})", len(STARTS), round(high, 3))

    single = {(name, thing): [] for name in STARTS for thing in ("write", "exit")}
    for name, text in rows.items():
        for row in map(json.loads, text.splitlines()):
            if (name, row["what"]) in single:
                single[name, row["what"]] += [took / 1e3 / (rule.PIECE if row["what"] == "exit" else 1) for took in row["said"]]
    for name in STARTS:
        fact(f"write-{name}-us", round(median(single[name, "write"])), "microseconds for a synced write of 4096 bytes, the middle one", len(single[name, "write"]))
        fact(f"exit-{name}-us", round(median(single[name, "exit"]), 2), "microseconds out of the machine and in again (cpuid), the middle one", len(single[name, "exit"]))
    mine, theirs = single["before", "write"] + single["after", "write"], single["makers", "write"]
    fact("write-over-1-ms", sum(one > 1000 for one in mine), "of my synced writes that took longer than 1 ms", len(mine))
    fact("write-makers-over-1-ms", sum(one > 1000 for one in theirs), "of the synced writes with virtax alone that took longer than 1 ms", len(theirs))
    fact("write-longest-ms", round(max(mine) / 1e3), "milliseconds for my longest synced write", len(mine))

    for clients in (1, 8):
        before, makers, after = ([run["tps"] for run in runs[name] if run["clients"] == clients] for name in STARTS)
        fact(f"pgbench-{clients}-ratio", round(median(makers) / median(before + after), 3), f"times the transactions a second of pgbench with {clients} clients that the makers' virtax does, against mine", len(before + makers + after))
        fact(f"pgbench-{clients}-makers", round(median(makers)), f"transactions a second with {clients} clients and the makers' virtax, the middle run, worst: the slowest", len(makers), round(min(makers)))
        fact(f"pgbench-{clients}-mine", round(median(before + after)), f"transactions a second with {clients} clients and my build, the middle of both starts, worst: the slowest", len(before + after), round(min(before + after)))
        fact(f"pgbench-{clients}-apart", sum(run > max(before + after) for run in makers), f"runs with {clients} clients and the makers' virtax that were faster than each of my six", len(makers))


if __name__ == "__main__":
    main()
