#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One round of results/rented-13: trial.py as it is in results/rented-11, with these differences and nothing else:

 1. What belongs to one server comes from server.json beside this file: the places of the network card and the graphics unit, the last moments
    for the begin of a round and for an order, and how many crashes there may be in all. With an empty place in it nothing is crashed.
 2. When the card has another driver than `ice`, the look at its two ports is left out, and each crash says so in said.txt.
 3. The time is asked once more right before the order that crashes the server. real.py asks it before the wait for the console, and that wait
    can take 15 minutes.
 4. `round.py may-begin` ends with 0 as long as a round may begin, and with 4 afterwards. pair.sh asks that first.
 5. A first yes of `raise status` later than 240 s after the panic is a crash that is not whole. real.py would take a later one too."""
import json
import os
from pathlib import Path
import re
import sys
import time

import trial
from trial import real

SETTINGS = Path(os.environ.get("SERVER_JSON") or Path(real.HERE) / "server.json")
NEEDED = ("processors", "card_driver", "card_ports", "card_names", "last_begin", "last_order", "most_crashes", "filled_in")
trial_crash, trial_ports = real.Real.crash, trial.ports


def settings(path):
    """What server.json says. The graphics unit and its USB controller may be null when the server has none; nothing else may."""
    its = json.loads(path.read_text(encoding="utf-8"))
    empty = [name for name in NEEDED if its.get(name) is None]
    if empty:
        sys.exit(f"server.json is not filled in: {', '.join(empty)}")
    if (its.get("graphics") is None) != (its.get("usb") is None):
        sys.exit("server.json names only one of the graphics unit and its USB controller")
    return its


def crash(self, n, processor):
    if time.time() > min(self.args.last, IS["last_order"]):
        raise (real.Loss if self.crashed else real.Incomplete)("the last moment for an order is over, asked right before it")
    return trial_crash(self, n, processor)


def ports(kernel):
    if IS["card_driver"] != "ice":
        print(f"the card's driver is {IS['card_driver']}: the look at its two ports is left out", flush=True)
        return []
    return trial_ports(kernel)


def late(rows):
    """The crashes after which `raise status` said yes for the first time later than it has to."""
    return [row["crash"] for row in rows if row["after_panic_ms"]["protected"] > real.PROTECTED * 1000]


def main():
    if sys.argv[1:] == ["may-begin"]:
        over = time.time() > IS["last_begin"]
        print("no round begins any more" if over else "a round may begin")
        return 4 if over else 0
    code = real.main()
    folder = Path(sys.argv[2])  # round.py row <new folder> ...
    rows = [json.loads(line) for line in (folder / "rounds.jsonl").read_text(encoding="utf-8").splitlines()] if (folder / "rounds.jsonl").exists() else []
    if late(rows):
        print(f"NOT WHOLE: the first yes of raise status came later than {real.PROTECTED} s after crash {late(rows)}", flush=True)
        return 1
    return code


IS = settings(SETTINGS)
trial.ports, real.Real.crash = ports, crash
real.LAST, real.MOST["row"], real.ORDERS = IS["last_order"], IS["most_crashes"], Path(real.HERE) / "orders-13.txt"
real.GRAPHICS, real.USB = IS["graphics"], IS["usb"]
real.CARD = re.compile("|".join([rf" {re.escape(IS['card_driver'])}\b", *map(re.escape, [*IS["card_ports"], *IS["card_names"]])]))
if __name__ == "__main__":
    sys.exit(main())
