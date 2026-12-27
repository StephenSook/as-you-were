#!/usr/bin/env python3
"""count.py <folder>...: what became of each usual restart, from the raw files of a round alone.

look.txt is what look.py saw through QEMU's monitor, trace.txt what KVM told of the same server: for which processors it accepted an
interrupt that cannot be held off (NMI), and each write to the port that resets the server. The first restart of a round is the one of the installation,
before any crash. It says how often this firmware resets the server at a usual start.
"""

import json
import re
import sys
from pathlib import Path

LINE = re.compile(r"(\d\d):(\d\d):(\d\d\.\d{3}) (event (\w+) (\{.*\}), |HANG: |a usual start: .* Linux began (\d+) s after it|reset by hand)")
# A Linux that begins so much later than at the restart of the installation is not usual, and neither is one that is reset so soon again:
# between two restarts of a round lies a crash at least.
LATE, SOON = 10, 10
NMI = re.compile(r" (\d+\.\d+): kvm:kvm_apic_accept_irq: apicid (\d+) vec 0 \(NMI\|edge\)")
# Linux ends its restart with an f there. SeaBIOS then writes a 2 and a 6 of its own.
RESET = re.compile(r" (\d+\.\d+):\s+kvm:kvm_pio: pio_write at 0xcf9 size 1 count 1 val 0xf ")


def seen(text):
    """Each restart that the server itself began: how many resets of its own until Linux began, after how long that was, and what went
    wrong with it. What nobody saw to its end is wrong."""
    found, open_, began = [], False, 0
    for hours, minutes, seconds, what, event, data, after in LINE.findall(text):
        at = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        if event == "RESET" and json.loads(data)["guest"]:
            if open_:
                found[-1]["resets"] += 1
            elif found and at - began < SOON:
                found[-1]["wrong"].append("it was reset again after Linux had begun")
                found[-1]["resets"] += 1
                open_ = True
            else:
                found.append({"resets": 1, "after": None, "wrong": []})
                open_ = True
        elif not found:
            if not event:
                raise ValueError(f"{what} without a restart before it")
        elif event == "STOP":
            found[-1]["wrong"].insert(0, "QEMU stopped the server")
        elif event == "SHUTDOWN" and open_ and json.loads(data)["guest"]:
            found[-1]["wrong"].append("the server went off")
        elif event == "RESET" and open_:
            found[-1]["wrong"].append("it was reset from outside")
        elif what == "HANG: ":
            found[-1]["wrong"].append("it hung")
        elif after and open_:
            found[-1]["after"], open_, began = int(after), False, at
    return found


def told(text):
    """For each restart by Linux the processors that were sent an NMI since the one before."""
    if "PERF_RECORD_LOST" in text:
        raise ValueError("the trace lost events, so it counts nothing")
    found, now = [], []
    for line in text.splitlines():
        if nmi := NMI.search(line):
            now.append(int(nmi[2]))
        elif RESET.search(line):
            found.append(now)
            now = []
    return found


def restarts(folder):
    """The restarts of a round after the one of the installation."""
    all_ = seen((folder / "look.txt").read_text())
    if len(all_) < 2:
        raise ValueError(f"{folder}: no restart after the installation")
    trace = folder / "trace.txt"
    nmis = told(trace.read_text()) if trace.exists() else [None] * len(all_)
    if len(nmis) != len(all_):
        raise ValueError(f"{folder}: {len(all_)} restarts seen, {len(nmis)} in the trace")
    usual, *rest = all_
    if usual["wrong"] or usual["after"] is None or (nmis[0] or []):
        raise ValueError(f"{folder}: the restart of the installation was not usual")
    for one, sent in zip(rest, nmis[1:], strict=True):
        if one["resets"] != usual["resets"]:
            one["wrong"].append(f"{one['resets']} resets")
        if one["after"] is None:
            one["wrong"].append("no Linux was seen after it")
        elif one["after"] > usual["after"] + LATE:
            one["wrong"].append(f"Linux began only {one['after']} s after it")
        one["usual"] = not one["wrong"]
        one["came"] = "as usual" if one["usual"] else one["wrong"][0]
        one["to 0"] = None if sent is None else sent.count(0)
    return rest


def row(folder):
    all_ = restarts(folder)
    sent = sorted({one["to 0"] for one in all_ if one["to 0"] is not None})
    came = [one["came"] for one in all_ if not one["usual"]]
    return " | ".join(
        (
            f"[`{folder.name}`]({folder.name})",
            f"{sum(one['usual'] for one in all_)} of {len(all_)}",
            ", ".join(came) or "",
            " or ".join(map(str, sent)) or "not traced",
        )
    )


if __name__ == "__main__":
    # Without a folder there is nothing to count, and that is no answer.
    if len(sys.argv) < 2:
        sys.exit("count.py <folder of a round>...: the restarts of each round, as a row of its page")
    for name in sys.argv[1:]:
        print(f"| {row(Path(name))} |")
