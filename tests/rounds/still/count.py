#!/usr/bin/env python3
"""Counts what the raw output of rounds of still.sh shows. Usage: count.py <folder of a round>..."""

import json
import re
import sys
from pathlib import Path

LOOK = re.compile(
    r"look: (\d+) of (\d+) pages changed, first (\S+); own marked pages whole (\d+); a deaf processor counted (\d+)"
)
MARKS = re.compile(r"look: marked pages whole: kept (\d+), of the dead Linux (\d+)")


def judge(folder):
    """Gives (complete, right, what was seen)."""
    meta = json.loads((folder / "round.json").read_text())
    console = (folder / "console.txt").read_text(errors="replace")
    wakes = [json.loads(line) for line in (folder / "wake.jsonl").read_text().splitlines()]
    kind, deaf = meta["kind"], meta["deaf"]
    panics = console.count("Kernel panic - not syncing")
    planted = console.count("Kernel panic - not syncing: planted by a test")
    if planted != 1:
        return False, False, f"{planted} planted panics on the console"
    if len(wakes) != 1:
        return False, False, f"{len(wakes)} records of a second Linux in /keep"
    wake = wakes[0]
    machines = console.count("look: the machines would go on now")
    looks, marks = LOOK.findall(console), MARKS.findall(console)
    seen = f"panics {panics}, went on {wake['went_on']}, stand-ins for machines {machines}"
    if wake["reasons"]:
        seen += f", reasons: {'; '.join(wake['reasons'])}"
    if looks:
        seen += f", pages written by others {looks[0][0]} of {looks[0][1]}, deaf one counted {looks[0][4]}"
    if marks:
        seen += f", marks kept {marks[0][0]}, dead {marks[0][1]}, own {looks[0][3] if looks else '?'}"
    if wake["after_ms"] is not None:
        seen += f", checked {wake['after_ms']} ms after the stop"
    if wake["went_on"] and (len(looks) != 1 or len(marks) != 1):
        return False, False, seen + ", and the look did not end"

    silent = [f"processor {deaf} (APIC {deaf}) did not answer the stop"]
    refused = not wake["went_on"] and machines == 0
    whole = wake["went_on"] and machines == 1 and not wake["reasons"] and wake["processors"] == meta["processors"]
    others = deaf_one = 0
    if looks:
        others, deaf_one = int(looks[0][0]), int(looks[0][4])
        whole = whole and others == 0 and deaf_one == 0 and looks[0][3] == "1000" and marks[0][0] == "1000"
    right = {
        "whole": lambda: whole,
        "less": lambda: whole and wake["processors"] == 3,
        "deaf": lambda: refused and wake["reasons"] == silent,
        "late": lambda: whole or (refused and wake["reasons"] == silent),
        "stranger": lambda: refused
        and len(wake["reasons"]) == 1
        and "(1234:11e8) may write into memory and is not on the list" in wake["reasons"][0],
        # The two that have to go wrong.
        "CONTROL-deaf": lambda: wake["went_on"] and wake["reasons"] == silent and others > 0 and deaf_one > 0,
        "CONTROL-cards": lambda: wake["went_on"] and not wake["reasons"] and others > 0 and deaf_one == 0,
    }[kind]()
    return True, right and panics == 1, seen


def main():
    kinds, code = {}, 0
    for folder in map(Path, sys.argv[1:]):
        try:
            complete, right, seen = judge(folder)
        except (OSError, ValueError, KeyError, IndexError) as error:
            complete, right, seen = False, False, f"cannot be read: {error!r}"
        word = "as it has to be" if right else "WRONG" if complete else "INCOMPLETE"
        print(f"{folder.name}: {word}: {seen}")
        count = kinds.setdefault(folder.name.rsplit("-", 1)[0], [0, 0, 0])
        count[0 if right else 1 if complete else 2] += 1
        code = max(code, 0 if right else 1 if complete else 2)
    if len(sys.argv) > 2:
        for kind, (right, wrong, incomplete) in sorted(kinds.items()):
            print(f"TOTAL {kind}: {right} as it has to be, {wrong} wrong, {incomplete} not complete")
    if not kinds:
        print("no rounds")
        code = 2
    sys.exit(code)


main()
