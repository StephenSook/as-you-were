#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The numbers of this page that another text may name, one FACT line for each, and a line for each of the 50 rounds. counted.py [<this folder>]

Written after the series, on 30 December 2026. It gives no new verdict. A round is held when all three counters say so: word.txt of the round,
tests/hundred/count.py, which is asked once more here of the raw files, and the last line of third-count.txt, "HELD through 2". The three do not look at
the loaded machine, so its record (load/ask.json) is read again here, and has to say that all is there. All these files have to be those of the
round, by its starts, silences and times (tests/hundred/rounds.py). What the repaired
third counter says (third-count-repaired.txt) is printed beside it for every round and decides nothing, as before.md has it. The times are those
that the round wrote into rounds.jsonl. What the kernel said comes from the log after each crash. The transactions are those of pgbench/, and part 4
is what each machine's judge said in both-1 to both-3.
How many rounds there have to be is read from before.md, the plan, and when one is not here, nothing is counted and the exit code is 2."""
from datetime import datetime
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import table  # noqa: E402
sys.path.append(str(HERE.parent.parent / "tests/hundred"))
from rounds import RAW, crashes_of, each, last_word, own, run, whole  # noqa: E402

COMMIT = "969a6ec051156c0d8bfe14d3482b19eb4f185a34"
PROTECTED = 240  # s after a panic in which raise status has to say yes, by before.md. A later yes is not held.
ASLEEP = "does not wake: Device or resource busy"
USB = "0000:07:00.3 "  # the controller for which the second Linux waits; the last word of its line in after-devices.txt is its driver, or none
PICTURE = "0000:07:00.0 "  # the graphics unit, which offers no reset
OFF = "card 0000:07:00.0 (1002:13c0) could not be reset after the crash, so it is kept off the bus and gets no driver"


def clock(text):
    return datetime.strptime(text, "%H:%M:%S.%f" if "." in text else "%H:%M:%S")


def in_time(ms):
    """Whether this is a time, which the loop writes in whole ms, and one that the plan allows for the first yes."""
    return type(ms) is int and 0 <= ms <= PROTECTED * 1000


def of(folder, many):
    one = table.one(folder)
    second = subprocess.run([sys.executable, "-B", HERE.parent.parent / "tests/hundred/count.py", folder], capture_output=True, text=True, encoding="utf-8")
    second = last_word(second, many)
    if (one["word"] == "HELD") != (second == "HELD"):
        sys.exit(f"{folder.name}: its word is {one['word']}, and the raw files say {second}")
    if len(one["rows"]) != many or not all(one["log"]):
        sys.exit(f"{folder.name}: {len(one['rows'])} crashes, and a kernel's log after {sum(one['log'])} of them")
    fits = own(folder)
    held = (one["word"], second, one["third"]) == ("HELD", "HELD", f"HELD through {many}") and not any(row["reasons"] for row in one["rows"]) and all(in_time(row["after_panic_ms"]["protected"]) for row in one["rows"]) and fits == "HELD"
    cards = (folder / "after-devices.txt").read_text(encoding="utf-8").splitlines()
    usb, picture = ([line.split() for line in cards if line.startswith(name)] for name in (USB, PICTURE))
    said = re.split(r"^== after crash \d\n", (folder / "after-raise-status.txt").read_text(encoding="utf-8"), flags=re.M)[1:]
    off = [OFF in answer and words[-3:] == ["bus", "0", "none"] for answer, words in zip(said, picture, strict=True)]
    # The time that raise status gives for the crash, in whole seconds, against the panic by the clock of the server that asks, and against the start of
    # the second Linux in the same answer. All rounds were played by day, so the hours of one day are enough.
    told = [[clock(re.search(words + r" [\d-]+T([\d:]+)Z", answer, re.M)[1]) for words in ("the last crash", r"^Linux \S+ started")] for answer in said]
    late = [(crash - clock(row["panic_utc"])).total_seconds() for (crash, _), row in zip(told, one["rows"], strict=True)]
    return dict(one, held=held, fits=fits, asleep=[ASLEEP in table.log_after(folder, crash) for crash in (1, 2)], usb=[words[-1] for words in usb], off=off, late=late,
                after_start=[crash > start for crash, start in told])


def main(folder):
    def fact(name, value, unit, n, worst=None):
        print("FACT " + json.dumps({"id": f"rented-13-{name}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": COMMIT, "run": "python3 results/rented-13/counted.py"}))

    paths, plan = whole(folder, files=("word.txt", "third-count.txt", "third-count-repaired.txt", "rounds.jsonl", "logins.txt", "after-kernel.txt", "after-devices.txt", "after-raise-status.txt", *RAW))
    many = crashes_of(folder)
    rounds = each(lambda path: of(path, many), paths)
    for one in rounds:
        print(f"round-{one['number']:<2} {'held' if one['held'] else 'not held'}: " + ", ".join(
            f"crash {row['panic_utc'][:8]} on processor {row['processor']} of {row['of']}, silent {row['silent_ms']} and {row['listener_silent_ms']} ms, ready after {row['after_panic_ms']['protected'] / 1000:.1f} s"
            + (", waited for a USB controller" if waited else "") + (", a processor woke later" if asleep else "") + (", an interrupt was left" if stale else "")
            for row, waited, asleep, stale in zip(one["rows"], one["waited"], one["asleep"], one["stale"])) + f", beside it the repaired third counter: {one['repaired']}" + ("" if one["fits"] == "HELD" else f". Its files: {one['fits']}"))
    crashes, server = [row for one in rounds for row in one["rows"]], "of the third rented server"
    fact("rounds-held", sum(one["held"] for one in rounds), f"rounds of two crashes {server} in a row, under load, that are held by all counters: both machines and their three connections went on", len(rounds))
    fact("crashes-held", sum(2 for one in rounds if one["held"]), f"crashes {server} in those rounds after which both machines and their three connections went on", len(crashes))
    for which, name in enumerate(("first", "second")):
        rows = [one["rows"][which] for one in rounds]
        for key, who in (("silent_ms", "asks"), ("listener_silent_ms", "listens")):
            waits = [row[key] for row in rows]
            fact(f"{name}-{who}", max(waits), f"ms that the connection that {who} heard nothing at the {name} crash of a round, the longest, worst: the shortest", len(waits), min(waits))
            fact(f"{name}-{who}-s", round(max(waits) / 1000, 1), f"s that the connection that {who} heard nothing at the {name} crash of a round, the longest, worst: the shortest", len(waits), round(min(waits) / 1000, 1))
            fact(f"{name}-{who}-half-s", round(median(waits) / 1000, 1), f"s that the connection that {who} heard nothing at the {name} crash of a round, the middle one", len(waits))
        ready = [round(row["after_panic_ms"]["protected"] / 1000, 1) for row in rows]
        fact(f"{name}-protected", max(ready), f"s from the {name} crash of a round until raise status said yes again, the longest, worst: the shortest. The test asks for other things first", len(ready), min(ready))
        late = [one["late"][which] for one in rounds]
        fact(f"{name}-told-late", round(max(late), 1), f"s from the {name} crash of a round, by the clock of the server that asks, until the time that raise status gives for it, the longest, worst: the shortest. That time has whole seconds", len(late), round(min(late), 1))
        fact(f"{name}-waited", sum(bool(one["waited"][which]) for one in rounds), f"{name} crashes of a round after which the second Linux waited 5 s for a USB controller that did not answer", len(rounds))
    fact("first-away", sum(one["usb"][:1] == ["none"] for one in rounds), "first crashes of a round after which that USB controller had no driver", len(rounds))
    fact("second-back", sum(one["usb"][1:] == ["xhci_hcd"] for one in rounds), "second crashes of a round after which it had its driver again, with no usual start in between", len(rounds))
    fact("picture-off", sum(one["off"] == [True, True] for one in rounds), "rounds in which the graphics unit, which offers no reset, was off the bus and without a driver after the first crash and after the second", len(rounds))
    fact("soon", sum(one["rows"][0]["silent_ms"] < 10000 for one in rounds), "first crashes of a round at which the connection that asks was silent for less than 10 s", len(rounds))
    fact("asleep", sum(sum(one["asleep"]) for one in rounds), f"crashes {server} after which one processor did not wake at the first call", len(crashes))
    fact("told-late", sum(seconds > 0 for one in rounds for seconds in one["late"]), f"crashes {server} for which raise status gives a later time than that of the panic", len(crashes))
    fact("told-after-start", sum(sum(one["after_start"]) for one in rounds), f"crashes {server} for which raise status gives a later time than for the start of the second Linux in the same answer", len(crashes))
    fact("stale", sum(sum(one["stale"]) for one in rounds), f"crashes {server} after which an interrupt was left that the dead Linux had never ended", len(crashes))
    fact("processors", min(row["processors"] for row in crashes), "processors that ran after a crash, the fewest, worst: before the first crash", len(crashes), rounds[0]["rows"][0]["of"])
    fact("journal-whole", sum(one["whole"] for one in rounds), "rounds in which the server's journal of its logins was whole", len(rounds))
    refused = sum("Connection refused" in (folder / f"round-{one['number']}/load/said.txt").read_text(encoding="utf-8") if (folder / f"round-{one['number']}/load/said.txt").exists() else 0 for one in rounds)
    fact("refused", refused, "rounds in which the load's first try for its connection was refused before the crash", len(rounds))

    tps = {arm: {} for arm in ("c-ours-1", "c-makers", "c-ours-2")}
    for arm, of_ in tps.items():
        for line in (folder / "pgbench" / arm / "runs.jsonl").read_text(encoding="utf-8").splitlines():
            run = json.loads(line)
            of_.setdefault(run["clients"], []).append(run["tps"])
    for clients in (1, 8):
        mine, theirs = tps["c-ours-1"][clients] + tps["c-ours-2"][clients], tps["c-makers"][clients]
        fact(f"pgbench-{clients}-ratio", round(median(theirs) / median(mine), 3), f"times the transactions a second of pgbench with {clients} clients that the makers' virtax does, against mine", len(mine) + len(theirs))
        fact(f"pgbench-{clients}-makers", round(median(theirs)), f"transactions a second with {clients} clients and the makers' virtax, the middle run, worst: the slowest", len(theirs), round(min(theirs)))
        fact(f"pgbench-{clients}-mine", round(median(mine)), f"transactions a second with {clients} clients and my build, the middle of both starts, worst: the slowest", len(mine), round(min(mine)))
        fact(f"pgbench-{clients}-apart", sum(run > max(mine) for run in theirs), f"runs with {clients} clients and the makers' virtax that were faster than each of my six", len(theirs))

    both = {name: [json.loads(text.split(" ", 2)[2]) | {"word": " ".join(text.split(" ")[:2])} for number in (1, 2, 3)
                   for text in re.findall(rf"^{name}: (.*)$", (folder / f"both-{number}/word.txt").read_text(encoding="utf-8"), re.M)] for name in ("kept", "plain")}
    waits = [one["longest_silence_s"] for one in both["kept"]]
    fact("both-kept", sum(one["word"] == "WENT ON" and one["same_postgres"] and one["open_row_is_there"] and not one["missing"] for one in both["kept"]), f"crashes {server} after which the Postgres in the machine that is kept went on with its open transaction", len(both["kept"]))
    fact("both-kept-silent", max(waits), "s that a client of that Postgres heard nothing, the longest, worst: the shortest", len(waits), min(waits))
    fact("both-plain", sum(one["word"] == "STARTED ANEW" and not one["same_postgres"] and not one["missing"] for one in both["plain"]), "of the same crashes after which the machine beside it, which is not kept, started anew from its disk", len(both["plain"]))
    anew = [one["new_connection_after_s"] for one in both["plain"]]
    fact("both-plain-new", max(anew), "s from the order to crash until a new connection to that machine was answered, the longest, worst: the shortest", len(anew), min(anew))
    print(plan)


if __name__ == "__main__":
    run(main, Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
