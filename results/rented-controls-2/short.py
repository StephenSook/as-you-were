"""short.py   how short the three rounds with the makers' virtax were, and what the one look at another machine found, one FACT line for each: python3 results/rented-controls-2/short.py
It is no judge. The first number is out of judged/, the look out of written.txt and the answers of the third machine of d-makers-1."""
import json
from pathlib import Path
here = Path(__file__).parent; build = "59704e324c8510093f8a6c4f6685b693088d2d46"
def fact(name, value, unit, n, worst=None):
    print("FACT " + json.dumps(dict(id=f"rented-controls-2-{name}", value=value, unit=unit, n=n, worst=worst, commit=build, run="python3 results/rented-controls-2/short.py")))
def panic(name):  # what the caller wrote about its order to crash
    path, = (here / name / "judged").glob("*-panic/events.jsonl"); one, = [e["data"] for e in map(json.loads, open(path, encoding="utf-8")) if e["step"] == "panic"]; return one
after = [panic(f"d-makers-{i}")["asked_ms"] / 1000 for i in (1, 2, 3)]
fact("short-s", round(min(after)), "s from the caller's beginning to the order to crash, the shortest of three rounds, worst: the longest", 3, round(max(after)))
there = [(int(a), int(b) / 1e9) for a, b in (l.split()[:2] for l in open(here / "written.txt") if l[0].isdigit())]
wrote = [r[2] for r in map(json.loads, open(here / "d-makers-1/old-connection/rows.jsonl")) if r[0] == "old" and r[2] % 10 == 0]
assert [a for a, _ in there] == wrote[:len(there)], "not the oldest ones"
order = panic("d-makers-1")["asked_ns"] / 1e9 + float((here / "d-makers-1/old-connection/server-b-raw-to-wall.txt").read_text())
fact("look-there", len(there), "of the writes of another machine, one a second, that were on the disk, all of them older than the others", len(wrote))
fact("look-span-s", round(order - there[0][1]), "s from the first of them to the order to crash", 1)
