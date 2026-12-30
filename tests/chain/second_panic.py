#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What became of a server whose second Linux panicked too, while `raise grow` was at work (second-panic.sh).

  second_panic.py <folder> enough|loaded"""
import gzip
from pathlib import Path
import re
import sys

PANIC = "Kernel panic - not syncing"
LINUX = "Linux version "
# What the build for this test writes right before it panics.
PLANTED = 'planted by a test: after the step '


def console(text):
    """The console from the first panic on, cut at each panic."""
    return text.split(PANIC)[1:]


def confirmed(folder):
    """How many lines came to each caller, and those of them that the machine's file does not have in its first start."""
    lines = gzip.open(folder / "numbers.txt.gz", "rt").read().splitlines()
    starts = [at for at, line in enumerate(lines) if line.startswith("start ")]
    first = lines[starts[0] + 1:starts[1] if len(starts) > 1 else None]
    has = {"asks": {int(one.split()[0]) for one in first if not one.startswith("say ")}, "listens": {int(one.split()[1]) for one in first if one.startswith("say ")}}
    came = {}
    for name in has:
        said = (folder / "second-count.txt").read_text()
        words = re.search(rf"^The connection that {name}: [\d,]+ lines, the last with the count (\d+)", said, re.M)
        came[name] = int(words[1])
    return len(starts), came, {name: sorted(set(range(1, came[name] + 1)) - has[name]) for name in has}


def judge(folder, step):
    """All that did not come as it had to."""
    wrong = []

    def ask(true, words):
        if not true:
            wrong.append(words)
    parts = console((folder / "console-A.txt").read_text(errors="replace"))
    ask(len(parts) == 2, f"the server panicked {len(parts)} times and not 2")
    between = parts[0] if parts else ""
    ask(f"{PLANTED}{step}" in between, f"no word of a panic planted after the step {step}")
    words = re.findall(r"planted: protected: (yes|no), loaded: (\d)", between)
    ask(words, "the second Linux did not say whether it is protected")
    ask(all(yes == "no" or (step == "loaded" and there == "1") for yes, there in words), "it called itself protected while raise grow was at work")
    loaded = {word for _, word in words}
    after = (folder / "linux-after.txt").read_text()
    starts, came, missing = confirmed(folder)
    for name, numbers in missing.items():
        ask(came[name] > 0 and not numbers, f"{len(numbers)} of {came[name]} lines that came to the connection that {name} are not in the machine's file")
    ended = (folder / "row-ended-with.txt").read_text().strip()
    count = (folder / "second-count.txt").read_text()
    of = {what: word for word, what in re.findall(r"^(HELD|LOST): (.+)$", count, re.M)}
    if step == "enough":
        ask(ended == "0", f"the row ended with {ended}")
        ask(loaded == {"0"}, "a next second Linux was loaded before the second panic")
        ask("raise.boot=" not in after, "the server did not restart as any computer does")
        ask(starts == 2, f"the machine started {starts} times and not twice")
        ask(list(of.values()) == ["LOST"] * 3, "not all three were lost: the machine and both connections")
    else:
        ask("1" in loaded, "no next second Linux was loaded before the second panic")
        ask("raise.boot=" in after, "the server restarted, although a second Linux was loaded")
        ask(starts == 1, f"the machine started {starts} times and not once")
        ask(of.get("the machine") == "HELD", "the machine did not go on")
        # The network's list of this start may not be there yet. Then the server says that it is not protected, and both can be lost.
        ask(len(of) == 3 and len(set(list(of.values())[1:])) == 1, "one connection was held and the other one was not")
    print(f"after {step}: {len(parts)} panics, {len(words)} words on the console between them, the machine started {starts} time(s), "
          f"{came['asks']:,} and {came['listens']:,} lines came to the callers, {sum(map(len, missing.values()))} of them are not in its file; "
          + ", ".join(f"{what} {word}" for what, word in of.items()))
    return wrong


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ("enough", "loaded"):
        sys.exit(__doc__)
    wrong = judge(Path(sys.argv[1]), sys.argv[2])
    print("\n".join(f"WRONG: {one}" for one in wrong) or "It came as it has to.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
