"""How often a machine of cpu.sh missed a trap of its breakpoint before its server crashed, and how often without a crash.

losses.py <round>... -- <calm machine>...

Traps are lost in clusters and seldom, so a machine counts as one number: did it miss any in so many turns? The first calm
machine is asked for as many turns as the first round had before its crash, and so on. One that made fewer is named and
left out with its round. Without the dashes it says the same of the rounds alone.
"""
import json
import pathlib
import re
import sys


def before(folder):
    """The machine's lines, as (turns of all its processors, turns with a loss): in a round those before the crash."""
    folder, last = pathlib.Path(folder), None
    console = folder / "console.txt"
    if console.exists():
        stop = re.search(r"^round: stop (.*)$", console.read_text(errors="replace"), re.M)
        if not stop:
            return []
        last = json.loads(stop[1])["sent"]
    said = re.findall(r" n=(\d+) .*? bad_traps=(\d+) .*? work=([\d,]+)", (folder / "far.txt").read_text(errors="replace"))
    return [(sum(map(int, work.split(","))), int(bad)) for number, bad, work in said if last is None or int(number) <= last]


def share(name, seen):
    missed = [bad for _, bad in seen if bad]
    turns = sum(turns for turns, _ in seen)
    print(f"{name}: {len(missed)} of {len(seen)} machines missed a trap; {sum(missed)} of {turns} turns")


def main(words):
    at = words.index("--") if "--" in words else len(words)
    rounds, calm = words[:at], words[at + 1:]
    ends = [lines[-1] if (lines := before(folder)) else None for folder in rounds]
    for folder, end in zip(rounds, ends):
        if not end:
            print(f"left out: {folder} says nothing before a crash")
    if not calm:
        return share("before the crash", [end for end in ends if end])
    if len(calm) != len(rounds):
        sys.exit(f"{len(calm)} calm machines for {len(rounds)} rounds")
    pairs = []
    for folder, end in zip(calm, ends):
        same = next((line for line in before(folder) if end and line[0] >= end[0]), None)
        if same:
            pairs.append((end, same))
        elif end:
            print(f"left out: {folder} made fewer than {end[0]} turns")
    share("before the crash", [end for end, _ in pairs])
    share("without a crash", [same for _, same in pairs])


if __name__ == "__main__":
    main(sys.argv[1:])
