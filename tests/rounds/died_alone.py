#!/usr/bin/env python3
"""Server 1 dies as died.py lets server 3 die. It keeps no machine, but the table of the callers' connections: it is the
cluster's ingress. In this order:

  interrupt  a wrong write in an interrupt. Our second Linux has to go on there
  unread     the same, but before it the second Linux is loaded once more by a loader that does not find the name of Linux's
             count of machine checks. It has to load all the same and say so. After the crash all has to go on, and a person
             is told to look at the hardware
  hardware   an error of the hardware. Our second Linux has to refuse, or a damaged table would be used

Such a server has no second Linux after a crash that it went on from, until somebody restarts it (docs/LIMITS.md). So it is
restarted here before it dies again.

  ALONE=<new folder> THEN=tests/rounds/died_alone.py tests/rounds/three.sh ways <folder of a round> <way> <release> --looks

Nothing asks for the callers' connections here. What becomes of them after a crash that goes on is in the rounds of
cluster.py. This is only about whether the second Linux goes on, and what it says."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import died
from faults import boot
from virtax import Rig
from witness import clock, save

WAYS = ("interrupt", "unread", "hardware")
# The loader reads the names of Linux there. A file without the one name lies over it until this Linux ends.
HIDDEN = """set -e; grep -v ' mce_panicked$' /proc/kallsyms > /root/names
test $(grep -c . /root/names) = $(($(grep -c . /proc/kallsyms) - 1)); mount --bind /root/names /proc/kallsyms
code=0; /usr/lib/raise/raise arm 2>&1 || code=$?; echo "it ended with $code" """
NOTE = "note: after a crash only the words in its log can tell whether a machine check ended this Linux: "
UNREAD = "what ended the dead Linux is not known: its count of machine checks cannot be read: "


def restarted(call):
    """When this server runs on a second Linux, somebody restarts it. Whether it needed a reset by hand for that."""
    if not died.HIT.second():
        return False
    before = boot(died.HIT)
    try:
        call("ssh", "systemctl reboot", timeout=60)
    except (RuntimeError, subprocess.TimeoutExpired):
        pass  # The connection ends with the server. Whether it restarted is looked at.
    there, pressed = died.came_back(before)
    if not there or died.HIT.second():
        raise RuntimeError("server 1 did not restart as a computer does")
    return bool(pressed)


def one(root, way):
    call = died.HIT.call
    by_hand = restarted(call)
    # Only a server that is protected shows anything: without a second Linux it starts again in any case.
    # ignored: the word it says is looked at, whatever the exit code
    ready, _ = died.wait_for(lambda: call("ssh", "/usr/lib/raise/raise status > /dev/null 2>&1 && echo yes || true",
                                          timeout=30).strip() == "yes", time.monotonic() + 180)
    before = boot(died.HIT)
    fault = "interrupt" if way == "unread" else way
    died.ready_to_die(call, fault)
    loader = call("ssh", HIDDEN, timeout=120) if way == "unread" else ""
    (root / "loader.txt").write_text(loader)
    begun, asked = (died.folder_of_the_server() / "console.txt").stat().st_size, clock()
    died.die(fault, call)
    there, pressed = died.came_back(before)
    second = bool(died.HIT.second()) if there else None
    # ignored: the same
    works, _ = died.wait_for(lambda: call("ssh", "systemctl is-active virtax-ingress || true",
                                          timeout=6).strip() == "active", time.monotonic() + 120)
    text, after = died.both_words(begun)
    (root / "last-words.txt").write_text(text)
    (root / "next-words.txt").write_text(after)
    planted, named = died.of_the_fault(fault, text)
    found = dict(way=way, server=1, protected=bool(ready), loader=loader.splitlines(), planted=planted, named=named, second_linux=second,
                 reset_by_hand=by_hand or bool(pressed), login_s=there and round((there - asked) / died.SEC, 1), works=bool(works),
                 looks=died.looked(after, died.status_of_the_server(root)))
    save(root / "alone.json", found, "x")
    return found


def as_expected(found):
    if not (found["protected"] and found["planted"] and found["named"] and found["works"]) or found["reset_by_hand"]:
        return False
    if found["way"] == "unread":
        loader, looks = found["loader"], found["looks"]
        return (found["second_linux"] is True and "it ended with 0" in loader and any(NOTE in line for line in loader)
                and looks["refused"] == [] and [why.startswith(UNREAD) for why in looks["unclear"]] == [True]
                and looks["told"] == looks["unclear"])
    return (found["second_linux"] == (died.expected(found["way"], True, True) == "second")
            and found["looks"] == died.of_the_end(found["way"]))


def main():
    died.HIT = Rig(60)
    root, good = Path(os.environ["ALONE"]), True
    root.mkdir(parents=True)
    with died.searched_after(root):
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
