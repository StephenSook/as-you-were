# SPDX-License-Identifier: Apache-2.0
"""Where the processors of two test servers run on the real server, for below.sh.

below.py <pid> <pid> <how> <seconds>
  free    where Linux likes, on eight processors that both share
  apart   each on a processor of its own, so that no processor of the real server ever runs both
  mixed   each moves on every 20 ms, to where one of the other server has just run
"""
import os
import pathlib
import sys
import time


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


if __name__ == "__main__":
    main(*sys.argv[1:])
