# SPDX-License-Identifier: Apache-2.0
"""The judge of tests/rounds/restarted.sh.

    restarted.py <folder>   for each restart with a crash after it: did all machines start again, does the worker's record
                            give each one memory of its own, and did each go on in the crash and get back to the worker
    restarted.py fits <file>   whether a crash may be ordered, by what region.py said right before it

A piece of memory that the record gives to two machines is wrong, whether this crash hit them or not. The kept region has
to have TIMES as much as the machines together, else the round is about a full region and is INCOMPLETE. So is one of which
nothing says what the region had. What was wrong after a crash stays WRONG in both cases: this rule takes no failure away."""
from collections import Counter
import json
from pathlib import Path
import sys

TIMES = json.loads((Path(__file__).parents[1] / "stock.json").read_text())["region"]["value"]  # stock.json says why.


def unfit(file):
    """Why the machines may not have had room in the kept region, and whether that is known. None when they had it."""
    try:
        said = json.loads(file.read_text())
        need, pages = TIMES * sum(said["machines"]), said["pages"]
        if said["keeps"] and said["machines"]:
            return (f"{TIMES} times the memory of the machines is {need >> 20} MiB, and the kept region has {pages >> 20} MiB for it", True) if need > pages else None
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return "nothing says how much the kept region had", False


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
    bad, open_, starts = 0, 0, set()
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
        short = None if found else unfit(folder / f"region-{time}.json")
        open_ += bool(short)
        print(f"{time}: " + (f"WRONG, {'; '.join(found)}" if found else f"INCOMPLETE, {short[0]}" if short
                             else f"{count} machines went on, and the worker has them"))
    print(f"{times - bad - open_} of {times} as it has to be")
    return 1 if bad else 2 if open_ else 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "fits":
        short = unfit(Path(sys.argv[2]))
        print(short[0] if short else "the machines fit in the kept region", file=sys.stderr)
        sys.exit(1 if short and short[1] else 0)
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
