# SPDX-License-Identifier: Apache-2.0
"""Where the processors of two test servers run on the real server, for below.sh, and what came of it.

below.py <pid> <pid> <how> <seconds>
  free    where Linux likes, on eight processors that both share
  apart   each on a processor of its own, so that no processor of the real server ever runs both
  mixed   each moves on every 20 ms, to where one of the other server has just run

below.py count <folder>   the losses of each run, and of the rounds with a crash that lie in after-a-crash
"""
import json
import os
import pathlib
import re
import sys
import tarfile
import time

import traps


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


def crashed(file):
    """How many traps a machine had missed when its server crashed, and how many ms after its first line from then on it
    says that it missed more: None if it never did."""
    with tarfile.open(file) as archive:
        texts = {pathlib.PurePath(one.name).name: archive.extractfile(one).read().decode(errors="replace")
                 for one in archive if one.isfile() and one.name.endswith(("/far.txt", "/console.txt"))}
    sent = json.loads(re.search(r"^round: stop (.*)$", texts["console.txt"], re.M)[1])["sent"]
    lines = [tuple(map(int, one)) for one in re.findall(r" n=(\d+) .*? bad_traps=(\d+) .*? up=(\d+)", texts["far.txt"])]
    before = [missed for number, missed, _ in lines if number <= sent]
    after = [(missed, up) for number, missed, up in lines if number > sent]
    if not after:
        raise ValueError(f"{file} says nothing after its crash")
    more = [up for missed, up in after if missed > max(before, default=0)]
    return max(before, default=0), round((more[0] - after[0][1]) / 1e6) if more else None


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
    for how in ("apart", "loose"):
        rounds = [crashed(file) for file in sorted(folder.glob(f"after-a-crash/{how}-*.tar.xz"))]
        after = [late for _, late in rounds if late is not None]
        print(f"after a crash, {how}: missed before it in {sum(before > 0 for before, _ in rounds)} of {len(rounds)} rounds, "
              f"after it in {len(after)}, seen {', '.join(map(str, after)) or 'at no'} ms after the comeback")
        tree = trees(folder.glob(f"after-a-crash/{how}*.txt"))
        if how == "apart":
            clean = sum(one == (0, None) for one in rounds)
            fact("apart-after-a-crash", clean, len(rounds), "of the rounds: no trap missed, the server's processors held apart", tree)
        else:
            fact("loose-after-a-crash", len(after), len(rounds), "of these rounds: some missed after the crash", tree)
            fact("loose-after-a-crash-latest", max(after, default=0), len(rounds), "ms after the comeback, at most", tree)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "count":
        count(sys.argv[2])
    else:
        main(*sys.argv[1:])
