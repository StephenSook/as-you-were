# SPDX-License-Identifier: Apache-2.0
"""The sums of tests/rounds/waits.sh.

    waits.py ask <address> <port>   what stood.py in a machine tells
    waits.py sum <folder>           for each crash: how long it stopped the machines, and the longest wait after that

The crash itself is the longest wait of all, for a machine and for its caller. What counts here is what comes after its
end, while the second Linux takes the memory and the server's own system starts."""
import json
from pathlib import Path
import socket
import statistics
import sys


def ask(address, port):
    with socket.create_connection((address, int(port)), 5) as peer, peer.makefile() as answer:
        text = answer.read()
    json.loads(text)
    print(text)


def machine(told):
    """For each processor of a machine: the crash, and the longest time after it that it stood still, in ms."""
    for processor, stood in sorted(told["stood"].items()):
        if not stood:
            raise ValueError(f"processor {processor} saw no crash")
        at, crash = max(stood, key=lambda one: one[1])
        yield crash, max((late for begun, late in stood if begun > at), default=0)


def caller(rows):
    """The same for a caller, from its own numbers. What it had sent in the crash was answered at the end of it."""
    *slow, last = rows
    if last["wrong"] or last["broke"] or len(last["boots"]) != 1 or last["answered"] != last["asked"]:
        raise ValueError(f"the connection did not hold: {last}")
    crash = max(slow, key=lambda row: row["took_ms"])
    over = crash["sent"] + crash["took_ms"] / 1000
    return crash["took_ms"], max((row["took_ms"] for row in slow if row["sent"] > over), default=0)


def crash(folder):
    seen = {"machine": [], "caller": []}
    for file in sorted(folder.glob("stood-*.json")):
        seen["machine"] += machine(json.loads(file.read_text()))
    for file in sorted(folder.glob("asked-*.jsonl")):
        seen["caller"].append(caller([json.loads(line) for line in file.read_text().splitlines()]))
    if not seen["machine"] or not seen["caller"]:
        raise ValueError(f"{folder.name}: nobody saw anything")
    return seen


def main(folder):
    after, wrong = {}, 0
    for one in sorted(folder.glob("*-[0-9]*")):
        kind = one.name.rpartition("-")[0]
        try:
            seen = crash(one)
            # The one kind has to have taken the memory, and the other one not.
            if ("ms: checked" in (one / "steps.txt").read_text()) != (kind == "grows"):
                raise ValueError("the memory was taken in the wrong kind")
        except (OSError, ValueError, KeyError) as error:
            print(f"{one.name}: WRONG, {error}")
            wrong += 1
            continue
        said = []
        for who, waits in seen.items():
            longest = max(late for _, late in waits)
            after.setdefault((kind, who), []).append(longest)
            said.append(f"{who}s: the crash {max(crash for crash, _ in waits):.0f} ms, then at most {longest:.1f} ms")
        print(f"{one.name}: {'; '.join(said)}")
    for (kind, who), longest in sorted(after.items()):
        print(f"{kind}, longest wait of a {who} after the crash: median {statistics.median(longest):.1f} ms, "
              f"longest {max(longest):.1f} ms of {len(longest)} crashes")
    return 1 if wrong or not after else 0


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "ask":
        ask(*sys.argv[2:])
    elif len(sys.argv) == 3 and sys.argv[1] == "sum":
        sys.exit(main(Path(sys.argv[2])))
    else:
        sys.exit(__doc__)
