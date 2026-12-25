"""sum.py <folder of guard.sh>: one row for each state and machine: the middle of each kind of work, exits a second at rest, and what each
program of the server ran meanwhile."""
import json
import pathlib
import sys
from statistics import median

folder = pathlib.Path(sys.argv[1])
WORK = ["start", "answer", "write", "loop", "start-again"]
missing = []
UNIT = {"start": ("ms", 1e6), "answer": ("ms", 1e6), "write": ("ms", 1e6), "loop": ("ns", 1), "start-again": ("ms", 1e6)}
print(f"{'state':16}{'':4}" + "".join(f"{w + ' ' + UNIT[w][0]:>16}" for w in WORK) + f"{'longest answer':>16}{'exits/s rest':>14}{'exits/s all':>13}")
for state in ["alone", "none-kept", "one-kept", "no-watch", "no-watch-no-net", "no-net", "again", "raised"]:
    file = folder / state / "rows.jsonl"
    if not file.exists():
        print(f"{state:16}not there")
        missing.append(state)
        continue
    rows = [json.loads(line) for line in file.open()]
    for name in sorted({r["name"] for r in rows}):
        line = f"{state:16}{name:4}"
        mine = [r for r in rows if r["name"] == name]
        for what in WORK:
            took = [r["said"][1] / r["said"][0] for r in mine if r["what"] == what] if what == "loop" else [x for r in mine if r["what"] == what for x in r["said"]]
            line += f"{median(took) / UNIT[what][1]:16.3f}" if took else f"{'-':>16}"
        longest = [x for r in mine if r["what"] == "answer" for x in r["said"]]
        line += f"{max(longest) / 1e6:16.1f}" if longest else f"{'-':>16}"
        rest = [r for r in mine if r["what"] == "rest"]
        line += f"{sum(r['kvm'].get('exits', 0) for r in rest) / (sum(r['took_ns'] for r in rest) / 1e9):14.0f}" if rest else f"{'-':>14}"
        line += f"{sum(r['kvm'].get('exits', 0) for r in mine) / (sum(r['took_ns'] for r in mine) / 1e9):13.0f}"
        print(line)
for state in ["alone", "none-kept", "one-kept", "no-watch", "no-watch-no-net", "no-net", "again", "raised"]:
    used = []
    for end in "ab":
        file = folder / f"{state}-used-{end}.txt"
        if not file.exists() or not file.read_text().strip():
            break
        lines = file.read_text().split("\n")
        ran = {x.rsplit(" ", 1)[0]: int(x.rsplit(" ", 1)[1]) for x in lines if x and not x.startswith("cpu ") and x.count(" ") == 1 and "." not in x}
        used.append((ran, float([x for x in lines if x][-1].split()[0])))
    if len(used) == 2:
        (before, began), (after, ended) = used
        most = sorted(((after[k] - before.get(k, 0), k) for k in after), reverse=True)[:9]
        print(f"{state:16}{ended - began:7.0f} s, per cent of one processor: " + ", ".join(f"{k} {v / (ended - began):.1f}" for v, k in most if v > 0))
if missing:
    print(f"MISSING {len(missing)}: {' '.join(missing)}")
    sys.exit(1)
