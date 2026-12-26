#!/usr/bin/env python3
"""Replay the two recorded TCP streams on one clock, aligned at the console panics."""
import argparse
import re
import sys
from pathlib import Path

import draw
from draw import FROST, INK, PANIC, SILENCE, TEAL, box, n, need, text

ROOT = Path(__file__).resolve().parents[2]
PANIC_MS = 2500
STOP = 11000
LOOP = STOP + 3000
ROW = 160


class Continued(draw.Round):
    """Check the judged stream without requiring a separate transcript of the console."""

    def check(self):
        need(self.said["verdict"] == "PASS" and self.meta["before"] == self.meta["after"],
             "the machine did not survive")
        self.gap = max(self.gaps)
        self.at = self.gaps.index(self.gap)
        need(self.gap == self.said["silence_ms"] == self.crashes[self.name], "silence disagrees with judges")
        need(len(self.tcp) == len(self.answers) and len(self.ends(self.tcp)) == 1 and
             self.event("stream")["data"]["result"] == "continuous", "the connection changed")
        version = re.match(r"vx (\d[\d.]*)\+ayw\.([0-9a-f]{12}), built from ([0-9a-f]{40})", self.meta["virtax"])
        need(version and version[3] == self.meta["provenance"]["build"] and version[3].startswith(version[2]),
             "unknown build of As You Were")
        self.virtax = version[1]


def recordings(results):
    plain = draw.Plain(results / "rented-controls-2", "d-makers-1")
    ours = Continued(results / "rented-2", "b-1")
    need((plain.virtax, plain.planted, plain.cpu, plain.seed) ==
         (ours.virtax, ours.planted, ours.cpu, ours.seed), "different tests")
    for run in (plain, ours):
        event = run.event("panic")
        need(run.said["round"] == 1 and run.event("stream")["data"]["count"] == len(run.answers),
             f"{run.name}: wrong round or stream length")
        # The event was logged just after the console saw the panic. Check its
        # count against the answers on the same clock, even if both stamps move.
        count = event["count"]
        need(event["data"]["asked_ms"] <= run.panic <= event["t_ms"] and
             run.answers[count - 1]["t_ms"] <= event["t_ms"] < run.answers[count]["t_ms"],
             f"{run.name}: panic time and answer count disagree")
        need(all(gap > 0 for gap in run.gaps), f"{run.name}: answers must have distinct times")
        need([q["count"] for q in run.asked] == list(range(1, len(run.answers) + 1 + (run is plain))),
             f"{run.name}: caller and answers disagree")
    need(plain.said["observed"] == "guest_restarted" and ours.said["observed"] == "crash_survived",
         "the outcome changed")
    return plain, ours


def clock(run, row):
    return PANIC_MS + row["t_ms"] - run.panic


def visible(run):
    past = [row for row in run.answers if clock(run, row) <= 0]
    need(past, "no answer at the start of the picture")
    return [(0, past[-1]["count"])] + [(clock(run, row), row["count"]) for row in run.answers
                                      if 0 < clock(run, row) <= STOP]


def description(plain, ours):
    before, after = ours.answers[ours.at:ours.at + 2]
    return (f"Two host Linux panics, aligned. With virtax v{plain.virtax} alone, the caller gets "
            f"answer {n(len(plain.answers))}, waits {n(plain.gap)} ms and later sees a TCP reset. "
            f"With As You Were, {n(ours.gap)} ms pass between answers {n(before['count'])} and "
            f"{n(after['count'])} on the same TCP connection. The VM keeps running.")


def animation(name, frames, prop="opacity", easing="step-end"):
    # Six decimal places in percent keep the millisecond clock on either platform.
    rules = "".join(f"{100 * ms / LOOP:.6f}%{{{prop}:{value}}}" for ms, value in frames)
    return (f"#{name}{{animation:{name} {LOOP}ms {easing} infinite}}\n"
            f"@keyframes {name}{{{rules}}}\n")


def group(name, body, shown=False):
    return f'<g id="{name}" opacity="{int(shown)}">{body}</g>'


def counter(side, x, top, width, changes):
    # The window is one row high. Step to the next whole row at receipt time.
    labels = "".join(f'<text y="{i * ROW}">{n(count)}</text>' for i, (_, count) in enumerate(changes))
    strip = (f'<svg x="{x}" y="{top}" width="{width}" height="{ROW}" overflow="hidden">'
             f'<g transform="translate(0 120)" class="count"><g id="{side}">{labels}</g></g></svg>')
    frames = [(time, f"translateY({-i * ROW}px)") for i, (time, _) in enumerate(changes)]
    return strip, animation(side, frames, "transform")


def plot(run, x, top, width, start, resume):
    """One step per reply, on fixed axes. Leave the wait blank between streams."""
    height = 230
    # The window goes past the last answer: a line that ends on its edge shines through the cover there.
    edge = width + 8

    def px(time):
        return (time + 1000) * width / (STOP + 1000)

    def py(count):
        return height - count * height / 1400

    side = "plain" if run.kind == "plain" else "ours"
    grid = "".join(box(0, y, edge, 2, draw.FOG) for y in (0, height // 2, height))
    parts = [box(px(start), 0, px(resume) - px(start), height, SILENCE), grid]
    dots, events = [], []
    path = ""
    for row in run.answers:
        time = clock(run, row)
        if -1000 <= time <= STOP:
            u, v = px(time), py(row["count"])
            if not path or time == resume:
                path += f"M{u:.2f} {v:.2f}"
            else:
                path += f"H{u:.2f}V{v:.2f}"
            if time == start or (time == resume and resume < STOP):
                name = side + ("Stop" if time == start else "Start")
                dot = f'<circle cx="{x+u:.2f}" cy="{top+v:.2f}" r="10" fill="{TEAL}" stroke="{INK}" stroke-width="5"/>'
                if time == start:
                    dot += text(x + u - 22, top + v - 22, n(row["count"]), "note halo", text_anchor="end")
                else:
                    dot += text(x + u + 16, top + v + 46, n(row["count"]), "note halo")
                dots.append(group(name, dot, True))
                events.append(animation(name, [(0, 0), (time, 1)]))
    parts.append(f'<path d="{path}" stroke="{INK}" stroke-width="6" fill="none"/>')
    # Cover future answers with an empty grid. With motion off it sits outside the plot.
    cover = box(0, 0, edge, height + 2, FROST) + grid
    parts.append(f'<g id="{side}" transform="translate({width})">{cover}</g>')
    sweep = animation(side, [(0, f"translateX({px(0):.4f}px)"), (STOP, f"translateX({width}px)"),
                             (LOOP, f"translateX({width}px)")], "transform", "linear")
    chart = f'<svg x="{x}" y="{top}" width="{edge}" height="{height+2}" overflow="hidden">{"".join(parts)}</svg>'
    mark = x + px(PANIC_MS)
    line = (f'<path d="M{mark:.2f} {top}v{height}" stroke="{PANIC}" stroke-width="6" stroke-dasharray="16 12"/>'
            + text(mark, top - 16, "panic", "note", text_anchor="middle"))
    return chart, line, dots, [sweep, *events]


def picture(plain, ours, narrow):
    width, margin, gutter = (720, 32, 36) if narrow else (1600, 64, 80)
    column = (width - 2 * margin - gutter) // 2
    right = width - margin - column
    top = 334 if narrow else 274
    title = "Host Linux panics. One VM goes on."
    if narrow:
        parts = [text(margin, 86, "Host Linux panics.", "head less"),
                 text(margin, 161, "One VM goes on.", "head less")]
    else:
        parts = [text(margin, 114, title, "head")]
    parts.append(text(margin, top - 102, "Real server. Answers counted by a caller.", "lead"))
    parts.extend([text(margin, top, f"virtax v{plain.virtax} alone", "name"),
                  text(right, top, "with As You Were", "name")])
    lost = clock(plain, plain.answers[-1])
    before, after = ours.answers[ours.at:ours.at + 2]
    pause, resume = clock(ours, before), clock(ours, after)
    need(PANIC_MS <= lost < STOP < lost + plain.gap and PANIC_MS <= pause < resume < STOP,
         "the waits no longer fit the replay")
    styles = [animation("live", [(0, 1), (STOP, 0)]), animation("outcome", [(0, 0), (STOP, 1)]),
              animation("panic", [(0, 0), (PANIC_MS, 1)]),
              animation("quiet", [(0, 0), (pause, 1), (resume, 0)]),
              animation("waiting", [(0, 0), (lost, 1), (STOP, 0)]),
              animation("kept", [(0, 0), (resume, 1)])]
    live, ending, marks, dots = [], [], [], []
    status = top + 526
    for run, side, x, start, end in ((plain, "left", margin, lost, STOP), (ours, "right", right, pause, resume)):
        changes = visible(run)
        strip, steps = counter(side, x, top + 10, column, changes)
        live.append(strip)
        styles.append(steps)
        ending.append(text(x, top + 130, n(changes[-1][1]), "count"))
        chart, line, points, motion = plot(run, x, top + 218, column, start, end)
        parts.append(chart)
        marks.append(line)
        dots.extend(points)
        styles.extend(motion)
        styles.append(animation(side + "Up", [(0, 1), (start, 0)]))
        parts.append(group(side + "Up", text(x, status, "Receiving answers", "state")))
    parts.extend([group("panic", "".join(marks), True), *dots, group("live", "".join(live)),
                  group("waiting", text(margin, status, "No answer", "state")),
                  group("quiet", text(right, status, "No answer", "state"))])
    ending += [text(margin, status, "TCP reset later", "state"),
               text(margin, status + 42, f"Part of the {n(plain.gap)} ms", "note"),
               text(margin, status + 78, "wait skipped", "note")]
    parts.append(group("outcome", "".join(ending), True))
    parts.append(group("kept", text(right, status, "Same TCP connection", "state") +
                       text(right, status + 42, "Answers resumed", "note") +
                       text(right, status + 78, f"after {n(ours.gap)} ms", "note"), True))
    css = (".count{font-size:124px;font-weight:700}.state{font-size:36px;font-weight:700}\n"
           + (".name{font-size:38px}.state{font-size:28px}.count{font-size:106px}\n" if narrow else "")
           + "@media (prefers-reduced-motion: no-preference){\n" + "".join(styles) + "}\n")
    svg = draw.svg(FROST, INK, title, description(plain, ours), parts, ("Anybody", "Instrument Sans"),
                   (width, top + 670))
    return svg.replace("pictures/draw.py", "pictures/moving.py").replace("</style>", css + "</style>").encode("utf-8")


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--to", type=Path, default=ROOT / "docs/pictures")
    parser.add_argument("--check", action="store_true", help="compare both files byte for byte without writing")
    args = parser.parse_args(args)
    try:
        plain, ours = recordings(args.results)
        images = {args.to / name: picture(plain, ours, narrow)
                  for name, narrow in (("moving.svg", False), ("moving-narrow.svg", True))}
        for path, data in images.items():
            need(len(data) < 300000, f"{path.name} is too large")
            if args.check:
                need(path.is_file() and path.read_bytes() == data, f"{path.name} is missing or different")
        if not args.check:
            args.to.mkdir(parents=True, exist_ok=True)
            for path, data in images.items():
                path.write_bytes(data)
    except (draw.Refused, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        print(f"no picture: {exc}", file=sys.stderr)
        return 1
    print(description(plain, ours))
    return 0


if __name__ == "__main__":
    sys.exit(main())
