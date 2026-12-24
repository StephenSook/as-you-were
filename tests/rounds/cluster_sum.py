"""Counts the recorded crashes of three servers, from the files of each run alone.

  cluster_sum.py <folder>               reads every run in it (cluster_judge.py judges it once more) and writes summary.txt
                                        there: what became of each machine, and the numbers that a text may name, as
                                        tests/facts.py wants them. A run is a folder, or a packed one: <run>.tar.xz.
                                        With both of one name, the folder has to hold what the packed one holds
  cluster_sum.py --check <folder>       ends with 1 if summary.txt says something else
  cluster_sum.py --pack <from> <to>     packs each run into the new folder <to>, after judge.py and recheck.go read every
                                        round of it and agreed, and writes summary.txt there

Runs with different programs are never counted into one number: a folder has the runs of one commit and one virtax.
Every run that was started is in its folder. One that broke off, so that nothing is known of any machine after a crash, is
shown with what it broke off at. It counts as started and is in no other number."""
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


def contents(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def unpack(packed, place):
    """The run of one archive, in a new folder of its own. An archive holds the files of the run that it is named after and
    nothing else, and each of them once: so none can write over what another one held."""
    name = packed.name.removesuffix(".tar.xz")
    with tarfile.open(packed) as tar:
        members = tar.getmembers()
        for member in members:
            parts = member.name.split("/")
            if parts[0] != name or {"", ".", ".."} & set(parts) or not (member.isfile() or member.isdir()):
                raise ValueError(f"{packed} holds {member.name}, which is no file of run {name}")
        if len({member.name for member in members}) != len(members) or f"{name}/cases.json" not in tar.getnames():
            raise ValueError(f"{packed} has a file twice, or is no run")
        place.mkdir()
        tar.extractall(place, filter="data")
    return place / name


@contextmanager
def runs(folder):
    """Every run in there, by its name. A packed one is unpacked for this time."""
    with tempfile.TemporaryDirectory() as d:
        found = {p.parent.name: p.parent for p in folder.glob("*/cases.json")}
        for n, packed in enumerate(sorted(folder.glob("*.tar.xz"))):
            run = unpack(packed, Path(d) / str(n))
            if (folder / run.name).is_dir() and contents(folder / run.name) != contents(run):
                raise ValueError(f"{folder / run.name} is not what {packed.name} holds")
            found[run.name] = run
        if not found:
            raise ValueError(f"{folder} has no runs")
        yield [run for _, run in sorted(found.items())]


def pack(source, target):
    target.mkdir(parents=True)
    with runs(source) as found, tempfile.TemporaryDirectory() as d:
        checker = record.build(Path(d) / "recheck")
        for run in found:
            whole = not broke_off(judge(run))
            for i, trial in enumerate(json.loads((run / "cases.json").read_text())):
                path = run / f"{trial['round']}-{trial['case']}"
                if whole or all((path / name).is_file() for name in record.RAW):
                    record.pack(path, Path(d) / f"run-{run.name}-{i}", checker)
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


def broke_off(found):
    return {m["verdict"] for m in found["machines"].values()} <= {"INCOMPLETE"}


def broken(root, found):
    """Which rounds had no end, and by which error. What was not begun has no line."""
    at = [f"{row['round']}-{row['case']} {row['observed']}" for row in read(root / "rounds.jsonl")[0]
          if row["verdict"] != "PASS"]
    return (f"It broke off at {', '.join(at) or 'nothing that a round tells'}. It is in no number below.\n"
            f"{found['verdict']}: not shown: {', '.join(found['gaps'])}")


def spread(values):
    """The middle one and the largest one."""
    values = [v for v in values if v is not None]
    return (statistics.median(values), max(values), len(values)) if values else (None, None, 0)


def went_down(found):
    """The machines whose own server crashed, by their number."""
    return {i: m for i, m in found["machines"].items() if m["case"] != "live"}


def unread(name, found):
    """The machines of a run of which it is not known what of their confirmed writes the disk had after the crash."""
    return [f"run {name}, machine {i}: " + ("nobody knows what was confirmed, so it is in no number of writes"
                                            if m["confirmed"] is None else
                                            f"its disk could not be read, so its {m['confirmed']} confirmed writes count as not kept")
            for i, m in went_down(found).items() if None in (m["confirmed"], m["on_disk"])]


def numbers(name, found, commit):
    started, found = len(found), [f for f in found if not broke_off(f)]
    # Those whose own server crashed. The others were only asked meanwhile, and have numbers of their own.
    crashed = [list(went_down(f).values()) for f in found]
    machines = [m for of_one_run in crashed for m in of_one_run]
    beside = [m for f in found for m in f["machines"].values() if m["case"] == "live"]
    kept = [sum(m["verdict"] == "PASS" for m in of_one_run) for of_one_run in crashed]
    # A write that was on its way can be on the disk too. Of a disk that nobody could read, none counts as kept, and all that
    # were confirmed to it stay in the n.
    looked = [dict(m, on_disk=m["on_disk"] or 0) for m in machines if m["confirmed"] is not None]
    lines = {"runs": (len(found), "runs", started, None),
             "went-on": (sum(kept), "machines", len(machines), min(kept, default=None)),
             "marker-kept": (sum(m["disk_survived"] is True for m in machines), "machines", len(machines), None),
             "disks-read": (sum(m["on_disk"] is not None for m in machines), "machines", len(machines), None),
             "confirmed-on-disk": (sum(min(m["on_disk"], m["confirmed"]) for m in looked), "writes",
                                   sum(m["confirmed"] for m in looked), None),
             "confirmed-before-on-disk": (sum(min(m["on_disk"], m["confirmed_before"] or 0) for m in looked), "writes",
                                          sum(m["confirmed_before"] or 0 for m in looked), None),
             "confirmed-before-order-on-disk": (
                 sum(min(m["on_disk"], m["confirmed_before_order"] or 0) for m in looked), "writes",
                 sum(m["confirmed_before_order"] or 0 for m in looked), None),
             "met-request": (sum(f["met"].get("request", 0) for f in found), "machines", len(machines), None),
             "met-guest-line": (sum(f["met"].get("guest_line", 0) for f in found), "machines", len(machines), None)}
    if beside:
        lines["beside-went-on"] = (sum(m["verdict"] == "PASS" for m in beside), "machines", len(beside), None)
        lines["beside-answered"] = (sum(m["answered_beside"] for m in beside), "questions",
                                    sum(m["asked_beside"] for m in beside), None)
        middle, worst, n = spread([m["longest_wait_ms"] for m in beside])
        lines["beside-slowest-ms"] = (middle, "milliseconds", n, worst)
        lines["called-dead"] = (sum(len(f["gave_up"]) for f in found), "servers", sum(len(f["back"]) for f in found), None)
    # From the order to crash until virtax's worker on that server runs again.
    worker = [f["times"].get(f"server {n} virtax") for f in found for n in f["back"] if beside and n != "1"]
    for key, values in (("beside-pause-s", [m["longest_pause_ms"] / 1000 for m in beside]), ("worker-s", worker),
                        ("silent-s", [m["silence_ms"] / 1000 for m in machines if m["verdict"] == "PASS"]),
                        ("started-again-s", [m["again_ms"] / 1000 for m in machines if m["again_ms"] is not None]),
                        ("wrote-s", [m["wrote_ms"] / 1000 for m in machines if m["wrote_ms"] is not None]),
                        ("last-panic-s", [f["times"].get("last panic") for f in found]),
                        ("leader-s", [f["times"].get("leader") for f in found]),
                        ("machine-age-s", [m["age_s"] for m in machines]),
                        ("server-up-s", [s for f in found for s in f["up_s"].values()])):
        middle, worst, n = spread(values)
        if n:
            lines[key] = (round(middle, 1), "seconds", n, round(worst, 1))
    middle, worst, n = spread([f["load"] for f in found])
    if n:
        lines["load-before"] = (round(middle, 2), "load", n, round(worst, 2))
    return ["FACT " + json.dumps(dict(id=f"{name}-{key}", value=value, unit=unit, n=n, worst=worst, commit=commit, run=name))
            for key, (value, unit, n, worst) in lines.items()]


def name_of(folder):
    """The runs of one question can lie side by side in one folder. The names of their numbers begin with its name."""
    parts = folder.resolve().parts
    return "-".join(parts[parts.index("results") + 1:]) if "results" in parts else folder.name


def summary(folder):
    with runs(folder) as roots:
        found = {root: judge(root) for root in roots}
        makers = set().union(*map(made_by, found))
        said = {root: broken(root, one) if broke_off(one) else words(one) for root, one in found.items()}
    if len(makers) != 1:
        raise ValueError(f"{folder}: {len(makers)} different programs made these runs")
    (commit, virtax), = makers
    ends = Counter(f["verdict"] for f in found.values())
    lines = [f"{name_of(folder)}: {len(found)} {"run" if len(found) == 1 else "runs"}, {virtax} Tests at {commit}: "
             + ", ".join(f"{n} {end}" for end, n in sorted(ends.items())), ""]
    for root, one in found.items():
        lines += [f"run {root.name}, " + ("as planned" if expected(one) else "NOT as planned"), said[root],
                  *([] if broke_off(one) else unread(root.name, one)), ""]
    return "\n".join(lines + numbers(name_of(folder), list(found.values()), commit)) + "\n"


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
