#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Whether virtax's tests came to the same end with crashes of the server under them as without one. It reads files, and asks no server.

  judge.py <folder of the run without a crash> <folder of the run with crashes> --tests <list> --crashes <n>
  judge.py list <folder of a run>        the tests of that run and their ends, a line each: <package> <kind> <program> <test> <end>

What it reads in each folder (.xz and .gz too): run.txt, what the machine wrote on its own disk; viewed.txt, the same lines as they came over
one connection, with the clock of the computer outside; panics.txt, when the server panicked, by the same clock.

SAME means all of this:
  - each run has one start of the machine and of inside.py, and one end
  - each test program of the list began once and was over once, and none did beside them
  - each test of the list passed in both runs, and none ran beside them; the tests that a program names are as many as its own last line says.
    A few tests start their program once more for one test, and that says its own lines in between. Then the longest count is the program's
  - what came over the connection is what the machine wrote, line for line
  - the run without a crash had no panic, and the other one as many as were asked for
  - each panic came while the tests ran, after the first program began and before the last one was over, and a test came to its end after the last panic
Exit code: 0 the same, 1 not the same, 2 a file is missing or cannot be read."""
import argparse
from collections import Counter
import gzip
import lzma
from pathlib import Path
import re
import sys

START = re.compile(r"== start ([0-9a-f-]{36}) ([0-9a-f]{16}) \d+")
RUN, OVER = re.compile(r"== run (\S+) (\S+) (\S+)"), re.compile(r"== over (\S+) (\S+) (\S+) exit (-?\d+) after ([\d.]+) s")
# Rust's test program writes a test's name and then its end, and what a test logs can come in between. Then the end begins a line of its own.
TEST = re.compile(r"\btest (\S+)(?: - should panic)? \.\.\. (ok|FAILED|ignored)\b")
NAMED, LATE = re.compile(r"^test (\S+)(?: - should panic)? \.\.\. "), re.compile(r"^(ok|FAILED|ignored)\b")
SUM = re.compile(r"test result: (ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored; \d+ measured; (\d+) filtered out")
MOST = 12


def read(folder, name):
    for end, opens in (("", open), (".xz", lzma.open), (".gz", gzip.open)):
        if (path := folder / (name + end)).exists():
            with opens(path, "rb") as file:
                return file.read().decode(errors="replace")
    raise FileNotFoundError(folder / name)


class Run:
    """One run, from the lines that came over the connection. Each has two numbers before it: the clock outside and the machine's own."""

    def __init__(self, folder):
        self.wrong, self.starts, self.ends, self.programs, self.tests = [], [], [], {}, {}
        self.ended = []  # (clock outside, test, its end) of each test that ran, in their order
        self.panics = [int(row.split()[1]) for row in read(folder, "panics.txt").splitlines()]
        # Not splitlines(): what a test says can hold other signs that Python takes for the end of a line.
        viewed, wrote = (read(folder, name).removesuffix("\n").split("\n") for name in ("viewed.txt", "run.txt"))
        its = named = None
        for row in viewed:
            clock, _, line = row.split(" ", 2) if row.count(" ") > 1 else (*row.split(" "), "")
            clock = int(clock)
            if line.startswith("== "):
                if found := START.fullmatch(line):
                    self.starts.append(found.groups())
                elif found := RUN.fullmatch(line):
                    its = found.groups()
                    self.programs.setdefault(its, []).append(dict(began=clock, over=None, code=None, sums=[]))
                elif found := OVER.fullmatch(line):
                    if found.groups()[:3] != its:
                        self.wrong.append(f"{' '.join(found.groups()[:3])} was over and had not begun")
                    else:
                        self.programs[its][-1].update(over=clock, code=int(found[4]))
                    its = None
                elif line.startswith("== end "):
                    self.ends.append(line)
                else:
                    self.wrong.append(f"a line that nobody knows: {line[:80]}")
                continue
            found = TEST.findall(line)
            if not found and named and (late := LATE.match(line)):
                found = [(named, late[1])]
            if found:
                named = None
            elif late := NAMED.match(line):
                named = late[1]
            for name, end in found:
                self.tests.setdefault((*(its or ("?",) * 3), name), []).append(end)
                if end != "ignored":
                    self.ended.append((clock, (*(its or ("?",) * 3), name), end))
            if found := SUM.search(line):
                self.programs[its][-1]["sums"].append(tuple(map(int, found.groups()[1:4])))
        if [row.split(" ", 1)[1] for row in viewed] != wrote:
            self.wrong.append(f"what came over the connection ({len(viewed)} lines) is not what the machine wrote ({len(wrote)} lines)")
        if len(self.starts) != 1:
            self.wrong.append(f"{len(self.starts)} starts of the machine or of its program, not one")
        if len(self.ends) != 1:
            self.wrong.append(f"{len(self.ends)} ends of the run, not one")
        for its, runs in self.programs.items():
            name = " ".join(its)
            if len(runs) != 1:
                self.wrong.append(f"{name} began {len(runs)} times")
            for one in runs:
                if one["over"] is None:
                    self.wrong.append(f"{name} was not over")
                elif not one["sums"]:
                    self.wrong.append(f"{name} has no last line")
                else:
                    ends, most = Counter(self.end(key) for key in self.tests if key[:3] == its), max(one["sums"], key=sum)
                    if (ends["ok"], ends["FAILED"], ends["ignored"]) != most:
                        self.wrong.append(f"{name} counts {most} as ok, failed and ignored, and its lines have {ends['ok'], ends['FAILED'], ends['ignored']}")
                    if len(one["sums"]) == 1:
                        self.wrong += [f"{' '.join(key)} came to an end {len(found)} times" for key, found in self.tests.items() if key[:3] == its and len(found) != 1]

    def end(self, key):
        """How a test ended. One that ended more than once has the worst of these ends, and one that virtax ignores stays ignored."""
        return next(end for end in ("FAILED", "ignored", "ok") if end in self.tests[key])

    def passed(self):
        return {key for key in self.tests if self.end(key) == "ok"}


def compared(plain, crashed, tests, crashes):
    """What is not as it has to be, and a line for each panic."""
    wrong = [f"without a crash: {text}" for text in plain.wrong] + [f"with crashes: {text}" for text in crashed.wrong]
    for name, its in ("without a crash", plain), ("with crashes", crashed):
        ran = {key for key in its.tests if its.end(key) != "ignored"}
        wrong += [f"{name}: {' '.join(key)}: {' '.join(its.tests.get(key, ['did not run']))}" for key in sorted(tests - its.passed())]
        wrong += [f"{name}: {' '.join(key)} is not in the list" for key in sorted(ran - tests)]
        wrong += [f"{name}: {' '.join(its_name)} ended with {one['code']}" for its_name, runs in its.programs.items() for one in runs if one["code"] not in (0, None)]
    if list(plain.programs) != list(crashed.programs):
        wrong.append("the two runs did not start the same programs in the same order")
    if plain.panics:
        wrong.append(f"the run without a crash had {len(plain.panics)}")
    if len(crashed.panics) != crashes:
        wrong.append(f"{len(crashed.panics)} panics, not {crashes}")
    began = min((one["began"] for runs in crashed.programs.values() for one in runs), default=0)
    over = max((one["over"] or 0 for runs in crashed.programs.values() for one in runs), default=0)
    rows = []
    for number, panic in enumerate(crashed.panics, 1):
        its = next((name for name, runs in crashed.programs.items() for one in runs if one["began"] < panic and (one["over"] or 0) > panic), None)
        before = sum(at < panic for at, _, _ in crashed.ended)
        after = sum(at > panic and key[:3] == its for at, key, _ in crashed.ended) if its else 0
        if not began < panic < over:
            wrong.append(f"panic {number} did not come while the tests ran")
        rows.append(f"panic {number}: {before:,} tests had come to their end. It met {' '.join(its) if its else 'no program'}, and {after} of its tests ended after it")
    if crashed.panics and not any(at > crashed.panics[-1] for at, _, _ in crashed.ended):
        wrong.append("no test came to its end after the last panic")
    return wrong, rows


def main():
    if sys.argv[1:2] == ["list"] and len(sys.argv) == 3:
        its = Run(Path(sys.argv[2]))
        for key in its.tests:
            print(*key, its.end(key), sep="\t")
        return 0
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("plain", type=Path)
    p.add_argument("crashed", type=Path)
    p.add_argument("--tests", type=Path, required=True)
    p.add_argument("--crashes", type=int, required=True)
    args = p.parse_args()
    tests = {tuple(line.split("\t")) for line in args.tests.read_text().splitlines() if line and not line.startswith("#")}
    if not tests or any(len(key) != 4 for key in tests):
        print("the list has no tests, or a line that is none")
        return 2
    plain, crashed = Run(args.plain), Run(args.crashed)
    wrong, rows = compared(plain, crashed, tests, args.crashes)
    print("\n".join(rows))
    for name, its in ("without a crash", plain), ("with crashes", crashed):
        print(f"{name}: {len(its.passed()):,} tests ok in {len(its.programs)} programs, {sum(its.end(key) == 'FAILED' for key in its.tests)} failed, "
              f"{len(its.starts)} start, {len(its.panics)} panics of the server")
    for text in wrong[:MOST]:
        print(f"  {text}")
    if len(wrong) > MOST:
        print(f"  and {len(wrong) - MOST} more")
    print(f"SAME: the {len(tests):,} tests of the list passed in both runs" if not wrong else f"NOT THE SAME: {len(wrong)} things are not as they have to be")
    return 1 if wrong else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, IndexError) as error:
        print(f"cannot be read: {type(error).__name__}: {error}")
        sys.exit(2)
