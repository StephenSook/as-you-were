#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The numbers of this folder that a text may name, one FACT line for each. counted.py [<this folder>]

It asks tests/hundred/count.py, which reads the raw files alone, whether the machine and both connections were held. The times are those
that the loop wrote into rounds.jsonl, the looks at the server's memory are those that servermem.py printed, and the devices are read out
of the kernel's log and of the state that was kept after each crash."""
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BUILD = "16489dd1d84fb7ed09f0051b56c1d65605829d38"
GRAPHICS, USB = "0000:07:00.0", "0000:07:00.4"


def fact(name, value, unit, n, worst=None):
    print("FACT " + json.dumps({"id": f"rented-8-{name}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": BUILD, "run": "python3 results/rented-8/counted.py"}))


def second(folder):
    """What the second counter says: how many panics it saw, how many of the three it calls held or lost, and the lines that it read."""
    said = subprocess.run([sys.executable, "-B", HERE.parent.parent / "tests/hundred/count.py", folder], capture_output=True, text=True).stdout
    lines = [int(one.replace(",", "")) for one in re.findall(r"^The connection that \w+: ([\d,]+) lines", said, re.M)]
    return int(re.search(r"^The servers panicked (\d+) times", said, re.M)[1]), len(re.findall(r"^HELD: ", said, re.M)), len(re.findall(r"^LOST: ", said, re.M)), sum(lines)


def text(folder, crash, name):
    return (folder / f"after-{crash}-{name}.txt").read_text(encoding="utf-8")


def main(folder):
    row = folder / "row"
    panics, held, lost, lines = second(row)
    rounds = [json.loads(line) for line in (row / "rounds.jsonl").read_text(encoding="utf-8").splitlines()]
    if (held, lost) != (3, 0) or panics != len(rounds):
        sys.exit("the second counter does not say that the row was held, or it saw other panics: no number is made")
    many = len(rounds)
    fact("row-held", panics, "crashes of a real server in a row, with no restart in between, after which the machine and both connections went on", panics)
    again = [round(one["after_panic_ms"]["protected"] / 1000, 1) for one in rounds]
    fact("row-protected", max(again), "s from the panic until raise status said yes again, the longest, worst: the shortest", many, min(again))
    silent = [one[name] for one in rounds for name in ("silent_ms", "listener_silent_ms")]
    fact("row-silent", max(silent), "ms that one of the two callers heard nothing, the longest, worst: the shortest", len(silent), min(silent))
    ends = [re.search(r"^END: (\d+) looks at 8192 MiB in \d+ s, (\d+) pieces wrong$", (row / f"servermem-{one['crash']}.txt").read_text(encoding="utf-8"), re.M).groups() for one in rounds]
    fact("row-looks", sum(int(one[0]) for one in ends), "looks at 8192 MiB of the second Linux's memory, worst: the wrong pieces in all of them", many, sum(int(one[1]) for one in ends))
    fact("row-lines", lines, "lines of the machine over both connections, none missing and none twice", 2)
    later = [one["crash"] for one in rounds if one["crash"] > 1]
    off = [crash for crash in later if text(row, crash, "override").strip() == "off-until-the-restart" and re.search(rf"^{GRAPHICS} \S+ \S+ bus 0 none$", text(row, crash, "devices"), re.M)
           and f"amdgpu {GRAPHICS}" not in text(row, crash, "kernel")]
    fact("row-graphics-off", len(off), "second Linuxes from the second crash on in which the graphics unit was off the bus, without a driver, and the driver wrote no line about it", len(later))
    alive = [crash for crash in later if not any(USB in line and "HC died" in line for line in text(row, crash, "kernel").splitlines())]
    fact("row-usb-alive", len(alive), "second Linuxes from the second crash on in which the USB controller did not die", len(later))
    away = [round(one["away_mib"]) for one in rounds]
    fact("row-away", away[-1], "MiB of the server's memory that stayed away after the last crash, worst: after the first", many, away[0])
    fact("row-processors", min(one["processors"] for one in rounds), "processors that ran after the crashes, the fewest, of the 12 of the server", many)
    if (folder / "control").is_dir():
        panics, held, lost, _ = second(folder / "control")
        fact("control-lost", lost, "of the three (machine, both connections) that were lost with the second crash of the control", 3)
        print(f"the control: {panics} panics, {held} held, {lost} lost: {(folder / 'control/word.txt').read_text(encoding='utf-8').strip()}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
