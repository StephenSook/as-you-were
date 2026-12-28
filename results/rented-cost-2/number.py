"""How the numbers of results/rented-cost-2 are made, their bounds and their words, fixed before the first measurement.
usage: number.py <t-ours-1 rows.jsonl> <t-ours-2 rows.jsonl> <t-stock-1 rows.jsonl> <t-stock-2 rows.jsonl>

A row, a turn, a machine and a group count as in results/rented-cost-1/number.py. A machine whose name begins with N is one of ours that is not kept, one with K
is one of ours that is kept, and one with P is plain virtax.
1. sync / stock and keep / stock: the geometric mean of the two starts of ours divided by that of the two starts of plain virtax. Above 1 we are slower.
2. keep / sync: within each start of ours, kept divided by not kept, and the geometric mean of the two starts.
3. The controls: for each arm its first start divided by its second.
4. The bounds: 2,000 times, machines are drawn with replacement within each arm of each measurement and then turns within each drawn machine; the 10th from below and
from above. The start of the lot is fixed.
5. "slower" or "faster" only when the bounds leave out 1 and each control of the arms in it and one divided by that control, and the number is 3 of 100 or more away
from 1. Everything else is "not seen"."""
import importlib.util
import json
from pathlib import Path
import random
import sys

its = importlib.util.spec_from_file_location("first", Path(__file__).resolve().parent.parent / "rented-cost-1/number.py")
first = importlib.util.module_from_spec(its)
its.loader.exec_module(first)
mean, group, draw = first.mean, first.group, first.draw
THINGS = "start", "answer", "write", "loop", "start-again", "exit"


def arms(path, letters):
    """For each arm of one measurement and each thing, the turns of its machines."""
    names = {json.loads(line)["name"] for line in Path(path).read_text().splitlines()}
    wrong = [name for name in names if name[0] not in letters]
    if wrong or any(not any(name[0] == letter for name in names) for letter in letters):
        raise SystemExit(f"{path}: machines {sorted(names)} for the arms {letters}")
    return {letter: first.read(path, {name for name in names if name[0] == letter}) for letter in letters}


def bounds(make, groups, times=2000):
    d = random.Random(20261225)
    all_of_them = sorted(make(*[draw(one, d) for one in groups]) for _ in range(times))
    return all_of_them[times // 200 - 1], all_of_them[-(times // 200)]


def word(n, low, high, controls):
    edges = [1, *controls, *(1 / one for one in controls)]
    return "slower" if low > max(edges) and n >= 1.03 else "faster" if high < min(edges) and n <= 1 / 1.03 else "not seen"


def two(a, b):
    return mean([group(a), group(b)])


def main(ours, stock):
    ours, stock = [arms(path, "NK") for path in ours], [arms(path, "P") for path in stock]
    print("machines", *(f"{len(one[letter]['answer'])} {letter}" for one in ours + stock for letter in one))
    for thing in THINGS:
        have = [one[letter].get(thing) for one in ours + stock for letter in one]
        if None in have:
            print(f"{thing:12} no number")
            continue
        n1, k1, n2, k2, p1, p2 = [ours[0]["N"][thing], ours[0]["K"][thing], ours[1]["N"][thing], ours[1]["K"][thing], stock[0]["P"][thing], stock[1]["P"][thing]]
        control = {"sync": group(n1) / group(n2), "keep": group(k1) / group(k2), "stock": group(p1) / group(p2)}
        print(f"{thing:12} first start / second: " + ", ".join(f"{name} {value:.3f}" for name, value in control.items()))
        for name, make, groups in (("sync / stock", lambda a, b, c, d: two(a, b) / two(c, d), (n1, n2, p1, p2)), ("keep / stock", lambda a, b, c, d: two(a, b) / two(c, d), (k1, k2, p1, p2)),
                                   ("keep / sync", lambda a, b, c, d: mean([group(a) / group(c), group(b) / group(d)]), (k1, k2, n1, n2))):
            n, (low, high) = make(*groups), bounds(make, groups)
            print(f"{'':12} {name:13} {n:.3f} ({low:.3f} to {high:.3f})   {word(n, low, high, [control[one] for one in name.split(' / ')])}")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(sys.argv[1:3], sys.argv[3:5])
