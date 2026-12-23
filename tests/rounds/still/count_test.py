#!/usr/bin/env python3
"""Does count.py see what is wrong? It gets one round that is right, and the same one with one thing changed each time."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PANIC = "[   14.9] Kernel panic - not syncing: planted by a test, on processor 1\n"
OOPS = (
    "[   14.9] planted by a test: a wrong write in an interrupt, on processor 1\n"
    "[   14.9] BUG: kernel NULL pointer dereference, address: 0000000000000000\n"
    "[   14.9] Oops: Oops: 0002 [#1] SMP NOPTI\n"
)
LOOK = (
    "look: the machines would go on now\n"
    "look: marked pages whole: kept 1000, of the dead Linux 1000\n"
    "look: 0 of 917210 pages changed, first 0; own marked pages whole 1000; a deaf processor counted 0\n"
)
WAKE = {"went_on": True, "reasons": [], "processors": 4, "after_ms": 900, "differences": []}


def judged(kind, console, wake=WAKE, segfaults=""):
    """The word that count.py has for this round."""
    with tempfile.TemporaryDirectory() as folder:
        to = Path(folder) / f"{kind}-1"
        to.mkdir()
        (to / "round.json").write_text(json.dumps({"kind": kind, "deaf": -1, "processors": 4}))
        (to / "console.txt").write_text(console)
        (to / "wake.jsonl").write_text(json.dumps(wake) + "\n")
        (to / "segfaults.txt").write_text(segfaults)
        run = subprocess.run(
            [sys.executable, "-I", HERE / "count.py", to], capture_output=True, text=True, check=False
        )
        return run.stdout.split(": ")[1] if run.returncode in (0, 1, 2) and run.stdout else run.stderr


CASES = [
    ("a round that is right", "as it has to be", ("whole", PANIC + LOOK)),
    ("a crash without a word of a panic", "as it has to be", ("oops", OOPS + LOOK)),
    ("an oops where a panic was planted", "WRONG", ("whole", PANIC + OOPS[OOPS.index("[   14.9] BUG") :] + LOOK)),
    ("a second panic", "WRONG", ("whole", PANIC + LOOK + "[    2.0] Kernel panic - not syncing: Fatal exception\n")),
    ("a processor that hangs", "WRONG", ("whole", PANIC + LOOK + "[   30.0] watchdog: BUG: soft lockup - CPU#1\n")),
    ("no crash of ours", "INCOMPLETE", ("whole", LOOK)),
    ("marked pages of the dead Linux are gone", "WRONG", ("whole", PANIC + LOOK.replace("Linux 1000", "Linux 999"))),
    ("marked pages of the kept region are gone", "WRONG", ("whole", PANIC + LOOK.replace("kept 1000", "kept 0"))),
    ("own marked pages are gone", "WRONG", ("whole", PANIC + LOOK.replace("whole 1000;", "whole 999;"))),
    ("somebody wrote", "WRONG", ("whole", PANIC + LOOK.replace(" 0 of 917210", " 1 of 917210"))),
    ("it did not go on", "WRONG", ("whole", PANIC, {**WAKE, "went_on": False, "reasons": ["a"]})),
    ("a fault of the computer below", "INCOMPLETE", ("whole", PANIC + LOOK, WAKE, "a[1]: segfault at 1 ip 2 sp 3 error 46\n")),
]


def main():
    failed = 0
    for what, want, case in CASES:
        got = judged(*case)
        failed += got != want
        print(f"{'ok  ' if got == want else 'FAIL'}  {what}: {got}")
    print(f"count: {len(CASES) - failed} ok, {failed} failed")
    sys.exit(failed > 0)


main()
