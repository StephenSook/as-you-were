"""How the number of results/rented-cost-1 is made, its bounds and its word, fixed before the first measurement. Chosen on trials, which are not counted.
usage: number.py <c-ours-1/out/rows.jsonl> <c-makers/out/rows.jsonl> <c-ours-2/out/rows.jsonl>       or  number.py --two <rows:names> <rows:names>   for a look at two groups
1. A turn's value of a machine: the middle of its single times of that thing (for counting: the time of one count; for "exit": of one time out and in again).
2. A machine's value: the geometric mean over its turns, so that a step which holds for a quarter of the turns weighs a quarter. 3. A group's value: the geometric mean over its machines.
4. The number: ours (both measurements, each with the same weight) divided by the makers'. Above 1 we are slower. The control: ours before divided by ours after.
5. The bounds: 2,000 times, machines are drawn with replacement within each measurement and then turns within each drawn machine; the 10th from below and from above (99 of 100). The seed is fixed.
6. "slower" or "faster" only when the bounds leave out 1, the control and one divided by the control, and the number is 3 of 100 or more away from 1: the makers' virtax is measured in ONE start of the
server, and two starts of one build differed by more than its machines did in the trials. Everything else is "not seen", with the bounds beside it.
7. "exit" has a number only when KVM counted at least as many exits in each turn as the instruction was given."""
import json, math, random, sys
from statistics import median
PIECE = 20000  # as in inside.py
def value(r): return r["said"][1] / r["said"][0] if r["what"] == "loop" else median(r["said"]) / (PIECE if r["what"] == "exit" else 1)
def read(path, names=None):
    rows = [json.loads(l) for l in open(path)]; got = {}
    for r in rows:
        if r["what"] != "rest" and (names is None or r["name"] in names): got.setdefault(r["what"], {}).setdefault(r["name"], []).append(value(r))
    for r in rows:
        if r["what"] == "exit" and r["kvm"].get("exits", 0) < PIECE * len(r["said"]) and got.pop("exit", None): print(f"{path}: turn {r['turn']} of {r['name']}: {r['kvm'].get('exits')} exits for {PIECE * len(r['said'])} times cpuid")
    return {w: list(m.values()) for w, m in got.items()}
mean = lambda x: math.exp(sum(map(math.log, x)) / len(x))
group = lambda machines: mean([mean(m) for m in machines])
def draw(machines, d): return [d.choices(m, k=len(m)) for m in d.choices(machines, k=len(machines))]
def bounds(make, groups, times=2000):
    d = random.Random(20261225); r = sorted(make(*[draw(g, d) for g in groups]) for _ in range(times)); return r[times // 200 - 1], r[-(times // 200)]
def word(n, lo, hi, c):
    low, high = min(c, 1 / c, 1), max(c, 1 / c, 1); return "slower" if lo > high and n >= 1.03 else "faster" if hi < low and n <= 1 / 1.03 else "not seen"
if __name__ == "__main__":
    if sys.argv[1] == "--two":
        A, B = (read(p, n.split(",")) for p, n in (x.rsplit(":", 1) for x in sys.argv[2:4]))
        for w in A: make = lambda a, b: group(a) / group(b); print("%-12s %.3f (%.3f to %.3f)" % (w, make(A[w], B[w]), *bounds(make, (A[w], B[w]))))
        raise SystemExit
    one, theirs, two = (read(p) for p in sys.argv[1:4]); print("machines", *(len(x["answer"]) for x in (one, theirs, two)), "turns", *(sorted({len(m) for w in x.values() for m in w}) for x in (one, theirs, two)))
    for w in {**one, **theirs, **two}:
        if not (w in one and w in theirs and w in two): print(f"{w:12} no number"); continue
        make = lambda a, m, b: math.sqrt(group(a) * group(b)) / group(m); check = lambda a, b: group(a) / group(b); g = (one[w], theirs[w], two[w])
        n, (lo, hi), c, (cl, ch) = make(*g), bounds(make, g), check(one[w], two[w]), bounds(check, (one[w], two[w]))
        print(f"{w:12} ours / makers' {n:.3f} ({lo:.3f} to {hi:.3f})   control {c:.3f} ({cl:.3f} to {ch:.3f})   {word(n, lo, hi, c)}")
