# SPDX-License-Identifier: Apache-2.0
"""Counts the recorded rounds of elsewhere.py, from the files of each round alone.

  elsewhere_sum.py <folder>               reads every round in it and writes summary.txt there: what its judge says of it now,
                                          and the numbers that a text may name, as tests/facts.py wants them. A round is a
                                          packed folder that elsewhere.py wrote (<name>.tar.xz), or such a folder
  elsewhere_sum.py --check <folder>       ends with 1 if summary.txt says something else
  elsewhere_sum.py --pack <from> <to>     packs each round into the folder <to>, and writes summary.txt there

A list that was written before the rounds began has to be there, beside them or one folder above (orders.txt, see ordered.py).
One above is for all the folders beside each other that have none of their own.
Each round is the one of that list with its name, by the time that the round wrote down itself. A round of the list that no
folder shows has a word there on why. The judge was changed after some of them ran, so the code that a round ended with can be
another one than what the judge says now. Then the list says so, or this ends with an error.

Rounds of one kind are counted together: `cut` lost its server's network in a crash, `alive` lost it without a crash, `crash` is
`cut` with virtax alone, and `straight` crashed and kept its network. In `...-late` the operator waited until the cluster called
the server dead."""
import json
from pathlib import Path
import re
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cluster_sum  # noqa: E402
from cluster_sum import name_of, plain, runs, with_numbers  # noqa: E402
import elsewhere  # noqa: E402
from key_search import known_as, why_not  # noqa: E402
import ordered  # noqa: E402

MARK = "meta.json"
REFUSED = "virtax did not give the machine back to the first server"


def no_key(root):
    """Refuses a round that was not searched for the keys of its servers, or holds one, however it ended."""
    if why := why_not(root, "SHA256SUMS"):
        raise ValueError(f"{root}: {why}")


def as_searched(root):
    """Refuses a round with a file that was not there or was another one when its sums were taken, right after the search."""
    if not (root / "SHA256SUMS").is_file():
        raise ValueError(f"{root}: it did not come to its end")
    sums = dict(reversed(line.split("  ")) for line in (root / "SHA256SUMS").read_text().splitlines())
    there = {path.name: known_as(path) for path in root.iterdir() if path.is_file() and path.name not in ("SHA256SUMS", "programs.txt")}
    if later := sorted(name for name in there.keys() | sums.keys() - {"programs.txt"} if there.get(name) != sums.get(name)):
        raise ValueError(f"{root}: written after its files were searched for keys: {', '.join(later)}")


def played(folder):
    """The rounds of the list that this folder shows, by their names. Each of the list is in one folder, or it says why not."""
    place = next((p for p in (folder, folder.parent) if (p / "orders.txt").is_file()), None)
    if place is None:
        raise ValueError(f"{folder}: there is no list that was written before the rounds")
    order, seen = ordered.read(place / "orders.txt"), {}
    others = {p.parent for p in place.glob("*/*.tar.xz") if not (p.parent / "orders.txt").is_file()} if place != folder else set()
    for series in {folder} | others:
        with runs(series, MARK) as roots:
            for root in roots:
                no_key(root)
                at, run = json.loads((root / MARK).read_text())["utc"], order.get(root.name, {})
                if root.name in seen or "ended" not in run or "why" in run or not run["written"][:19] <= run["began"] <= at[:19] <= run["ended"]:
                    raise ValueError(f"{series / root.name} is no round that {place / 'orders.txt'} has as one of its own")
                seen[root.name] = series
    if silent := [name for name, run in order.items() if name not in seen and "why" not in run]:
        raise ValueError(f"{place / 'orders.txt'} does not say where {', '.join(silent)} is")
    return {name: order[name] for name, series in seen.items() if series == folder}


def kind(meta):
    what = "alive" if meta["alive"] else ("crash" if meta["plain"] else "cut") if meta["cut"] else "straight"
    return what + "-late" * bool(meta.get("late"))


def numbers(name, found, commit):
    """The rounds of one kind, as facts: only those that the judge could judge, and those in which virtax refused."""
    whole = [one for one in found if one["code"] in (0, 1)]
    lines = {"refused": (sum(REFUSED in one["words"] for one in found), "rounds", len(found), None)}
    if whole:
        lines |= {"passed": (sum(one["code"] == 0 for one in whole), "rounds", len(whole), None),
                  "stayed": (sum("two_run" in one["faults"] for one in whole), "rounds", len(whole), None),
                  "no-start": (sum("not_from_its_disk" in one["faults"] for one in whole), "rounds", len(whole), None)}
    two = [float(hit[1]) for one in whole if (hit := re.search(r"there were two for at (?:least|most) ([\d.]+) s", one["words"]))]
    if two:
        lines["two-s"] = (max(two), "seconds", len(two), max(two))
    return ["FACT " + json.dumps(dict(id=f"{name}-{key}", value=value, unit=unit, n=n, worst=worst, commit=commit, run=name))
            for key, (value, unit, n, worst) in lines.items()]


def summary(folder):
    order, kinds = played(folder), {}
    lines = [f"{name_of(folder)}: {len(order)} rounds in which a machine was given to another server", ""]
    with runs(folder, MARK) as roots:
        for root in sorted(roots, key=lambda root: order[root.name]["began"]):
            run, (code, faults, words) = order[root.name], elsewhere.look(root)
            lines.append(f"{root.name} began at {run['began'].replace('T', ' ')} UTC, tests of commit {run['tests']}")
            if "broke" in run:
                if code != 2:
                    raise ValueError(f"{root}: the list says that it broke off, and its files do not")
                lines += [f"It broke off: {run['broke']}. It is in no number below", ""]
                continue
            if code != run["code"]:
                lines.append(f"It ended with {run['code']}. The judge was changed since, and says now:")
            lines += [words, ""]
            kinds.setdefault(kind(json.loads((root / MARK).read_text())), []).append(
                dict(code=code, faults=faults, words=words, tests=run["tests"]))
    facts = []
    for which, found in sorted(kinds.items()):
        facts += numbers(f"{name_of(folder)}-{which}", found, found[-1]["tests"])
    return with_numbers(lines, facts)


def pack(source, target):
    with runs(source, MARK) as found:
        for run in found:
            no_key(run)
            as_searched(run)
        target.mkdir(parents=True, exist_ok=True)
        for run in found:
            with tarfile.open(target / (run.name + ".tar.xz"), "x:xz") as tar:
                tar.add(run, run.name, filter=plain)


if __name__ == "__main__":
    raise SystemExit(cluster_sum.main(sys.argv[1:], pack, summary, __doc__))
