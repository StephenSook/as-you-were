# SPDX-License-Identifier: Apache-2.0
"""Counts the recorded rounds of points.py, from the files of each round alone.

  points_sum.py <folder>               reads every round in it and writes summary.txt there: what its judge says of it now,
                                       and the numbers that a text may name, as tests/facts.py wants them. A round is a
                                       packed folder that points.py wrote (<name>.tar.xz), or such a folder
  points_sum.py --check <folder>       ends with 1 if summary.txt says something else
  points_sum.py --pack <from> <to>     packs each round into the folder <to>, and writes summary.txt there. The journals of its
                                       servers are not packed: no number is read from them. SHA256SUMS of the round lists them

The list that was written before the rounds began (orders.txt) and what it has to say of each: as in elsewhere_sum.py.

Rounds with the same time between two points are counted together. Those whose program also looked at the list of machines
(--list) are counted by themselves, and so are those with our build.
Counted is every round that came to its crash. A round that ended before that, or whose computer failed, is shown with its
reason and is in no number. Each number is the middle one of its rounds, and `worst` the largest. The pauses are those of all
points in these rounds."""
import json
from pathlib import Path
import statistics
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cluster_sum  # noqa: E402
from cluster_sum import name_of, plain, runs, with_numbers  # noqa: E402
from elsewhere_sum import MARK, played  # noqa: E402
import points  # noqa: E402

UNITS = dict(point_age_s="seconds", answers_gone="answers", writes_gone="lines", writes_on_old_disk="lines", silent_s="seconds",
             new_silent_s="seconds", first_took_s="seconds", after_notice_s="seconds", noticed_s="seconds", started_s="seconds", routed_s="seconds", old_silent_s="seconds",
             old_ended_s="seconds", old_waited_s="seconds", answered_on_ms="ms", otherwise_most_ms="ms", points_failed="points")


def pack(source, target):
    target.mkdir(parents=True, exist_ok=True)
    with runs(source, MARK) as found:
        for run in found:
            with tarfile.open(target / (run.name + ".tar.xz"), "x:xz") as tar:
                tar.add(run, run.name, filter=lambda member: None if Path(member.name).name.startswith("journal-") else plain(member))


def numbers(name, found, commit):
    lines = {"went-on": (sum(bool(one["numbers"].get("went_on")) for one in found), "rounds", len(found), None),
             "connection-went-on": (sum(bool(one["numbers"].get("old_went_on")) for one in found), "rounds", len(found), None)}
    for key, unit in UNITS.items():
        if had := [one["numbers"][key] for one in found if key in one["numbers"]]:
            lines[key.replace("_", "-")] = (round(statistics.median(had), 2), unit, len(had), max(had))
    if still := [ms for one in found for ms in one["numbers"].get("still_ms", [])]:
        lines["still-ms"] = (round(statistics.median(still), 1), "ms", len(still), max(still))
    return ["FACT " + json.dumps(dict(id=f"{name}-{key}", value=value, unit=unit, n=n, worst=worst, commit=commit, run=name))
            for key, (value, unit, n, worst) in lines.items()]


def summary(folder):
    order, kinds = played(folder), {}
    lines = [f"{name_of(folder)}: {len(order)} rounds in which the server of a machine crashed, for a comparison with saved points", ""]
    with runs(folder, MARK) as roots:
        for root in sorted(roots, key=lambda root: order[root.name]["began"]):
            run, meta, (code, _, words, had) = order[root.name], json.loads((root / MARK).read_text()), points.look(root)
            lines.append(f"{root.name} began at {run['began'].replace('T', ' ')} UTC, tests of commit {run['tests']}")
            if ("broke" in run) != (code in (2, 3)):
                raise ValueError(f"{root.name}: of a round that counts for nothing the list says why it broke off, and of no other")
            if code != run["code"]:
                lines.append(f"It ended with {run['code']}. The judge was changed since, and says now:")
            by_list = bool(meta.get("list"))
            kind = f"{meta['every']}s" + "-list" * by_list if meta["plain"] else "ours"
            took = f"a point every {meta['every']} s" + ", and a look at the list of machines" * by_list if meta["plain"] else f"our build and no points, by the times of one every {meta['every']} s"
            lines.append(f"{meta['virtax']}, {took}, and the crash when {meta['part']} of the time to the next one was over")
            lines += [words, *([f"  {json.dumps(had)}"] if had else []), ""]
            if code in (0, 1):
                kinds.setdefault(kind, []).append(dict(code=code, numbers=had, tests=run["tests"]))
    return with_numbers(lines, [fact for kind, found in sorted(kinds.items())
                                for fact in numbers(f"{name_of(folder)}-{kind}", found, found[-1]["tests"])])


if __name__ == "__main__":
    raise SystemExit(cluster_sum.main(sys.argv[1:], pack, summary, __doc__))
