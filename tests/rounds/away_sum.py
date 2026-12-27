# SPDX-License-Identifier: Apache-2.0
"""Counts the recorded rounds of away.py, from the files of each round alone.

  away_sum.py <folder>                 reads every round in it and writes summary.txt there: what its judge says of it now, and
                                       the numbers that a text may name, as tests/facts.py wants them. A round is a packed
                                       folder that away.py wrote (<name>.tar.xz), or such a folder
  away_sum.py --check <folder>         ends with 1 if summary.txt says something else
  away_sum.py --pack <from> <to>       packs each round into the folder <to>, and writes summary.txt there

The list that was written before the rounds began (orders.txt) and what it has to say of each: as in elsewhere_sum.py.

Counted is every round that came to its crash, with virtax alone to its order to move. A round that ended before that, or
whose computer failed, is shown with its reason and is in no number. The times are only of rounds that went all the way: the
middle one and the longest."""
import json
from pathlib import Path
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import away  # noqa: E402
import cluster_sum  # noqa: E402
from cluster_sum import name_of, runs, with_numbers  # noqa: E402
from elsewhere_sum import MARK, pack, played  # noqa: E402

TIMES = {"crash_silent_ms": "ms", "away_silent_ms": "ms", "restart_silent_ms": "ms", "home_silent_ms": "ms",
         "away_took_s": "seconds", "home_took_s": "seconds", "ready_s": "seconds"}


def numbers(name, found, commit):
    counted = [one for one in found if one["code"] in (0, 1)]
    if not counted:
        return []
    lines = {"went-on": (sum(one["code"] == 0 for one in counted), "rounds", len(counted), None)}
    whole = [one["times"] for one in counted if one["times"]]
    for key, unit in TIMES.items():
        if had := [times[key] for times in whole if times.get(key) is not None]:
            lines[key.replace("_", "-")] = (round(statistics.median(had), 2), unit, len(had), max(had))
    if whole:
        lines["own-went-on"] = (sum(times.get("own_went_on", False) for times in whole), "rounds", len(whole), None)
        tried = sum(times["new_tried"] for times in whole)
        lines["new-answered"] = (tried - sum(times["new_failed"] for times in whole), "connections", tried, None)
    return ["FACT " + json.dumps(dict(id=f"{name}-{key}", value=value, unit=unit, n=n, worst=worst, commit=commit, run=name))
            for key, (value, unit, n, worst) in lines.items()]


def summary(folder):
    order, found = played(folder), []
    lines = [f"{name_of(folder)}: {len(order)} rounds in which a machine was moved away and home again", ""]
    with runs(folder, MARK) as roots:
        for root in sorted(roots, key=lambda root: order[root.name]["began"]):
            run, meta, (code, _, words, times) = order[root.name], json.loads((root / MARK).read_text()), away.look(root)
            lines.append(f"{root.name} began at {run['began'].replace('T', ' ')} UTC, tests of commit {run['tests']}")
            if ("broke" in run) != (code in (2, 3)):
                raise ValueError(f"{root.name}: of a round that counts for nothing the list says why it broke off, and of no other")
            if code != run["code"]:
                lines.append(f"It ended with {run['code']}. The judge was changed since, and says now:")
            if "seed" in meta:
                lines.append(f"seed {meta['seed']}: the machine was {meta['age']} s old, then {meta['settle']} s until the order to move, and "
                             f"{meta['rest']} s on the other server before the restart")
            lines += [words, ""]
            found.append(dict(code=code, times=times, tests=run["tests"]))
    return with_numbers(lines, numbers(name_of(folder), found, found[-1]["tests"]))


if __name__ == "__main__":
    raise SystemExit(cluster_sum.main(sys.argv[1:], pack, summary, __doc__))
