#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Counts the rounds of this folder by the rule of before.md, out of the files that the judges and the others left.
count.py [<folder>]   prints one line for each round and the numbers after 50 and after 100. It ends with 0 when each
round that was ordered has its files and the word that the script wrote on the day is the word that these files give."""
import json
import math
import re
import statistics
import sys
from pathlib import Path

PLACES = (50, 100)
LATE = "answer_read_late"
STILL, SAID = 1.5, 0.5  # seconds: how long the recorder of the console stood still, and when that began at the latest


def text(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def least(good, of):
    """The lower end of the two-sided Clopper-Pearson interval, 95 of 100, for good out of of."""
    if not good:
        return 0.0
    low, high = 0.0, 1.0
    for _ in range(60):
        half = (low + high) / 2
        beyond = sum(math.comb(of, k) * half**k * (1 - half) ** (of - k) for k in range(good, of + 1))
        low, high = (half, high) if beyond < 0.025 else (low, half)
    return low


def judged(folder):
    """The row of the panic and whether the three cases are PASS, FAIL and PASS as they have to be."""
    rows = [json.loads(line) for line in text(folder / "judged/rounds.jsonl").splitlines() if line.strip()]
    cases = {row["case"]: row for row in rows}
    right = len(rows) == 3 and {c: r["verdict"] for c, r in cases.items()} == {"live": "PASS", "panic": "PASS", "restart": "FAIL"}
    return cases.get("panic", {}), right


def stood_still(folder):
    """Did the program on server-b that records the console write no time while the line of the panic had to come? In
    p-1 and p-2 the times are those of the small questions of a third computer. All of them are of server-b's clock."""
    try:
        order = float(text(folder / "hold.txt").splitlines()[-1])
        came = sorted(float(line.split()[4]) for line in text(folder / "line-gaps.txt").splitlines())
    except (IndexError, ValueError):
        return False
    before = [t for t in came if t <= order + SAID]
    after = [t for t in came if t > order + SAID]
    return bool(before) and (not after or after[0] - before[-1] > STILL and after[0] > order + STILL)


def only_late(folder):
    """Both judges say INCOMPLETE for the panic, only because its line came too late, and judge.py found nothing else."""
    rows = {r["case"]: r for r in map(json.loads, filter(str.strip, text(folder / "judged/rounds.jsonl").splitlines()))}
    said = {c: r["verdict"] for c, r in rows.items()}
    others = r"with all checks, \d+: INCOMPLETE answer_read_late\nwithout the moment of the line, \d+: PASS crash_survived"
    return (said == {"live": "PASS", "panic": "INCOMPLETE", "restart": "FAIL"} and rows["panic"]["reasons"] == [LATE]
            and bool(re.fullmatch(others, text(folder / "others.txt").strip())) and stood_still(folder))


def word(folder, load, long):
    """(went on, the word, why not whole). Went on: both judges say PASS for the panic. None: there is no verdict."""
    panic, right = judged(folder)
    late = not right and only_late(folder)
    bad = [] if right or late else ["the judges"]
    if '"clocks": "fit"' not in text(folder / "clocks.txt") or re.search("INCOMPLETE|INVALID", text(folder / "clocks.txt")):
        bad.append("the clocks")
    if text(folder / "caller-errors.txt").strip() != "the caller's error file was empty":
        bad.append("the caller")
    if ": the word is of this round and of " not in text(folder / "mine.txt"):
        bad.append("not the word of this round")
    if [line.split(":")[0] for line in text(folder / "deaf.txt").splitlines()] != ["WHOLE", "the same start of the machine before and after"]:
        bad.append("the second machine")
    if long != "0" and not text(folder / "old.txt").startswith("WENT ON"):
        bad.append("the old connection")
    said = text(folder / "load.txt").strip()
    missed = load == "eight" and re.fullmatch(r"WRONG [1-6] of 6 machines missed something; .+", said)
    fine = {"idle": said == "none", "eight": said == "RIGHT none of 6 machines missed anything"}.get(load, said.startswith("RIGHT ") and "\n" not in said)
    if not fine and not missed:
        bad.append("the load")
    if panic.get("verdict") == "PASS" and panic.get("silence_ms") is None:
        bad.append("no silence")
    if late and missed:
        bad.append("the judges")
    name = "not whole" if bad else "no verdict" if late else "went on, and a trap was missed" if missed else "whole"
    return None if name == "no verdict" else panic.get("verdict") == "PASS", name, bad, panic.get("silence_ms")


NOT = "not played"
KINDS = ("whole", "went on, and a trap was missed", "no verdict", "not whole")
WORDS = ("WHOLE", "WENT ON, BUT A TRAP WAS MISSED", "NO VERDICT, ", "NOT WHOLE")


def share(went, of):
    return f"{went} of {of} went on, at least {math.floor(least(went, of) * 1000) / 10} of 100"


def main(folder):
    rows, wrong = [], []
    for line in text(folder / "order.txt").splitlines():
        name, _, load, wait, hold, long = line.split()
        if not (folder / name / "begun.txt").is_file():
            rows.append((name, load, None, NOT, [], None))
            continue
        went, kind, bad, silent = word(folder / name, load, long)
        day = text(folder / name / "word.txt")
        if not day.startswith(WORDS[KINDS.index(kind)]):
            wrong.append(f"{name}: on the day the word was {day[:60]!r}, and these files say {kind}")
        rows.append((name, load, went, kind, bad, silent))
        print(f"{name} {load}: {kind}{', silent for ' + str(silent) + ' ms' if silent is not None else ''}{'; ' + ', '.join(bad) if bad else ''}")
    played = [row for row in rows if row[3] != NOT]
    after = [row[0] for row in rows[len(played):] if row[3] != NOT]
    if after:
        wrong.append(f"a round was left out before {after[0]}")
    for place in [p for p in PLACES if p <= len(played)] or [len(played)]:
        part = played[:place]
        if not part:
            print("no round was played")
            break
        went = sum(bool(row[2]) for row in part)
        kinds = {k: sum(row[3] == k for row in part) for k in KINDS}
        judged_ones = place - kinds["no verdict"]
        silent = sorted(row[5] for row in part if row[2] and row[5] is not None)
        print(f"after {place}: {share(went, judged_ones)}; " + ", ".join(f"{n} {k}" for k, n in kinds.items()))
        if judged_ones != place:
            print(f"  with each round without a verdict counted as lost: {share(went, place)}")
        if silent:
            print(f"  silent for {silent[0]} to {silent[-1]} ms, half of them for {statistics.median(silent):g} ms or less")
        for load in ("idle", "net", "disk", "eight"):
            of = [row for row in part if row[1] == load]
            print(f"  {load}: {sum(bool(row[2]) for row in of)} of {sum(row[2] is not None for row in of)} went on")
    if len(played) not in PLACES:
        print(f"{len(played)} of {len(rows)} rounds were played")
    for line in wrong:
        print("WRONG", line)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent))
