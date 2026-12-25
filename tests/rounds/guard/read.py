"""read.py <rows.jsonl> <pair>...   a pair is A/B: for each thing the middle of each turn, A against B, and over all turns the middle, the least and the most."""
import json, sys
from statistics import median
rows = [json.loads(l) for l in open(sys.argv[1])]; pairs = [p.split("/") for p in sys.argv[2:]]; turns = max(r["turn"] for r in rows) + 1
def value(r): return r["said"][1] / r["said"][0] if r["what"] == "loop" else median(r["said"])
def rate(r, key="exits"): return r["kvm"].get(key, float("nan")) / (r["took_ns"] / 1e9)
at = {(r["turn"], r["name"], r["what"]): r for r in rows}; names = sorted({r["name"] for r in rows}); whats = list(dict.fromkeys(r["what"] for r in rows))
print("turns", turns, "rows", len(rows), "expected", turns * len(names) * len(whats))
for what in whats:
    for n in names:
        mine = [at[t, n, what] for t in range(turns)]; kinds = {}
        for r in mine:
            for k, v in r["kvm"].items(): kinds[k] = kinds.get(k, 0) + v
        top = sorted(((v, k) for k, v in kinds.items() if v and not k.startswith("pages_")), reverse=True)[:6]; line = f"{what:12}{n:5}"
        if what != "rest":
            every = [x for r in mine for x in r["said"]] if what != "loop" else [value(r) for r in mine]; every.sort()
            line += f" middle {median(every) / 1e3:10.4f} us  99 of 100 {every[int(len(every) * .99)] / 1e3:10.2f} us  worst {every[-1] / 1e3:10.2f} us"
        print(line, f" exits a second {median(rate(r) for r in mine):9.0f}  ", " ".join(f"{k}={v}" for v, k in top), mine[-1]["kvm_now"])
    for a, b in pairs:
        if what == "rest": r = [rate(at[t, a, what]) / (rate(at[t, b, what]) or float("nan")) for t in range(turns)]; word = "exits"
        else: r = [value(at[t, a, what]) / value(at[t, b, what]) for t in range(turns)]; word = "time"
        print(f"{what:12}{a}/{b} {word}: middle {median(r):.3f}, least {min(r):.3f}, most {max(r):.3f}, above 1 in {sum(x > 1 for x in r)} of {len(r)}")
