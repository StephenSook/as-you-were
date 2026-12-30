#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""clocks.py <folder of a case>...   do the caller's clock and the machine's clock fit in this round?

Two computers, two clocks. The machine writes its own clock into each answer. An answer cannot leave before its question was sent, and not after it
has come. So each exchange gives the difference of the two clocks a lowest and a highest value, and one difference has to fit all of them. If none
does, a clock was set, jumped or ran at another speed, and then an answer that came too early, or a silence that was longer, could hide in it: the
round is INCOMPLETE. Allowed is what two good crystals may differ in: 100 millionths of the time. Uncounted, beside the judges."""
import json, sys
from pathlib import Path

RATE = 100e-6


def rows(path): return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def look(folder):
    asked = {r["count"]: r for r in rows(folder / "caller.jsonl")}
    pairs = []
    for r in rows(folder / "guest.jsonl"):
        q = asked.get(r["count"])
        if q and "clock" in r:
            clock = r["clock"] / 1e6
            # Times are whole ms, cut off: what is written as 5 was before 6.
            pairs.append((clock, clock - (r["t_ms"] + 1), clock - q["t_ms"] if q["sender"] == "caller" else None, r["count"]))
    if sum(p[2] is not None for p in pairs) < 10:
        return dict(clocks="not looked at", why="fewer than 10 questions of the caller")
    born = pairs[0][0]
    low = max((p[1] - RATE * (p[0] - born), p) for p in pairs)
    high = min((p[2] + RATE * (p[0] - born), p) for p in pairs if p[2] is not None)
    # The two sides of the longest hole, for what the machine's clock did while the server was dead.
    hole = max(range(1, len(pairs)), key=lambda i: pairs[i][0] - pairs[i - 1][0]) if len(pairs) > 1 else 0
    side = lambda some: (round(max(p[1] for p in some), 1), round(min((p[2] for p in some if p[2] is not None), default=float("nan")), 1))
    return dict(clocks="fit" if low[0] <= high[0] else "INCOMPLETE", exchanges=len(pairs), room_ms=round(high[0] - low[0], 1),
                before_hole=side(pairs[:hole]), after_hole=side(pairs[hole:]), hole_ms=round(pairs[hole][0] - pairs[hole - 1][0], 1),
                **({} if low[0] <= high[0] else dict(why=f"answer {low[1][3]} came before it could have left, held against question {high[1][3]}")))


def test():
    """Red when it has to be: the machine's clock set forward or back by 20 ms in the middle, and one that runs 1 % too fast."""
    import tempfile
    def make(change):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); c, g = [], []
            for n in range(1, 401):
                at = n * 50; c.append(dict(count=n, sender="caller", t_ms=at)); g.append(dict(count=n, t_ms=at + 3, clock=int(1e6 * change(at + 1.5, n))))
            for name, some in (("caller", c), ("guest", g)): (d / f"{name}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in some))
            return look(d)["clocks"]
    want = [("right", lambda t, n: t + 3000, "fit"), ("set forward", lambda t, n: t + 3000 + 20 * (n > 200), "INCOMPLETE"),
            ("set back", lambda t, n: t + 3000 - 20 * (n > 200), "INCOMPLETE"), ("1 % too fast", lambda t, n: t * 1.01, "INCOMPLETE"),
            ("one answer 10 ms early", lambda t, n: t + 3000 - 10 * (n == 200), "INCOMPLETE")]
    bad = [name for name, change, end in want if make(change) != end]
    print("test:", len(want), "right" if not bad else f"WRONG: {bad}"); return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["test"]: sys.exit(test())
    ends = [(p, look(Path(p))) for p in sys.argv[1:]]
    for p, e in ends: print(Path(p).parent.name, Path(p).name, json.dumps(e))
    sys.exit(any(e["clocks"] != "fit" for p, e in ends if p.endswith("panic") or e["clocks"] == "INCOMPLETE"))
