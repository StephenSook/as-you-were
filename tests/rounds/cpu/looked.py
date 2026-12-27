#!/usr/bin/env python3
"""What became of the registers of the machine of odd/odd.c while its server's own QEMU was given orders. Nothing crashes.

    looked.py <folder>    before.txt, then registers-1.txt and so on and interrupt-1.txt and so on: all that the machine and its
                          monitor had said before the first order, and some time after each one

The machine names each register that is not what it had been when it began to hold it. Exit code: 0 it named none, 1 it named
some, 2 the files do not show it."""
import re
import sys
from pathlib import Path

ORDERS = {"registers": "orders to say the registers", "interrupt": "interrupts from outside"}


def named(text):
    """The registers that the machine named, each with its turn, and the last turn that it speaks of."""
    turns = [int(turn) for turn in re.findall(r"^odd: turn=(\d+) ", text, re.M)]
    return re.findall(r"^odd: WRONG turn=(\d+) (\S+)", text, re.M), max(turns, default=0)


def look(folder):
    """A line for each kind of order, and how it ends."""
    last = (folder / "before.txt").read_text()
    wrong, turn = named(last)
    if not turn or wrong:
        return ["INCOMPLETE: before the first order the machine " + ("had changed registers" if wrong else "did not hold its registers")], 2
    lines, code = [], 0
    for order, words in ORDERS.items():
        files = sorted(folder.glob(order + "-*.txt"), key=lambda path: int(path.stem.rpartition("-")[2]))
        if not files:
            return [f"INCOMPLETE: there were no {words}"], 2
        names = {}
        for path in files:
            text = path.read_text()
            if not text.startswith(last):
                return [f"INCOMPLETE: {path.name} does not go on where the one before it ended"], 2
            wrong, now = named(text)
            fresh = wrong[len(named(last)[0]):]
            for name in dict.fromkeys(name for _, name in fresh):
                names[name] = names.get(name, 0) + 1
            last = text
        if now <= turn:
            return [f"INCOMPLETE: the machine did not go on after the {words}"], 2
        turn = now
        lines.append(f"{len(files)} {words}: " + (", ".join(f"{name} changed after {n}" for name, n in names.items()) or "no register changed"))
        code |= bool(names)
    return lines, code


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    said, how = look(Path(sys.argv[1]))
    print(*said, sep="\n")
    sys.exit(how)
