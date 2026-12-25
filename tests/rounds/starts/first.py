"""first.py <log.txt of a job>... [--old <log.txt of a job>...]: how long it took from the order for a machine to its first answer.

A start is late when there was no machine, or no first answer, within the 300 seconds that ./try gives to each of the two. It
counts with 600 seconds, more than any that was not late: how long it would have taken is not known. For each processor both
sides stand beside each other: the share that was late, and the middle value of the seconds. "Ours slower" only when the exact test for two shares or
the rank test, one-sided, gives below 5 percent; otherwise "not decided", and never "alike". The ratio of the two middle values
comes with the range in which it lies in 95 of 100 draws of the same starts. With --old the starts of an earlier build stand
beside these: that one is only called worse where its range lies wholly above the new one."""
import collections
import pathlib
import random
import re
import statistics
import sys
from math import comb, erfc, sqrt

LATE = {"NO MACHINE", "NO FIRST ANSWER"}


def starts(files):
    """{(processor, side): [(seconds, late)]}, and the starts that broke off, which say nothing"""
    found, broken = collections.defaultdict(list), []
    for file in files:
        for line in pathlib.Path(file).read_text().splitlines():
            if "START|" not in line:
                continue
            _, _, side, processor, end = line.split("|")[:5]
            if side == "control":
                continue
            if end.startswith("BROKE OFF"):
                broken.append(line)
                continue
            machine, first = (int(m[1]) if (m := re.search(rf"{what} (\d+) s", line)) else None for what in ("the machine", "its first answer"))
            if (end == "NO MACHINE") != (machine is None):
                raise SystemExit(f"this line contradicts itself: {line}")
            found[processor, side].append((600 if end in LATE else machine + first, end in LATE))
    return found, broken


def shares(ours, of_ours, alone, of_alone):
    """That so many of all late starts, or more, are ours by chance alone"""
    late = ours + alone
    return sum(comb(of_ours, n) * comb(of_alone, late - n) for n in range(ours, min(of_ours, late) + 1)) / comb(of_ours + of_alone, late)


def ranks(ours, alone):
    """That ours lie so high among all by chance alone (Mann and Whitney, by the normal curve, with what ties take away)"""
    both, wins = sorted(ours + alone), sum((a > b) + (a == b) / 2 for a in ours for b in alone)
    n, m, ties = len(ours), len(alone), sum(t**3 - t for t in collections.Counter(both).values())
    spread = sqrt(n * m / 12 * (n + m + 1 - ties / ((n + m) * (n + m - 1))))
    return 0.5 * erfc((wins - n * m / 2 - 0.5) / spread / sqrt(2)) if spread else 1.0


def ratio(ours, alone):
    """The ratio of the middle values, and where it lies in 95 of 100 draws"""
    draw = random.Random(1)
    many = sorted(statistics.median(draw.choices(ours, k=len(ours))) / statistics.median(draw.choices(alone, k=len(alone))) for _ in range(4000))
    return statistics.median(ours) / statistics.median(alone), many[100], many[3899]


def told(found, name):
    ranges = {}
    for processor in sorted({processor for processor, _ in found}):
        alone = found.get((processor, "alone"), [])
        for side in sorted({side for of, side in found if of == processor} - {"alone"}):
            ours = found[processor, side]
            if len(ours) < 2 or len(alone) < 2:
                print(f"{name}, {processor}, {side}: too few starts ({len(ours)} beside {len(alone)} alone)")
                continue
            late = sum(x[1] for x in ours), sum(x[1] for x in alone)
            seconds = [x[0] for x in ours], [x[0] for x in alone]
            p, q = shares(late[0], len(ours), late[1], len(alone)), ranks(*seconds)
            middle, low, high = ranges[processor, side] = ratio(*seconds)
            print(f"{name}, {processor}, {side}: late {late[0]} of {len(ours)}, alone {late[1]} of {len(alone)} (by chance {100 * p:.2g} percent); "
                  f"middle {statistics.median(seconds[0]):g} s, alone {statistics.median(seconds[1]):g} s, {middle:.2f} times ({low:.2f} to {high:.2f}; "
                  f"by chance {100 * q:.2g} percent): {'SLOWER' if min(p, q) < 0.05 else 'NOT DECIDED'}")
    return ranges


if __name__ == "__main__":
    files = sys.argv[1:]
    at = files.index("--old") if "--old" in files else len(files)
    new, broken = starts(files[:at])
    if not new:
        raise SystemExit("no start in these files")
    ranges = told(new, "now")
    for line in broken:
        print("broke off:", line)
    if files[at + 1:]:
        for key, (middle, low, high) in told(starts(files[at + 1:])[0], "before").items():
            if key in ranges:
                now = ranges[key]
                word = "the earlier build was slower" if low > now[2] else "the new one is slower" if high < now[1] else "NOT DECIDED which of the two is slower"
                print(f"{key[0]}, {key[1]}: {middle:.2f} times before, {now[0]:.2f} times now: {word}")
