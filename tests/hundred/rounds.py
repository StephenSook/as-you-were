#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Counts each round of a folder again with count.py, which reads the raw files of a round alone.

  rounds.py <folder>

One line for each round-<n>: HELD, or what is not so. count.py counts trials without a crash too. Here a round is held only when its files
have a panic, no other silence is as long as one at a panic, and the machine looked at its memory. How many rounds there have to be stands in the
plan of the folder, before.md, which was public before the first one. The last line says how many there are, and ends with HELD when each of them is
held, else with LOST. Exit code: 0 all held, 1 not all, 2 a round of the plan is not here, no plan is here, or a round has a file that cannot be read."""
from pathlib import Path
import re
import subprocess
import sys

COUNT = Path(__file__).resolve().with_name("count.py")
# Where the plans of results/rented-10 to rented-13 say how many rounds they have.
PLAN = re.compile(r"^(?:# Plan of (\w+) (?:more )?(?:rounds|crashes)\b|\*\*The number is (\w+), fixed here,\*\*)", re.M)
WORDS = "one two three four five six seven eight nine ten".split()


def planned(folder):
    """How many rounds the folder's own plan has, or None."""
    plan = Path(folder) / "before.md"
    said = PLAN.search(plan.read_text(encoding="utf-8")) if plan.is_file() else None
    word = said and (said[1] or said[2])
    return word and (int(word) if word.isdecimal() else WORDS.index(word) + 1)


def whole(folder, names=None, file="."):
    """The folders of all rounds of the plan, and a line that says so. names: what the rounds are called, else round-1, round-2 and so on. file: what
    each has to have. When one is not here, when there is one more, or when no plan says how many there have to be, this ends the program with 2."""
    folder, many = Path(folder), planned(folder)
    if many is None:
        print(f"{folder}: no plan (before.md) says here how many rounds there have to be, so nothing is counted")
        sys.exit(2)
    names = names or [f"round-{number}" for number in range(1, many + 1)]
    gone = [name for name in names if not (folder / name / file).exists()]
    more = [path.name for path in folder.glob("round-*") if path.name not in names]
    if gone or more or len(names) != many:
        print(f"The plan has {many} rounds, and {len(names) - len(gone)} of the {len(names)} that are named are here. Nothing is counted." +
              (f" Not here: {', '.join(gone)}." if gone else "") + (f" Not in the plan: {', '.join(sorted(more))}." if more else ""))
        sys.exit(2)
    return [folder / name for name in names], f"The plan has {many} rounds, and all {len(names)} are here."


def last_word(done):
    """The last word that count.py said, when it ended with 0. What stands before another end is no word."""
    words = done.stdout.split()
    return words[-1] if done.returncode == 0 and words else f"no word, count.py ended with {done.returncode}"


def lacks(said):
    """What a round with crashes has to have, and count.py does not ask for."""
    found = []
    if not int(re.search(r"^The servers panicked (\d+) times", said, re.M)[1]):
        found.append("no panic in its files")
    elif any(map(int, re.findall(r" and (\d+) of them were over \d+ ms", said))):
        found.append("a long silence without a panic")
    if not int(re.search(r" looked at its memory (\d+) times", said)[1]):
        found.append("no look at the memory")
    return found


def main(folder):
    if not any(Path(folder).glob("round-*")):
        print(f"{folder}: no folder round-<n>")
        return 2
    rounds, plan = whole(folder)
    held = 0
    for path in rounds:
        done = subprocess.run([sys.executable, "-B", str(COUNT), str(path)], capture_output=True, text=True, encoding="utf-8")
        if done.returncode not in (0, 1):
            print(f"{path.name}: count.py ended with {done.returncode}: {(done.stderr or done.stdout).strip()}")
            return 2
        said = done.stdout.splitlines()
        panics = next(line for line in said if line.startswith("The servers panicked "))
        missing = lacks(done.stdout)
        held += done.returncode == 0 and not missing
        print(f"{path.name}: {'LOST: ' + ', '.join(missing) if missing else said[-1]}. {panics}")
    print(plan)
    print(f"{held} of {len(rounds)} rounds: {'HELD' if held == len(rounds) else 'LOST'}")
    return 0 if held == len(rounds) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
