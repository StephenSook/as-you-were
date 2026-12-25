"""On a computer under a virtual server, as root: mover.py <seconds>. The control of numbers.py: from the moment a virtual server
is there, each thread that runs one of its processors is sent from one real processor to another and back, all the time. A
count that shows nothing while this runs would say nothing about a server that is left alone.
"""
import glob
import os
import pathlib
import random
import sys
import time


def threads():
    """The threads of all processors that this computer's KVM runs"""
    found = set()
    for file in glob.glob("/sys/kernel/debug/kvm/*/vcpu*/pid"):
        try:
            found.add(int(pathlib.Path(file).read_text()))
        except (OSError, ValueError):
            pass  # ignored: that server went down while we looked
    return sorted(found - {0})


def stay(pick):
    """Half of the times no longer than the order takes, else up to a tenth of a millisecond, or about one"""
    much = pick.random()
    if much < 0.5:
        return
    if much < 0.9:
        until = time.perf_counter() + pick.random() * 1e-4
        while time.perf_counter() < until:
            pass
    else:
        time.sleep(pick.expovariate(1000))


def main(seconds):
    have, pick = sorted(os.sched_getaffinity(0)), random.Random(11)
    end, looked, known, moves = time.monotonic() + seconds, 0, [], 0
    while time.monotonic() < end:
        if time.monotonic() - looked > 1:
            looked, known = time.monotonic(), threads()
        if not known:
            time.sleep(0.2)
            continue
        one, there = pick.choice(known), pick.sample(have, 2)
        try:
            for processor in there:
                os.sched_setaffinity(one, {processor})
                stay(pick)
            moves += 1
        except ProcessLookupError:
            looked = 0
    for one in threads():
        try:
            os.sched_setaffinity(one, set(have))
        except ProcessLookupError:
            pass  # ignored: it has ended, and nothing of it is left on one processor
    print(f"{moves} moves", flush=True)


main(float(sys.argv[1]))
