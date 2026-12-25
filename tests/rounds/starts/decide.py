"""decide.py <log.txt of a job>...: counts the lines START of all jobs of the series, and says what was decided.

A start counts for the test when its machine gave a first answer. One that never did, or that broke off, is told by itself. The
test is the exact one for two shares, one-sided, with the starts that were really played: is a silence for good more often with
our build than with virtax alone? Below 5 percent it says "ours more often". Otherwise it is "not decided", and never "alike":
then both counts stand there with the highest share that each side can still have (95 percent)."""
import collections
import pathlib
import sys
from math import comb


def chance(ours, of_ours, alone, of_alone):
    """That so many of all silences, or more, are ours by chance alone"""
    silent = ours + alone
    return sum(comb(of_ours, n) * comb(of_alone, silent - n) for n in range(ours, min(of_ours, silent) + 1)) / comb(of_ours + of_alone, silent)


def highest(silent, of):
    """The share at which so few silences, or fewer, would come in one of twenty such series"""
    low, high = 0.0, 1.0
    for _ in range(60):
        share = (low + high) / 2
        if sum(comb(of, n) * share**n * (1 - share) ** (of - n) for n in range(silent + 1)) > 0.05:
            low = share
        else:
            high = share
    return high


ends = collections.defaultdict(collections.Counter)
for file in sys.argv[1:]:
    for line in pathlib.Path(file).read_text().splitlines():
        if "START|" in line:
            _, _, side, processor, end = line.split("|")[:5]
            ends[side, processor][end.split(" with ")[0]] += 1
print("side, processor, how its starts ended")
for (side, processor), how in sorted(ends.items()):
    print(f"{side}, {processor}: {dict(how)}")
silent, played = collections.Counter(), collections.Counter()
for (side, _), how in ends.items():
    silent[side] += how["SILENT FOR GOOD"]
    played[side] += sum(how[end] for end in ("SILENT FOR GOOD", "THE CONNECTION ENDED", "answered to the end"))
for side in ("alone", "ours"):
    print(f"{side}: {silent[side]} silent for good of {played[side]}, at most {100 * highest(silent[side], played[side]):.1f} percent")
if not played["ours"] or not played["alone"]:
    sys.exit("one side was not played")
p = chance(silent["ours"], played["ours"], silent["alone"], played["alone"])
print(f"by chance alone: {100 * p:.1f} percent. {'OURS MORE OFTEN' if p < 0.05 else 'NOT DECIDED'}")
