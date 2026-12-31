#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The numbers of this trial that a text may name, one FACT line for each, and a line for each round. counted.py [<this folder>]

Written after the trial, on 29 December 2026. It gives no new verdict. A round is held when all three counters say so: word.txt of the loop,
tests/hundred/count.py, which is asked once more here of the raw files, and third-count.txt, whose last line has to be "HELD through 2". The
three do not look at the loaded machine, so its record (load/ask.json) is read again here, and has to say that all is there. All these files have to be
those of the round, by its starts, silences and times (tests/hundred/rounds.py). The times are those that the loop wrote into rounds.jsonl, and what the
build ended after a crash is from checks.txt.
How many rounds there have to be is read from before.md, the plan, and when one is not here, nothing is counted and the exit code is 2."""
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent.parent / "tests/hundred"))
sys.dont_write_bytecode = True
from rounds import RAW, crashes_of, each, last_word, own, run, whole  # noqa: E402
COMMIT = "969a6ec051156c0d8bfe14d3482b19eb4f185a34"


def of(folder, many):
    word = (folder / "word.txt").read_text(encoding="utf-8").strip()
    second = subprocess.run([sys.executable, "-B", HERE.parent.parent / "tests/hundred/count.py", folder], capture_output=True, text=True, encoding="utf-8")
    second = last_word(second, many)
    third = ((folder / "third-count.txt").read_text(encoding="utf-8").strip().splitlines() or ["nothing"])[-1]
    crashes = [json.loads(line) for line in (folder / "rounds.jsonl").read_text(encoding="utf-8").splitlines()]
    looks = [json.loads(line) for line in (folder / "checks.txt").read_text(encoding="utf-8").splitlines() if line.startswith("[{")]
    if (word == "HELD") != (second == "HELD"):
        sys.exit(f"{folder.name}: the loop says {word}, and the raw files say {second}")
    if len(looks) != len(crashes):
        sys.exit(f"{folder.name}: {len(crashes)} crashes, and {len(looks)} looks into the interrupt controllers")
    fits = own(folder)
    held = (word, second, third) == ("HELD", "HELD", f"HELD through {many}") and len(crashes) == many and not any(crash["reasons"] for crash in crashes) and fits == "HELD"
    return dict(held=held, fits=fits, third=third, crashes=crashes, ended=[any(one["ended"] for one in look) for look in looks])


def main(folder):
    def fact(name, value, unit, n, worst=None):
        print("FACT " + json.dumps({"id": f"rented-11-{name}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": COMMIT, "run": "python3 results/rented-11/counted.py"}))

    paths, plan = whole(folder, files=("word.txt", "third-count.txt", "rounds.jsonl", "checks.txt", *RAW))
    many = crashes_of(folder)
    all_ = each(lambda path: of(path, many), paths)
    for path, one in zip(paths, all_):
        print(f"{path.name:8} {'held' if one['held'] else 'not held'}: " + ", ".join(
            f"crash {crash['panic_utc'][:8]} on processor {crash['processor']} of {crash['of']}, silent {crash['silent_ms']} and {crash['listener_silent_ms']} ms, "
            f"ready after {crash['after_panic_ms']['protected'] / 1000:.1f} s{', an interrupt was left and ended' if ended else ''}" for crash, ended in zip(one["crashes"], one["ended"])) + ("" if one["fits"] == "HELD" else f". Its files: {one['fits']}"))
    held = [one for one in all_ if one["held"]]
    crashes = [crash for one in held for crash in one["crashes"]]
    fact("rounds-held", len(held), "rounds of two crashes of a real server in a row, under load, that are held by all three counters: both machines and their three connections went on", len(all_))
    fact("crashes-held", len(crashes), "crashes of a real server in those rounds after which both machines and their three connections went on", sum(len(one["crashes"]) for one in all_))
    fact("ended", sum(sum(one["ended"]) for one in all_), "crashes of a real server after which the build found an interrupt that the dead Linux had left, and ended it", sum(len(one["ended"]) for one in all_))
    if not crashes:
        print("No crash is held, so no time is counted.")
        print(plan)
        return
    silent = [max(crash["silent_ms"], crash["listener_silent_ms"]) for crash in crashes]
    fact("silent", max(silent), "ms that one of the two callers heard nothing at a held crash, the longest, worst: the shortest", len(silent), min(silent))
    again = [round(crash["after_panic_ms"]["protected"] / 1000, 1) for crash in crashes]
    fact("protected", max(again), "s from the crash until raise status said yes again, the longest, worst: the shortest. The test asks for other things first", len(again), min(again))
    print(plan)


if __name__ == "__main__":
    run(main, Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
