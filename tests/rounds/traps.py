# SPDX-License-Identifier: Apache-2.0
"""How many traps of a hardware breakpoint a machine loses. It orders no crash: it runs in an ordinary machine that is on.

  traps.py count <turns> [<planted>]   in the machine, as root. Each processor writes a watched word again and again, and
                                       after each turn compares how often it wrote with how often it trapped. <turns> of
                                       each kind for each processor. In turn number <planted> one write is left out, or
                                       with `after <n>` in the first turn after each n-th standstill of a second or more.
  traps.py sum <ours>... -- <other>... whether the runs before the dashes lose more often than those behind them, by one
                                       raw file for each run. Ends with 1 if they do, and with 2 when a file is not whole
                                       or there are fewer than five on a side.
  traps.py across <file> <utc>         whether a machine whose server crashed at this time (`utc` in what the second Linux
                                       writes of it) missed any from then on. Each processor names its longest standstill,
                                       which has to be the crash. Ends with 1 if it did, and with 2 when that does not fit.
                                       One of less than a second is no crash. That was added on 27 December 2026, after
                                       the counted crashes: in copies of them a standstill of 0.03 s was taken for one.
  traps.py paused <file> <ran>         whether a machine that was only stopped 120 times, for a second or more each, misses
                                       some soon after that. The answer is YES, NO or OPEN. Ends with 2 without an answer,
                                       also when its processors did not share one of the server, which <ran> says. When
                                       writes were left out after some of them it says only whether it saw all of these.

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
# So many turns of each kind has each processor to make after a crash, as in one run without one.
AFTER = 650
# After a crash 4 of 88 machines missed something in the first 407 ms. If a pause alone does that, 5.5 of 120 pauses have it, and
# none in 4 of 1,000 such tests. Losses that come at any time, at the pace of before the crashes, make 0.8 of 120, and four or
# more in 1 of 100 tests. So none and four are an answer, and what lies between is none.
SOON, PAUSES, ENOUGH = 0.407, 120, 4
# No turn takes nearly as long by itself.
PAUSE = 1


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
    odd = stops = 0
    every = int(planted.split()[1]) if isinstance(planted, str) else 0

    def nobody(number, frame):
        nonlocal odd
        odd += 1

    signal.signal(signal.SIGTRAP, nobody)
    page = mmap.mmap(-1, mmap.PAGESIZE)
    word = ctypes.c_uint64.from_buffer(page)
    counter = watch(ctypes.addressof(word))
    seen = 0
    tally = {kind: {"turns": 0, "with_loss": 0, "lost": 0} for kind in KINDS}
    longest, since = {}, time.time()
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
                say("lost", {"processor": at, "kind": kind, "turn": turn, "lost": lost, "of": writes, "at": time.time()})
            time.sleep(rest)
        was, since = since, time.time()
        if since - was > PAUSE:
            say("paused", {"processor": at, "turn": turn, "from": was, "to": since})
            stops += 1
            if every and stops % every == 0:
                planted = turn + 1
        if not longest or since - was > longest["to"] - longest["from"]:
            longest = {"turn": turn, "from": was, "to": since}
    say("stood", {"processor": at, **longest})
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


def across(file, crashed):
    """Did the machine of this file miss a trap in the turn in which its server crashed, or later?"""
    text = open(file).read()
    read(text)
    lines = [line.split(" ", 1) for line in text.splitlines()]
    said = {what: [json.loads(rest) for which, rest in lines if which == what] for what in ("begin", "lost", "stood")}
    stood, turns = {one["processor"]: one for one in said["stood"]}, said["begin"][0]["turns"]
    for at in range(said["begin"][0]["processors"]):
        if at not in stood:
            raise ValueError(f"processor {at} does not say when it stood still")
        own = stood[at]
        # The second Linux writes whole seconds.
        if not own["from"] - 1 <= crashed <= own["to"]:
            raise ValueError(f"processor {at} stood still from {own['from']} to {own['to']} at the longest, not at {crashed}")
        if own["to"] - own["from"] < PAUSE:
            raise ValueError(f"no crash seen at the crash: processor {at} stood still for only {own['to'] - own['from']:.3f} s")
        if turns - own["turn"] < AFTER:
            raise ValueError(f"processor {at} made {turns - own['turn']} turns after the crash, and {AFTER} are the least")
        print(f"processor {at} stood still for {own['to'] - own['from']:.3f} s in turn {own['turn']} of {turns}")
    after = [one for one in said["lost"] if one["turn"] >= stood[one["processor"]]["turn"]]
    print(f"missed before the crash: {len(said['lost']) - len(after)} turns")
    for one in after:
        # From the end of the turn in which it stood still, so up to a turn too few. Raw files of before do not have it.
        when = f" {1000 * (one['at'] - stood[one['processor']]['to']):.0f} ms after the comeback" if "at" in one else ""
        print(f"WRONG processor {one['processor']} missed {one['lost']} of {one['of']} traps{when} in {one['kind']} turn {one['turn']}")
    if not after:
        print("RIGHT no trap was missed from the crash on")
    return int(bool(after))


def share(ran, processors):
    """Complains unless all processors of the machine ran on one of the server. <ran> has a line for each at the beginning
    and at the end: which one it is, on which processor of the server it ran last, and for how long until then."""
    seen = {}
    for when, name, processor, ticks in map(str.split, open(ran)):
        seen.setdefault(name, {})[when] = processor, int(ticks)
    if len(seen) != processors or any(set(one) != {"begin", "end"} for one in seen.values()):
        raise ValueError(f"{len(seen)} of the machine's {processors} processors were seen on the server")
    if len({processor for one in seen.values() for processor, _ in one.values()}) != 1:
        raise ValueError("the machine's processors did not share one")
    for name, one in sorted(seen.items()):
        if one["end"][1] <= one["begin"][1]:
            raise ValueError(f"{name} did not run")


def paused(file, ran):
    """After how many of the pauses did the machine miss a trap soon?"""
    text = open(file).read()
    read(text)
    lines = [line.split(" ", 1) for line in text.splitlines()]
    said = {what: [json.loads(rest) for which, rest in lines if which == what] for what in ("begin", "lost", "paused")}
    soon, other, each = set(), 0, []
    for at in range(said["begin"][0]["processors"]):
        here = set()
        own = [one for one in said["paused"] if one["processor"] == at]
        if len(own) != PAUSES:
            raise ValueError(f"processor {at} tells of {len(own)} pauses, and it takes {PAUSES}")
        for lost in said["lost"]:
            if lost["processor"] == at:
                # In the turn that was stopped too, as nothing says on which side of the pause it was.
                after = {number for number, one in enumerate(own)
                         if lost["turn"] == one["turn"] or 0 <= lost["at"] - one["to"] <= SOON}
                here |= after
                other += not after
        soon |= here
        each.append(here)
    share(ran, said["begin"][0]["processors"])
    if planted := said["begin"][0]["planted"]:
        every = int(planted.split()[1])
        left_out = set(range(every - 1, PAUSES, every))
        # Each processor left out its own.
        seen = left_out.intersection(*each)
        print(f"PLANTED and {'seen' if seen == left_out else 'NOT SEEN as it was'}: {len(seen)} of {len(left_out)} pauses, "
              f"{f'{len(soon - left_out)} others, ' if soon - left_out else ''}and other turns {other} times")
        return int(seen != left_out)
    print(f"{'YES' if len(soon) >= ENOUGH else 'OPEN' if soon else 'NO'} {len(soon) or 'none'} of {PAUSES} pauses had a loss within "
          f"{1000 * SOON:.0f} ms, and {f'{ENOUGH} are enough' if len(soon) >= ENOUGH else f'other turns {other} times'}")
    return 0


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
        case ["across", file, crashed]:
            try:
                sys.exit(across(file, int(crashed)))
            except (OSError, ValueError, KeyError) as error:
                sys.exit(print(f"INCOMPLETE {file}: {error}") or 2)
        case ["paused", file, ran]:
            try:
                sys.exit(paused(file, ran))
            except (OSError, ValueError, KeyError) as error:
                sys.exit(print(f"INCOMPLETE {file}: {error}") or 2)
        case ["count", turns, planted]:
            sys.exit(count(int(turns), int(planted)))
        case ["count", turns, "after", every]:
            sys.exit(count(int(turns), f"after {int(every)}"))
        case ["sum", *files] if files.count("--") == 1:
            sys.exit(total(files[:files.index("--")], files[files.index("--") + 1:]))
        case _:
            sys.exit(__doc__)
