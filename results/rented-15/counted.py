#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The numbers of this page that another text may name, one FACT line for each, and a line for each of the five rounds. counted.py [<this folder>]

Written after the series, on 31 December 2026. It gives no new verdict. The rounds are judged as counted.py of rented-13 judges its own, because the
plan has the same rules: it is called here. The time of the installation and its steps are those of install/steps.tsv, from the first command to the
end of the first `raise status`. A step that no page told is marked NOT FROM THE PAGES there. Which files open for a user who is not root is from
rights.txt. How many rounds there have to be is read from before.md, the plan, and when one is not here, nothing is counted and the exit code is 2."""
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("rented_13", HERE.parent / "rented-13/counted.py")
rented_13 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rented_13)
from rounds import RAW, crashes_of, each, run, whole  # noqa: E402

COMMIT = "969a6ec051156c0d8bfe14d3482b19eb4f185a34"
FILES = ("word.txt", "third-count.txt", "third-count-repaired.txt", "rounds.jsonl", "logins.txt", "after-kernel.txt", "after-devices.txt", "after-raise-status.txt", *RAW)


def installed(folder):
    """The steps up to the first yes of raise status, and how long they took."""
    head, *rows = [line.split("\t") for line in (folder / "install/steps.tsv").read_text(encoding="utf-8").splitlines()]
    rows = [dict(zip(head, row)) for row in rows]
    last = next(at for at, row in enumerate(rows, 1) if row["command"].startswith("raise status"))
    begin, end = (datetime.strptime(when, "%Y-%m-%dT%H:%M:%SZ") for when in (rows[0]["begin"], rows[last - 1]["end"]))
    if rows[last - 1]["exit"] != "0" or "protected against a crash of this server's Linux: yes" not in (folder / "install/terminal.txt").read_text(encoding="utf-8"):
        sys.exit("raise status did not say yes, so there is no time of an installation")
    return rows[:last], int((end - begin).total_seconds())


def rights(folder):
    """For each place: how many files are below it, and how many of them open for a user who is not root. None for a place that is not there."""
    found = {}
    for part in re.split(r"^== ", (folder / "rights.txt").read_text(encoding="utf-8"), flags=re.M)[1:]:
        place, *lines = part.splitlines()
        opened = [int(line.split(": ")[1]) for line in lines if line.startswith("files that open: ")]
        found[place] = (sum(" regular " in line and line[0].isdigit() for line in lines), opened[0]) if opened else None
    return found


def main(folder):
    def fact(name, value, unit, n, worst=None):
        print("FACT " + json.dumps({"id": f"rented-15-{name}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": COMMIT, "run": "python3 results/rented-15/counted.py"}))

    paths, plan = whole(folder, files=FILES)
    many, server = crashes_of(folder), "of the third rented server, with a new system that the public pages alone had set up"
    rounds = each(lambda path: rented_13.of(path, many), paths)
    for one in rounds:
        print(f"round-{one['number']} {'held' if one['held'] else 'not held'}: " + ", ".join(
            f"crash {row['panic_utc'][:8]} on processor {row['processor']} of {row['of']}, silent {row['silent_ms']} and {row['listener_silent_ms']} ms, ready after {row['after_panic_ms']['protected'] / 1000:.1f} s"
            for row in one["rows"]) + f", beside it the repaired third counter: {one['repaired']}" + ("" if one["fits"] == "HELD" else f". Its files: {one['fits']}"))
    fact("rounds-held", sum(one["held"] for one in rounds), f"rounds of two crashes {server}, that are held by all three counters: both machines and their three connections went on", len(rounds))
    fact("crashes-held", sum(len(one["rows"]) for one in rounds if one["held"]), f"crashes {server}, in those rounds after which both machines and their three connections went on", sum(len(one["rows"]) for one in rounds))
    steps, seconds = installed(folder)
    fact("install-s", seconds, "s from the first command on the new system to the yes of raise status", 1)
    fact("install-untold", sum(row["where from"].startswith("NOT FROM THE PAGES") for row in steps), "of the steps from the first command to that yes, those that no page told", len(steps))
    opened = rights(folder)
    for name, places, what in (("keep", ("/keep", "/keep/machines", "/keep/worker"), "/keep, where my build keeps the machines"), ("etc", ("/etc/virtax",), "/etc/virtax"),
                               ("disk", ("/var/lib/virtax",), "/var/lib/virtax, what virtax keeps on the server's own disk"), ("run", ("/run/virtax",), "/run/virtax")):
        files = max(opened[place][0] for place in places)  # /keep has the two others in it
        fact(f"{name}-opens", max(opened[place][1] for place in places), f"of the files in {what}, those that open for a user who is not root", files)
    print(plan)


if __name__ == "__main__":
    run(main, Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
