#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What came out of each run of the makers' script here, counted from what it printed. counted.py [<this folder>]

runs.txt names every computer that was asked to play, with its run on GitHub: the trials, and those of the count, 1 and up. For each arm this reads
printed.txt again: the verdict of the script, PASS or FAIL, and its lines with "ok:", "FAILED:" and "is left out". It gives no verdict of its own.
An arm without a verdict is "no result", with the reason that runs.txt gives. arm.json, which the run itself wrote beside it, has to say the same.
Two readings stand beside it and decide nothing. programs.txt: whether the programs that ran are those of the release. stop.txt: how long virtax's storage
server took to end when the script took everything down, and whether it ended with something that was not in the pool yet.
Exit code: 0 counted, 2 something is missing or two files say two things. Then nothing is counted."""
from datetime import datetime
import json
from pathlib import Path
import re
import sys

COMMIT = "969a6ec051156c0d8bfe14d3482b19eb4f185a34"
NAMES = {"plain": "virtax alone", "ours": "my build"}
VERDICT = re.compile(r"PASS|FAIL \(\d+\)")
LINE = re.compile(r"\d\d:\d\d:\d\d (ok|FAILED|known): (.*)")
RUN = "virtax/installer/try/hosts-proof single, see results/hosts-proof/README.md"


def stop(why):
    print(f"NOT COUNTED: {why}")
    raise SystemExit(2)


def arm(folder):
    """The verdict of one run of the script, or None, and its lines of each kind."""
    if not (folder / "printed.txt").is_file():
        return None, [], [], []
    lines = (folder / "printed.txt").read_text(encoding="utf-8").splitlines()
    verdicts = [line for line in lines if VERDICT.fullmatch(line)]
    if len(verdicts) > 1:
        stop(f"{folder.parent.name}/{folder.name} has {len(verdicts)} verdicts")
    said = [found.groups() for found in map(LINE.fullmatch, lines) if found]
    ok, failed = ([what for kind, what in said if kind == one] for one in ("ok", "FAILED"))
    out = [what for kind, what in said if kind == "known" and what.endswith(" is left out")]
    verdict = verdicts[0] if verdicts else None
    if verdict:
        beside = json.loads((folder / "arm.json").read_text(encoding="utf-8"))
        wanted = {"arm": folder.name, "last": verdict, "ok": len(ok), "failed": len(failed), "left_out": len(out)}
        if {name: beside[name] for name in wanted} != wanted:
            stop(f"{folder.parent.name}/{folder.name}: arm.json does not say what printed.txt says")
        if (verdict == "PASS") != (not failed):
            stop(f"{folder.parent.name}/{folder.name}: {verdict}, with {len(failed)} lines FAILED")
    return verdict, ok, failed, out


def ending(folder):
    """How many seconds the storage server took to end, and whether something was left that the pool did not have. None where the log does not say it."""
    lines = (folder / "stop.txt").read_text(encoding="utf-8").splitlines() if (folder / "stop.txt").is_file() else []
    at = {word: [datetime.fromisoformat(line.split()[0]) for line in lines if f"{word} virtax-storage.service" in line] for word in ("Stopping", "Stopped")}
    if [len(times) for times in at.values()] != [1, 1]:
        return None
    return (at["Stopped"][0] - at["Stopping"][0]).total_seconds(), any("stopping with layers not yet in the pool" in line for line in lines)


def programs(folder):
    """How many of virtax's programs were read while they ran. Each has to be the one of the release."""
    lines = (folder / "programs.txt").read_text(encoding="utf-8").splitlines() if (folder / "programs.txt").is_file() else []
    read = [line for line in lines if line != "not read"]
    if wrong := [line for line in read if not re.fullmatch(r"virtax-[a-z]+ [0-9a-f]{64} as in the release", line)]:
        stop(f"{folder.parent.name}/{folder.name}: {wrong[0]}")
    return len(read)


def main(here):
    rows = [line.split("\t") for line in (here / "runs.txt").read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    if not rows or any(len(row) != 5 for row in rows):
        stop("runs.txt has a line without its five fields")
    folders = {path.name for path in here.iterdir() if path.is_dir() and path.name != "__pycache__"}
    if strange := folders - {row[0] for row in rows}:
        stop(f"runs.txt does not name {', '.join(sorted(strange))}")
    passed, judged, both = dict.fromkeys(NAMES, 0), dict.fromkeys(NAMES, 0), 0
    ends = {which: [] for which in NAMES}
    asked = [row[0] for row in rows if not row[0].startswith("trial-")]
    for name, _run, processor, ping, note in rows:
        print(f"{name}: {processor}; pings: {ping}{'; ' + note if note != '-' else ''}")
        results = 0
        for which, said in NAMES.items():
            verdict, ok, failed, out = arm(here / name / which)
            print(f"  {said:12}  {verdict or 'no result'}, {len(ok)} ok, {len(failed)} failed, {len(out)} left out")
            for what in failed:
                print(f"                FAILED: {what}")
            if verdict:
                end, read = ending(here / name / which), programs(here / name / which)
                took = "not in the log" if end is None else f"{end[0]:.1f} s" + (", with something left that was not in the pool yet" if end[1] else "")
                print(f"                programs read while they ran: {read or 'none'}; the storage server's end: {took}")
                if name in asked and end:
                    ends[which].append(end)
            results += verdict is not None
            if name in asked and verdict:
                judged[which] += 1
                passed[which] += verdict == "PASS"
        both += name in asked and results == 2
    print()
    print(f"The count: {len(asked)} computers, {both} of them with a verdict in both arms. The trials are not in it.")
    for which, said in NAMES.items():
        print(f"  {said:12}  PASS {passed[which]} of {judged[which]}, no result {len(asked) - judged[which]}")
    print("The storage server's end, when the script stopped virtax's control plane before it:")
    for which, said in NAMES.items():
        if ends[which]:
            print(f"  {said:12}  something was left in {sum(left for _, left in ends[which])} of {len(ends[which])}, the longest end took {max(took for took, _ in ends[which]):.1f} s, the shortest {min(took for took, _ in ends[which]):.1f} s")
    print()
    for which, unit in (("plain", "with virtax v0.1.19 alone"), ("ours", "with the virtax of the build that I hand in")):
        if judged[which]:
            print("FACT " + json.dumps({"id": f"hosts-proof-{which}-passed", "value": passed[which], "n": judged[which], "worst": None, "commit": COMMIT, "run": RUN,
                                        "unit": f"runs of the makers' own proof of a release that gave a verdict, {unit}, those that said PASS"}))
        if ends[which]:
            print("FACT " + json.dumps({"id": f"hosts-proof-{which}-left-at-stop", "value": sum(left for _, left in ends[which]), "n": len(ends[which]), "worst": None, "commit": COMMIT,
                                        "run": RUN, "unit": f"of these runs {unit}, those in which the storage server ended with something that was not in the pool yet"}))
    if asked:
        print("FACT " + json.dumps({"id": "hosts-proof-no-result", "value": 2 * len(asked) - sum(judged.values()), "n": 2 * len(asked), "worst": None, "commit": COMMIT,
                                    "run": RUN, "unit": "of the runs of the makers' own proof that the plan asked for, in both arms, those without a verdict"}))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent)
