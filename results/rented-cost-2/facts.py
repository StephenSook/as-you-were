"""facts.py   the numbers of this page, one FACT line for each, out of the four rows.jsonl: python3 results/rented-cost-2/facts.py
Written after the measurement. The rule is number.py's, which was public before it. `facts.py tables` prints the tables of the page."""
import json
from pathlib import Path
from statistics import median
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import number as rule  # noqa: E402

FILES = [HERE / name / "rows.jsonl" for name in ("t-ours-1", "t-ours-2", "t-stock-1", "t-stock-2")]
BUILD = "592c7376d606797c97b037ce492cca5baa9936fc"
WORDS = {"answer": "one question and its answer", "write": "one write of 4096 bytes, synced", "start": "one start of a small program", "start-again": "the same start again, later in the turn",
         "loop": "counting on one processor, one count", "exit": "one time out of the machine and in again (`cpuid`)"}
ARMS = {"N": "sync", "K": "keep", "P": "stock"}


def numbers():
    """For each thing: its three numbers with bounds and word, and the control of each arm."""
    ours, stock = [rule.arms(path, "NK") for path in FILES[:2]], [rule.arms(path, "P") for path in FILES[2:]]
    for thing in WORDS:
        n1, k1, n2, k2, p1, p2 = [ours[0]["N"][thing], ours[0]["K"][thing], ours[1]["N"][thing], ours[1]["K"][thing], stock[0]["P"][thing], stock[1]["P"][thing]]
        group = rule.group
        control = dict(sync=group(n1) / group(n2), keep=group(k1) / group(k2), stock=group(p1) / group(p2))
        found = {}
        for name, make, groups in (("sync / stock", lambda a, b, c, d: rule.two(a, b) / rule.two(c, d), (n1, n2, p1, p2)), ("keep / stock", lambda a, b, c, d: rule.two(a, b) / rule.two(c, d), (k1, k2, p1, p2)),
                                   ("keep / sync", lambda a, b, c, d: rule.mean([group(a) / group(c), group(b) / group(d)]), (k1, k2, n1, n2))):
            value, (low, high) = make(*groups), rule.bounds(make, groups)
            found[name] = value, low, high, rule.word(value, low, high, [control[one] for one in name.split(" / ")])
        yield thing, found, control


def times():
    """Every single time in microseconds, by arm and thing."""
    found = {}
    for path in FILES:
        for row in map(json.loads, path.read_text().splitlines()):
            if row["what"] in ("rest", "loop"):
                continue
            part = rule.first.PIECE if row["what"] == "exit" else 1
            found.setdefault((ARMS[row["name"][0]], row["what"]), []).extend(one / 1e3 / part for one in row["said"])
    return found


def fact(name, value, unit, n, worst=None):
    print("FACT " + json.dumps(dict(id=f"rented-cost-2-{name}", value=value, unit=unit, n=n, worst=worst, commit=BUILD, run="python3 results/rented-cost-2/facts.py")))


def main():
    every, single = list(numbers()), times()
    if sys.argv[1:] == ["tables"]:
        for thing, found, control in every:
            print(f"| {WORDS[thing]} | " + " | ".join(f"{value:.3f} ({low:.3f} to {high:.3f}), {word}" for value, low, high, word in found.values()) + " |")
        print()
        for thing, _, control in every:
            print(f"| {WORDS[thing]} | " + " | ".join(f"{control[arm]:.3f}" for arm in ("stock", "sync", "keep")) + " |")
        print()
        for thing in ("answer", "write", "start", "start-again", "exit"):
            print(f"| {WORDS[thing]} | " + " | ".join(f"{median(one):,.2f} / {sorted(one)[len(one) * 99 // 100]:,.2f} / {max(one):,.2f}" for one in (single[arm, thing] for arm in ("stock", "sync", "keep"))) + " |")
        return
    for thing, found, _ in every:
        for name, (value, low, high, word) in found.items():
            fact(f"{thing}-{name.replace(' / ', '-')}", round(value, 3), f"times as long, {name}, worst: the upper bound ({word})", 4, round(high, 3))
    for arm in ("stock", "sync", "keep"):
        writes = single[arm, "write"]
        fact(f"write-{arm}-us", round(median(writes)), "microseconds for a synced write of 4096 bytes, the middle one", len(writes))
        fact(f"write-{arm}-over-1-ms", sum(one > 1000 for one in writes), "synced writes that took longer than 1 ms", len(writes))
        fact(f"exit-{arm}-us", round(median(single[arm, "exit"]), 2), "microseconds out of the machine and in again (cpuid), the middle one", len(single[arm, "exit"]))


if __name__ == "__main__":
    main()
