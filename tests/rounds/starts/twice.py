#!/usr/bin/env python3
"""twice.py <folder of a job>...: was the program of a machine started twice, and does the machine still run?

One line for each start, read from its cost.txt, with "?" for what that file does not hold:
- given up: the tries of the worker to begin the machine's program that it broke off after 20 seconds, and whether the last try
  before init's answer was one of them.
- cut by a ping: the tries that ended because init did not answer the monitor's ping in time.
- starts: how often init says in the machine's own log that it started the program.
- in use: whether a program that was started a second time said that its port is taken.
- machine: its state at the end. "stopped, wanted running" is one whose program was not begun yet: it did not stop.
Then the sums for each processor and side.
"""

import collections
import pathlib
import re
import sys

SAY = {None: "?", True: "yes", False: "no"}


def part(said, name):
    """What the command that begins with `name` said, or None where it is not there or did not work."""
    found = re.search(rf"^=== {re.escape(name)}[^\n]*\n(.*?)(?=^=== |\Z)", said, re.MULTILINE | re.DOTALL)
    return found[1] if found and "\n--- code " not in "\n" + found[1] else None


def read(folder):
    path = folder / "cost.txt"
    said = re.sub(r"\x1b\[[0-9;]*m", "", path.read_text(encoding="utf-8", errors="replace")) if path.exists() else ""
    tries = dict(re.findall(r"T([\d:.]+Z)\s+(?:INFO|WARN) virtax_worker::inside: (init [^\n]*)", said))
    order = [tries[moment] for moment in sorted(tries)]
    up = ["did not answer within" in line for line in order]
    began = [at for at, line in enumerate(order) if "init began" in line]
    log, wrote = part(said, "timeout 20 vx machine exec"), part(said, "cat /root/followed.txt")
    state = re.search(r"^mch_\w+\s+plain\s+\w+\s+(\w+)(?: \S+ (\w+))?", said, re.MULTILINE)
    return {
        "up": sum(up),
        "cut": sum('"http2 error"' in line for line in order),
        "last": bool(began and began[0] and up[began[0] - 1]),
        "starts": len(set(re.findall(r"INFO the command runs pid=\d+", log))) if log and "virtax-init" in log else None,
        "used": None if wrote is None else "in use" in wrote,
        "state": state and (f"{state[1]}, wanted {state[2]}" if state[2] else state[1]),
    }


def main():
    sums = collections.defaultdict(collections.Counter)
    for job in map(pathlib.Path, sys.argv[1:]):
        for line in (job / "log.txt").read_text(encoding="utf-8", errors="replace").splitlines():
            if "START|" not in line:
                continue
            number, side, processor, end, *_ = line.split("START|", 1)[1].split("|")
            saw = read(job / f"{number}-{side}")
            twice = True if saw["used"] or (saw["starts"] or 0) > 1 else False if saw["starts"] else None
            print(
                f"{job.name} {number} {side}, {processor}: {end}; given up {saw['up']}, the last one before init's answer:"
                f" {SAY[saw['last']]}; cut by a ping {saw['cut']}; starts {saw['starts'] or '?'}; in use: {SAY[saw['used']]}; machine {saw['state'] or '?'}"
            )
            sums[processor, side].update(
                {
                    "starts": 1,
                    "a try given up": saw["up"] > 0,
                    "the last try given up": saw["last"],
                    "a try cut by a ping": saw["cut"] > 0,
                    "program started twice": twice is True,
                    "not known whether twice": twice is None,
                    "machine stopped": saw["state"] == "stopped",
                    "its program not begun in time": (saw["state"] or "").endswith("wanted running"),
                    "stopped without a second start that was seen": saw["state"] == "stopped" and twice is not True,
                    "state not known": saw["state"] is None,
                }
            )
    for (processor, side), count in sorted(sums.items()):
        print(f"{processor}, {side}: " + ", ".join(f"{name} {int(number)}" for name, number in count.items()))


main()
