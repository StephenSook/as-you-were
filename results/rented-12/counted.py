#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The numbers of this folder that a text may name, one FACT line for each, and a line for each round. counted.py [<this folder>]

A round is held when all three counters say so: its word.txt, which has the loop's word and that of tests/hundred/count.py (asked once more
here, of the raw files), and third-count.txt, whose last line has to be "HELD through 1". The record of the loaded machine (load/ask.json),
which the three do not read, has to say that all is there too. All these files have to be those of the round, by its starts, silences and times
(tests/hundred/rounds.py). way-word.txt says whether the server died in the way of its series. The times are those that the loop wrote into rounds.jsonl.
For `lockup` the time of the hang comes from the kernel's own clock on the console: from the module's line to the panic. How many rounds there have to be
is read from before.md, the plan, and when one is not here, nothing is counted and the exit code is 2."""
import json
import lzma
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent.parent / "tests/hundred"))
sys.dont_write_bytecode = True
from rounds import LOAD, RAW, crashes_of, each, last_word, need, own, run, whole  # noqa: E402
WAYS = ("oops", "irq", "vcpu", "lockup", "write")


def read(path):
    packed = path.with_name(path.name + ".xz")
    return lzma.open(packed, "rt", encoding="utf-8").read() if packed.exists() else path.read_text(encoding="utf-8")


def second(folder, way, many):
    """What tests/hundred/count.py says, with the first line of this way's death in the place of the usual panic (programs/as_way.py)."""
    done = subprocess.run([sys.executable, "-B", HERE / "programs/as_way.py", way, "count", folder.resolve()], cwd=HERE.parent.parent, capture_output=True, text=True)
    return last_word(done, many)


def hang(folder):
    """How long the processor stood still until the panic, in s by the kernel's clock."""
    text = read(folder / "way.txt")
    line, panic = (re.search(rf"^\[ *(\d+\.\d+)\] {what}", text, re.M) for what in ("die: lockup: on processor", "Kernel panic - not syncing: Hard LOCKUP"))
    return round(float(panic[1]) - float(line[1]), 1) if line and panic else None


def of(folder, name, many):
    """What became of one round."""
    way = name.split("-")[0]
    word = (folder / "word.txt").read_text(encoding="utf-8").strip()
    rounds = [json.loads(line) for line in (folder / "rounds.jsonl").read_text(encoding="utf-8").splitlines()] if (folder / "rounds.jsonl").exists() else []
    one = rounds[0] if len(rounds) == 1 else None
    this_way = (folder / "way-word.txt").exists() and (folder / "way-word.txt").read_text(encoding="utf-8").startswith(f"THIS WAY: {way}")
    if word.startswith(("NOT PLAYED", "NOT CRASHED")):
        return dict(name=name, way=way, came=word.split(",")[0], held=None)
    first = word.startswith("HELD, ")
    # The third counter's word is printed for each round that was played, and a hang is timed in each round of its way.
    need(folder, *(["rounds.jsonl", "way-word.txt", *RAW] if first else []), "third-count.txt", *LOAD, *(["way.txt"] if way == "lockup" else []))
    again = second(folder, way, many) if first else "HELD"
    if first and (one is None or again.startswith("no word")):
        sys.exit(f"{name}: its word says held, and the raw files say {'no crash' if one is None else again}")
    third = ((folder / "third-count.txt").read_text(encoding="utf-8").strip().splitlines() or ["nothing"])[-1]
    fits = own(folder) if first else "HELD"
    held = first and (again, third, fits) == ("HELD", "HELD through 1", "HELD")
    came = "held" if held else "not held" + ("" if again == "HELD" else f", the second counter says {again}") + ("" if fits == "HELD" else f", {fits}")
    return dict(name=name, way=way, came=came, held=held, word=word, third=third, this_way=this_way, one=one, hang=hang(folder) if way == "lockup" else None)


def main(folder):
    build = re.search(r"^# The release.*?commit ([0-9a-f]{40})", (folder / "what.txt").read_text(encoding="utf-8"))
    commit = build[1] if build else "969a6ec051156c0d8bfe14d3482b19eb4f185a34"

    def fact(name, value, unit, n, worst=None):
        print("FACT " + json.dumps({"id": f"rented-12-{name}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": commit, "run": "python3 results/rented-12/counted.py"}))

    order = [line.split()[1] for line in (folder / "order.txt").read_text(encoding="utf-8").splitlines() if re.match(r" *\d+ ", line)]
    paths, plan = whole(folder, order, WAYS, ("word.txt",))
    many = crashes_of(folder)
    all_ = each(lambda path: of(path, path.name, many), paths)
    for number, one in enumerate(all_, 1):
        row = one.get("one")
        print(f"round {number:2} {one['name']:9} {one['came']}" + ("" if one["held"] is None else f" (its word: {one['word']}; the third counter: {one['third']})") + ("" if one["held"] is None or one["this_way"] else ", another way") +
              (f", crash {row['panic_utc'][:8]}, silent {row['silent_ms']} and {row['listener_silent_ms']} ms, ready after {row['after_panic_ms']['protected'] / 1000:.1f} s, {round(row['away_mib'])} MiB away" if row else "") +
              (f", stood still for {one['hang']} s" if one.get("hang") else ""))
    for way in WAYS:
        its = [one for one in all_ if one["way"] == way and one["held"] is not None and (one["this_way"] or not one["held"])]
        if its:
            fact(f"{way}-held", sum(one["held"] for one in its), f"crashes of a real server by the way {way} that are held by all three counters: both machines and their three connections went on", len(its))
        rows = [one["one"] for one in its if one["held"]]
        if rows:
            silent = [max(row["silent_ms"], row["listener_silent_ms"]) for row in rows]
            fact(f"{way}-silent", max(silent), "ms that one of the two callers heard nothing at a held crash, the longest, worst: the shortest", len(rows), min(silent))
            every = [max(one["one"]["silent_ms"], one["one"]["listener_silent_ms"]) for one in its if one["one"]]
            fact(f"{way}-silent-every", max(every), "ms that one of the two callers heard nothing at a crash of this way, held or not, the longest, worst: the shortest", len(every), min(every))
            again = [round(row["after_panic_ms"]["protected"] / 1000, 1) for row in rows]
            fact(f"{way}-protected", max(again), "s from the crash until raise status said yes again, the longest, worst: the shortest", len(rows), min(again))
    print(plan)


if __name__ == "__main__":
    run(main, Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
