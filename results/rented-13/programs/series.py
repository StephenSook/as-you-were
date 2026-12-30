#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Which round of the 50 may begin now, or why none may. It holds the rules of before.md on when the series begins, goes on and ends.

  series.py <the folder with the rounds>

A round's folder is round-<n>. One that did not begin was moved to round-<n>-not-begun-<k> before the next start. Each has the word of pair.sh
in word.txt. The answer is one line. With code 0 it is the name of the folder of the round that may begin, and pair.sh begins no other one.
With code 1 it says why none may."""
import json
from pathlib import Path
import re
import sys
import time

ROUNDS, STARTS = 50, 3
FIRST = 1798720200  # 31 December 2026, 12:30 UTC. After that the series does not begin at all.


def word(folder):
    path = folder / "word.txt"
    return path.read_text(encoding="utf-8", errors="replace").split(":")[0].strip() if path.exists() else ""


def may(folder, now, last_begin):
    """The name of the round that may begin, and nothing, or nothing and why none may."""
    held, not_begun = {}, {}
    for one in folder.iterdir():
        if match := re.fullmatch(r"round-(\d+)", one.name):
            held[int(match[1])] = word(one)
        elif match := re.fullmatch(r"round-(\d+)-not-begun-(\d+)", one.name):
            if word(one) != "NOT BEGUN":
                return None, f"{one.name} has another word: {word(one) or 'none'}"
            not_begun.setdefault(int(match[1]), set()).add(int(match[2]))
    for number in sorted(held):
        if held[number] != "HELD":
            return None, f"the series is over: round {number} is {held[number] or 'without a word'}"
    number = len(held) + 1
    if sorted(held) != list(range(1, number)) or any(n > number or starts != set(range(1, len(starts) + 1)) for n, starts in not_begun.items()):
        return None, "the rounds that are here do not follow one after the other"
    if number > ROUNDS:
        return None, f"the series is over: {ROUNDS} rounds are held"
    if len(not_begun.get(number, ())) >= STARTS:
        return None, f"the series is over: round {number} did not begin {STARTS} times"
    if now > last_begin:
        return None, "it is too late: no round begins any more"
    if not held and not not_begun and now > FIRST:
        return None, "it is too late: the series does not begin any more"
    return f"round-{number}", None


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    name, why = may(Path(sys.argv[1]), time.time(), json.loads((Path(__file__).resolve().parent / "server.json").read_text(encoding="utf-8"))["last_begin"])
    print(name or why)
    sys.exit(not name)
