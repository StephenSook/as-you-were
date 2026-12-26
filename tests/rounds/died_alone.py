#!/usr/bin/env python3
"""Server 1 dies as died.py lets server 3 die. It keeps no machine, but the table of the callers' connections: it is the
cluster's ingress. First by a wrong write in an interrupt, and our second Linux has to go on there. Then by an error of the
hardware, and it has to refuse, or a damaged table would be used.

  ALONE=<new folder> THEN=tests/rounds/died_alone.py tests/rounds/three.sh ways <folder of a round> <way> <release> --looks

Nothing asks for the callers' connections here. What becomes of them after a crash that goes on is in the rounds of
cluster.py. This is only about whether the second Linux goes on, and what it says."""
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import died
from faults import boot
from virtax import Rig
from witness import clock, save

WAYS = ("interrupt", "hardware")


def one(root, way):
    call = died.HIT.call
    # Only a server that is protected shows anything: without a second Linux it starts again in any case.
    # ignored: the word it says is looked at, whatever the exit code
    ready, _ = died.wait_for(lambda: call("ssh", "/usr/lib/raise/raise status > /dev/null 2>&1 && echo yes || true",
                                          timeout=30).strip() == "yes", time.monotonic() + 180)
    before = boot(died.HIT)
    died.ready_to_die(call, way)
    begun, asked = (died.folder_of_the_server() / "console.txt").stat().st_size, clock()
    died.die(way, call)
    there, pressed = died.came_back(before)
    second = bool(died.HIT.second()) if there else None
    # ignored: the same
    works, _ = died.wait_for(lambda: call("ssh", "systemctl is-active virtax-ingress || true",
                                          timeout=6).strip() == "active", time.monotonic() + 120)
    text, after = died.both_words(begun)
    (root / "last-words.txt").write_text(text)
    (root / "next-words.txt").write_text(after)
    planted, named = died.of_the_fault(way, text)
    found = dict(way=way, server=1, protected=bool(ready), planted=planted, named=named, second_linux=second,
                 reset_by_hand=bool(pressed), login_s=there and round((there - asked) / died.SEC, 1), works=bool(works),
                 looks=died.looked(after, died.status_of_the_server(root)))
    save(root / "alone.json", found, "x")
    return found


def as_expected(found):
    return (found["protected"] and found["planted"] and found["named"] and found["works"] and not found["reset_by_hand"]
            and found["second_linux"] == (died.expected(found["way"], True, True) == "second")
            and found["looks"] == died.of_the_end(found["way"]))


def main():
    died.HIT = Rig(60)
    root, good = Path(os.environ["ALONE"]), True
    root.mkdir(parents=True)
    for way in WAYS:
        (root / way).mkdir()
        found = one(root / way, way)
        good = as_expected(found) and good
        print(json.dumps(found), "as expected" if as_expected(found) else "NOT as expected", flush=True)
        if found["login_s"] is None:
            break
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
