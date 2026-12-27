#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The numbers of this folder that a text may name, one FACT line for each. counted.py [<folder>]

It counts nothing by itself: it runs count.py, which was public before the first crash, and takes its numbers out of
what that program prints. Two more come from the files of each round: how long after the question to raise the panic came
(right.txt, hold.txt), and whether the old connection of each tenth round went on (old.txt). Written after the rounds."""
import contextlib
import io
import json
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "de53afe1b208c09a2c00ff13f55d13dd59431939"


def fact(name, value, unit, n, worst=None):
    row = {"id": f"rented-4-{name}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": COMMIT,
           "run": "python3 results/rented-4/counted.py"}
    print("FACT " + json.dumps(row))


def main(folder):
    sys.path.insert(0, str(HERE))
    sys.dont_write_bytecode = True
    import count
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        code = count.main(folder)
    said = said.getvalue()
    if code or f"judge {COMMIT}" not in (folder / "what.txt").read_text(encoding="utf-8"):
        sys.exit("count.py says that something is wrong, or the build is another one: no number is made")
    parts = re.split(r"^after (\d+): ", said, flags=re.M)[1:]
    for place, text in zip(parts[::2], parts[1::2]):
        went, of, least, whole = re.match(r"(\d+) of (\d+) went on, at least ([\d.]+) of 100; (\d+) whole", text).groups()
        fact(f"went-on-after-{place}", int(went), f"crashes of a real server after which the machine went on, after round {place}", int(of))
        fact(f"whole-after-{place}", int(whole), f"rounds in which everything beside the judged machine was right too, after round {place}", int(of))
        fact(f"least-after-{place}", float(least), "% of such crashes, the lower end of the 95% interval (Clopper-Pearson)", int(of))
        short, long, half = re.search(r"silent for (\d+) to (\d+) ms, half of them for ([\d.]+) ms", text).groups()
        fact(f"silent-after-{place}", int(long), f"ms that the caller heard nothing, the longest of the rounds, worst: the shortest, after round {place}", int(of), int(short))
        fact(f"silent-half-after-{place}", float(half), f"ms that the caller heard nothing, in half of the rounds this long or less, after round {place}", int(of))
        for load, good, all_ in re.findall(r"^  (idle|net|disk|eight): (\d+) of (\d+) went on$", text, re.M):
            fact(f"{load}-after-{place}", int(good), f"crashes with the load {load} after which the machine went on, after round {place}", int(all_))
    rounds = [line.split() for line in (folder / "order.txt").read_text(encoding="utf-8").splitlines()]
    apart, yes, old = [], 0, []
    for name, *_, long in rounds:
        asked, status = (folder / name / "right.txt").read_text(encoding="utf-8").splitlines()[:2]
        panic = float((folder / name / "hold.txt").read_text(encoding="utf-8").split()[-1])
        apart.append(round(panic - datetime.fromisoformat(asked.replace("Z", "+00:00")).timestamp(), 1))
        yes += status == "status 0"
        if long != "0":
            old.append((folder / name / "old.txt").read_text(encoding="utf-8").startswith("WENT ON"))
    fact("raise-said-yes", yes, "rounds in which raise status said yes right before the order", len(rounds))
    fact("raise-to-panic", max(apart), "s from the question to raise status to the panic, the longest of the rounds, worst: the shortest", len(rounds), min(apart))
    fact("old-went-on", sum(old), "rounds in which one old connection to one more machine was answered until 600 s after the comeback", len(old))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
