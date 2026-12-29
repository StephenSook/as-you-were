"""count.py <folder>: of each round the longest wait of both callers in ms, and of each machine that was started from a point whether its program
is the same start as the judged machine's and found no wrong page. Ends with 1 if one is not."""
import lzma
import re
import sys
from pathlib import Path
F = Path(sys.argv[1]); good = bad = 0; per = {}
for d in sorted(x.parent for x in F.glob("*/said.txt")):
    t = (d / "said.txt").read_text(encoding="utf-8")
    for name, point, phase, said, start in re.findall(r"(the point [a-z ]+) (pnt_\w+): a machine from it is (\w+), and its program answers: '([^']*)'; the judged machine is start \('([^)]*)'\)", t):
        w = said.split(); ok = len(w) == 7 and f"{w[2]}', '{w[3]}" == start and w[6] == "0"; good += ok; bad += not ok; per.setdefault(name, []).append((d.name, ok))
    gaps = {}
    for f in ("asks", "listens"):
        at = [int(l.split()[0]) for l in lzma.open(d / f"{f}.txt.xz", "rt") if l.split() and l.split()[0].isdigit()]; gaps[f] = max((b - a) / 1e6 for a, b in zip(at, at[1:])) if len(at) > 2 else None
    print(d.name, gaps)
print(good, "answers right,", bad, "wrong"); print({k: len(v) for k, v in per.items()}); print({k: [n for n, _ in v] for k, v in per.items() if "moment" in k})
sys.exit(bad > 0 or not good)
