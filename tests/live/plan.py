#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The moments of the crashes under the live page. site/live-plan.json has them, and the page draws one row for each, whatever came of it.

  plan.py            writes that file
  plan.py --check    ends with 1 when the file is another one than this program makes
  plan.py --table    the rows for results/live-1/before.md, each with its round of the public beacon"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

FILE = Path(__file__).resolve().parents[2] / "site/live-plan.json"
FIRST, SLOTS, EVERY = datetime(2027, 1, 1, 12, tzinfo=timezone.utc), 33, timedelta(hours=2)
ENDS = "2027-01-04T06:00:00Z"
# The beacon drand, chain "quicknet": when its round 1 was due, and how often one comes. A slot's round is due DRAWN seconds before the slot.
GENESIS, PERIOD, DRAWN = 1692803367, 3, 600


def utc(at):
    """Seconds since 1970 as the time that the files have."""
    return datetime.fromtimestamp(int(at), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seconds(slot):
    return int(datetime.strptime(slot, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


def beacon(slot):
    """The round of the beacon that says on which processor the crash of this slot comes."""
    return (seconds(slot) - DRAWN - GENESIS) // PERIOD + 1


def text():
    slots = [utc((FIRST + n * EVERY).timestamp()) for n in range(SLOTS)]
    return json.dumps(dict(schema=1, plan="results/live-1/before.md", ends_utc=ENDS, slots=slots), indent=2) + "\n"


def read(path=FILE):
    """The plan out of its file. Another one than this program makes is refused, so that nothing crashes at a moment that is not public."""
    its = json.loads(path.read_text(encoding="utf-8"))
    if its != json.loads(text()):
        raise ValueError(f"{path.name} is not the plan that plan.py makes")
    return its


def main(words, path=FILE):
    if words == ["--table"]:
        print("\n".join(f"| {n} | {slot[:10]} {slot[11:16]} | {beacon(slot)} |" for n, slot in enumerate(json.loads(text())["slots"], 1)))
        return 0
    if words == ["--check"]:
        same = path.exists() and path.read_bytes() == text().encode()
        print(f"{path.name}: {'as plan.py makes it' if same else 'another one than plan.py makes'}")
        return 0 if same else 1
    if words:
        sys.exit(__doc__)
    path.write_text(text(), encoding="utf-8", newline="\n")
    print(f"{path.name}: {SLOTS} moments")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
