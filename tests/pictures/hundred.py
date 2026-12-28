#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Draw the silences on two TCP connections from one series of server crashes.

By default draw the recorded series in results/hundred/hundred-1.
Use --reason for an early stop without a lost connection. For another run
give --build and --date together to replace the plan in the small print.
"""
import argparse
import base64
import importlib.util
import lzma
import math
import re
import statistics
import struct
import sys
import textwrap
import zlib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = ROOT / "results/hundred"
SERIES = RESULTS / "hundred-1"


def local(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


count = local(HERE.parent / "hundred/count.py")
draw = local(HERE / "draw.py")
need = draw.need
MS = 1_000_000
EXAMPLE = "a made-up run, to try the program"
CONNECTIONS = ("asks", "listens")
# The strip and the picture of the rented server (hundred_real.py) have one fixed height of their charts, from nothing to 4 seconds,
# so that the two hundreds on the front page can be compared by eye.
TOP, STEP = 4000, 1000


@dataclass
class Call:
    gaps: list[int | None]  # ns. A lost connection may have no next line.
    other: int
    lost: bool


@dataclass
class Series:
    asks: Call
    listens: Call
    target: int
    reason: str
    context: str
    example: bool

    @property
    def rounds(self):
        return len(self.asks.gaps)

    @property
    def loss(self):
        return self.asks.lost or self.listens.lost

    def result(self):
        n = self.rounds
        if self.loss:
            who = ('"asks" and "listens" were' if self.asks.lost and self.listens.lost
                   else 'The "asks" connection was' if self.asks.lost else 'The "listens" connection was')
            return f"{who} lost at crash {n} of {self.target}."
        if self.reason:
            return f"{n} of {self.target} crashes with both connections open ({self.reason})."
        return f"Both connections stayed open through {n} crashes."


def raw(folder, name, silent=False):
    copies = [folder / (name + ext) for ext in ("", ".gz", ".xz") if (folder / (name + ext)).is_file()]
    need(len(copies) == 1, f"{name}: expected one recording, found {len(copies)}")
    try:
        data = count.read(folder, name)
    except (OSError, EOFError, lzma.LZMAError, zlib.error) as exc:
        raise draw.Refused(f"{name}: cannot read the recording ({exc})") from exc
    need(data or silent, f"{name} is empty")
    return data


def rows(folder, name):
    data = raw(folder, name)
    need(data.endswith(b"\n") and data.isascii(), f"{name}: broken or incomplete line")
    return data.decode("ascii").splitlines()


def crashes(folder, target):
    panics = []
    for i, row in enumerate(rows(folder, "panics.txt")):
        match = re.fullmatch(r"(\d+) (\d+) ([AB])", row)
        need(match, f"panics.txt line {i + 1}: expected two times and the server")
        before, seen = map(int, match.group(1, 2))
        need(before <= seen and (not panics or panics[-1][1] < before),
             f"panics.txt line {i + 1}: times out of order")
        need(match[3] == "AB"[i % 2], f"panics.txt line {i + 1}: servers did not take turns")
        panics.append((before, seen))
    need(0 < len(panics) <= target, f"panics.txt: expected between 1 and {target} crashes")
    # The short recordings do not include the consoles. If present, check both.
    if any(folder.glob("console-?.txt")):
        for i, server in enumerate("AB"):
            # The console of a server that did not crash may hold nothing.
            console = raw(folder, f"console-{server}.txt", silent=not panics[i::2]).replace(b"\0", b"")
            found = re.findall(rb"(?<!end )Kernel panic - not syncing", console)
            need(len(found) == len(panics[i::2]), f"console-{server}.txt disagrees with panics.txt")
    return panics


def machine(folder):
    lines = rows(folder, "numbers.txt")
    start = count.START.fullmatch(lines[0])
    need(start, "numbers.txt: no start at the beginning")
    own = {"asks": [], "listens": []}
    for i, row in enumerate(lines[1:], 2):
        need(not row.startswith("start "), f"numbers.txt line {i}: another start (control or restart)")
        say = row.startswith("say ")
        line = row.removeprefix("say ")
        match = count.LINE.fullmatch(line)
        stream = own["listens" if say else "asks"]
        need(match and match.group(3, 4) == start.group(1, 2)
             and int(match[1]) == int(match[2]) == len(stream) + 1 and not int(match[7]),
             f"numbers.txt line {i}: bad line, start, number or memory check")
        stream.append(line)
    return own


def packets(folder, name, received, lost, unread):
    """These captures contain IPv4 and TCP headers only. Count bytes once, even on a retry."""
    file = f"{name}.pcap"
    data = raw(folder, file)
    need(len(data) >= 24 and data[:8] == b"\x4d\x3c\xb2\xa1\x02\x00\x04\x00"
         and struct.unpack_from("<I", data, 20)[0] == 101, f"{file}: bad packet header")
    at, last, sent = 24, -1, 0
    pair = None
    opening = {}
    ahead = []
    while at < len(data):
        why = f"{file}: broken packet at byte {at}"
        need(at + 16 <= len(data), why)
        sec, ns, kept, size = struct.unpack_from("<4I", data, at)
        at += 16
        moment = sec * 10**9 + ns
        need(last <= moment and ns < 10**9 and 40 <= kept <= size and at + kept <= len(data), why)
        last = moment
        ip = (data[at] & 15) * 4
        need(data[at] >> 4 == 4 and data[at + 9] == 6 and 20 <= ip <= kept - 20, why)
        need(struct.unpack_from(">H", data, at + 2)[0] == size, why)
        src, dst, seq, _, words, flags = struct.unpack_from(">HHIIBB", data, at + ip)
        header = ip + (words >> 4) * 4
        need(ip + 20 <= header <= kept, why)
        at += kept
        if pair is None:
            need(flags & 2 and not flags & 16 and src != dst, f"{file}: missing TCP open")
            pair = src, dst
        caller = src == pair[0]
        need((src, dst) == (pair if caller else pair[::-1]), f"{file}: ports changed (control or another connection)")
        if flags & 2:
            need(caller != bool(flags & 16) and opening.setdefault(caller, seq) == seq,
                 f"{file}: connection opened again")
        if flags & 5:
            need(lost, f"{file}: connection ended without a caller error")
        if not caller and size > header:
            need(False in opening, f"{file}: missing server open")
            start = (seq - opening[False] - 1) % 2**32
            end = start + size - header
            if start > sent:
                ahead.append((start, end))
            else:
                sent = max(sent, end)
    # A packet can come out of order. Its bytes only count if the gap was filled.
    for start, end in sorted(ahead):
        need(start <= sent, f"{file}: missing bytes after byte {sent}")
        sent = max(sent, end)
    need(len(opening) == 2 and received <= sent <= received + unread,
         f"{file}: TCP open or byte count disagrees with {name}.txt")
    return pair


def match_gaps(file, long, panics, last, ended):
    """Match once, in file order, as in count.silent. A dying server can still send a last line."""
    gaps = []
    for i, (before, seen) in enumerate(panics, 1):
        match = next(((a, b) for a, b in long if a <= seen + count.DYING * MS and b >= before), None)
        if match:
            long.remove(match)
            gaps.append(match[1] - match[0])
        elif ended and i == len(panics) and last <= seen + count.DYING * MS:
            gaps.append(None)
        else:
            raise draw.Refused(f"{file}: no matching silence for crash {i}")
    return gaps, len(long)


def caller(folder, name, own, panics):
    file = f"{name}.txt"
    log = rows(folder, file)
    last, received, lines = 0, 0, 0
    long = []
    ended = stopped = False
    for i, row in enumerate(log, 1):
        why = f"{file} line {i}"
        match = re.fullmatch(r"(\d+) (\d+) (\d+) (.+)", row)
        need(match, f"{why}: broken line")
        asked, came, number = map(int, match.group(1, 2, 3))
        need(last <= asked <= came and last < came and number == i, f"{why}: bad time or number")
        line = match[4]
        if i == len(log):
            stopped = name == "listens" and line == "stopped"
            ended = bool(re.fullmatch(r"(?:Connection(?:Reset|Aborted)?|BrokenPipe|Timeout|OS)Error: .+", line))
            if stopped or ended:
                need(came >= panics[-1][0], f"{why}: ended before the last crash")
                if stopped:
                    received += len(line) + 1
                break
        need(i <= len(own) and own[i - 1] == line, f"{why}: disagrees with numbers.txt")
        if last and came - last > count.LONG * MS:
            long.append((last, came))
        if not last:
            need(came < panics[0][0], f"{file}: no reply before the first crash in panics.txt")
        last = came
        received += len(line) + 1
        lines += 1
    need(lines and (ended or lines == len(own)), f"{file}: missing lines from numbers.txt")
    need(name == "asks" or stopped or ended, f"{file}: missing final word or error")
    # A reset can leave bytes in the socket. Bound them by what the machine actually wrote.
    unread = sum(len(line) + 1 for line in own[lines:]) if ended else 0
    pair = packets(folder, name, received, ended, unread)
    gaps, other = match_gaps(file, long, panics, last, ended)
    return Call(gaps, other, ended), pair


def played_day(folder, day):
    # The packet times are relative. The report dates the first UTC time in rounds.txt.
    first = re.match(r"\s*1 A +panic (\d\d:\d\d:\d\d)\.", rows(folder, "rounds.txt")[0])
    report = (RESULTS / "README.md").read_text(encoding="utf-8")
    stamp = re.search(r"The first panic came at (\S+) UTC on (\d+ \w+) and the last", report)
    need(first and stamp and first[1] == stamp[1], "first panic in rounds.txt disagrees with the series report")
    need(day.rsplit(" ", 1)[0] == stamp[2], "day in orders.txt disagrees with the series report")
    return day


def read_series(folder=SERIES, reason="", example=False, build=None, day=None):
    plan = (RESULTS / "orders.txt").read_text(encoding="utf-8")

    def planned(pattern):
        found = re.search(pattern, plan, re.M)
        need(found, "cannot find the series details in orders.txt")
        return found[1]

    target = int(planned(r"^  (\d+) rounds, one after the other"))
    if example:
        need(not build and not day, "the example uses the practice in orders.txt")
        build = planned(r"with the first build, ([0-9a-f]+)\.")
        day = planned(r"The practice, on (\d+ \w+) from") + " " + planned(r"^Written (\d{4})-")
        context = f"from practice build {build} on {day} UTC"
    elif build or day:
        need(build and day and re.fullmatch(r"[0-9a-f]{7,40}", build), "give --build HEX and --date YYYY-MM-DD together")
        context = f"build {build[:12]} on {date.fromisoformat(day)} UTC"
    else:
        build = planned(r"The build is ([0-9a-f]{40}),")
        day = planned(r"In the night to (\d+ \w+ \d{4})")
        if folder.resolve() == SERIES:
            context = f"build {build[:12]} on {played_day(folder, day)} UTC"
        else:
            context = f"planned build {build[:12]} for {day} UTC"
    panics = crashes(folder, target)
    own = machine(folder)
    asks, first = caller(folder, "asks", own["asks"], panics)
    listens, second = caller(folder, "listens", own["listens"], panics)
    need(first != second, "asks.pcap and listens.pcap show the same connection twice")
    reason = " ".join(reason.split()).rstrip(".")
    if len(panics) < target and not (asks.lost or listens.lost):
        need(reason and reason.isascii(), f"{len(panics)} of {target} crashes: give the reason with --reason in plain ASCII")
    else:
        need(not reason, "--reason is only for an early stop without a lost connection")
    return Series(asks, listens, target, reason, context, example)


def milliseconds(ns):
    return None if ns is None else math.floor(ns / MS + 0.5)


def summary_line(name, waits):
    ended = [v for v in waits if v is not None]
    if not ended:
        return f"{name}  no completed silences"
    # Of an even number the middle lies between two. A half goes up, as in the counts beside it.
    middle = math.floor(statistics.median(ended) + 0.5)
    return f"{name}  {min(ended):,} / {middle:,} / {max(ended):,}"


def scale(values, *, clip=True):
    """Only clip bars where there is room to print the full value under each arrow."""
    if not values:
        return 0
    typical = statistics.median(values)
    high = max(values)
    if clip and high > 5 * typical:
        high = 2 * typical
    step = 10 ** max(0, len(str(int(high))) - 2)
    return 2 * step * math.ceil(high / (2 * step))


def style():
    fonts = []
    for face, (path, weight) in draw.FACES.items():
        data = base64.b64encode((draw.FONTS / path).read_bytes()).decode("ascii")
        fonts.append(f'@font-face{{font-family:"{face}";{weight};src:url(data:font/woff2;base64,{data}) format("woff2")}}')
    return "\n".join(fonts) + f"""
:root{{--paper:{draw.FROST};--ink:{draw.INK};--sub:{draw.SERVER};--grid:{draw.FOG};--a:#00756C;--loss:{draw.PANIC};--alert:#AC2F1E}}
@media (prefers-color-scheme:dark){{
  :root{{--paper:{draw.INK};--ink:{draw.FROST};--sub:{draw.SOFT};--grid:{draw.SERVER};--a:{draw.TEAL};--loss:{draw.CORAL};--alert:{draw.CORAL}}}
}}
text{{fill:var(--ink);font-family:"Instrument Sans",sans-serif;font-weight:600;font-variant-numeric:tabular-nums}}
.head{{font-family:"Anybody",sans-serif;font-weight:800;font-stretch:72%}}
.example{{font-family:"Martian Mono",monospace;font-weight:500}}
.axis,.note{{fill:var(--sub);font-weight:500}}
.round{{font-weight:700}}
.a{{fill:var(--a)}}
.lost{{fill:var(--alert)}}
"""


def wrap(words, size, room):
    # Leave space for wide letters, including a reason supplied by the operator.
    line = ""
    width = 0
    for word in words.split():
        for piece in textwrap.wrap(word, int(room / size), break_on_hyphens=False):
            length = size * sum(0.34 if c in "ifjlt.,:()" else 0.98 if c in "MWmw@%" else 0.67 for c in piece)
            if line and width + length > room:
                yield line
                line, width = "", 0
            line += (" " if line else "") + piece
            width += length + 0.3 * size
    if line:
        yield line


def longest_silences(series):
    # Find each peak before rounding. The two peaks need not be at the same crash.
    peaks = []
    for name, call in zip(CONNECTIONS, (series.asks, series.listens)):
        done = [(gap, i) for i, gap in enumerate(call.gaps, 1) if gap is not None]
        if done:
            gap, crash = max(done, key=lambda item: item[0])
            peaks.append((f"{name} {milliseconds(gap):,} ms", crash))
    if not peaks:
        return "No silence ended before the loss"
    if len({crash for _, crash in peaks}) == 1:
        return f"Longest at crash {peaks[0][1]} | " + " | ".join(label for label, _ in peaks)
    return "Longest | " + " | ".join(f"{label} at {crash}" for label, crash in peaks)


def picture(series, narrow, strip=False):
    w, margin, left = (375, 11, 53) if narrow else (1200, 40, 110)
    right = w - margin
    parts = []

    def text(x, y, words, size, look="", anchor="start"):
        parts.append(f'<text x="{x:g}" y="{y:g}" text-anchor="{anchor}" font-size="{size:g}" '
                     f'class="{look}">{escape(str(words))}</text>')

    def line(x, y, end, color="grid"):
        parts.append(f'<path d="M{x:g} {y:g}H{end:g}" stroke="var(--{color})"/>')

    def bar(x, y, width, height, color):
        parts.append(f'<rect x="{x:g}" y="{y:g}" width="{width:g}" height="{height:g}" fill="var(--{color})"/>')

    def cross(x, y, r):
        parts.append(f'<path d="M{x-r:g} {y-r:g}l{2*r:g} {2*r:g}m0 {-2*r:g}l{-2*r:g} {2*r:g}" '
                     f'stroke="var(--loss)" stroke-width="{0.54*r:g}"/>')

    pairs = [(milliseconds(a), milliseconds(b)) for a, b in zip(series.asks.gaps, series.listens.gaps, strict=True)]
    values = [v for pair in pairs for v in pair if v is not None]
    # A silence that does not fit, as in a made-up run, makes the strip higher. It is never cut there.
    top = max(TOP, scale(values, clip=False)) if strip else scale(values)
    if narrow:
        left = max(left, 12 + 7 * len(draw.n(top)))
    arrows = any(value > top for value in values)
    title = series.result()
    summary = "One virtual machine, one start, two TCP connections"
    y = 25 if narrow else 42
    if series.example:
        text(margin, y, EXAMPLE, 12 if narrow else 17, "example")
        y += 36 if narrow else 58
    else:
        y += 12 if narrow else 24
    heading = title.partition(" (")[0]
    if narrow:
        split = " at crash " if series.loss else " with both " if series.reason else " through "
        first, _, rest = heading.partition(split)
        headings = (first, split.lstrip() + rest)
    else:
        headings = (heading,)
    for row in headings:
        text(margin, y, row, 27 if narrow else 47, "head lost" if series.loss else "head")
        y += 31 if narrow else 39
    if series.reason:
        reason = list(wrap(f"({series.reason}).", 16 if narrow else 22, right - margin))
        if strip and len(reason) > 2:  # The full reason stays in the title and the large picture.
            reason = [reason[0], reason[1].rstrip(".") + "..."]
        for row in reason:
            text(margin, y, row, 16 if narrow else 22)
            y += 24 if narrow else 34
    if not strip:
        text(margin, y, summary, 14 if narrow else 23)
        y += 17 if narrow else 25
        line(margin, y, right)
        y += 28 if narrow else 38
    text(margin, y, "Silence in ms", 16 if narrow else 23, "round")
    for x, color, label in [(132 if narrow else 263, "a", "asks"), (249 if narrow else 449, "ink", "listens")]:
        size = 11 if narrow else 16
        bar(x, y - size, size, size, color)
        text(x + size + 7, y, label, 15 if narrow else 22)
    longest = longest_silences(series)
    y += 25 if narrow else 0
    size = 13 if narrow else 20
    if len(longest) > 55:
        size = 11 if narrow else 17
    text(margin if narrow else right, y, longest, size, "round", "start" if narrow else "end")
    if strip:
        y += 25 if narrow else 36
        row_count = 2 if narrow and series.rounds > 1 else 1
        columns = math.ceil(series.rounds / row_count)
        # Leave room for two separate crosses even at the end of a full row.
        extra_room = (26 if narrow else 36) if series.loss else 0
        bottom_limit = 418 if narrow else 338
        row_gap = 38
        height = (bottom_limit - y - (row_count - 1) * row_gap) // row_count
    else:
        if arrows:
            y += 22 if narrow else 28
            text(margin if narrow else right, y, f"Arrows go beyond {top:,} ms", 13 if narrow else 19,
                 "note", "start" if narrow else "end")
        y += 26 if narrow else 34
        digits = max(4, len(str(max(values, default=0))))
        columns = min(10 if narrow else 20, int((right - left) / ((7 if narrow else 11) * digits + 3)))
        extra_room = 0
        height = 70 if narrow else 93

    step = (right - left - extra_room) / columns
    width = min(step, 60) * 0.30 if strip else step * 0.20
    intervals = TOP // STEP if strip else 2
    ticks = range(0, top + 1, top // intervals) if top else [0]
    for start in range(0, len(pairs), columns):
        bottom = y + height
        baseline = bottom + (21 if narrow else 28)
        stride = 18 if narrow else 24
        for tick in ticks:
            here = bottom - height * tick / max(1, top)
            line(left, here, right, "sub" if tick == 0 else "grid")
            text(left - 6, here + (4 if narrow else 5), draw.n(tick), 11 if narrow else 16, "axis", "end")
        for j, label in enumerate(("Crash",) if strip else ("Crash", *CONNECTIONS)):
            text(left - 6, baseline + j * stride, label, 11.5 if narrow else 17,
                 "a round" if j == 1 else "round", "end")
        row = pairs[start:start + columns]
        for j, pair in enumerate(row):
            number = start + j + 1
            loss = number == series.rounds and series.loss
            x = left + step * (j + 0.5) + (extra_room / 2 if loss else 0)
            desc = ", ".join(f"{label} {value:,} ms" if value is not None else f"{label} no next line"
                             for label, value in zip(CONNECTIONS, pair))
            parts.append(f'<g data-round="{number}"><title>Crash {number}, {desc}{" (loss)" if loss else ""}</title>')
            # On the strip, label the ends and every tenth crash that clears both ends.
            room = min(j, len(row) - 1 - j) * step
            if not strip or j in (0, len(row) - 1) or (number % 10 == 0 and room >= 32):
                size = (11.5 if narrow else 16) if strip else (13 if narrow else 19)
                last = strip and j == len(row) - 1 and len(str(number)) > 2
                text(right if last else x, baseline, number, size, "round lost" if loss else "round",
                     "end" if last else "middle")
            pitch = min(step + (extra_room if loss else 0), 60) if strip else step
            for k, (value, call) in enumerate(zip(pair, (series.asks, series.listens))):
                color = "ink" if k else "a"
                pos = x + (1 if k else -1) * pitch * (0.20 if strip else 0.18)
                if value is not None:
                    h = height * min(value, top) / top
                    bar(pos - width / 2, bottom - h, width, h, color)
                    if value > top:
                        tip = step * 0.15
                        parts.append(f'<path d="M{pos:g} {y-8}l{-tip:g} 9h{2*tip:g}Z" fill="var(--{color})"/>')
                failed = loss and call.lost
                if failed:
                    cross(pos, bottom - height / 2, 4 if narrow else 6)
                if not strip:
                    label = "lost" if value is None else str(value)
                    text(x, baseline + (k + 1) * stride, label, 11.5 if narrow else 17,
                         "lost" if failed else color, "middle")
            parts.append("</g>")
        y = bottom + row_gap if strip else baseline + 2 * stride + (29 if narrow else 41)

    alt = (f"{summary}. The caller asks on the left and listens on the right. "
           f"Each pair gives the time between lines in milliseconds. {longest}. ")
    setup = "Two virtual servers on one computer took turns crashing."
    moves = ("A move was planned after each crash." if series.loss or series.reason
             else "A planned move followed each crash.")
    build = series.context[0].upper() + series.context[1:] + "."
    if strip:
        line(margin, bottom_limit + (32 if narrow else 44), right)
        notes = [setup, moves, build] if narrow else [f"{setup} {moves}", build]
        for i, row in enumerate(notes):
            text(margin, bottom_limit + (51 + 18 * i if narrow else 70 + 25 * i), row, 12 if narrow else 18, "note")
        alt += " ".join(notes)
        return svg(w, 518 if narrow else 450, series, alt, parts)

    line(margin, y - 10, right)
    y += 13 if narrow else 22
    key = "Least / middle / most in ms"
    asks, listens = [summary_line(name, waits) for name, waits in zip(CONNECTIONS, zip(*pairs))]
    text(margin, y, key, 15 if narrow else 20, "round")
    text(margin if narrow else 395, y + (22 if narrow else 0), asks, 15 if narrow else 20, "a")
    text(margin if narrow else 790, y + (44 if narrow else 0), listens, 15 if narrow else 20)
    y += 73 if narrow else 34
    extra = f"Other waits over {count.LONG:,} ms"
    text(margin, y, extra, 14 if narrow else 19)
    text(right - (135 if narrow else 232), y, f"asks  {series.asks.other:,}", 14 if narrow else 19, "a")
    text(right, y, f"listens  {series.listens.other:,}", 14 if narrow else 19, "", "end")
    note = f"{setup} {moves} The bars leave out the moves and controls."
    y += 25 if narrow else 34
    for row in [*wrap(note, 13 if narrow else 18, right - margin), build]:
        text(margin, y, row, 13 if narrow else 18, "note")
        y += 18 if narrow else 25
    height = y + (3 if narrow else 10)
    alt += f"{key}. {asks}. {listens}. {extra}, asks {series.asks.other:,}, listens {series.listens.other:,}. {note} {build}"
    return svg(w, height, series, alt, parts)


def svg(w, height, series, alt, parts):
    title = series.result()
    body = "\n".join(parts)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {height}" width="{w}" height="{height}" '
            'role="img" aria-labelledby="title alt">\n'
            '<!-- Made by tests/pictures/hundred.py. Fonts under the SIL Open Font License 1.1 in tests/pictures/fonts/ -->\n'
            f'<title id="title">{EXAMPLE + ". " if series.example else ""}{escape(title)} Silences on asks and listens.</title>\n'
            f'<desc id="alt">{escape(alt)}</desc>\n<style>\n{style()}</style>\n'
            f'<rect width="{w}" height="{height}" fill="var(--paper)"/>\n{body}\n</svg>\n').encode("utf-8")


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=SERIES)
    parser.add_argument("--to", type=Path, help="output directory (default docs/pictures, or examples for --example)")
    parser.add_argument("--check", action="store_true", help="compare bytes without writing")
    parser.add_argument("--reason", default="", help="why the run stopped early")
    parser.add_argument("--build", help="release commit")
    parser.add_argument("--date", help="UTC day of the run")
    parser.add_argument("--example", action="store_true", help="mark the made-up run from practice")
    args = parser.parse_args(args)
    target = args.to or ROOT / ("examples" if args.example else "docs/pictures")
    try:
        series = read_series(args.folder, args.reason, args.example, args.build, args.date)
        outputs = {
            target / "hundred.svg": picture(series, narrow=False),
            target / "hundred-narrow.svg": picture(series, narrow=True),
            target / "hundred-strip.svg": picture(series, narrow=False, strip=True),
            target / "hundred-strip-narrow.svg": picture(series, narrow=True, strip=True),
        }
        if args.check:
            for path, data in outputs.items():
                need(path.is_file() and path.read_bytes() == data, f"{path.name} is missing or different")
        else:
            target.mkdir(parents=True, exist_ok=True)
            for path, data in outputs.items():
                path.write_bytes(data)
    except (draw.Refused, OSError, ValueError) as exc:
        print(f"no picture: {exc}", file=sys.stderr)
        return 1
    print((EXAMPLE + ". " if series.example else "") + series.result())
    return 0


if __name__ == "__main__":
    sys.exit(main())
