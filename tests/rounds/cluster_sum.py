"""Counts the recorded crashes of three servers, from the files of each run alone.

  cluster_sum.py <folder>           reads every run in it (cluster_judge.py judges it once more) and writes summary.txt there:
                                    what became of each machine, and the numbers that a text may name, as tests/facts.py wants them
  cluster_sum.py --check <folder>   ends with 1 if summary.txt says something else

Runs with different programs are never counted into one number: a folder has the runs of one commit and one virtax."""
from collections import Counter
import json
from pathlib import Path
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "qemu")]
from cluster_judge import expected, judge, words
from judge import read


def runs(folder):
    return sorted(p.parent for p in folder.glob("*/cases.json"))


def made_by(root):
    """The commit of the test, and what `vx version` said, of every round in this run."""
    rows = [row for path in root.glob("*/meta.json") for row in read(path)[0]]
    return {(row["provenance"]["commit"], row["virtax"]) for row in rows}


def spread(values):
    """The middle one and the largest one."""
    values = [v for v in values if v is not None]
    return (statistics.median(values), max(values), len(values)) if values else (None, None, 0)


def numbers(name, found, commit):
    machines = [m for f in found for m in f["machines"].values()]
    kept = [f["kept"] for f in found]
    lines = {"runs": (len(found), "runs", len(found), None),
             "went-on": (sum(kept), "machines", len(machines), min(kept)),
             "marker-kept": (sum(m["disk_survived"] is True for m in machines), "machines", len(machines), None),
             "met-request": (sum(f["met"].get("request", 0) for f in found), "machines", len(machines), None),
             "met-guest-line": (sum(f["met"].get("guest_line", 0) for f in found), "machines", len(machines), None)}
    for key, values in (("silent-s", [m["silence_ms"] / 1000 for m in machines if m["verdict"] == "PASS"]),
                        ("started-again-s", [m["again_ms"] / 1000 for m in machines if m["again_ms"] is not None]),
                        ("last-panic-s", [f["times"].get("last panic") for f in found]),
                        ("leader-s", [f["times"].get("leader") for f in found]),
                        ("machine-age-s", [m["age_s"] for m in machines]),
                        ("server-up-s", [s for f in found for s in f["up_s"].values()])):
        middle, worst, n = spread(values)
        if n:
            lines[key] = (round(middle, 1), "seconds", n, round(worst, 1))
    return ["FACT " + json.dumps(dict(id=f"{name}-{key}", value=value, unit=unit, n=n, worst=worst, commit=commit, run=name))
            for key, (value, unit, n, worst) in lines.items()]


def summary(folder):
    found = {root: judge(root) for root in runs(folder)}
    makers = set().union(*map(made_by, found))
    if len(makers) != 1:
        raise ValueError(f"{folder}: {len(makers)} different programs made these runs")
    (commit, virtax), = makers
    ends = Counter(f["verdict"] for f in found.values())
    lines = [f"{folder.name}: {len(found)} {"crash" if len(found) == 1 else "crashes"}, {virtax} Tests at {commit}: "
             + ", ".join(f"{n} {end}" for end, n in sorted(ends.items())), ""]
    for root, one in found.items():
        lines += [f"run {root.name}, " + ("as planned" if expected(one) else "NOT as planned"), words(one), ""]
    return "\n".join(lines + numbers(folder.name, list(found.values()), commit)) + "\n"


def main(argv):
    check, folders = argv[:1] == ["--check"], [Path(a) for a in argv if a != "--check"]
    if not folders or not all(runs(f) for f in folders):
        print(__doc__, file=sys.stderr)
        return 2
    good = True
    for folder in folders:
        text, target = summary(folder), folder / "summary.txt"
        if check:
            same = target.is_file() and target.read_text() == text
            print(f"{target}: " + ("as the files of its runs say" if same else "differs from the files of its runs"))
            good &= same
        else:
            target.write_text(text)
            print(text, end="")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
