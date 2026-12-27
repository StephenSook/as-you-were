#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Draw how long the caller heard nothing at each of the 100 crashes of the rented server.

Every number is a fact of results/facts.json. Each round is judged again from its files in results/rented-4,
by the count.py that was public before the crashes. When the two disagree there is no picture.
--check compares the pictures with docs/pictures byte for byte and writes nothing.
"""
import argparse
import importlib.util
import json
import statistics
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SERIES = ROOT / "results/rented-4"
FACTS = ROOT / "results/facts.json"
# The loads in the order of the table in results/rented-4/README.md, in the words of the front page.
LOADS = {"idle": "idle", "net": "network traffic", "disk": "disk writes", "eight": "six more machines"}
NAMES = ("hundred-real.svg", "hundred-real-narrow.svg")


def local(path, name=None):
    spec = importlib.util.spec_from_file_location(name or path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hundred = local(HERE / "hundred.py")
draw = hundred.draw
need = draw.need
# The height of the charts is fixed, and the same as that of the strip of the virtual servers. No silence of a series can stretch or shrink it.
TOP, STEP = hundred.TOP, hundred.STEP


@dataclass
class Crash:
    number: int
    load: str
    silent: int  # ms


@dataclass
class Series:
    crashes: list[Crash]
    shortest: int
    longest: int
    half: float
    over: int  # crashes with a silence over 3 s
    again: float  # s until the machine itself was sending again, at the latest
    build: str
    cpu: str
    days: str

    def of(self, load):
        return [crash for crash in self.crashes if crash.load == load]


def days(first, last):
    if first == last:
        return f"{first.day} {first:%B %Y}"
    need((first.year, first.month) == (last.year, last.month), "the series goes over the end of a month: say its days anew")
    return f"{first.day} {'and' if last.day - first.day == 1 else 'to'} {last.day} {last:%B %Y}"


def read_series(folder=SERIES, facts=FACTS):
    count = local(folder / "count.py", "count_of_the_real_hundred")
    known = json.loads(facts.read_text(encoding="utf-8"))

    def fact(name, of):
        need(f"rented-4-{name}" in known, f"results/facts.json has no rented-4-{name}")
        one = known[f"rented-4-{name}"]
        need(one["n"] == of, f"rented-4-{name} is of {one['n']}, and not of {of}")
        builds.add(one["commit"])
        return one

    builds, processors, begun, crashes = set(), set(), [], []
    for i, line in enumerate(draw.read(folder / "order.txt").splitlines(), 1):
        name, _, load, _, _, long = line.split()
        need(name == f"h-{i:03}" and load in LOADS, f"order.txt line {i}: another name or load")
        went, word, why, silent = count.word(folder / name, load, long)
        need(went is True and word == "whole", f"{name}: {word}{' (' + ', '.join(why) + ')' if why else ''}. This picture is only for a series that is whole")
        need(fact(f"silence-{name}", 1)["value"] == silent, f"{name}: its files say {silent} ms, and results/facts.json says something else")
        need(0 < silent <= TOP, f"{name}: {silent} ms do not fit into the fixed height of {TOP} ms")
        panic = next((folder / name / "judged").glob("*-panic"))
        made = json.loads(draw.read(panic / "meta.json"))["provenance"]
        builds.add(made["build"])
        processors.add(made["cpu"])
        begun.append(datetime.fromisoformat(draw.read(folder / name / "begun.txt").split()[0]))
        crashes.append(Crash(i, load, silent))

    total, waits = len(crashes), [crash.silent for crash in crashes]
    need(fact(f"went-on-after-{total}", total)["value"] == total, "results/facts.json counts other crashes")
    ends, half = fact(f"silent-after-{total}", total), fact(f"silent-half-after-{total}", total)["value"]
    need((ends["worst"], ends["value"], half) == (min(waits), max(waits), statistics.median(waits)), "the silences and their facts disagree")
    for load in LOADS:
        same = sum(crash.load == load for crash in crashes)
        need(fact(f"{load}-after-{total}", same)["value"] == same > 0, f"the crashes with the load {load} and their fact disagree")
    over = fact("over-three", total)["value"]
    need(over == sum(wait > 3000 for wait in waits), "the silences over 3 s and their fact disagree")
    again = fact("again", total)["value"]
    need(len(builds) == len(processors) == 1 and begun == sorted(begun), "the rounds are of more than one build or server, or out of order")
    cpu = processors.pop().split(" 6-Core")[0]
    return Series(crashes, min(waits), max(waits), half, over, again, builds.pop(), cpu, days(begun[0], begun[-1]))


def picture(series, narrow):
    w, margin, left = (375, 11, 50) if narrow else (1200, 40, 100)
    right, n, total = w - margin, draw.n, len(series.crashes)
    parts = []

    def text(x, y, words, size, look="", anchor="start"):
        parts.append(f'<text x="{x:g}" y="{y:g}" text-anchor="{anchor}" font-size="{size:g}" class="{look}">{escape(words)}</text>')

    def line(x, y, end, color="grid"):
        parts.append(f'<path d="M{x:g} {y:g}H{end:g}" stroke="var(--{color})"/>')

    title = f"The machine went on after each of {total} crashes."
    lead = "How long a caller heard nothing when a real server's Linux panicked"
    spread = f"{n(series.shortest)} to {n(series.longest)} ms, half of them {series.half:,g} ms or less"
    longer = (f"In {series.over} of {total} crashes the wait was over 3 s: the caller's TCP repeats a question after pauses that double. "
              f"The machine itself was sending again after {series.again:g} s at the latest.")
    setup = f"One rented server with an {series.cpu}, restarted before each crash. Each load in the order played."
    build = f"Build {series.build[:12]}, {series.days} UTC."

    y = 37 if narrow else 66
    for row in (f"The machine went on after", f"each of {total} crashes.") if narrow else (title,):
        text(margin, y, row, 27 if narrow else 47, "head")
        y += 31 if narrow else 36
    y -= 5 if narrow else 0
    for row in hundred.wrap(lead, 14 if narrow else 23, right - margin):
        text(margin, y, row, 14 if narrow else 23)
        y += 18 if narrow else 37
    y += 8 if narrow else 4
    text(margin, y, "Silence in ms", 14 if narrow else 20, "round")
    y += 19 if narrow else 0
    text(margin if narrow else right, y, spread, 13 if narrow else 20, "round", "start" if narrow else "end")

    height, gap, across = (115, 16, 2) if narrow else (197, 34, 4)  # as high as the strip of hundred.py
    room = (right - left - (across - 1) * gap) / across
    y += 22 if narrow else 30
    loads = list(LOADS.items())
    for start in range(0, len(loads), across):
        bottom = y + height
        for tick in range(0, TOP + 1, STEP):
            text(left - 6, bottom - height * tick / TOP + (4 if narrow else 5), n(tick), 11 if narrow else 16, "axis", "end")
        for i, (load, words) in enumerate(loads[start:start + across]):
            x, same = left + i * (room + gap), series.of(load)
            for tick in range(0, TOP + 1, STEP):
                line(x, bottom - height * tick / TOP, x + room, "sub" if tick == 0 else "grid")
            pitch = room / len(same)
            most = max(same, key=lambda crash: crash.silent)
            for j, crash in enumerate(same):
                high = height * crash.silent / TOP
                parts.append(f'<g data-round="{crash.number}" data-load="{load}"><title>Crash {crash.number}, {words}, {n(crash.silent)} ms</title>'
                             f'<rect x="{x + pitch * (j + 0.2):g}" y="{bottom - high:g}" width="{pitch * 0.6:g}" height="{high:g}" fill="var(--a)"/></g>')
                if crash is most:
                    half = 15 if narrow else 22
                    text(min(max(x + pitch * (j + 0.5), x + half), x + room - half), bottom - high - (3 if narrow else 5), n(crash.silent), 11 if narrow else 16, "round", "middle")
            text(x, bottom + (17 if narrow else 27), words, 13 if narrow else 20, "round")
            text(x, bottom + (33 if narrow else 50), f"{len(same)} of {len(same)} went on", 12 if narrow else 17, "a")
        y = bottom + (62 if narrow else 0)

    y = bottom + (46 if narrow else 68)
    line(margin, y, right)
    y += 18 if narrow else 27
    size, step = (12, 16) if narrow else (17, 24)
    # The wide lines are broken by hand. wrap() leaves room for the widest letters, more than these need.
    for sentence in (longer, setup, build):
        for row in hundred.wrap(sentence, size, 1.12 * (right - margin)) if narrow else sentence.replace(". The machine", ".\nThe machine").split("\n"):
            text(margin, y, row, size, "note")
            y += step
    high = round(y - step + (10 if narrow else 16))
    each = ". ".join(f"{words}, {len(series.of(load))} of {len(series.of(load))}, longest {n(max(c.silent for c in series.of(load)))} ms" for load, words in LOADS.items())
    alt = (f"One bar for each of {total} crashes, in milliseconds on a scale from 0 to {n(TOP)}, in four groups by load. The caller heard nothing for {spread}. "
           f"The machine went on: {each}. {longer} {setup} {build}")
    body = "\n".join(parts)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {high}" width="{w}" height="{high}" role="img" aria-labelledby="title alt">\n'
            '<!-- Made by tests/pictures/hundred_real.py. Fonts under the SIL Open Font License 1.1 in tests/pictures/fonts/ -->\n'
            f'<title id="title">{escape(title)}</title>\n<desc id="alt">{escape(alt)}</desc>\n<style>\n{hundred.style()}</style>\n'
            f'<rect width="{w}" height="{high}" fill="var(--paper)"/>\n{body}\n</svg>\n').encode("utf-8")


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--series", type=Path, default=SERIES, help="another copy of results/rented-4")
    parser.add_argument("--facts", type=Path, default=FACTS)
    parser.add_argument("--to", type=Path, default=ROOT / "docs/pictures")
    parser.add_argument("--check", action="store_true", help="compare bytes without writing")
    args = parser.parse_args(args)
    try:
        series = read_series(args.series, args.facts)
        made = {args.to / name: picture(series, "narrow" in name) for name in NAMES}
        if args.check:
            for path, data in made.items():
                need(path.is_file() and path.read_bytes() == data, f"{path.name} is missing or different")
        else:
            args.to.mkdir(parents=True, exist_ok=True)
            for path, data in made.items():
                path.write_bytes(data)
    except (draw.Refused, OSError, KeyError, StopIteration, TypeError, ValueError) as why:
        print(f"no picture: {type(why).__name__}: {why}", file=sys.stderr)
        return 1
    print(f"{len(series.crashes)} crashes, {series.shortest:,} to {series.longest:,} ms: {' and '.join(NAMES)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
