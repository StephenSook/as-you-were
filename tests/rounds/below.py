# SPDX-License-Identifier: Apache-2.0
"""Where the processors of two test servers run on the real server, for below.sh, and what came of it.

below.py <pid> <pid> <how> <seconds>
  free    where Linux likes, on eight processors that both share
  apart   each on a processor of its own, so that no processor of the real server ever runs both
  mixed   each moves on every 20 ms, to where one of the other server has just run

below.py looked <pid> <file>   until it is ended with SIGTERM: a line with the time, the number of the test server's processor
                               and that of the real one, each time one of them runs somewhere else than at the last look

below.py paused <folder>       how often the thread of the server moved in a round of paused.sh, and how often soon after a pause

below.py count <folder>   the losses of each run, and those after a crash: of the rounds in after-a-crash, and of every round
                          in the folders beside this one whose machine had two processors and whose server had loose threads
"""
import json
import os
import pathlib
import re
import signal
import sys
import tarfile
import time

import traps

# Beside the folder that is counted. In all other rounds with two processors the threads were held apart.
LOOSE = ("crash-busy-1", "crash-controls-1", *(f"processors/{series}" for series in (
    "older-1", "older-2", "older-3", "notes-control-1", "notes-control-2", "two-1", "two-2", "loose")))


def threads(pid):
    vcpus = sorted(pathlib.Path("/sys/kernel/debug/kvm").glob(f"{pid}-*/vcpu*"))
    return [int(vcpu.joinpath("pid").read_text()) for vcpu in vcpus]


def main(one, two, how, seconds):
    room = sorted(os.sched_getaffinity(int(one)))[:8]
    one, two = threads(one), threads(two)
    if len(one) != 4 or len(two) != 4 or len(room) != 8:
        sys.exit(f"{len(one)} and {len(two)} threads for {len(room)} processors, and not 4 and 4 for 8")
    moves = 0
    if how == "free":
        for thread in one + two:
            os.sched_setaffinity(thread, room)
    elif how == "apart":
        for thread, core in zip(one + two, room):
            os.sched_setaffinity(thread, {core})
    else:
        in_turn = [thread for pair in zip(one, two) for thread in pair]
        print("mixed", *in_turn, "on", *room, flush=True)
        end = time.monotonic() + float(seconds)
        while time.monotonic() < end:
            for at, thread in enumerate(in_turn):
                os.sched_setaffinity(thread, {room[(at + moves) % 8]})
            moves += 1
            time.sleep(0.02)
    for thread in one + two:
        print(how, thread, *sorted(os.sched_getaffinity(thread)))


def looked(pid, file):
    """Looks about every ms. How far apart the looks were at the most says how short a stay can have been missed."""
    ended = []
    signal.signal(signal.SIGTERM, lambda *_: ended.append(True))
    stats = [os.open(f"/proc/{thread}/stat", os.O_RDONLY) for thread in threads(pid)]
    was, looks, apart, last = {}, 0, 0, time.time_ns()
    with open(file, "w") as out:
        while not ended:
            now = time.time_ns()
            looks, apart, last = looks + 1, max(apart, now - last), now
            for number, stat in enumerate(stats):
                # The name in brackets can have blanks. The processor is the 39th field, and the first behind it is the third.
                core = int(os.pread(stat, 4096, 0).rpartition(b")")[2].split()[36])
                if was.get(number) != core:
                    was[number] = core
                    out.write(f"{now} {number} {core}\n")
            time.sleep(0.001)
        out.write(f"looked {looks} times, at the most {apart / 1e6:.1f} ms apart\n")


def where(text):
    """When each of the threads moved. The first line of a thread is no move."""
    *lines, end = text.splitlines()
    if not end.startswith("looked "):
        raise ValueError("it did not look until the end")
    moved = {}
    for line in lines:
        when, number, _ = map(int, line.split())
        if number in moved:
            moved[number].append(when)
        else:
            moved[number] = []
    return moved


def paused(folder):
    folder = pathlib.Path(folder)
    # The machine is on the first processor of its server. The other one is off. The times of the pauses are the machine's own.
    moved = [when / 1e9 for when in where((folder / "looked.txt").read_text())[0]]
    lines = [line.split(" ", 1) for line in (folder / "traps.txt").read_text().splitlines()]
    pauses = [one for one in (json.loads(rest) for what, rest in lines if what == "paused") if one["processor"] == 0]
    # paused.sh lets it run for 1.7 s after each.
    first, last = pauses[0]["from"], pauses[-1]["to"] + 1.7
    soon = sum(any(one["to"] <= when <= one["to"] + traps.SOON for one in pauses) for when in moved)
    print(f"{len(pauses)} pauses in {last - first:.0f} s: the thread of the server moved {sum(first <= when <= last for when in moved)} "
          f"times, {soon} of them within {1000 * traps.SOON:.0f} ms after a pause")


def packed(file):
    """The files of each round in it."""
    rounds = {}
    with tarfile.open(file) as archive:
        for one in archive:
            if one.isfile():
                path = pathlib.PurePath(one.name)
                rounds.setdefault(path.parent, {})[path.name] = archive.extractfile(one).read().decode(errors="replace")
    return list(rounds.values())


def crashed(texts):
    """How many traps a machine had missed when its server crashed, and how many ms after its first line from then on it
    says that it missed more: None if it never did. And how many seconds its lines tell of before the crash and after it."""
    sent = json.loads(re.search(r"^round: stop (.*)$", texts["console.txt"], re.M)[1])["sent"]
    lines = [tuple(map(int, one)) for one in re.findall(r" n=(\d+) .*? bad_traps=(\d+) .*? up=(\d+)", texts["far.txt"])]
    before = [(missed, up) for number, missed, up in lines if number <= sent]
    after = [(missed, up) for number, missed, up in lines if number > sent]
    if not after:
        raise ValueError("a round says nothing after its crash")
    had = max((missed for missed, _ in before), default=0)
    more = [up for missed, up in after if missed > had]
    return had, round((more[0] - after[0][1]) / 1e6) if more else None, *((part[-1][1] - part[0][1]) / 1e9 if part else 0
                                                                       for part in (before, after))


def over(texts):
    """The same of a round of traps-crash.sh, whose machine tells its turns and not the time. So this is the latest it can
    have been if a turn took no longer then than on average until the server was stopped, when all of them were over."""
    traps.read(texts["traps.txt"])
    said = [line.split(" ", 1) for line in texts["traps.txt"].splitlines()]
    turns = json.loads(said[0][1])["turns"]
    stood = {one["processor"]: one["turn"] for one in (json.loads(rest) for what, rest in said if what == "stood")}
    lost = [one["turn"] - stood[one["processor"]] for one in (json.loads(rest) for what, rest in said if what == "lost")]
    stopped = re.findall(r"^\[ *([\d.]+)\] reboot: Restarting system", texts["console.txt"], re.M)
    if not stopped:
        raise ValueError("a round does not say when its server was stopped")
    after = [(turn + 1) * 1000 * float(stopped[-1]) / (turns - max(stood.values())) for turn in lost if turn >= 0]
    return sum(turn < 0 for turn in lost), round(min(after)) if after else None


def at_once(file):
    """Of a round of traps-crash.sh with more machines than one: how many turns missed something before the crash, of how many,
    and the same from the turn of the crash on. What was left out on purpose is not counted."""
    before, after = [0, 0], [0, 0]
    for texts in packed(file):
        if "traps.txt" not in texts:
            continue
        traps.read(texts["traps.txt"])
        said = [(what, json.loads(rest)) for what, rest in (line.split(" ", 1) for line in texts["traps.txt"].splitlines())]
        begin, stood = said[0][1], {one["processor"]: one["turn"] for what, one in said if what == "stood"}
        for turn in stood.values():
            before[1] += len(traps.KINDS) * (turn - 1)
            after[1] += len(traps.KINDS) * (begin["turns"] - turn + 1)
        for what, one in said:
            if what == "lost" and one["lost"] > (one["turn"] == begin.get("planted")):
                (after if one["turn"] >= stood[one["processor"]] else before)[0] += 1
    return before, after


def loose(results):
    """What `crashed` says of each round with two processors, and how many more of them did not go on."""
    said, silent = [], 0
    for series in LOOSE:
        pack = results / f"{series}.tar.xz"
        rounds = packed(pack) if pack.exists() else [
            {file.name: file.read_text(encoding="utf-8", errors="replace") for file in folder.iterdir()}
            for folder in sorted((results / series).iterdir()) if folder.is_dir()]
        for texts in rounds:
            if "far.txt" in texts and json.loads(texts["round.json"])["processors"] == 2:
                try:
                    said.append(crashed(texts))
                except ValueError:
                    silent += 1
    return said, silent


def fact(name, value, n, unit, commit):
    """A number that a text may name, as tests/facts.py reads it."""
    print("FACT " + json.dumps({"id": f"traps-{name}", "value": value, "unit": unit, "n": n, "worst": None, "commit": commit,
                                "run": "python3 tests/rounds/below.py count results/traps-below"}))


def trees(files):
    return ", ".join(sorted({re.search(r"^tree \w+", file.read_text(), re.M)[0] for file in files}))


def count(folder):
    folder = pathlib.Path(folder)
    for how in ("free", "apart", "mixed"):
        runs = [traps.read(file.read_text()) for file in sorted(folder.glob(f"{how}-*-*/traps.txt"))]
        if not runs:
            raise ValueError(f"{folder} has no run with the threads {how}")
        for kind in traps.KINDS:
            missed = [run[kind]["with_loss"] for run in runs]
            print(f"{how}: something missed in {', '.join(map(str, missed))}, at most {max(missed)} "
                  f"of {runs[0][kind]['turns']} {kind} turns")
            if kind == "busy" and how != "apart":
                fact(f"below-{'loose' if how == 'free' else how}", max(missed), runs[0][kind]["turns"],
                     "of the busy turns of a run missed something, at most", "none, virtax 0.1.19 as published")
    # The ones of traps-crash.sh come last, and are added to those of cpu.sh below.
    for how, read in (("apart", crashed), ("loose", crashed), ("whole", over)):
        rounds = [read(*packed(file))[:2] for file in sorted(folder.glob(f"after-a-crash/{how}-*.tar.xz"))]
        after = [late for _, late in rounds if late is not None]
        print(f"after a crash, {how}: missed before it in {sum(before > 0 for before, _ in rounds)} of {len(rounds)} rounds, "
              f"after it in {len(after)}, seen {', '.join(map(str, after)) or 'at no'} ms after the comeback"
              + (" at the latest" if how == "whole" else ""))
        if how == "apart":
            fact("apart-after-a-crash", rounds.count((0, None)), len(rounds),
                 "of the rounds: no trap missed, the server's processors held apart", trees(folder.glob("after-a-crash/apart*.txt")))
    # Another kind of round, so it stands by itself.
    file, = folder.glob("at-once/*.tar.xz")
    (lost, turns), (lost_after, turns_after) = at_once(file)
    print(f"machines at once, {file.name.split('.')[0]}: missed in {lost} of {turns} turns before the crash, in {lost_after} of {turns_after} after it")
    for when, value, n in (("before", lost, turns), ("after", lost_after, turns_after)):
        fact(f"at-once-{when}", value, n, f"of the turns {when} the crash: some missed that was not left out on purpose, in one round",
             re.search(r"^build (\w+)", file.with_name(file.name.replace(".tar.xz", ".txt")).read_text(), re.M)[1])
    every, silent = loose(folder.parent)
    before = sum(one[0] > 0 for one in every)
    late = sorted(one[1] for one in every if one[1] is not None)
    print(f"every round with two processors and loose threads: {len(every)} went on and {silent} more did not go on. "
          f"Missed before the crash in {before} of them, in {sum(one[2] for one in every):.0f} s, "
          f"after it in {len(late)}, in {sum(one[3] for one in every):.0f} s, seen {', '.join(map(str, late))} ms after the comeback")
    late, trees_of = sorted(late + after), "the trees and builds that the where.txt of these series name"
    soon = [one for one in late if one < 1000]
    fact("loose-after-a-crash", len(late), len(every) + len(rounds),
         "of the rounds: some missed after the crash, the server's processors loose", trees_of)
    fact("loose-soon-after-a-crash", max(soon), len(soon), "ms after the comeback, at most, in these rounds", trees_of)
    fact("loose-latest-after-a-crash", max(late), len(late), "ms after the comeback, at most", trees_of)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "count":
        count(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == "looked":
        looked(*sys.argv[2:])
    elif len(sys.argv) == 3 and sys.argv[1] == "paused":
        paused(sys.argv[2])
    else:
        main(*sys.argv[1:])
