"""Which runs were ordered before they began, and which of them a folder shows. Both ways: a run that nobody ordered is
refused, and so is a list of which one is not there without a word on why.

A series has a file orders.txt beside its runs, or one folder above them when two series share one. One that has its own is
held against that one alone. A series that neither list knows is refused. People can read the list, and these lines of it are
read here:

  written at 04:58:36.518, or a line in which such a time stands: when the list below it was written
  written on 27 December 2026 at 18:16:31   the same, for a list written on another day than that of its runs
  tests of commit 0123abc           in that line or below it: with which tests the list was played
    <name> ours NEW ...               a run of the list, as tests/rounds/three.sh takes it (ours, plain, ways, page,
                                      elsewhere, away or away-crash)
    04:58:36 <name> begins, ...       what the program that works through the list wrote down
    05:03:20 <name> ended with 0
    <name> is not here: <why>         a run of the list that the folder does not show
    <name> broke off: <why>           one that the folder shows, and that has no end
    <name> was held back: <why>       one that did not begin with this list, so that a later list can order it again
    From here on it is 27 December 2026.   the times below are of that day. The first date in the list is that of those above

The run itself says which one it is: its machines are named after it, and virtax wrote down when it made them."""
from datetime import datetime
import json
from pathlib import Path
import re
import tarfile

TIME = r"\d\d:\d\d:\d\d"


def the_day(words):
    return datetime.strptime(words, "%d %B %Y").date().isoformat()


def read(path):
    """Every ordered run: when its list was written, when it began and ended and with what, or why it is not shown."""
    text, runs, written, tests = path.read_text(), {}, None, None
    day = the_day(re.search(r"\b\d+ [A-Z][a-z]+ \d{4}\b", text)[0])
    for line in text.splitlines():
        on = re.search(rf"\bwritten on (\d+ [A-Za-z]+ \d{{4}}) at ({TIME})\b", line)
        if at := re.search(rf"\b{TIME}\.\d+", line):
            written, tests = f"{day}T{at[0]}", None
        elif on:
            written, tests = f"{the_day(on[1])}T{on[2]}", None
        if with_these := re.search(r"\btests of commit ([0-9a-f]{7,40})\b", line, re.IGNORECASE):
            tests = with_these[1]
        if at or on:
            continue
        if found := re.match(r"  From here on it is (.+)\.$", line):
            if (later := the_day(found[1])) <= day:
                raise ValueError(f"{path}: {later} does not come after {day}")
            day = later
        elif found := re.match(r"  (\S+) +(?:ours|plain|ways|page|elsewhere|away|away-crash) NEW\b", line):
            if found[1] in runs or written is None:
                raise ValueError(f"{path}: {found[1]} was ordered twice, or nobody knows when")
            runs[found[1]] = dict(written=written, tests=tests)
        elif found := re.match(rf"  ({TIME}) (\S+) (?:(begins)|ended with (\d+))", line):
            runs[found[2]].update(dict(began=f"{day}T{found[1]}") if found[3] else
                                  dict(ended=f"{day}T{found[1]}", code=int(found[4])))
        elif found := re.match(r"  (\S+) was held back: .+", line):
            if len(runs[found[1]]) != 2:
                raise ValueError(f"{path}: {found[1]} began, so it was not held back")
            del runs[found[1]]
        elif found := re.match(r"  (\S+) (is not here|broke off): (.+)", line):
            runs[found[1]].update({"why" if found[2] == "is not here" else "broke": found[3]})
    return runs


def made(rows):
    """The name that the machines have from their run, and when virtax made the first of them."""
    machines = json.loads(rows.splitlines()[0])["said"]["ctl-1"]["machine"]
    # A run that broke off can have left its own ones behind, stopped.
    mine = [m for m in machines if m["name"] and m["phase"] != "stopped"]
    names = {m["name"].rsplit("-", 1)[0] for m in mine}
    if len(names) != 1:
        raise ValueError(f"machines of {len(names)} runs")
    return names.pop(), min(m["made"] for m in mine)


def shown(folder):
    """The runs in a folder, by the name that they have there."""
    found = {}
    for path in folder.glob("*.tar.xz"):
        name = path.name.removesuffix(".tar.xz")
        with tarfile.open(path) as tar:
            found[name] = made(tar.extractfile(f"{name}/control.jsonl").read())
    for path in folder.glob("*/control.jsonl"):
        found[path.parent.name] = made(path.read_bytes())
    return found


def match(folder):
    """Which ordered run each run of this folder is, with the code that it ended with. None if there is no list."""
    found = of_the_list(folder)
    return found and {name: (called, run["code"]) for name, (called, run) in found.items()}


def of_the_list(folder):
    """The same, with all that the list says of each run."""
    place = next((p for p in (folder, folder.parent) if (p / "orders.txt").is_file()), None)
    if place is None:
        return None
    runs, whose = read(place / "orders.txt"), {}
    beside = {p.parent.parent for p in place.glob("*/*/control.jsonl")} | {p.parent for p in place.glob("*/*.tar.xz")}
    shares = {series for series in beside if not (series / "orders.txt").is_file()} if place != folder else set()
    for series in {folder} | shares:
        for name, (called, at) in shown(series).items():
            mine = [n for n, run in runs.items() if Path(n).name == called and "ended" in run
                    and run["written"][:19] <= run["began"] <= at[:19] <= run["ended"]]
            if len(mine) != 1 or mine[0] in whose or "why" in runs[mine[0]]:
                raise ValueError(f"{series / name} is no run that {place / 'orders.txt'} has as one of its own")
            whose[mine[0]] = (series, name)
    if silent := [n for n, run in runs.items() if n not in whose and "why" not in run]:
        raise ValueError(f"{place / 'orders.txt'} does not say where {', '.join(silent)} is")
    return {name: (n, runs[n]) for n, (series, name) in whose.items() if series == folder}
