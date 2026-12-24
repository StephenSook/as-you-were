# SPDX-License-Identifier: Apache-2.0
"""The sums of tests/rounds/waits.sh.

    waits.py clocks                 this computer's two clocks at one moment
    waits.py ask <address> <port>   what stood.py in a machine tells, and when it did
    waits.py sum <folder>           for each crash: how long it stopped the machines, and the longest wait after that

The crash stops a machine and its caller too. Which of their waits was the crash is known from when it was asked for, and
not from its length. What counts here is what comes after its end, while the second Linux takes the memory and the
server's own system starts."""
import json
from pathlib import Path
import re
import socket
import statistics
import sys
import time

KINDS = "grows", "CONTROL-stays"
# As waits.sh makes the machines.
PROCESSORS = 2
# The wait of a crash begins at most so long after the crash was asked for, in seconds, and has at least so many ms.
SOON, LONG = 2, 500
# The two clocks of a machine and of this computer are put together with the time that one question takes.
CLOCKS = 0.1
# What was decided before any run: with raise grow the median of the first answers after a crash is at most so many ms later
# than without it, and afterwards no answer takes longer than so many ms. Fewer rounds of each kind decide nothing.
LATER, LONGEST, ROUNDS = 100, 500, 5


def clocks():
    print(json.dumps(dict(time=time.time(), raw_ns=time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))))


def ask(address, port):
    with socket.create_connection((address, int(port)), 5) as peer, peer.makefile() as answer:
        told = json.loads(answer.read())
    print(json.dumps(dict(told_at=time.time(), **told)))


def asked(folder):
    """When this crash was asked for, on the clock of the callers."""
    both = json.loads((folder / "clocks.json").read_text())
    at = int(re.search(r"^asked_ns=(\d+)$", (folder / "crash.txt").read_text(), re.M)[1])
    return both["time"] + (at - both["raw_ns"]) / 1e9


def split(waits, at, who):
    """The wait of the crash that was asked for at `at`, and the longest one after its end, both in ms. `waits` are pairs of
    when one began and how many ms it had."""
    waits = sorted(waits)
    found = [(begun, late) for begun, late in waits if at - CLOCKS <= begun <= at + SOON and late >= LONG]
    if not found:
        raise ValueError(f"{who} did not stand still at the crash")
    begun, crash = found[0]
    end = begun + crash / 1000
    # What began in the crash is a part of it only up to its end.
    later = [min(late, (one + late / 1000 - end) * 1000) for one, late in waits if one > begun]
    return crash, max([0, *later])


def machine(told, at, name):
    """The two for each processor of a machine."""
    if len(told["stood"]) != PROCESSORS:
        raise ValueError(f"{name} told of {len(told['stood'])} processors")
    ahead = told["told_at"] - told["now"]
    for processor, stood in sorted(told["stood"].items()):
        yield split([(begun + ahead, late) for begun, late in stood], at, f"processor {processor} of {name}")


def caller(rows, at, name):
    """The two for a caller, from its own numbers."""
    *slow, last = rows
    if last["wrong"] or last["broke"] or len(last["boots"]) != 1 or last["answered"] != last["asked"]:
        raise ValueError(f"the connection did not hold: {last}")
    return split([(row["sent"], row["took_ms"]) for row in slow], at, f"the caller of {name}")


def crash(folder, kind, machines):
    steps = (folder / "steps.txt").read_text()
    grew = "ms: checked" in steps, "NOT PROTECTED" not in steps, "\nloaded ends with 0\n" in steps
    if kind == "grows" and not all(grew):
        raise ValueError("the memory was not taken, or not to the end")
    if kind != "grows" and any(grew):
        raise ValueError("the second Linux took the memory, or was protected")
    at = asked(folder)
    seen = {"machine": [], "caller": []}
    for number in range(1, machines + 1):
        name = f"machine {number}"
        seen["machine"] += machine(json.loads((folder / f"stood-{number}.json").read_text()), at, name)
        rows = [json.loads(line) for line in (folder / f"asked-{number}.jsonl").read_text().splitlines()]
        seen["caller"].append(caller(rows, at, name))
    return seen


def decided(first, longest, rounds):
    """What is said about the limits, a line each, and whether all of them are kept."""
    if rounds < ROUNDS:
        return [f"NOT DECIDED: {rounds} rounds of each kind, and it takes {ROUNDS}"], False
    with_it, without = (statistics.median(first[kind]) for kind in KINDS)
    kept = with_it - without <= LATER, longest <= LONGEST
    lines = [
        f"first answer after the crash: median {with_it:.0f} ms of {len(first[KINDS[0]])} with raise grow, "
        f"{without:.0f} ms of {len(first[KINDS[1]])} without it, {with_it - without:.0f} ms later, at most {LATER}",
        f"longest answer after that with raise grow: {longest:.1f} ms, at most {LONGEST}",
    ]
    return [f"{'KEPT' if one else 'MISSED'}: {line}" for one, line in zip(kept, lines)], all(kept)


def main(folder):
    machines = len((folder / "machines").read_text().splitlines())
    rounds = int((folder / "rounds").read_text())
    after, first, wrong = {}, {}, 0
    for name, kind in ((f"{kind}-{number}", kind) for number in range(1, rounds + 1) for kind in KINDS):
        try:
            seen = crash(folder / name, kind, machines)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"{name}: WRONG, {error}")
            wrong += 1
            continue
        first.setdefault(kind, []).extend(crash for crash, _ in seen["caller"])
        said = []
        for who, waits in seen.items():
            longest = max(late for _, late in waits)
            after.setdefault((kind, who), []).append(longest)
            said.append(f"{who}s: the crash {max(crash for crash, _ in waits):.0f} ms, then at most {longest:.1f} ms")
        print(f"{name}: {'; '.join(said)}")
    for (kind, who), longest in sorted(after.items()):
        print(f"{kind}, longest wait of a {who} after the crash: median {statistics.median(longest):.1f} ms, "
              f"longest {max(longest):.1f} ms of {len(longest)} crashes")
    if wrong:
        print(f"NOT DECIDED: {wrong} crashes are no numbers")
        return 1
    lines, kept = decided(first, max(after[KINDS[0], "caller"]), rounds)
    print("\n".join(lines))
    return 0 if kept else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["clocks"]:
        clocks()
    elif len(sys.argv) == 4 and sys.argv[1] == "ask":
        ask(*sys.argv[2:])
    elif len(sys.argv) == 3 and sys.argv[1] == "sum":
        sys.exit(main(Path(sys.argv[2])))
    else:
        sys.exit(__doc__)
