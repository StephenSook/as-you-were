#!/usr/bin/env python3
"""Draw the time between replies in results/rented-2/two-seconds.txt."""
import argparse
import importlib.util
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = Path("results/rented-2/two-seconds.txt")
spec = importlib.util.spec_from_file_location("draw", HERE / "draw.py")
draw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(draw)
need = draw.need

STEPS = {
    "stop": "from the last answer until the crash path tells the other processors to stop",
    "linux": "until the first program of the second Linux runs",
    "told": "until virtax's worker is told of the machines",
    "drives": "until the server's own drives are there",
    "storage": "until the storage server is started",
    "network": "until the network is there",
    "goes": "until the machine goes on",
    "answer": "until its first answer is at the caller",
}
TOTAL = "together, the silence that the judges found"
TITLE = ("Kernel startup takes longest.", "The network comes next.")


@dataclass(frozen=True)
class Crash:
    name: str
    steps: dict
    total: int

    def edges(self):
        """The top of the bar has the earliest stop, the bottom the latest."""
        top = bottom = 0
        yield top, bottom
        for key, (low, high) in self.steps.items():
            # A later stop moves every fixed step right and shortens the last wait.
            if key == "answer":
                low, high = high, low
            top += low
            bottom += high
            yield top, bottom

    def label(self, key):
        low, high = self.steps[key]
        return f"{low} to {high}" if low != high else str(low)


def parse(source):
    table = source.partition("\n\n")[0].splitlines()
    need(table and table[0].split() == ["ms", "b-1", "b-2", "b-3"], "expected the three crash columns in ms")
    names = table[0].split()[1:]
    rows = []
    for i, label in enumerate([*STEPS.values(), TOTAL], 1):
        need(i < len(table) and table[i].startswith(label + " "), f"expected step {i}: {label}")
        cells = re.split(r"\s{2,}", table[i][len(label):].strip())
        need(len(cells) == len(names), f"expected a time for each crash: {label}")
        rows.append(cells)
    need(len(table) == len(rows) + 1, "extra step after the silence")

    facts = [json.loads(line[5:]) for line in source.splitlines() if line.startswith("FACT ")]
    commits = {fact["commit"] for fact in facts}
    need(len(commits) == 1, "expected one commit in the FACT lines")
    commit = commits.pop()
    need(re.fullmatch("[0-9a-f]{40}", commit), "bad commit in the FACT lines")
    number = r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)"
    crashes = []
    for name, column in zip(names, zip(*rows), strict=True):
        steps = {}
        for key, cell in zip(STEPS, column[:-1], strict=True):
            pattern = f"{number} to {number}" if key in ("stop", "answer") else number
            need(re.fullmatch(pattern, cell), f"{name}: bad time for {key}: {cell}")
            times = [int(s.replace(",", "")) for s in cell.split(" to ")]
            need(times[0] <= times[-1], f"{name}: backwards range for {key}")
            steps[key] = times[0], times[-1]
        need(re.fullmatch(number, column[-1]), f"{name}: bad silence")
        crash = Crash(name, steps, int(column[-1].replace(",", "")))
        ends = list(crash.edges())[-1]
        need(ends == (crash.total, crash.total),
             f"{name}: the steps add up to {ends[0]} and {ends[1]} ms at the two limits, expected {crash.total} ms")

        # The second table times overlapping work. Only the first table divides the silence.
        prefix = f"{SOURCE.parent.name}-{name}-within-"
        records = [(f["id"][len(prefix):], f) for f in facts if f["id"].startswith(prefix)]
        need([k for k, _ in records] == [*STEPS, "whole", "modules", "waited"],
             f"{name}: missing, extra or out-of-order FACT")
        for key, fact in records:
            if key in steps:
                high = fact["value"] if fact["worst"] is None else fact["worst"]
                need(steps[key] == (fact["value"], high), f"{name}: {key} disagrees with its FACT")
        setup = sum(steps[k][0] for k in ("told", "drives", "storage"))
        need(steps["linux"][0] > steps["network"][0] > max(setup, steps["stop"][1], steps["answer"][1], steps["goes"][0]),
             f"{name}: the title no longer fits these times")
        crashes.append(crash)
    return crashes, commit[:12]


STYLE = f"""
:root{{--paper:{draw.FROST};--ink:{draw.INK};--sub:{draw.SERVER};--grid:{draw.FOG};
      --kernel:#00756C;--on-kernel:{draw.FROST}}}
@media (prefers-color-scheme:dark){{
  :root{{--paper:{draw.INK};--ink:{draw.FROST};--sub:{draw.SOFT};--grid:{draw.SERVER};
        --kernel:{draw.TEAL};--on-kernel:{draw.INK}}}
}}
text{{font-weight:600}}
.heading{{font-family:"Anybody",sans-serif;font-weight:800;font-stretch:72%}}
.detail,.source{{fill:var(--sub);font-weight:500}}
.value{{font-weight:700}}
"""


def picture(crashes, commit, narrow):
    width, margin = (375, 11) if narrow else (1200, 40)
    right = width - margin
    top, pitch, height = (149, 116, 53) if narrow else (220, 157, 76)
    size, small = (14, 12) if narrow else (22, 19)
    parts = []

    def text(x, y, words, px, look="", anchor="start", fill=None):
        parts.append(draw.text(x, y, words, look, fill, text_anchor=anchor, font_size=px))

    heading = " ".join(TITLE)
    for i, line in enumerate(TITLE if narrow else [heading]):
        text(margin, 33 + 31 * i if narrow else 66, line, 27 if narrow else 47, "heading")
    source = f"Commit {commit}   /   {SOURCE.parent.as_posix()}"
    text(margin, 85 if narrow else 100, source, small, "source")
    intro = "Time between replies on the open connection (ms)"
    text(margin, 111 if narrow else 158, intro, size, "value")
    alt = [intro + "."]
    peak = max(c.total for c in crashes)
    scale = (right - margin) / peak

    def x(ms):
        return margin + scale * ms

    for row, crash in enumerate(crashes):
        y = top + row * pitch
        base = y - (8 if narrow else 13)
        total = f"{draw.n(crash.total)} ms"
        number = f"Crash {row + 1}"
        text(margin, base, number, size, "value")
        text(margin + (66 if narrow else 153), base, "To stop " + crash.label("stop"), small)
        text(right - (76 if narrow else 191), base, "To reply " + crash.label("answer"), small, anchor="end")
        text(right, base, total, size, "value", "end")
        edges = list(crash.edges())
        colors = ("sub", "kernel", "grid", "grid", "grid", "ink", "grid", "sub")
        for i, (key, color) in enumerate(zip(STEPS, colors, strict=True)):
            a, b = map(x, edges[i])
            c, d = map(x, edges[i + 1])
            points = f"{a:.4f},{y} {c:.4f},{y} {d:.4f},{y+height} {b:.4f},{y+height}"
            parts.append(f'<polygon points="{points}" fill="var(--{color})">'
                         f'<title>{STEPS[key]}: {crash.label(key)} ms</title></polygon>')
            if key in ("drives", "storage"):
                # Short marks keep the middle of the group clear for its label.
                parts.append(f'<path d="M{a:g} {y}v6M{b:g} {y+height}v-6" stroke="var(--sub)"/>')
        for start, end, label, ink in ((1, 2, "Kernel start", "var(--on-kernel)"),
                                       (2, 5, "Setup", "var(--ink)"),
                                       (5, 6, "Network wait", "var(--paper)")):
            mid = x((sum(edges[start]) + sum(edges[end])) / 4)
            duration = edges[end][0] - edges[start][0]
            text(mid, y + (20 if narrow else 27), label, small, anchor="middle", fill=ink)
            text(mid, y + (43 if narrow else 63), str(duration), 19 if narrow else 30, "value", "middle", ink)
        below = y + height + (17 if narrow else 26)
        setup = (f"Setup = worker {crash.label('told')} + drives {crash.label('drives')}"
                 f" + storage {crash.label('storage')}")
        text(margin, below, setup, small, "detail")
        text(right, below, "Resume " + crash.label("goes"), small, "detail", "end")
        alt.append(f"{number} ({crash.name}), {total}. " + ", ".join(f"{crash.label(key)} ms {label}" for key, label in STEPS.items()) + ".")

    axis = top + len(crashes) * pitch - (26 if narrow else 29)
    parts.append(f'<path d="M{margin} {axis}H{right}" stroke="var(--sub)"/>')
    step = int(round(peak / 4, 2 - len(str(peak))))
    for tick in range(0, peak + 1, step):
        parts.append(f'<path d="M{x(tick):g} {axis}v5" stroke="var(--sub)"/>')
        anchor = "start" if not tick else "end" if tick > peak - step / 2 else "middle"
        text(x(tick), axis + (20 if narrow else 28), draw.n(tick), small, "detail", anchor)
    notes = ("Network setup overlaps storage. The network",
             "bar counts only the wait left after storage starts.",
             "The top edge shows the earliest stop.",
             "The bottom edge shows the latest stop.")
    lines = notes if narrow else [" ".join(notes[:2]), " ".join(notes[2:])]
    y = axis + (49 if narrow else 70)
    for line in lines:
        text(margin, y, line, size, "detail")
        y += 19 if narrow else 31
    alt.extend([*notes, source + "."])
    svg = draw.svg("var(--paper)", "var(--ink)", heading, " ".join(alt), parts, size=(width, y + margin // 2))
    return svg.replace("pictures/draw.py", "pictures/two_seconds.py").replace("</style>", STYLE + "</style>").encode()


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare both pictures without writing")
    parser.add_argument("--to", type=Path, default=ROOT / "docs/pictures")
    args = parser.parse_args(args)
    try:
        crashes, commit = parse(draw.read(ROOT / SOURCE))
        outputs = {"two-seconds.svg": picture(crashes, commit, False),
                   "two-seconds-narrow.svg": picture(crashes, commit, True)}
        if not args.check:
            args.to.mkdir(parents=True, exist_ok=True)
        for name, data in outputs.items():
            path = args.to / name
            if args.check:
                need(path.is_file() and path.read_bytes() == data, f"{name} is missing or different")
            else:
                path.write_bytes(data)
    except (draw.Refused, OSError, ValueError, KeyError, TypeError) as error:
        print(f"no picture: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
