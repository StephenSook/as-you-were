#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What came out of each run of the makers' script here, counted from what it printed. counted.py [<this folder>]

runs.txt names every computer that was asked to play, with its run on GitHub: the trials, those of the count (1 to 10), and those of the second series,
which plays on two kinds of AMD processor alone (amd-1 and up). A computer that was asked and did not play is named too. For each arm this reads
printed.txt again: the verdict of the script, PASS or FAIL, and its lines with "ok:", "FAILED:" and "is left out". It gives no verdict of its own.
An arm without a verdict is "no result", with the reason that runs.txt gives. arm.json, which the run itself wrote beside it, has to say the same.
Two readings stand beside it and decide nothing. programs.txt: whether the programs that ran are those of the release. stop.txt: how long virtax's storage
server took to end when the script took everything down, and whether it ended with something that was not in the pool yet.
The counter was public before the first run of the count. The lines for each processor and the second series were added after it.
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
KINDS = (  # of the checks that failed, by the words of the script
    ("a new size is not seen inside in 15 s", r"resized to \d"),
    ("a machine is not there or does not answer, and the script ends", r"no machine m\d"),
    ("the first try at a public port is refused", r"public port \d+ of m1 answers: curl: \(7\)"),
    ("the machine's count is empty or not there after a wake or in a machine from a point", r".*: note \w*, counter "),
)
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


def series(rows, seen, name, title, fact):
    """The sums of one series, for all its computers and for each kind of processor, and its FACT lines."""
    asked = [row for row in rows if re.fullmatch(name, row[0])]
    if not asked:
        return []
    play = [row[0] for row in asked if row[4] != "not played"]
    kinds = {row[0]: row[2].split(",")[0] for row in asked}
    both = sum(all(seen[one, which]["verdict"] for which in NAMES) for one in play)
    print(f"{title}: {len(asked)} computers, {len(play)} of them played, {both} with a verdict in both arms.")
    facts = []

    def put(tail, value, n, unit):
        facts.append("FACT " + json.dumps({"id": f"{fact}-{tail}", "value": value, "n": n, "worst": None, "commit": COMMIT, "run": RUN, "unit": unit}))

    of = {"plain": "with virtax v0.1.19 alone", "ours": "with the virtax of the build that I hand in"}
    for which, said in NAMES.items():
        judged = [one for one in play if seen[one, which]["verdict"]]
        passed = [one for one in judged if seen[one, which]["verdict"] == "PASS"]
        print(f"  {said:12}  PASS {len(passed)} of {len(judged)}, no result {len(play) - len(judged)}")
        put(f"{which}-passed", len(passed), len(judged), f"runs of the makers' own proof of a release that gave a verdict, {of[which]}, those that said PASS")
        for kind in sorted({kinds[one] for one in play}):
            here = [one for one in judged if kinds[one] == kind]
            print(f"      {kind + ':':28} PASS {sum(one in passed for one in here)} of {len(here)}")
        for tail, words, those in (("intel", "Intel", "a processor by Intel"), ("9v45", "AMD EPYC 9V45", "an AMD EPYC 9V45"), ("9v74", "AMD EPYC 9V74", "an AMD EPYC 9V74")):
            here = [one for one in judged if kinds[one].startswith(words)]
            if here and len(here) < len(judged):
                put(f"{which}-passed-{tail}", sum(one in passed for one in here), len(here), f"of these runs {of[which]}, those on {those} that said PASS")
    print("  Which checks failed, and in how many of the runs with a verdict:")
    for what, words in (*KINDS, ("something else", None)):
        has = {which: sum(any(re.match(words, one) if words else not any(re.match(of, one) for _, of in KINDS) for one in seen[name, which]["failed"]) for name in play if seen[name, which]["verdict"])
               for which in NAMES}
        print(f"      {what}: virtax alone {has['plain']}, my build {has['ours']}")
    lost = sum(not seen[one, which]["verdict"] for one in play for which in NAMES)
    put("no-result", lost, 2 * len(play), "of the runs of the makers' own proof on the computers that played, in both arms, those without a verdict")
    print("  The storage server's end, when the script had stopped virtax's control plane before it:")
    for which, said in NAMES.items():
        ends = [seen[one, which]["end"] for one in play if seen[one, which]["end"]]
        if ends:
            left = sum(some for _, some in ends)
            print(f"  {said:12}  something was left in {left} of {len(ends)}, the longest end took {max(ends)[0]:.1f} s, the shortest {min(ends)[0]:.1f} s")
            put(f"{which}-left-at-stop", left, len(ends), f"of these runs {of[which]}, those in which the storage server ended with something that was not in the pool yet")
    print()
    return facts


def main(here):
    rows = [line.split("\t") for line in (here / "runs.txt").read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    if not rows or any(len(row) != 5 for row in rows) or len({row[0] for row in rows}) != len(rows):
        stop("runs.txt has a line without its five fields, or a computer twice")
    if strange := [row[0] for row in rows if not re.fullmatch(r"trial-\d+|\d+|amd-\d+", row[0])]:
        stop(f"runs.txt has a computer of no series: {strange[0]}")
    folders = {path.name for path in here.iterdir() if path.is_dir() and path.name != "__pycache__"}
    if strange := folders ^ {row[0] for row in rows if row[4] != "not played"}:
        stop(f"runs.txt and the folders differ: {', '.join(sorted(strange))}")
    seen = {}
    for name, _run, processor, ping, note in rows:
        if note == "not played":
            print(f"{name}: {processor}; not played")
            continue
        print(f"{name}: {processor}; pings: {ping}{'; ' + note if note != '-' else ''}")
        for which, said in NAMES.items():
            verdict, ok, failed, out = arm(here / name / which)
            end, read = (ending(here / name / which), programs(here / name / which)) if verdict else (None, 0)
            seen[name, which] = {"verdict": verdict, "end": end, "failed": failed}
            print(f"  {said:12}  {verdict or 'no result'}, {len(ok)} ok, {len(failed)} failed, {len(out)} left out")
            for what in failed:
                print(f"                FAILED: {what}")
            if verdict:
                took = "not in the log" if end is None else f"{end[0]:.1f} s" + (", with something left that was not in the pool yet" if end[1] else "")
                print(f"                programs read while they ran: {read or 'none'}; the storage server's end: {took}")
    print()
    facts = series(rows, seen, r"\d+", "The count (the trials are not in it)", "hosts-proof")
    facts += series(rows, seen, r"amd-\d+", "The second series, on two kinds of AMD processor alone", "hosts-proof-amd")
    print("\n".join(facts))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent)
