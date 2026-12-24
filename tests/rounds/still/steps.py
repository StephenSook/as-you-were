#!/usr/bin/env python3
"""Whether each crash in the middle of `raise grow` ended as it has to. Usage: steps.py <steps.txt of a run>"""

import re
import sys
from pathlib import Path

LINE = re.compile(r"(\S+): planted (\d+), said before: (yes|no|), then: (back|restarted), has to be: (back|restarted)")


def wrong(line):
    """Why this one is not right, or None."""
    found = LINE.fullmatch(line)
    if not found:
        return "cannot be read"
    _, planted, said, after, ends = found.groups()
    if planted != "1":
        return "not one planted crash"
    if not said:
        return "nobody knows what it said before"
    if after == "restarted" and said == "yes":
        return "it said that it was protected, and it was not"
    return None if after == ends else "it ended in another way"


def main():
    lines = Path(sys.argv[1]).read_text().splitlines()
    bad = 0
    for line in lines:
        why = wrong(line)
        bad += why is not None
        print(f"{line}: {'as it has to be' if why is None else f'WRONG, {why}'}")
    print(f"{len(lines) - bad} as it has to be, {bad} wrong")
    sys.exit(bad > 0 or not lines)


if __name__ == "__main__":
    main()
