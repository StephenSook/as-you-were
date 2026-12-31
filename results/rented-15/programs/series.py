#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Which round of the five may begin now, or why none may. It is series.py of results/rented-13 with other numbers: five rounds, another last
moment for the first one, and a ledger of its own. It holds the rules of before.md on when the series begins, goes on and ends.

  series.py next             with code 0 the name of the round that may begin, with code 1 why none may. pair.sh begins no other one
  series.py begins <round>   asks the same once more, and writes the begin of this round into the ledger
  series.py ended <round>    writes the word of this round into the ledger
  series.py whole            ends with 0 when all five rounds are held, and with 1 and the reason when not

The ledger is rented-15-series.txt, in the folder above the one of this program. It has a line with the time for each begin and one for each word,
and nothing is ever taken out of it. The rounds are folders beside this program: round-<n>, and round-<n>-not-begun-<k> for a start that did not
begin and was moved aside. The ledger and the folders have to say the same, or no round begins."""
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
LEDGER = HERE.parent / "rented-15-series.txt"
ROUNDS, STARTS = 5, 3
FIRST = 1798747200  # 31 December 2026, 20:00 UTC. After that the series does not begin at all.
NUMBER = "([1-5])"


class Over(Exception):
    """Why no round may begin."""


def word_of(folder):
    path = folder / "word.txt"
    return path.read_text(encoding="utf-8", errors="replace").split(":")[0].strip() if path.exists() else ""


def seconds(stamp):
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def folders(here):
    """What the folders say: their names and their words."""
    found = {}
    for one in here.iterdir():
        if re.fullmatch(f"round-{NUMBER}(-not-begun-[1-{STARTS}])?", one.name):
            found[one.name] = word_of(one)
        elif re.fullmatch(f"round-{NUMBER}[.](panics|beacon|said)", one.name):
            continue  # pair.sh has them beside the folder while a round runs.
        elif one.name.startswith("round-") or (one.is_dir() and "round" in one.name.lower()):
            raise Over(f"{one.name} is no name of a round")
    return found


def read(ledger):
    """What the ledger says: how many rounds are held, how often the next one did not begin, and the folders that there have to be."""
    lines = ledger.read_text(encoding="utf-8").splitlines() if ledger.exists() else []
    held, not_begun, expected, begun, last = 0, 0, {}, None, 0
    for line in lines:
        match = re.fullmatch(f"(20[0-9TZ:-]+) (round-{NUMBER}) (?:(begins)|ended: (HELD|NOT BEGUN|NOT HELD|LOST))", line)
        if not match or bool(begun) == bool(match[4]) or (begun and match[2] != begun) or seconds(match[1]) < last:
            raise Over(f"no line of this ledger, or not in its order: {line[:80]!r}")
        if not last and seconds(match[1]) > FIRST:
            raise Over("the first round began too late")
        last, name = seconds(match[1]), match[2]
        if match[4]:
            if name != f"round-{held + 1}":
                raise Over(f"{name} stands in the ledger in the place of round-{held + 1}")
            begun = name
            continue
        begun = None
        if match[5] == "HELD":
            held, not_begun, expected[name] = held + 1, 0, "HELD"
        elif match[5] == "NOT BEGUN":
            not_begun += 1
            expected[f"{name}-not-begun-{not_begun}"] = "NOT BEGUN"
        else:
            raise Over(f"the series is over: {name} is {match[5]}")
        if not_begun == STARTS:
            raise Over(f"the series is over: {name} did not begin {STARTS} times")
    if begun:
        raise Over(f"{begun} has begun, and its word is missing")
    return held, expected


def agreed(here, ledger):
    """How many rounds are held and whether one has begun, when the folders and the ledger say the same."""
    found = folders(here)
    held, expected = read(ledger)
    if found != expected:
        other = sorted(name for name in found.keys() | expected.keys() if found.get(name) != expected.get(name))
        raise Over(f"the ledger and the folders do not say the same: {', '.join(other)[:200]}")
    return held, bool(expected)


def may(here, ledger, now, last_begin):
    """The name of the round that may begin, and nothing, or nothing and why none may."""
    try:
        held, begun = agreed(here, ledger)
    except Over as why:
        return None, str(why)
    if held == ROUNDS:
        return None, f"the series is over: {ROUNDS} rounds are held"
    if now > last_begin:
        return None, "it is too late: no round begins any more"
    if not begun and now > FIRST:
        return None, "it is too late: the series does not begin any more"
    return f"round-{held + 1}", None


def not_whole(here=HERE, ledger=LEDGER):
    """Why the series was not held to its end, or nothing when all its rounds are held."""
    try:
        held, _ = agreed(here, ledger)
    except Over as why:
        return str(why)
    return None if held == ROUNDS else f"{held} of {ROUNDS} rounds are held"


def write(file, now, what):
    file.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now))} {what}\n")
    file.flush()
    os.fsync(file.fileno())


def main(what, name=None):
    if what == "whole":
        why = not_whole()
        print(why or f"all {ROUNDS} rounds are held")
        return bool(why)
    last_begin = json.loads((HERE / "server.json").read_text(encoding="utf-8"))["last_begin"]
    if what == "next":
        name, why = may(HERE, LEDGER, time.time(), last_begin)
        print(name or why)
        return not name
    # From the look at the ledger until its new line is on the disk nobody else writes in it, and one time is asked for both.
    with LEDGER.open("a", encoding="utf-8") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        now = time.time()
        if what == "begins":
            next_one, why = may(HERE, LEDGER, now, last_begin)
            if next_one != name:
                print(next_one or why)
                return 1
            write(file, now, f"{name} begins")
            return 0
        lines, word = LEDGER.read_text(encoding="utf-8").splitlines(), word_of(HERE / name)
        if not lines or not lines[-1].endswith(f" {name} begins") or word not in ("HELD", "NOT BEGUN", "NOT HELD", "LOST"):
            print(f"{name} has not begun in the ledger, or it has no word: {word!r}")
            return 1
        write(file, now, f"{name} ended: {word}")
        return 0


if __name__ == "__main__":
    if sys.argv[1:] not in (["next"], ["whole"]) and not (len(sys.argv) == 3 and sys.argv[1] in ("begins", "ended")):
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
