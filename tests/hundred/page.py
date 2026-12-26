#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The tables of a played series for its page, from what the loop wrote down: rounds.jsonl and second-linux.txt.

    page.py <folder>          the tables
    page.py <folder> facts    its facts.txt, which tests/facts.py reads. There are none when a counter did not say HELD.
"""
import json
from pathlib import Path
import re
import statistics
import sys

from count import read


def row(name, values):
    """The 95th of 100 is a value that was measured, and not one between two. A half is rounded up."""
    values = sorted(values)
    shown = values[0], statistics.median(values), values[-(-95 * len(values) // 100) - 1], values[-1]
    return f"| {name} | " + " | ".join(f"{int(one + 0.5):,}" for one in shown) + " |"


def table(first, rows):
    return "\n".join([f"| {first} | least | middle | 95 of 100 | most |", "|---|---|---|---|---|", *(row(*one) for one in rows)])


def growth(text):
    """What the largest folders of each server's drive held at the first look and at the last, and how many files the journal had."""
    looks = {}
    for part in text.split("---- ")[1:]:
        held = {path: int(kib) for kib, path in re.findall(r"^(\d+)\t(\S+) KiB on the drive$", part, re.M)}
        looks.setdefault(re.match(r"round \d+, server (.)", part)[1], []).append((held, int(re.search(r"^(\d+) files of the journal$", part, re.M)[1])))
    ends = [look for name in sorted(looks) for look in (looks[name][0], looks[name][-1])]
    grown = [path for path in ends[0][0] if all(path in held for held, _ in ends) and
             any(ends[at + 1][0][path] - ends[at][0][path] >= 1024 for at in range(0, len(ends), 2))]
    heads = [f"{name}, {when}" for name in sorted(looks) for when in ("first", "last")]
    return "\n".join(["| Held, in MiB | " + " | ".join(heads) + " |", "|---" * (len(heads) + 1) + "|",
                      *(f"| `{path}` | " + " | ".join(f"{held[path] / 1024:,.0f}" for held, _ in ends) + " |" for path in grown),
                      "| files of the journal | " + " | ".join(str(files) for _, files in ends) + " |"])


def page(folder):
    rounds = [json.loads(line) for line in read(folder, "rounds.jsonl").splitlines()]
    steps = [one["after_panic_ms"] for one in rounds]

    def between(begin, end):
        return [one[end] - (one[begin] if begin else 0) for one in steps]
    looking = [round(100 * (one["asked_more"] - one["in_cluster"]) / one["moved"]) for one in steps]
    servers = ", ".join(f"{sum(one['server'] == name for one in rounds)} times {name}" for name in "AB")
    processors = " and ".join(f"{sum(one['processor'] == n for one in rounds)} on processor {n}" for n in (0, 1))
    first, last = rounds[0], rounds[-1]
    used = [one["second_linux_mib"]["with_machine"] for one in rounds]
    return "\n\n".join([
        f"{len(rounds)} rounds: {servers}. Of the panics {processors}.",
        table("The longest time without a line, in ms", [
            ("the panic, the connection that asks", [one["silent_ms"] for one in rounds]),
            ("the panic, the one that listens", [one["listener_silent_ms"] for one in rounds]),
            ("the move, the connection that asks", [one["move_silent_ms"][0] for one in rounds]),
            ("the move, the one that listens", [one["move_silent_ms"][1] for one in rounds]),
            ("the restart, the connection that asks", [one["restart_silent_ms"][0] for one in rounds]),
            ("the restart, the one that listens", [one["restart_silent_ms"][1] for one in rounds])]),
        table("The steps of a round one after the other, in ms", [
            ("from the panic to an answer of the machine", between(None, "answers")),
            ("until virtax's worker runs and the cluster has the server again", between("answers", "in_cluster")),
            ("the loop's own looking: 3 s, a look at the memory, two questions", between("in_cluster", "asked_more")),
            ("the move to the other server", between("asked_more", "moved")),
            ("a look at the empty server, and its restart in the usual way", between("moved", "restarted")),
            ("until the server calls itself protected again", between("restarted", "protected"))]),
        table("From the panic, in ms", [
            ("to the end of the move", between(None, "moved")),
            ("to a server that is protected again", between(None, "protected"))]),
        f"Of the time from the panic to the end of the move the loop's own looking is {min(looking)} to {max(looking)} of 100 parts, the middle "
        f"{statistics.median(looking):.0f}.",
        f"The machine's Linux was up for {last['up_s']:,.0f} s at the end of the last round. Its last numbers there: {last['lines'][1]:,} and {last['said']:,}.",
        f"The load of the computer was {min(one['load'][0] for one in rounds):.1f} to {max(one['load'][0] for one in rounds):.1f} at the crashes. "
        f"The latest crash came {max(one['late_s'] for one in rounds):.1f} s after its time. "
        f"The move was asked for more than once in {sum(one['move_tries'] > 1 for one in rounds)} rounds.",
        f"A second Linux with the machine used {min(one[1] for one in used):,} to {max(one[1] for one in used):,} of its {used[0][0]:,} MiB. "
        "Free on the servers' drives after the first round and after the last, in MiB: "
        + ", ".join(f"{name} {first['drives_free_mib'][name][0]:,} and {last['drives_free_mib'][name][0]:,}" for name in "AB") + ".",
        "The folders of the drives that grew by 1 MiB or more from the first look at a second Linux to the last:",
        growth(read(folder, "second-linux.txt").decode())])


def facts(folder):
    rounds = [json.loads(line) for line in read(folder, "rounds.jsonl").splitlines()]
    if not read(folder, "second-count.txt").endswith(b"\nHELD\n") or read(folder, "own-count.txt").count(b": HELD: ") != 2:
        sys.exit(f"{folder}: a counter did not say HELD")
    build = re.search(r"The build is ([0-9a-f]{40})", (folder.parent / "orders.txt").read_text())[1]

    def fact(name, value, unit, worst=None):
        one = {"id": f"hundred-{name}", "value": value, "unit": unit, "n": len(rounds), "worst": worst, "commit": build, "run": folder.name}
        return f"FACT {json.dumps(one)}\n"

    def silent(name, key):
        waits = [one[key] for one in rounds]
        return fact(f"{name}-silent-s", statistics.median(waits) / 1000, "seconds", max(waits) / 1000)
    return fact("held", len(rounds), "rounds") + silent("asks", "silent_ms") + silent("listens", "listener_silent_ms")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        print(page(Path(sys.argv[1])))
    elif sys.argv[2:] == ["facts"]:
        print(facts(Path(sys.argv[1])), end="")
    else:
        sys.exit(__doc__)
