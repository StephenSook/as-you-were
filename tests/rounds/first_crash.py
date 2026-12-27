#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Did the first crash of a virtual server take longer than its later ones? What three series say, from their raw files.

    first_crash.py          the second table of results/first-crash/README.md
    first_crash.py facts    results/first-crash/facts.txt, which tests/facts.py reads

The first crash is the first one since the QEMU of that server was started. A series is here only when its files say which crash
that was, and when the same QEMU crashed again later. None of the three was played for this comparison: it was made afterwards.
"""
import json
from pathlib import Path
import re
from statistics import median
import sys

RESULTS = Path(__file__).resolve().parents[2] / "results"
HEAD = ("Series", "Build", "Counted", "The first crash of a QEMU", "Later crashes", "The longest of them")
REAL = ("linux", "told", "drives", "storage", "network", "goes")  # the parts from the stop until the machine goes on


def has(name):
    return (RESULTS / name).read_text(encoding="utf-8")


def rows(name):
    return [json.loads(line) for line in has(name).splitlines()]


def says(name, sentence):
    """The page or plan that this reading leans on still says so, wherever its lines are broken."""
    if sentence not in " ".join(has(name).split()):
        sys.exit(f"results/{name} does not say: {sentence}")


def build(name):
    return re.search(r"\b[0-9a-f]{40}\b", has(name))[0]


def hundred(*keys):
    """Two servers crashed in turn. Before the rounds one of them had crashed already, in the controls."""
    says("hundred/orders.txt", "In the same start of the servers come two controls and a trial.")
    crashed = {line.split()[-1] for part in ("control-second", "control-network", "trial")
               for line in has(f"hundred/hundred-1-{part}/panics.txt").splitlines()}
    first, later = [], []
    for row in rows("hundred/hundred-1/rounds.jsonl"):
        (later if row["server"] in crashed else first).append([row[key] for key in keys])
        crashed.add(row["server"])
    return first, later


def three_disks():
    """Three crashes of one server that was made new for them."""
    says("three-disks/orders.txt", "It is made new for this series.")
    says("three-disks/README.md", "all three ran in one QEMU process, started once at 07:00:51.")
    crashes = [[row["silence_ms"] for row in rows(f"three-disks/three-disks-{n}/rounds.jsonl") if row["case"] == "panic"]
               for n in (1, 2, 3)]
    return crashes[:1], crashes[1:]


def uncounted():
    """Three crashes of one QEMU. Which one it was and how many it had had stands in memory.txt."""
    says("first-crash/README.md", f"with the build {build('three-disks/orders.txt')[:12]}.")
    first, later, seen = [], [], set()
    for at, folder in enumerate(("first-crash/first", "first-crash/second", "resized")):
        qemu, had = re.search(r"^-- qemu (\d+) began \S+ planted crashes in it until now: (\d+)$", has(f"{folder}/memory.txt"), re.M).groups()
        seen.add(qemu)
        if int(had) != at or len(seen) != 1:
            sys.exit(f"{folder} is not crash {at + 1} of one QEMU")
        if folder == "resized":
            silences = [int(ms) for ms in re.findall(r"^machine-\d: .* silent for (\d+) ms", has("resized/README.md"), re.M)]
        else:
            silences = [round(1000 * json.loads(has(f"{folder}/told.json").splitlines()[-1])["silence_s"])]
        (later if at else first).append(silences)
    return first, later


def real():
    """ms from the stop of the processors until the machine went on, in each counted crash of the real server."""
    found = {}
    for series in ("rented-2", "rented-3"):
        says(f"{series}/README.md", "The server had been restarted before each round")
        for name, value in re.findall(r'^FACT {"id": "([^"]+)", "value": (\d+),', has(f"{series}/two-seconds.txt"), re.M):
            found[name] = int(value)
    return {name: sum(found[f"{name}-within-{part}"] for part in REAL)
            for name in ("rented-2-b-1", "rented-2-b-2", "rented-2-b-3", "rented-3-e-1", "rented-3-e-2", "rented-3-e-3")}


def series():
    return (("hundred", "hundred/orders.txt", "yes", hundred("silent_ms", "listener_silent_ms")),
            ("three-disks", "three-disks/orders.txt", "yes", three_disks()),
            ("uncounted", "three-disks/orders.txt", "no", uncounted()))


def spoken(silences):
    return " and ".join(f"{ms / 1000:.3f}" for ms in silences) + " s"


def table():
    links = {"hundred": "[`hundred`](../hundred/README.md)", "three-disks": "[`three-disks`](../three-disks/README.md)",
             "uncounted": "the first three crashes above"}
    lines = [HEAD, ("---",) * 3 + ("---:",) * 3]
    for name, plan, counted, ((first,), later) in series():
        lines.append((links[name], build(plan)[:12], counted, spoken(first), str(len(later)), spoken([max(map(max, later))])))
    return "\n".join("| " + " | ".join(line) + " |" for line in lines) + "\n"


def facts():
    said, longest = [], []

    def fact(name, value, unit, n, worst, commit):
        one = {"id": f"first-crash-{name}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": commit,
               "run": "python3 tests/rounds/first_crash.py facts"}
        said.append(f"FACT {json.dumps(one)}\n")

    for name, plan, _, ((first,), later) in series():
        most = [max(one) / 1000 for one in later]
        longest.append(min(first) / 1000 > max(most))
        fact(f"{name}-s", min(first) / 1000, "seconds without an answer in the first crash of a QEMU, worst: at the other caller", 1,
             max(first) / 1000 if len(first) > 1 else None, build(plan))
        fact(f"{name}-later-s", round(median(most), 4), "seconds without an answer in the later crashes, at the caller that waited longer",
             len(later), max(most), build(plan))
    ((goes,),), later = hundred("goes_on_ms")
    plan = build("hundred/orders.txt")
    fact("hundred-goes-ms", goes, "ms by the second Linux's own count until the machine went on, in the first crash of a QEMU", 1, None, plan)
    fact("hundred-later-goes-ms", median(ms for ms, in later), "ms by the second Linux's own count until the machine went on, in the later crashes",
         len(later), max(ms for ms, in later), plan)
    fact("longest", sum(longest), "of the series in which the first crash of a QEMU took longer than each later one", len(longest), None,
         "56b716047 in one series and de53afe1b in two")
    times = real().values()
    fact("real-ms", min(times), "ms from the stop of a real server's processors until its machine went on, the shortest, worst: the longest",
         len(times), max(times), "59704e324 in three crashes and de53afe1b in three")
    return "".join(said)


if __name__ == "__main__":
    print({(): table, ("facts",): facts}[tuple(sys.argv[1:])](), end="")
