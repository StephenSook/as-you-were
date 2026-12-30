#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Draw one square for each crash of the hand-in build on the two rented servers that it was crashed on.
Read the two callers and the verdicts again. With --check, compare both SVGs without writing.
"""
import argparse
import importlib.util
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = ROOT / "results"
NAMES = ("squares.svg", "squares-narrow.svg")
WAYS = {"oops": "Bad address", "irq": "Timer interrupt", "vcpu": "VM interrupt", "lockup": "Hang", "write": "Disk write"}
TOP = 62_000  # ms
BEND = 4000  # ms, where the two ramps of the scale meet


def local(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hundred = local(HERE / "hundred.py")
draw = hundred.draw
need = draw.need
# The colours at nothing, at the bend and at the top. Each look has its own, so that a longer silence stands further off the ground:
# darker on the light one, lighter on the dark one. The words in a square have the colour of the ground.
SCALE = {"light": ("#49938B", "#006159", draw.INK), "dark": ("#2B7F78", draw.TEAL, "#E4FFF8")}


@dataclass
class Crash:
    series: str
    name: str
    number: int
    asks: int
    listens: int
    held: bool

    @property
    def silent(self):
        return max(self.asks, self.listens)


def read_round(folder, way=None):
    count = 1 if way else 2
    rows = draw.rows(folder / "rounds.jsonl")
    need([r["crash"] for r in rows] == list(range(1, count + 1)), f"{folder.name}: expected {count} crashes in order")
    word = draw.read(folder / "word.txt").strip()
    need(word == ("HELD, THIS WAY" if way else "HELD"), f"{folder.name}: unexpected verdict {word}")
    if way:
        need(draw.read(folder / "way-word.txt").strip() == f"THIS WAY: {way}", f"{folder.name}: another way")
    # In rented-12 word.txt leaves out the third counter. Its original last line decides the two hangs.
    third = draw.read(folder / "third-count.txt").strip().splitlines()[-1]
    held = third == f"HELD through {count}"
    need(held or (way == "lockup" and third == "NOT KNOWN listens unexplained uptime jump"),
         f"{folder.name}: unexpected third count {third}")
    crashes = []
    for row in rows:
        asks, listens = row["silent_ms"], row["listener_silent_ms"]
        need(all(type(ms) is int and 0 <= ms <= TOP for ms in (asks, listens)),
             f"{folder.name}: silences must fit the fixed scale of 0 to {TOP} ms")
        crashes.append(Crash(folder.parent.name, folder.name, row["crash"], asks, listens, held))
    return crashes


def read_series(results=RESULTS):
    pairs, singles, longest = results / "rented-11", results / "rented-12", results / "rented-13"
    builds = set()
    for folder in (pairs, singles, longest):
        # The third server got the public release, and its first line has the name of that one.
        build = re.search(r"\b(?:commit |build-)([0-9a-f]{12})", draw.read(folder / "what.txt").splitlines()[0])
        need(build and build[1].startswith("969a6ec05"), f"{folder.name}: expected the hand-in build")
        builds.add(build[1])
    need(len(builds) == 1, "the builds differ")

    def in_pairs(folder, count):
        rounds = sorted(folder.glob("round-*"), key=lambda p: int(p.name.split("-")[1]))
        need([p.name for p in rounds] == [f"round-{i}" for i in range(1, count + 1)], f"{folder.name}: expected rounds 1 to {count}")
        return [read_round(p) for p in rounds]

    first, third = in_pairs(pairs, 10), in_pairs(longest, 50)
    other = {way: [] for way in WAYS}
    for i, line in enumerate((l for l in draw.read(singles / "order.txt").splitlines() if not l.startswith("#")), 1):
        number, name = line.split()
        way = name.split("-")[0]
        need(int(number) == i and way in other and name == f"{way}-{len(other[way]) + 1}", f"order.txt: unexpected {line}")
        other[way].extend(read_round(singles / name, way))
    need(all(len(group) == 5 for group in other.values()), "rented-12: expected five rounds of each way")
    return first, other, third, builds.pop()[:9]


def colour(ms, look):
    # The same two straight ramps for every series. They meet at 4 s, so that the short waits can be told apart. Text and page say so.
    none, bend, top = SCALE[look]
    start, end, part = (none, bend, ms / BEND) if ms <= BEND else (bend, top, (ms - BEND) / (TOP - BEND))
    rgb = zip(bytes.fromhex(start[1:]), bytes.fromhex(end[1:]))
    return "#" + "".join(f"{round(a + (b - a) * part):02X}" for a, b in rgb)


def fill(ms):
    """The light colour, and the dark one for the rule of the style to take."""
    return f'class="scale" fill="{colour(ms, "light")}" style="--dark:{colour(ms, "dark")}"'


def picture(series, narrow):
    pairs, ways, third, build = series
    first = [c for pair in pairs for c in pair]
    last = [c for pair in third for c in pair]
    other = [c for group in ways.values() for c in group]
    missed = [c for c in other if not c.held]
    w, margin, panel = (375, 11, 353) if narrow else (1200, 40, 540)
    side, gap = (51, 4) if narrow else (68, 10)
    pitch = side + gap
    left = panel - 5 * pitch + gap
    parts = []

    def text(x, y, words, size, look="", anchor="start"):
        parts.append(f'<text x="{x:g}" y="{y:g}" text-anchor="{anchor}" font-size="{size:g}" class="{look}">{escape(words)}</text>')

    def rule(x, y, width):
        parts.append(f'<path d="M{x} {y}h{width}" stroke="var(--grid)"/>')

    def row(x, y, label, group):
        if narrow and label == WAYS["irq"]:
            text(x, y + 22, "Timer", 12, "round")
            text(x, y + 37, "interrupt", 12, "round")
        else:
            text(x, y + side / 2 + (4 if narrow else 6), label, 12 if narrow else 19, "round")
        for j, c in enumerate(group):
            square(x + left + j * pitch, y, c, side, 13 if narrow else 18)

    def square(at, y, c, side, size):
        middle = at + side / 2
        status = "held" if c.held else "not held"
        detail = (f"{c.series}, {c.name}, crash {c.number}, {status}. Asking caller {draw.n(c.asks)} ms, "
                  f"listening caller {draw.n(c.listens)} ms.")
        parts.append(f'<g data-series="{c.series}" data-round="{c.name}" data-crash="{c.number}" data-ms="{c.silent}" data-held="{str(c.held).lower()}">'
                     f'<title>{escape(detail)}</title>')
        # A crash that is not held has the colour of its silence like every other one, and an outline.
        # The fill lies over the inner half of the outline, so it takes no room from the words.
        outline = "" if c.held else f' stroke="var(--alert)" stroke-width="{3 if narrow else 7}" paint-order="stroke"'
        parts.append(f'<rect x="{at}" y="{y}" width="{side}" height="{side}" {fill(c.silent)}{outline}/>')
        baseline = y + side / 2 + (5 if narrow else 6)
        if not c.held:
            baseline = y + side / 2 - 2
            text(middle, baseline + (16 if narrow else 21), "not held*", 11 if narrow else 14, "on", "middle")
        text(middle, baseline, f"{c.silent / 1000:.3f}", size, "on", "middle")
        parts.append("</g>")

    title = "One square per server crash"
    lead = "One caller asked for each line. The other only listened."
    meaning = "Each square shows the longer silence in seconds."
    scale = f"Fixed scale from 0 to {TOP // 1000} s"
    text(margin, 36 if narrow else 65, title, 26 if narrow else 47, "head")
    text(margin, 62 if narrow else 104, lead, 13 if narrow else 22)
    text(margin, 81 if narrow else 134, meaning, 13 if narrow else 22)
    x, y = (margin, 111) if narrow else (790, 61)
    text(x, y, scale, 14 if narrow else 20, "round")
    for i, seconds in enumerate((0, 2, 4, 40, TOP // 1000)):
        at = x + i * (71 if narrow else 75)
        width = 67 if narrow else 70
        parts.append(f'<path d="M{at} {y + 11}h{width}v16h-{width}Z" {fill(seconds * 1000)}/>')
        text(at + width / 2, y + (43 if narrow else 50), f"{seconds} s", 12 if narrow else 16, "axis", "middle")

    def heading(x, y, title, counts, width=panel):
        rule(x, y, width)
        text(x, y + (27 if narrow else 43), title, 20 if narrow else 29, "round")
        text(x, y + (48 if narrow else 73), counts, 14 if narrow else 20, "a")
        return y + (62 if narrow else 94)

    pair_count = f"{sum(all(c.held for c in pair) for pair in pairs)} of {len(pairs)} rounds held"
    third_count = f"{sum(all(c.held for c in pair) for pair in third)} of {len(third)} rounds held"
    single_count = f"{sum(c.held for c in other)} of {len(other)} rounds held"
    top = 174
    y = heading(margin, top, "Two crashes per round", f"rented-11, a trial: {pair_count}")

    def fives(y, pairs):
        # Each column is a pair. The two round labels together take the height of the fifth row on the right.
        for start in range(0, len(pairs), 5):
            y += pitch / 2
            text(margin + left, y - (7 if narrow else 11), f"Rounds {start + 1} to {start + 5}", 13 if narrow else 18, "note")
            for k, label in enumerate(("First crash", "Second crash")):
                row(margin, y, label, [pair[k] for pair in pairs[start:start + 5]])
                y += pitch
        return y

    y = fives(y, pairs)
    x = margin if narrow else w - margin - panel
    y = heading(x, y + 17 if narrow else top, "One crash per round", f"rented-12, counted: {single_count}")
    for way, label in WAYS.items():
        row(x, y, label, ways[way])
        y += pitch

    y = heading(margin, y + 17, "Fifty rounds on a third server", f"rented-13, in pairs: {third_count}", panel if narrow else w - 2 * margin)
    wait = ("After each first crash its second Linux waited 5 s", "for a USB controller that did not answer.", "TCP's longer pauses add to that.")
    if narrow:
        for words in wait:
            text(margin, y + 9, words, 13, "note")
            y += 18
        y = fives(y, third)
    else:
        # Ten rounds in a block and two blocks beside each other, with smaller squares. The sixth place has the reason of the long waits.
        small, step = 51, 55
        for start in range(0, len(third), 10):
            at, down = margin + start // 10 % 2 * (w - 2 * margin - 10 * step + step - small), y + start // 20 * (2 * step + 44)
            text(at, down + 17, f"Rounds {start + 1} to {start + 10}: the first crash above, the second below", 17, "note")
            for j, pair in enumerate(third[start:start + 10]):
                for k, c in enumerate(pair):
                    square(at + j * step, down + 29 + k * step, c, small, 14)
        for k, words in enumerate(wait):
            text(w - margin - 10 * step + step - small, down + 58 + 27 * k, words, 19, "note")
        y = down + 29 + 2 * step

    why = "* The third counter could not explain a clock jump."
    page = 'See "What was not held" on the rented-12 page.'
    source = "Sources: rented-11, rented-12 and rented-13 in results/."
    release = f"Build {build} (public as fb0fea232)."
    y += 15
    rule(margin, y, panel if narrow else w - 2 * margin)
    y += 22 if narrow else 32
    if narrow:
        for words in (why, page, source, release):
            text(margin, y, words, 13, "note")
            y += 18
        height = int(y)
    else:
        text(margin, y, f"{why} {page}", 19, "note")
        text(margin, y + 29, f"{source} {release}", 17, "note")
        height = int(y + 51)

    def span(crashes):
        times = [c.silent for c in crashes]
        return f"{draw.n(min(times))} to {draw.n(max(times))} ms"

    each = ". ".join(f"{label}, {sum(c.held for c in ways[way])} of {len(ways[way])} held, {span(ways[way])}"
                     for way, label in WAYS.items())
    outlined = " and ".join(f"{c.name} ({draw.n(c.silent)} ms)" for c in missed)
    alt = (f"{len(first) + len(other) + len(last)} squares, one per crash of two rented servers. {lead} {meaning} {scale}, "
           "and its colour changes faster up to 4 s. The connection of the load is not drawn. "
           f"Two crashes per round in rented-11, a trial: {pair_count}, {span(first)}. One crash per round in rented-12, the counted series: {single_count}. "
           f"{each}. Two crashes per round in rented-13, on a third server: {third_count}, "
           f"{span([c for c in last if c.number == 1])} after the first crash of a round and {span([c for c in last if c.number == 2])} after the second. {' '.join(wait)} "
           f"Outlines mark {outlined} as not held. {why[2:]} {page} {source} {release}")
    body = "\n".join(parts)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {height}" width="{w}" height="{height}" role="img" aria-labelledby="title alt">\n'
            '<!-- Made by tests/pictures/squares.py. Fonts under the SIL Open Font License 1.1 in tests/pictures/fonts/ -->\n'
            f'<title id="title">{escape(title)}</title>\n<desc id="alt">{escape(alt)}</desc>\n<style>\n{hundred.style()}'
            f'.on{{fill:var(--paper)}}\n@media {draw.DARK}{{.scale{{fill:var(--dark)}}}}\n</style>\n'
            f'<rect width="{w}" height="{height}" fill="var(--paper)"/>\n{body}\n</svg>\n').encode("utf-8")


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--results", type=Path, default=RESULTS, help="folder with rented-11, rented-12 and rented-13")
    parser.add_argument("--to", type=Path, default=ROOT / "docs/pictures")
    parser.add_argument("--check", action="store_true", help="compare bytes without writing")
    args = parser.parse_args(args)
    try:
        series = read_series(args.results)
        made = {args.to / name: picture(series, "narrow" in name) for name in NAMES}
        if args.check:
            for path, data in made.items():
                need(path.is_file() and path.read_bytes() == data, f"{path.name} is missing or different")
        else:
            args.to.mkdir(parents=True, exist_ok=True)
            for path, data in made.items():
                path.write_bytes(data)
    except (draw.Refused, OSError, KeyError, IndexError, TypeError, ValueError) as why:
        print(f"no picture: {type(why).__name__}: {why}", file=sys.stderr)
        return 1
    pairs, ways, third, _ = series
    crashes = [c for group in [*pairs, *ways.values(), *third] for c in group]
    print(f"{len(crashes)} crashes, {sum(not c.held for c in crashes)} not held: {' and '.join(NAMES)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
