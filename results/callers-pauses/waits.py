"""waits.py <row> [<row> ...]: how long after the cable was back each kind of caller had its next answer, over all crashes of these rows, and the judged caller of each row."""
import json
from pathlib import Path
import re
import statistics
import sys

kinds, judged = {}, {}
for row in map(Path, sys.argv[1:]):
    for line in (row / "others.jsonl").read_text().splitlines():
        one = json.loads(line)
        assert one["ended"] is None and one["starts"] == 1 and one["wrong"] == 0, one
        kinds.setdefault(one["kind"], []).append(one["after_cable_ms"])
    judged[row.name] = [int(x) for x in re.findall(r"the judged caller heard again (\d+) ms", (row / "said.txt").read_text())]


def said(name, waits):
    print(f"{name:>8}: {len(waits):3} waits, the middle one {statistics.median(waits):6.0f} ms, the longest {max(waits):5} ms, over 1,000 ms: {sum(w > 1000 for w in waits)}")


for kind, waits in kinds.items():
    said(kind, waits)
for name, waits in judged.items():
    said(name, waits)
if len(judged) == 2:
    first, second = judged.values()
    pairs = list(zip(first, second))
    print(f"the judged caller, crash by crash: shorter in the second row in {sum(b < a for a, b in pairs)} of {len(pairs)}: " + ", ".join(f"{a}/{b}" for a, b in pairs))
