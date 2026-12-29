#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Counts each round of a folder again with count.py, which reads the raw files of a round alone.

  rounds.py <folder>

One line for each round-<n>: HELD, or what is not so. count.py counts trials without a crash too. Here a round is held only when its files
have a panic, no other silence is as long as one at a panic, and the machine looked at its memory. The last line says how many there are, and ends with HELD when each of them is
held, else with LOST. Exit code: 0 all held, 1 not all, 2 the folder has no such round, or a round has a file that cannot be read."""
from pathlib import Path
import re
import subprocess
import sys

COUNT = Path(__file__).resolve().with_name("count.py")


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
    rounds = sorted(Path(folder).glob("round-*"), key=lambda path: int(path.name.split("-")[1]))
    if not rounds:
        print(f"{folder}: no folder round-<n>")
        return 2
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
    print(f"{held} of {len(rounds)} rounds: {'HELD' if held == len(rounds) else 'LOST'}")
    return 0 if held == len(rounds) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
