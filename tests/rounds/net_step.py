#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""net_step.py <folder>: how long a second Linux takes from its storage server to its network, with two builds side by side.

The folder has one folder for each server, release-1, joined-1 and so on, with net-<crash>.txt in it: what raise-net wrote down in
/run/raise/net.txt, and the steps of the second Linux behind it. The first crash of each server is shown and does not count.

The rule, written before the rounds. THE BUILD: each counted crash of the joined build took longer than each of the release, and the
middles are 50 ms or more apart. THE SIZE: each counted crash of the release took 675 ms or more. Both can be true. UNDECIDED: neither.

Behind each crash stands a sum, made after the rounds: raise-net's own times put together, once with the packet programs of the worker and
of the ingress node loaded side by side, as in the release, and once one after the other, as in the joined build. It takes the network
cards as already there. So it says nothing about a server whose cards take long to appear, as those of a real one can.
"""

import json
import re
import statistics
import sys
from pathlib import Path

STEP = re.compile(r"^ *(\d+) ms (the storage server is started|the network is there)$", re.M)
WAITED = "waited for the machines' programs"


def side_by_side(worker, taps, ingress, host):
    return host + max(worker + taps, ingress)


def one_after_the_other(worker, taps, ingress, host):
    """The cards are there at once, so the ingress node waits for the worker's programs and for nothing else."""
    return max(worker + taps, worker + host + ingress)


def read(text):
    """From the storage server to the network in ms, and raise-net's own times in ms."""
    at = {what: int(ms) for ms, what in STEP.findall(text)}
    own = json.loads(next(line for line in text.splitlines() if line.startswith("{")))
    return at["the network is there"] - at["the storage server is started"], {what: us / 1000 for what, us in own["steps_us"]}


def parts(own):
    return tuple(own[what] for what in ("worker: opened", "worker: taps", "ingress: opened", "host and namespace"))


def measured(own):
    """The part of raise-net that the sum is about."""
    return own.get(WAITED, 0) + own["host and namespace"] + own["taps, programs and tables"]


def crashes(folder):
    """(server, crash, ms, raise-net's own times), in the order of the names."""
    for server in sorted(one for one in folder.iterdir() if one.is_dir()):
        for file in sorted(server.glob("net-*.txt")):
            yield server.name, int(file.stem.split("-")[1]), *read(file.read_text(errors="replace"))


def judge(release, joined):
    said = []
    if min(joined) > max(release) and statistics.median(joined) - statistics.median(release) >= 50:
        said.append("THE BUILD")
    if min(release) >= 675:
        said.append("THE SIZE")
    return " and ".join(said) or "UNDECIDED"


def main(folder):
    counted = {"release": [], "joined": []}
    for server, crash, ms, own in crashes(folder):
        four = parts(own)
        print(f"{server} crash {crash}: {ms} ms{'' if crash > 1 else ' (does not count)'}, waited {own.get(WAITED, 0):.0f} ms; "
              f"its parts {measured(own):.0f} ms, summed side by side {side_by_side(*four):.0f}, one after the other {one_after_the_other(*four):.0f}")
        if crash > 1:
            counted[server.split("-")[0]].append(ms)
    if len(counted["release"]) != 4 or len(counted["joined"]) != 4:
        sys.exit("NOT COMPLETE: four counted crashes of each build are needed")
    print("middles", *(f"{build} {statistics.median(times):.0f} ms" for build, times in counted.items()), judge(*counted.values()), sep=", ")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
