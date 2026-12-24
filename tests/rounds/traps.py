# SPDX-License-Identifier: Apache-2.0
"""How many traps of a hardware breakpoint a machine loses. It orders no crash: it runs in an ordinary machine that is on.

  traps.py count <turns> [<planted>]   in the machine, as root. Each processor writes a watched word again and again, and
                                       after each turn compares how often it wrote with how often it trapped. <turns> of
                                       each kind for each processor. In turn number <planted> one write is left out.
  traps.py sum <ours>... -- <other>... whether the runs before the dashes lose more often than those behind them, by one
                                       raw file for each run. Ends with 1 if they do, and with 2 when a file is not whole
                                       or there are fewer than five on a side.

Losses come in clusters, and the same build can lose five times as much in one run as in the next. So a run counts as one
number here, and its turns say nothing by themselves.

A busy turn has 91 writes and no rest, a quiet one 22 and then a rest of 10 ms, as in cpu/guest.c.
"""
import ctypes
import json
import mmap
import os
import random
import signal
import struct
import sys
import time
from itertools import combinations
from math import comb

KINDS = {"busy": (91, 0), "quiet": (22, 0.01)}
# So rarely may a difference come by chance alone before it is called one. Four runs on each side cannot show that.
CHANCE = 0.01
LEAST = 5


def watch(address):
    """Has the kernel count the traps of this processor at each write to these 8 bytes, by this program alone."""
    kernel, hypervisor = 1 << 5, 1 << 6
    asked = struct.pack("<IIQQQQQIIQQ", 5, 72, 0, 0, 0, 0, kernel | hypervisor, 0, 2, address, 8)
    libc = ctypes.CDLL(None, use_errno=True)
    counter = libc.syscall(298, ctypes.create_string_buffer(asked), 0, -1, ctypes.c_long(-1), ctypes.c_ulong(0))
    if counter < 0:
        raise OSError(ctypes.get_errno(), "perf_event_open")
    return counter


def say(what, said):
    # One write, so that the lines of the processors do not mix.
    os.write(1, f"{what} {json.dumps(said)}\n".encode())


def processor(at, turns, planted):
    os.sched_setaffinity(0, {at})
    odd = 0

    def nobody(number, frame):
        nonlocal odd
        odd += 1

    signal.signal(signal.SIGTRAP, nobody)
    page = mmap.mmap(-1, mmap.PAGESIZE)
    word = ctypes.c_uint64.from_buffer(page)
    counter = watch(ctypes.addressof(word))
    seen = 0
    tally = {kind: {"turns": 0, "with_loss": 0, "lost": 0} for kind in KINDS}
    for turn in range(1, turns + 1):
        for kind, (writes, rest) in KINDS.items():
            for number in range(writes):
                for _ in range(1500):
                    pass
                if turn != planted or number:
                    word.value = number
            now, = struct.unpack("<Q", os.read(counter, 8))
            lost, seen = writes - (now - seen), now
            tally[kind]["turns"] += 1
            if lost:
                tally[kind]["with_loss"] += 1
                tally[kind]["lost"] += lost
                say("lost", {"processor": at, "kind": kind, "turn": turn, "lost": lost, "of": writes})
            time.sleep(rest)
    for kind, own in tally.items():
        say("end", {"processor": at, "kind": kind, **own, "odd": odd})


def count(turns, planted=0):
    processors = sorted(os.sched_getaffinity(0))
    say("begin", {"processors": len(processors), "turns": turns, "planted": planted, "kernel": os.uname().release})
    children = []
    for at in processors:
        child = os.fork()
        if not child:
            processor(at, turns, planted)
            os._exit(0)
        children.append(child)
    return max(os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) for child in children)


def read(text):
    """The turns of each kind, and how many of them lost something. Refuses what is not whole."""
    lines = [line.split(" ", 1) for line in text.splitlines()]
    said = {what: [json.loads(rest) for which, rest in lines if which == what] for what in ("begin", "lost", "end")}
    if len(said["begin"]) != 1:
        raise ValueError("it says nothing of its beginning")
    begin = said["begin"][0]
    whole = {(end["processor"], end["kind"]): end for end in said["end"]}
    found = {kind: {"turns": 0, "with_loss": 0, "bursts": 0} for kind in KINDS}
    for at in range(begin["processors"]):
        for kind, own in found.items():
            end = whole.get((at, kind))
            if not end:
                raise ValueError(f"processor {at} did not come to its end")
            if end["turns"] != begin["turns"]:
                raise ValueError(f"processor {at} made {end['turns']} of {begin['turns']} turns")
            lost = [one for one in said["lost"] if (one["processor"], one["kind"]) == (at, kind)]
            if len(lost) != end["with_loss"]:
                raise ValueError(f"processor {at} counts {end['with_loss']} turns with a loss and names {len(lost)}")
            own["turns"] += end["turns"]
            own["with_loss"] += len(lost)
            own["bursts"] += sum(10 * one["lost"] > one["of"] for one in lost)
    return found


def dealt(ours, others):
    """The ways to deal all runs out to the two sides anew: what the first side has then, and how many of its own are in it."""
    every = [(one, 1) for one in ours] + [(one, 0) for one in others]
    # All of them for up to ten runs on a side. Beyond that there are too many, and so many of them say it as well.
    deals = combinations(every, len(ours))
    if comb(len(every), len(ours)) > 200_000:
        dealer = random.Random(1)
        deals = (dealer.sample(every, len(ours)) for _ in range(200_000))
    return [tuple(map(sum, zip(*deal))) for deal in deals]


def compared(ours, others):
    """In what part of the ways the first would have as much or more, if both were alike. And between which differences of
    the two the true one lies, by the same ways: all those that would not have been called a difference, at 5 of 100."""
    ways, own = dealt(ours, others), sum(ours)
    chance = sum(has >= own - 1e-9 for has, _ in ways) / len(ways)
    # With this difference taken from all of ours, that way of dealing would come out even with what was seen.
    even = sorted((own - has) / (len(ours) - kept) for has, kept in ways if kept < len(ours))
    return chance, even[int(0.025 * len(even))], even[-1 - int(0.025 * len(even))]


def total(ours, others):
    sides = []
    for files in (ours, others):
        if len(files) < LEAST:
            print(f"INCOMPLETE {len(files)} runs on a side, and {LEAST} are the least")
            return 2
        sides.append([])
        for file in files:
            try:
                with open(file) as text:
                    sides[-1].append(read(text.read()))
            except (OSError, ValueError, KeyError) as error:
                print(f"INCOMPLETE {file}: {error}")
                return 2
    more = 0
    for kind in KINDS:
        for what, name in (("with_loss", "with a loss"), ("bursts", "that lost more than a tenth")):
            # Of 1,000 turns, as the runs need not be of one length.
            own, other = ([1000 * run[kind][what] / run[kind]["turns"] for run in side] for side in sides)
            by_chance, least, most = compared(own, other)
            often = by_chance <= CHANCE
            more |= often
            print(f"{kind} turns {name}: {'MORE OFTEN' if often else 'not more often'}, of 1,000 "
                  f"{', '.join(f'{one:.1f}' for one in own)} against {', '.join(f'{one:.1f}' for one in other)}, "
                  f"by chance in {100 * by_chance:.1f} of 100. Ours has {least:+.1f} to {most:+.1f} more of 1,000 (95 of 100)")
    return int(more)


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["count", turns]:
            sys.exit(count(int(turns)))
        case ["count", turns, planted]:
            sys.exit(count(int(turns), int(planted)))
        case ["sum", *files] if files.count("--") == 1:
            sys.exit(total(files[:files.index("--")], files[files.index("--") + 1:]))
        case _:
            sys.exit(__doc__)
