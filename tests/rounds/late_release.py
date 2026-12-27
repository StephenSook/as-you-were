#!/usr/bin/env python3
"""The parts of late-release.sh that look from outside.

late_release.py call <address> <port> <file>         a new connection every 50 ms, each answer and each failure with this
                                                     computer's time, until it is ended
late_release.py record <console file> <byte> <file>  the serial console from that byte on as it comes, asciicast v2
late_release.py heard <file> <seconds since 1970>    ends with 0 when an answer began later than that
late_release.py judge <folder>                       what became of the machine, from the files of the round alone
"""
import datetime
import hashlib
import json
import pathlib
import re
import socket
import sys
import time

# The panic is on the console before the other processors stop, and the one that gets no time does not hear of it at all.
SETTLED = 4.0
LATE = re.compile(r"the server's processor 3 stopped only when the copying had begun")
# It stopped after the crash path had looked who has stopped, so nothing leads from the machine to what it wrote down.
UNSEEN = re.compile(r"processor 1: its registers were in a processor that did not write them down")


def call(address, port, path):
    with open(path, "w", buffering=1) as out:
        while True:
            began = time.time()
            try:
                with socket.create_connection((address, int(port)), 0.5) as machine, machine.makefile() as said:
                    row = {"answer": json.loads(said.readline())}
            except (OSError, ValueError) as error:
                row = {"error": type(error).__name__}
            out.write(json.dumps({"began": began, "ended": time.time(), **row}) + "\n")
            time.sleep(max(0, began + 0.05 - time.time()))


def record(console, start, path):
    with open(console, "rb") as source, open(path, "w", buffering=1, encoding="utf-8") as out:
        source.seek(int(start))
        began = time.time()
        # plain.py writes the times of another clock.
        raw = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) if hasattr(time, "CLOCK_MONOTONIC_RAW") else None
        out.write(json.dumps({"version": 2, "width": 200, "height": 50, "timestamp": int(began), "began": began, "raw_ns": raw}) + "\n")
        kept = b""
        while True:
            kept += source.read()
            # A character of several bytes can come in two pieces, so only whole lines go out.
            whole, newline, rest = kept.rpartition(b"\n")
            if newline:
                out.write(json.dumps([round(time.time() - began, 4), "o", (whole + newline).decode(errors="replace")]) + "\n")
                kept = rest
            time.sleep(0.002)


def rows(path):
    return [json.loads(line) for line in pathlib.Path(path).read_text().splitlines() if line.endswith("}")]


def heard(path, since):
    return any("answer" in row and row["began"] > float(since) for row in rows(path))


def console(folder):
    """The lines with the time at which each was seen."""
    first, *rest = (folder / "console.cast").read_text(encoding="utf-8").splitlines()
    began = json.loads(first)["began"]
    return [(began + at, re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line)) for at, _, text in map(json.loads, rest) for line in text.splitlines()]


def beside(folder, panic):
    """What became of the second machine, and whether it is what it has to be."""
    began = json.loads((folder / "console.cast").read_text(encoding="utf-8").splitlines()[0])
    told = rows(folder / "beside.jsonl")
    value = next(row["asked"]["keep"] for row in told if "keep" in row.get("asked", {}))
    answers = [(began["began"] + (row["ns"] - began["raw_ns"]) / 1e9, row["answer"]) for row in told if "answer" in row]
    right = all(answer["proof"] == hashlib.sha256(f"{value} {answer['q']}".encode()).hexdigest() for _, answer in answers)
    times = [at for at, _ in answers]
    starts, later = {answer["boot"] for _, answer in answers}, sum(at > panic + SETTLED for at in times)
    end = [row["end"] for row in told if "end" in row]
    print(f"the other machine, over one open connection: {sum(at < panic for at in times)} answers before the panic, {later} later than "
          f"{SETTLED:.0f} s after it, all of them right: {right}, starts of it: {len(starts)}, the longest time without an answer "
          f"{max(b - a for a, b in zip(times, times[1:])):.1f} s, the end of the connection: {', '.join(end)}")
    linux = [line for line in (folder / "boots.txt").read_text().splitlines()[1:] if line]
    second = len(linux) == 1 and linux[0].endswith(" second")
    print(f"the second Linux stayed: {second}")
    return right and len(starts) == 1 and later > 0 and end == ["time is over"] and second


def judge(folder):
    said = console(folder)
    panics = [at for at, line in said if "Kernel panic - not syncing: planted: processor 3 gets no time" in line]
    if len(panics) != 1:
        return f"INVALID the planted panic is {len(panics)} times on the console"
    held = re.findall(r"processor 3 had no time for (\d+) ms", (folder / "late.txt").read_text())
    if not held:
        return "INVALID processor 3 was not held"
    panic, = panics
    print(f"the panic {datetime.datetime.fromtimestamp(panic, datetime.UTC):%T.%f}, processor 3 had no time {len(held)} times, the last time for {held[-1]} ms")
    for at, line in said:
        if at >= panic and re.search(r"raise-(first|next)|goes on|NOT go on|no machine|Linux version|stopped only", line):
            print(f"  {at - panic:8.3f} s  {line.strip()[:300]}")
    answers = [(row["began"], row["answer"]["boot"]) for row in rows(folder / "caller.jsonl") if "answer" in row]
    before = {boot for at, boot in answers if at < panic}
    after = [(at, boot) for at, boot in answers if at > panic + SETTLED]
    two = (folder / "beside.jsonl").exists()
    if len(before) != 1 or not (after or two):
        return f"INCOMPLETE {len(before)} starts of the machine answered before the panic, and {len(after)} answers came after it"
    old, = before
    first = f", the first of these {after[0][0] - panic:.1f} s after it" if after else ""
    print(f"answers: {sum(at < panic for at, _ in answers)} before the panic, {len(after)} later than {SETTLED:.0f} s after it{first}")
    beats = [(int(line.split()[0]) / 1e9, line.split()[1]) for line in (folder / "beats.txt").read_text().splitlines() if len(line.split()) == 2]
    for boot in dict.fromkeys(boot for _, boot in beats):
        own = [at for at, one in beats if one == boot]
        print(f"on its disk: the start {boot[:8]}{' of before' if boot == old else ''} wrote from {own[0] - panic:+.1f} s "
              f"to {own[-1] - panic:+.1f} s, {len(own)} times")
    ran_on = any(boot == old for _, boot in after) or any(boot == old and at > panic + SETTLED for at, boot in beats)
    why = UNSEEN if (folder / "unseen.txt").exists() else LATE
    named = any(why.search(line) for at, line in said if at > panic)
    waits = why.search((folder / "machine.txt").read_text()) is not None
    look = (folder / "look.txt").read_text() if (folder / "look.txt").exists() else ""
    for line in re.findall(r"^processor 3: .*$", look, re.M):
        print(f"what the crash wrote down, read in the second Linux: {line}")
    print(f"the console names the {'reason' if why is UNSEEN else 'processor'}: {named}. `vx machine get` names it: {waits}. The start of before ran on: {ran_on}")
    if why is UNSEEN and not re.search(r"^processor 3: .*TOO LATE", look, re.M):
        return "INCOMPLETE nothing in the second Linux shows that processor 3 stopped after the copying had begun"
    if ran_on:
        return "WENT ON it is the same start of the machine as before the crash, and " + (
            "the console names the reason" if named and why is UNSEEN else "the console names the processor" if named else "nothing says that a processor stopped too late")
    if two:
        if beside(folder, panic) and named and waits and not after:
            return "REFUSED this machine alone was not brought back, the reason stands in both places, and the other one went on"
        return "WRONG not both machines did what they have to do"
    if named and waits and {boot for _, boot in after} - before:
        return "REFUSED the machine was not brought back, the reason stands in both places, and virtax started it again from its disk"
    return "WRONG the machine did not go on, and not all that has to be said of it is said"


def main(what, *words):
    if what == "call":
        call(*words)
    elif what == "record":
        record(*words)
    elif what == "heard":
        return 0 if heard(*words) else 1
    elif what == "judge":
        print(judge(pathlib.Path(words[0])))
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
