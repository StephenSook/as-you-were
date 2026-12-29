#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""At which crashes could an interrupt stay stuck in the processor's own controller? waited.py [<the folder results>]

It reads the published files of rented-9, rented-9-trials, rented-10 and rented-11 and nothing else. The control of rented-9 is not in it,
because no second Linux of mine had to go on there.

A second Linux often starts with one processor only, although the server has more (rented-9-trials tells when). For each crash the program
says how many processors ran in the Linux that crashed, on which one it crashed by its console, and which old numbers the next Linux met
before it had given any to a device. "spurious 8259A interrupt: IRQ1" is number 0x31, IRQ3 is 0x33, and "No irq handler for 0.36" is number
36 on processor 0. "Stale ISR" is Linux' own line for a number that stayed. A comeback that was not held left no log, except the one of the
build that looked for the cause.

It ends with an error when a chain has not as many crashes on its console as were ordered in it."""
import json
import lzma
from pathlib import Path
import re
import sys

# Each chain of crashes without a restart in between, and how many were ordered in it, by the pages of these folders
ORDERED = {"rented-9/row": 2, "rented-9/cause/1": 2, "rented-9/cause/2": 8, "rented-9-trials/word-only": 2, "rented-9-trials/cause": 2,
           **{f"rented-9-trials/round-{n}": 2 for n in range(1, 6)}, "rented-9-trials/round-6": 1,
           **{f"rented-10/{way}-{n}": 1 for way in ("oops", "irq", "vcpu", "lockup", "write") for n in range(1, 6)},
           **{f"rented-11/round-{n}": 2 for n in range(1, 11)}}
# How each ordered death begins on the console. An Oops and a BUG do not say "Kernel panic" here
DEATH = r"Kernel panic - not syncing: (?:sysrq triggered crash|die: |Hard LOCKUP)|BUG: kernel NULL pointer dereference|kernel BUG at"


def read(path):
    packed = path.with_name(path.name + ".xz")
    return lzma.open(packed, "rt", encoding="utf-8", errors="replace").read() if packed.exists() else path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def crashed_on(console):
    """The processor of each ordered death: the first "CPU:" line after its beginning."""
    begins = [m.end() for m in re.finditer(DEATH, console)]
    return [int(m[1]) if (m := re.search(r"\] CPU: (\d+) ", console[a:b])) else None for a, b in zip(begins, [*begins[1:], len(console)])]


def crashes(results, chain):
    folder = results / chain
    rows = [json.loads(line) for line in read(folder / "rounds.jsonl").splitlines()]
    logs = [part for part in re.split(r"(?m)^== after crash \d+.*\n", read(folder / "after-kernel.txt")) if "Linux version" in part]
    on = crashed_on(read(folder / "console-A.txt"))
    if len(on) != ORDERED[chain] or None in on:
        sys.exit(f"{chain}: {ORDERED[chain]} crashes were ordered, and its console shows {len(on)}, on processors {on}")
    if len(logs) != len(rows):
        sys.exit(f"{chain}: {len(rows)} comebacks were held, and there are {len(logs)} kernel logs")
    ran = "usual"
    for number, processor in enumerate(on, 1):
        held = number <= len(rows)
        if held and chain.split("/")[0] != "rented-10" and rows[number - 1]["processor"] != processor:
            sys.exit(f"{chain}: crash {number} was on processor {processor} by the console and on another one by the loop")
        log = logs[number - 1] if held else read(folder / "console-crash-2.txt") if number == 2 else ""
        met = sorted({a or b for a, b in re.findall(r"spurious 8259A interrupt: (IRQ\d+)|No irq handler for (\d+\.\d+)", log)})
        yield dict(chain=chain, number=number, on=processor, ran=ran, held=held, log=bool(log), met=met, stayed="Stale ISR" in log)
        many = re.search(r"Brought up 1 node, (\d+) CPU", log)
        ran = int(many[1]) if many else None


def main(results):
    all_ = [one for chain in ORDERED for one in crashes(results, chain)]
    for one in all_:
        if one["ran"] != "usual":
            print(f"{one['chain']:26} crash {one['number']} on processor {one['on']} of a second Linux with {one['ran']} running: {'held' if one['held'] else 'NOT HELD'}, "
                  + (("had waited: " + ", ".join(one["met"]) if one["met"] else "nothing had waited") + (", one stayed" if one["stayed"] else "") if one["log"] else "no log"))
    kinds = {"the usual Linux": lambda c: c["ran"] == "usual",
             "a second Linux with one processor, on processor 0": lambda c: c["ran"] == 1 and c["on"] == 0,
             "a second Linux with one processor, on another one": lambda c: c["ran"] == 1 and c["on"] != 0,
             "a second Linux with seven processors, on processor 0": lambda c: c["ran"] == 7 and c["on"] == 0,
             "a second Linux with seven processors, on another one": lambda c: c["ran"] == 7 and c["on"] != 0}
    print(f"\n{'The Linux that crashed, and where':54} crashes  held  with a log  IRQ1 had waited  IRQ3 too  one stayed  other numbers")
    total = 0
    for kind, of in kinds.items():
        its = [c for c in all_ if of(c)]
        logs = [c for c in its if c["log"]]
        total += len(its)
        print(f"{kind:54} {len(its):7} {sum(c['held'] for c in its):5} {len(logs):11} {sum('IRQ1' in c['met'] for c in logs):16} {sum({'IRQ1', 'IRQ3'} <= set(c['met']) for c in logs):9} "
              f"{sum(c['stayed'] for c in logs):11} {sum(any(not m.startswith('IRQ') for m in c['met']) for c in logs):14}")
    if total != len(all_) or total != sum(ORDERED.values()):
        sys.exit(f"{total} crashes are in the table, and {sum(ORDERED.values())} were ordered")
    print(f"{'all':54} {total:7}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
