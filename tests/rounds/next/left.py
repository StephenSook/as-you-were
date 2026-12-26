# SPDX-License-Identifier: Apache-2.0
"""What became of the connections of `tests/rounds/next.sh left`, from what the far ends heard (far.py) and what the
starter in the second Linux wrote down (steps.txt).

    left.py <folder>

It ends with 0 when each one is as it should be, and with 1 when one is not or nothing is known of it."""
import json
import pathlib
import sys

FOLDER = pathlib.Path(sys.argv[1])
LATER = 0.5  # A machine that runs says a word every 0.05 s, so an end after this time is not its own.


def main():
    ids = dict(line.split() for line in (FOLDER / "machines.txt").read_text().splitlines())
    said = [json.loads(line) for line in (FOLDER / "far.jsonl").read_text().splitlines()]
    steps = (FOLDER / "steps.txt").read_text()
    wrong = []
    for name in ("stays", "wide", "broken"):
        lines = [line for line in said if line["machine"] == name]
        last = next((line for line in reversed(lines) if "ended" in line), None)
        silent = max((line["seconds"] for line in lines if "seconds" in line), default=0)
        # It runs in both: the first is said once each of its disks is attached, the second when one is not after a second.
        went_on = any(f"machine {ids[name]} {words}" in steps for words in ("goes on", "still waits for its disks"))
        refused = f"machine {ids[name]} does NOT go on" in steps
        if last is None:
            wrong.append(f"{name}: nothing is known of its connection")
            continue
        told = f"it ended with {last['ended']} {last['at'] - last['last']:.1f} s after the last word" if last["ended"] \
            else f"it is still open, with {len(last['boots'])} Linux at its other end, silent for at most {silent} s"
        print(f"{name}: the machine {'goes on' if went_on else 'does not go on' if refused else 'is not named'}, "
              f"its connection: {told}")
        if name == "stays":
            right = went_on and not last["ended"] and len(last["boots"]) == 1 and silent > 0 and not last["out_of_order"]
        else:
            right = refused and last["ended"] == "ConnectionResetError" and last["at"] - last["last"] > LATER
        if not right:
            wrong.append(f"{name}: that is not as it should be")
    print(*(wrong or ["each one is as it should be"]), sep="\n")
    return bool(wrong)


sys.exit(main())
