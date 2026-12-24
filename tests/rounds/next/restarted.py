# SPDX-License-Identifier: Apache-2.0
"""The judge of tests/rounds/restarted.sh.

    restarted.py <folder>   for each restart with a crash after it: did all machines start again, does the worker's record
                            give each one memory of its own, and did each go on in the crash and get back to the worker

A piece of memory that the record gives to two machines is wrong, whether this crash hit them or not."""
from collections import Counter
import json
from pathlib import Path
import sys


def wrong(before, after, machines):
    """What is not as it has to be in one restart and the crash after it."""
    found = []
    if before["died"]:
        found.append("the restart was not a usual one: this Linux woke after a crash")
    if after["died"] != before["boot"]:
        found.append(f"the crash was that of {before['boot']}, and the Linux after it names {after['died'] or 'none'}")
    if before["loaded"] != "0":
        found.append("no second Linux waited before the crash")
    if sorted(before["starts"]) != sorted(machines) or sorted(after["starts"]) != sorted(machines):
        found.append("not all machines were asked")
    for when, looked in ("before", before), ("after", after):
        regions = Counter(name for names in looked["held"].values() for name in names)
        found += [f"the record gives {name} to {count} machines {when} the crash" for name, count in sorted(regions.items()) if count > 1]
    found += [f"the record has no memory for {machine}" for machine in machines if not before["held"].get(machine)]
    for machine in machines:
        was, now = before["starts"].get(machine), after["starts"].get(machine)
        if not was:
            found.append(f"{machine} did not start again after the restart")
        elif now != was:
            found.append(f"{machine} {'is another start' if now else 'does not answer'} after the crash")
    found += [f"the worker did not take {name.removesuffix('.json')} back" for name in after["waits"]]
    return found


def main(folder):
    times, count = map(int, (folder / "wanted").read_text().split())
    machines = (folder / "machines").read_text().split()
    if times < 1 or count < 1 or len(set(machines)) != count:
        print(f"WRONG: {len(set(machines))} machines instead of {count}, {times} times")
        return 1
    bad, starts = 0, set()
    for time in range(1, times + 1):
        try:
            before, after = (json.loads((folder / f"{what}-{time}.json").read_text()) for what in ("before", "after"))
            found = wrong(before, after, machines)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            before, found = None, [f"{type(error).__name__}: {error}"]
        if before:
            again = starts & {start for start in before["starts"].values() if start}
            found += [f"{len(again)} machines were not started anew by the restart"] if again else []
            starts |= set(before["starts"].values())
        bad += bool(found)
        print(f"{time}: {'WRONG, ' + '; '.join(found) if found else f'{count} machines went on, and the worker has them'}")
    print(f"{times - bad} of {times} as it has to be")
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
