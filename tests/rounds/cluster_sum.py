"""Counts the recorded crashes of three servers, from the files of each run alone.

  cluster_sum.py <folder>               reads every run in it (cluster_judge.py judges it once more) and writes summary.txt
                                        there: what became of each machine, and the numbers that a text may name, as
                                        tests/facts.py wants them. A run is a folder, or a packed one: <run>.tar.xz
  cluster_sum.py --check <folder>       ends with 1 if summary.txt says something else
  cluster_sum.py --pack <from> <to>     packs each run into the new folder <to>, after judge.py and recheck.go read every
                                        round of it and agreed, and writes summary.txt there

Runs with different programs are never counted into one number: a folder has the runs of one commit and one virtax."""
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path
import statistics
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "qemu")]
from cluster_judge import expected, judge, words
from judge import read
import record


@contextmanager
def runs(folder):
    """Every run in there, by its name. A packed one is unpacked for this time."""
    with tempfile.TemporaryDirectory() as d:
        for packed in folder.glob("*.tar.xz"):
            with tarfile.open(packed) as tar:
                tar.extractall(d, filter="data")
        found = sorted((p.parent for place in (folder, Path(d)) for p in place.glob("*/cases.json")), key=lambda p: p.name)
        if not found or len({p.name for p in found}) != len(found):
            raise ValueError(f"{folder} has no runs, or one twice")
        yield found


def pack(source, target):
    target.mkdir(parents=True)
    with runs(source) as found, tempfile.TemporaryDirectory() as d:
        checker = record.build(Path(d) / "recheck")
        for run in found:
            for i, trial in enumerate(json.loads((run / "cases.json").read_text())):
                record.pack(run / f"{trial['round']}-{trial['case']}", Path(d) / f"run-{run.name}-{i}", checker)
            with tarfile.open(target / (run.name + ".tar.xz"), "x:xz") as tar:
                tar.add(run, run.name, filter=plain)


def plain(member):
    """Who made it and when is not a part of it."""
    member.uid = member.gid = member.mtime = 0
    member.uname = member.gname = ""
    return member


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
    with runs(folder) as roots:
        found = {root: judge(root) for root in roots}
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
    if len(argv) == 3 and argv[0] == "--pack":
        pack(*map(Path, argv[1:]))
        argv = argv[2:]
    check, folders = argv[:1] == ["--check"], [Path(a) for a in argv if a != "--check"]
    if not folders:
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
