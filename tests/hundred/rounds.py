#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Counts each round of a folder again with count.py, which reads the raw files of a round alone.

  rounds.py <folder>

One line for each round-<n>: HELD, or what is not so. The last line says how many there are, and ends with HELD when each of them is
held, else with LOST. Exit code: 0 all held, 1 not all, 2 the folder has no such round, or a round has a file that cannot be read."""
from pathlib import Path
import subprocess
import sys

COUNT = Path(__file__).resolve().with_name("count.py")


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
        held += done.returncode == 0
        print(f"{path.name}: {said[-1]}. {panics}")
    print(f"{held} of {len(rounds)} rounds: {'HELD' if held == len(rounds) else 'LOST'}")
    return 0 if held == len(rounds) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
