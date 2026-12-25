"""facts.py   the numbers of this page that other pages name, one FACT line for each, out of the three rows.jsonl: python3 results/rented-cost-1/facts.py
Written after the measurement. The rule that makes the two ratios is number.py's, which is as it was before it."""
import json, math, re
from pathlib import Path
from statistics import median
import number as rule
here = Path(__file__).parent; files = [here / n / "rows.jsonl" for n in ("c-ours-1", "c-makers", "c-ours-2")]
names = ("before", "makers", "after"); build = "59704e324c8510093f8a6c4f6685b693088d2d46"
one, theirs, two = map(rule.read, files)
def times(path, what):  # each single one, in microseconds
    for row in map(json.loads, open(path)):
        if row["what"] == what: yield from (t / 1e3 / (rule.PIECE if what == "exit" else 1) for t in row["said"])
def fact(name, value, unit, n, worst=None):
    print("FACT " + json.dumps(dict(id=f"rented-cost-1-{name}", value=value, unit=unit, n=n, worst=worst, commit=build, run="python3 results/rented-cost-1/facts.py")))
for what, digits in (("write", 1), ("exit", 2)):
    make = lambda a, m, b: math.sqrt(rule.group(a) * rule.group(b)) / rule.group(m); sets = (one[what], theirs[what], two[what])
    fact(f"{what}-ratio", round(make(*sets), digits), "times as long as with virtax alone, worst: the upper bound", 3, round(rule.bounds(make, sets)[1], digits))
writes = [list(times(f, "write")) for f in files]
for name, w in zip(names, writes): fact(f"write-{name}-us", round(median(w)), "microseconds for a synced write of 4096 bytes, the middle one", len(w))
fact("write-bytes", int(re.search(r"b\"x\" \* (\d+)", (here / "inside.py").read_text())[1]), "bytes in each of these writes, as inside.py has it", 1)
ours = writes[0] + writes[2]
fact("write-over-1-ms", sum(t > 1000 for t in ours), "of our synced writes that took longer than 1 ms", len(ours)); fact("write-makers-over-1-ms", sum(t > 1000 for t in writes[1]), "of the synced writes with virtax alone that took longer than 1 ms", len(writes[1]))
fact("write-longest-ms", round(max(ours) / 1e3), "milliseconds for our longest synced write", len(ours))
for name, f in zip(names, files): t = list(times(f, "exit")); fact(f"exit-{name}-us", round(median(t), 2), "microseconds out of the machine and in again (cpuid), the middle one", len(t))
