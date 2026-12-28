#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The numbers of this folder that a text may name, one FACT line for each. counted.py [<folder>]

It takes the rounds from results/rented-4/count.py, which was public before the first of these crashes, and asks two more things of
the files: what `raise status` said right before each order (right.txt) and in the second Linux after it (raise-status-after.txt)."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
BUILD = "0c6fcfa0f832384c4eae844b706a80969fa05be1"
ANSWER = "protected against a crash of this server's Linux: "


def fact(name, value, unit, n, worst=None):
    print("FACT " + json.dumps({"id": f"rented-5-{name}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": BUILD, "run": "python3 results/rented-5/counted.py"}))


def main(folder):
    sys.dont_write_bytecode = True
    its = importlib.util.spec_from_file_location("count", HERE.parent / "rented-4/count.py")
    count = importlib.util.module_from_spec(its)
    its.loader.exec_module(count)
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        code = count.main(folder)
    said = said.getvalue()
    if code or f"build {BUILD}" not in (folder / "what.txt").read_text(encoding="utf-8"):
        sys.exit("count.py says that something is wrong, or the build is another one: no number is made")
    went, of, least, whole = re.search(r"^after 10: (\d+) of (\d+) went on, at least ([\d.]+) of 100; (\d+) whole", said, re.M).groups()
    fact("went-on", int(went), "crashes of a real server after which the machine went on", int(of))
    fact("whole", int(whole), "rounds in which everything beside the judged machine was right too", int(of))
    fact("least", float(least), "% of such crashes, the lower end of the 95% interval (Clopper-Pearson)", int(of))
    short, long, half = re.search(r"silent for (\d+) to (\d+) ms, half of them for ([\d.]+) ms", said).groups()
    fact("silent", int(long), "ms that the caller heard nothing, the longest of the rounds, worst: the shortest", int(of), int(short))
    fact("silent-half", float(half), "ms that the caller heard nothing, in half of the rounds this long or less", int(of))
    for load, good, all_ in re.findall(r"^  (idle|net|disk|eight): (\d+) of (\d+) went on$", said, re.M):
        fact(load, int(good), f"crashes with the load {load} after which the machine went on", int(all_))
    rounds = [line.split()[0] for line in (folder / "order.txt").read_text(encoding="utf-8").splitlines()]
    before = [(folder / name / "right.txt").read_text(encoding="utf-8").splitlines()[1] == "status 0" for name in rounds]
    after = [(folder / name / "raise-status-after.txt").read_text(encoding="utf-8").splitlines()[0] for name in rounds]
    if not all(line in (ANSWER + "yes", ANSWER + "no") for line in after):
        sys.exit("raise status said something else after a crash: no number is made")
    fact("said-yes-before", sum(before), "rounds in which raise status said yes right before the order", len(rounds))
    fact("said-no-after", after.count(ANSWER + "no"), "rounds in which raise status said no in the second Linux after the crash", len(rounds))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
