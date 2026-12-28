#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The numbers of this folder that a text may name, one FACT line for each. counted.py [<folder of a part>]

It asks tests/hundred/count.py, which reads the raw files alone, whether the machine and both connections were held. The times are those
that the loop wrote into rounds.jsonl, and the looks at the server's memory are those that servermem.py printed."""
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BUILD = "592c7376d606797c97b037ce492cca5baa9936fc"


def fact(name, value, unit, n, worst=None):
    print("FACT " + json.dumps({"id": f"rented-6-{name}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": BUILD, "run": "python3 results/rented-6/counted.py"}))


def main(folder):
    said = subprocess.run([sys.executable, "-B", HERE.parent.parent / "tests/hundred/count.py", folder], capture_output=True, text=True).stdout
    held = re.findall(r"^HELD: (.+)$", said, re.M)
    panics = int(re.search(r"^The servers panicked (\d+) times", said, re.M)[1])
    rounds = [json.loads(line) for line in (folder / "rounds.jsonl").read_text(encoding="utf-8").splitlines()]
    if len(held) != 3 or panics != len(rounds) or said.splitlines()[-1] != "HELD":
        sys.exit("the second counter does not say that this part was held, or it saw other panics: no number is made")
    fact("first-look-held", panics, "crashes of a real server in a row, with no restart in between, after which the machine and both connections went on", panics)
    again = [round(row["after_panic_ms"]["protected"] / 1000, 1) for row in rounds]
    fact("first-look-protected", max(again), "s from the panic until raise status said yes again, the longest, worst: the shortest", len(again), min(again))
    silent = [row[name] for row in rounds for name in ("silent_ms", "listener_silent_ms")]
    fact("first-look-silent", max(silent), "ms that one of the two callers heard nothing, the longest, worst: the shortest", len(silent), min(silent))
    ends = [re.search(r"^END: (\d+) looks at (\d+) MiB in (\d+) s, (\d+) pieces wrong$", (folder / f"servermem-{row['crash']}.txt").read_text(encoding="utf-8"), re.M).groups() for row in rounds]
    fact("first-look-looks", sum(int(one[0]) for one in ends), "looks at 8192 MiB of the second Linux's memory, worst: the wrong pieces in all of them", len(ends), sum(int(one[3]) for one in ends))
    away = [round(row["away_mib"]) for row in rounds]
    fact("first-look-away", max(away), "MiB of the server's memory that stayed away, after the last crash, worst: after the first", len(away), min(away))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "first-look")
