# SPDX-License-Identifier: Apache-2.0
"""Counts the recorded rounds of away_crash.py, from the files of each round alone.

  away_crash_sum.py <folder>               reads every round in it and writes summary.txt there: what its judge says of it now,
                                           and the numbers that a text may name, as tests/facts.py wants them. A round is a
                                           packed folder that away_crash.py wrote (<name>.tar.xz), or such a folder
  away_crash_sum.py --check <folder>       ends with 1 if summary.txt says something else
  away_crash_sum.py --pack <from> <to>     packs each round into the folder <to>, and writes summary.txt there

The list that was written before the rounds began (orders.txt) and what it has to say of each: as in elsewhere_sum.py.

Counted is every round that came to its crash. A round that ended before that, or whose computer failed, is shown with its
reason and is in no number. The silence is only of rounds in which the connection went on: the middle one and the longest."""
import json
from pathlib import Path
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import away_crash  # noqa: E402
import cluster_sum  # noqa: E402
from cluster_sum import name_of, runs, with_numbers  # noqa: E402
from elsewhere_sum import MARK, pack, played  # noqa: E402


def numbers(name, found, commit):
    counted = [one for one in found if one["code"] in (0, 1)]
    if not counted:
        return []
    lines = {"went-on": (sum(one["code"] == 0 for one in counted), "rounds", len(counted), None),
             "reset": (sum("reset" in one["names"] for one in counted), "rounds", len(counted), None)}
    for key, unit in (("silent_s", "seconds"), ("reset_s", "seconds"), ("missing", "bytes"), ("back_s", "seconds")):
        if had := [one["numbers"][key] for one in counted if key in one["numbers"]]:
            lines[key.replace("_", "-")] = (round(statistics.median(had), 2), unit, len(had), max(had))
    return ["FACT " + json.dumps(dict(id=f"{name}-{key}", value=value, unit=unit, n=n, worst=worst, commit=commit, run=name))
            for key, (value, unit, n, worst) in lines.items()]


def summary(folder):
    order, found = played(folder), []
    lines = [f"{name_of(folder)}: {len(order)} rounds in which the server crashed that a machine had opened a connection on and left", ""]
    with runs(folder, MARK) as roots:
        for root in sorted(roots, key=lambda root: order[root.name]["began"]):
            run, meta, (code, names, words, had) = order[root.name], json.loads((root / MARK).read_text()), away_crash.look(root)
            lines.append(f"{root.name} began at {run['began'].replace('T', ' ')} UTC, tests of commit {run['tests']}")
            if ("broke" in run) != (code in (2, 3)):
                raise ValueError(f"{root.name}: of a round that counts for nothing the list says why it broke off, and of no other")
            if code != run["code"]:
                lines.append(f"It ended with {run['code']}. The judge was changed since, and says now:")
            if "seed" in meta:
                lines.append(f"seed {meta['seed']}: the machine was {meta['age']} s old at the order to move, and then {meta['rest']} s on the "
                             "other server before the crash")
            lines += [words, ""]
            found.append(dict(code=code, names=names, numbers=had, tests=run["tests"]))
    return with_numbers(lines, numbers(name_of(folder), found, found[-1]["tests"]))


if __name__ == "__main__":
    raise SystemExit(cluster_sum.main(sys.argv[1:], pack, summary, __doc__))
