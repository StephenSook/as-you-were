"""What the verdict.json files that the runs of this folder wrote as they ended say, and the runs in the scan window.

  python3 results/cluster-spread/verdicts.py           prints it
  python3 results/cluster-spread/verdicts.py --check   ends with 1 if verdicts.txt beside this file says something else

Each run of ours wrote its verdict.json with the tests of commit 0c6fcfa0f832, when it ended. It is in the archive of the run.
orders.txt says when each run began and ended, and the load of the computer then.

The scan window: on the same computer, another job scanned the whole repository for secrets, with 4 processors at the lowest
priority, at some time between about 01:30 and 02:40 UTC. The runs that began at or after 01:30:00 and ended by 02:40:00 are
held against the other runs of ours. A run without a verdict.json is in neither group."""
import json
from pathlib import Path
import re
import statistics
import sys
import tarfile

HERE = Path(__file__).resolve().parent
WINDOW = ("01:30:00", "02:40:00")


def seconds(clock):
    hours, minutes, secs = map(int, clock.split(":"))
    return hours * 3600 + minutes * 60 + secs


def played(text):
    """When each run began and ended, by the lines of the program in orders.txt, and the load as it began."""
    began, ended, load = {}, {}, {}
    for line in text.splitlines():
        if found := re.fullmatch(r"  (\d\d:\d\d:\d\d) (\S+) begins, load ([\d.]+) .*", line):
            began[found[2]], load[found[2]] = found[1], float(found[3])
        elif found := re.fullmatch(r"  (\d\d:\d\d:\d\d) (\S+) ended with \d+", line):
            ended[found[2]] = found[1]
    return began, ended, load


def verdicts(folder):
    """The verdict.json of each run in the archives of a folder, by the name of the run."""
    found = {}
    for path in sorted(folder.glob("*.tar.xz")):
        name = path.name.removesuffix(".tar.xz")
        with tarfile.open(path) as tar:
            if f"{name}/verdict.json" in tar.getnames():
                found[name] = json.loads(tar.extractfile(f"{name}/verdict.json").read())
    return found


def by_number(names):
    return sorted(names, key=lambda name: int(name.rsplit("-", 1)[1]))


def report(here=HERE):
    began, ended, load = played((here / "orders.txt").read_text())
    lines = []
    for folder, called in (("ours-0c6fcfa0f832", "run-"), ("plain-0.1.19", "plain-")):
        runs = verdicts(here / folder)
        none = by_number(set(n for n in began if n.startswith(called)) - set(runs))
        lines += [f"{folder}: {len(runs)} verdict.json files, {sum(v['verdict'] == 'PASS' for v in runs.values())} PASS; "
                  f"machines that went on {sum(v['kept'] for v in runs.values())} of {sum(v['of'] for v in runs.values())}; "
                  f"rounds that count {sum(m['counts'] for v in runs.values() for m in v['machines'].values())}; "
                  f"new machines that answered {sum(bool(v['new'] and v['new']['answered']) for v in runs.values())}",
                  f"{folder}: runs without a verdict.json: {' '.join(none) or 'none'}"]
    runs = verdicts(here / "ours-0c6fcfa0f832")
    inside = [n for n in runs if seconds(began[n]) >= seconds(WINDOW[0]) and seconds(ended[n]) <= seconds(WINDOW[1])]
    for name, group in (("in the window", inside), ("the others", [n for n in runs if n not in inside])):
        longest = [max(m["silence_ms"] for m in runs[n]["machines"].values()) for n in group]
        middle = [statistics.median(m["silence_ms"] for m in runs[n]["machines"].values()) for n in group]
        lines.append(f"{name}: {len(group)} runs ({' '.join(by_number(group))}): the median of each run's longest silence "
                     f"{statistics.median(longest)} ms, the median of the runs' medians {statistics.median(middle)} ms, the "
                     f"median load as a run began {statistics.median(load[n] for n in group)}, the median time of a run "
                     f"{statistics.median(seconds(ended[n]) - seconds(began[n]) for n in group)} s")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    text = report()
    if sys.argv[1:] == ["--check"]:
        same = (HERE / "verdicts.txt").read_text() == text
        print("verdicts.txt: " + ("as the files say" if same else "differs from the files"))
        raise SystemExit(0 if same else 1)
    print(text, end="")
