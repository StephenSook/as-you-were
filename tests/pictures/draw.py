#!/usr/bin/env python3
"""Draws the pictures of docs/pictures/ from the files of one series of crashes, and puts them into README.md and docs/EARLIER-BUILDS.md.

usage: draw.py <folder of a series, such as results/rented-2> [--plain <folder>] [--round <name>] [--to <folder>] [--no-png]

It takes the round of the kind "ours" that stands topmost in the series' order.txt, or the one that --round names, and the
topmost one of the kind "plain", virtax alone, from the same order.txt or from that of the series that --plain names. Every
number and every line of a console comes from the files. When a file or a field is missing, when two files disagree, or when
a round did not end as the picture tells it, it says so, ends with 1 and writes nothing.
--to writes into another folder and leaves the two pages alone. --no-png leaves out the pictures for posts, which need
Chrome, Chromium or Edge on this computer ($BROWSER names another one).
"""
import argparse
import base64
import functools
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import textwrap
import zlib
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
FONTS = Path(__file__).with_name("fonts")
W, H, EDGE = 1600, 1000, 64
# The four pictures of the front page and of docs/EARLIER-BUILDS.md are drawn a second time for a narrow screen, with what stands side by side one below the other.
NARROW, SIDE = 720, 36

# The colours of the project's page.
INK, FROST, TEAL, CORAL = "#06212B", "#EDF6F3", "#17B5A6", "#FF6B57"
FOG, SERVER, SOFT = "#C8D3D1", "#24444F", "#A9C0C2"
# A silence on the light ground, and the line of a panic there: CORAL is too pale for a line on either of the two.
SILENCE, PANIC = "#D3DEDB", "#D63F2A"
# The charts have two looks, and the reader's own setting takes one: in light and in dark. In the drawing each colour stands by its name.
LOOKS = {"paper": (FROST, INK), "ink": (INK, FROST), "axis": (SERVER, SOFT), "grid": (FOG, SERVER), "silence": (SILENCE, "#15363F"), "panic": (PANIC, CORAL)}
DARK = "(prefers-color-scheme:dark)"
FACES = {
    "Anybody": ("anybody-latin-wdth-normal.woff2", "font-weight:100 900;font-stretch:50% 150%"),
    "Instrument Sans": ("instrument-sans-latin-wght-normal.woff2", "font-weight:400 700"),
    "Martian Mono": ("martian-mono-latin-wght-normal.woff2", "font-weight:100 800"),
}
# The axes of the chart. A longer round gets one step more, and the picture says where they end.
MOST_ANSWERS, STEP_ANSWERS = 1600, 400
MOST_S, STEP_S = 16, 2

# The picture of all silences: the crashes of virtual servers in the tables of docs/EARLIER-BUILDS.md, ours and those of virtax alone.
# Each folder and archive holds the raw files of its crashes, with rounds.jsonl of both judges.
COUNTED = [
    ("one virtual server crashes", ["vx/h-*"], ["witness-checks"]),
    ("three virtual servers crash at once", ["cluster-ours/*.tar.xz", "three-59704e324/all/*.tar.xz"], ["cluster-plain-old/*.tar.xz"]),
    ("one virtual server of three crashes", ["one-of-three/ours/*.tar.xz", "three-59704e324/one/*.tar.xz"], ["one-of-three/plain/*.tar.xz"]),
]
# The crashes of the same real server with a build before that of the series: ours, and those of virtax alone beside them.
EARLIER = [("rented-1", "rented-controls-1")]
LONG_S = 16
# Two sessions of psql, ours/ and plain/, each with psql.cast and console.cast, and about.json with the build.
PAIR = "results/psql-pair"
# Judged crashes with a build of ours that are not in that picture, because ./try wrote them down in another form. One was lost.
ELSEWHERE = ("ours-public-carried-on", "ours-public-lost",
             # How long those that carried on were asked: shorter than the lost one answered, in all but one.
             "ours-public-asked-shorter", "ours-public-last-answer-shortest", "ours-public-asked-shorter-longest")

# The console: what is shown, in this order. Each has to stand there once. The rest is counted and left out.
COLUMNS, WIDE = 94, 0.7  # Characters in a line, and the width of one of Martian Mono, in parts of its size.
SHOWN = [
    ("The server's Linux panics", [
        r"\[ *[\d.]+\] sysrq: Trigger a crash",
        r"\[ *[\d.]+\] Kernel panic - not syncing: .*"]),
    ("A second Linux starts in its place", [
        r"\[ *0\.000000\] Linux version \S+",
        r"raise-first: all \d+ processors of the dead Linux stopped, .*",
        r"raise-first: virtax's module found \d+ regions and \d+ layers of the dead Linux again"]),
    ("It brings the machine back. The times count from the crash", [
        r"raise-next: +\d+ ms the server's own drives are there",
        r"raise-next: +\d+ ms the storage server is started",
        r"raise-next: +\d+ ms the network is there",
        r"raise-next: +\d+ ms machine {machine} goes on",
        r"raise-first: it went on in a second Linux with .*",
        r"raise-first: the server's own system starts beside the machines"]),
]

# What the drawing of a comeback says, and the code that does it. A name that is gone from its file ends the program.
STEPS = {
    "before": [("raise/arm/src/load.rs", "pub fn load("), ("virtax/worker/kernel/c/keep.c", "struct page *virtax_keep_new(")],
    "panic": [("virtax/worker/kernel/c/crash.c", "void notrace virtax_crash_save("), ("virtax/worker/kernel/c/still.c", "void notrace virtax_stand("),
              ("virtax/worker/kernel/c/crash.c", "void notrace virtax_crash_all(")],
    "after": [("raise/first/src/devices.rs", "pub fn quiet("), ("raise/next/src/main.rs", "async fn before_machines<"),
              ("raise/next/src/machines.rs", "pub async fn go_on("), ("virtax/worker/bin/src/work/raised.rs", "async fn take_back(")],
}


class Refused(Exception):
    """Why no picture is made."""


def need(true, why):
    if not true:
        raise Refused(why)


def read(path):
    need(path.is_file(), f"{path.as_posix()} is not there")
    return path.read_text(encoding="utf-8")


def rows(path):
    return [json.loads(line) for line in read(path).splitlines()]


def n(number):
    return f"{number:,}"


class Round:
    """One crash of a real server, from its raw files, each number held against what the judges wrote."""
    kind = "ours"

    def __init__(self, series, name=None):
        self.series = series
        # The rounds of this kind, in the order that was fixed before.
        order = [line.split() for line in read(series / "order.txt").splitlines() if line.strip()]
        need(all(len(line) == 3 for line in order), f"{series.name}/order.txt has a line that is not: round, seed, kind")
        same = [line[0] for line in order if line[2] == self.kind]
        need(same, f"{series.name}/order.txt names no round of the kind {self.kind}")
        self.name = name or same[0]
        self.seed = next((line[1] for line in order if line[0] == self.name), None)
        need(self.name in same, f"{self.name} is no round of the kind {self.kind} in order.txt")
        self.said = self.judged(self.name)
        raw = series / self.name / f"judged/{self.said['round']}-panic"
        self.asked, self.answers, self.events, self.tcp = (
            rows(raw / f"{file}.jsonl") for file in ("caller", "guest", "events", "tcp"))
        self.meta = json.loads(read(raw / "meta.json"))

        # Both judges, for each crash of the series: did the machine go on, and how long was the silence?
        self.again = read(series / "again.txt")
        found = {}
        for row in re.findall(r"^(\S+) +(PASS|FAIL\S*|INVALID|INCOMPLETE) +(\S+) +(yes|no) +\S+ +\S+ +(\S+)", self.again, re.M):
            found[row[0]] = int(row[4]) if row[1:4] == ("PASS", "PASS", "yes") else None
        need(sorted(found) == sorted(line[0] for line in order), "again.txt and order.txt name other rounds")
        self.crashes = {name: found[name] for name in same}
        self.went = sum(ms is not None for ms in self.crashes.values())

        counts = [answer["count"] for answer in self.answers]
        need(counts and counts == list(range(1, len(counts) + 1)), f"{self.name}: the answers are not numbered from 1 on without a gap")
        need(len(counts) == self.said["confirmed"], f"{self.name}: {len(counts)} answers, and the judges counted {self.said['confirmed']}")
        self.gaps = [after["t_ms"] - before["t_ms"] for before, after in zip(self.answers, self.answers[1:])]
        need(min(self.gaps) >= 0, f"{self.name}: an answer came before the one ahead of it")
        panic = self.event("panic")["data"]
        self.panic, self.planted = panic["seen_ms"], (panic["planted"], re.sub(r"^\[ *[\d.]+\] ", "", panic["line"]))
        self.life = {(answer["boot"], answer["pid"]) for answer in self.answers}
        need(len(self.life) == 1, f"{self.name}: two starts of the machine answered on one connection")

        made = self.meta["provenance"]
        need(self.meta["rig"] == "metal", f"{self.name} is no round of a real server")
        self.cpu = re.sub(r" \d+-Core Processor$", "", made["cpu"])
        day = date.fromisoformat(made["date_utc"][:10])
        self.day = f"{day.day} {day:%B %Y}"
        # Who speaks next: a machine that speaks of itself was asked to wait before it does.
        self.waits = {"guest": True, "caller": False}[self.meta["trial"]["first"]]
        self.check()

    def judged(self, name):
        said = [row for row in rows(self.series / name / "judged/rounds.jsonl") if row["case"] == "panic"]
        need(len(said) == 1, f"{name}: {len(said)} crashes in rounds.jsonl")
        return said[0]

    def event(self, step):
        found = [event for event in self.events if event["step"] == step]
        need(len(found) == 1, f"{self.name}: events.jsonl has {len(found)} times: {step}")
        return found[0]

    def ends(self, tcp):
        return {(row["from_caller"]["socket"], row["from_caller"]["ends"], row["from_caller"]["state"]) for row in tcp}

    def check(self):
        """The machine went on, on one connection."""
        silence = self.crashes[self.name]
        need(silence is not None and self.said["verdict"] == "PASS", f"{self.name}: the judges do not say that the machine went on")
        need([question["count"] for question in self.asked] == [answer["count"] for answer in self.answers],
             f"{self.name}: not each question has its answer")
        facts = [json.loads(line[5:]) for line in self.again.splitlines() if line.startswith("FACT ")]
        facts = [fact["id"] for fact in facts if fact["id"].endswith(f"-silence-{self.name}") and fact["value"] == silence]
        need(len(facts) == 1, f"again.txt has no fact for the silence of {self.name}")
        self.fact = facts[0]
        # The silence is counted here once more.
        self.gap = max(self.gaps)
        self.at = self.gaps.index(self.gap)
        need(self.gap == silence == self.said["silence_ms"],
             f"{self.name}: the longest gap is {self.gap} ms, again.txt says {silence} and rounds.jsonl {self.said['silence_ms']}")
        need(self.panic < self.answers[self.at + 1]["t_ms"], f"{self.name}: the longest gap was over before the panic")
        need(len(self.ends(self.tcp)) == 1 and len(self.tcp) == len(self.answers), f"{self.name}: the caller had more than one connection")
        need(self.meta["before"] == self.meta["after"], f"{self.name}: virtax has another record of the machine")
        self.machine = self.meta["before"]["id"]
        self.console = read(self.series / self.name / "console.txt").splitlines()
        version = re.match(r"vx (\d[\d.]*)\+ayw\.([0-9a-f]{12}), built from ([0-9a-f]{40})", self.meta["virtax"])
        need(version and version[3] == self.meta["provenance"]["build"] and version[3].startswith(version[2]),
             f"{self.name}: which build it was is not clear")
        self.virtax, self.build = version[1], version[2]

    def rest(self):
        """The silence of each other round of this kind, or None after which the machine did not go on."""
        return {name: ms for name, ms in self.crashes.items() if name != self.name}

    def where(self):
        return f"results/{self.series.name}/{self.name}"

    def raw(self):
        return f"{self.where()}/judged/{self.said['round']}-panic"

    def source(self):
        return f"{self.day}. A real server with an {self.cpu}, virtax v{self.virtax} with As You Were, build {self.build}."


class Plain(Round):
    """One crash with virtax alone, after which the machine started again."""
    kind = "plain"

    def check(self):
        reasons = set(self.said["reasons"])
        need(self.crashes[self.name] is None and self.said["verdict"] == "FAIL" and {"guest_restarted", "connection_reset"} <= reasons,
             f"{self.name}: with virtax alone it did not end with a machine that started again and a connection that was reset, "
             f"so the contrast has to be told anew ({self.said['verdict']}: {', '.join(sorted(reasons))})")
        # The silence: from the last answer until the caller stopped to wait, because a new connection had met another start.
        need(self.meta["trial"]["expected"] == "FAIL", f"{self.name}: the plan of the round did not expect this")
        stopped, new = self.event("traffic_stopped"), self.event("new_connection")
        self.gap = stopped["t_ms"] - self.answers[-1]["t_ms"]
        need(self.gap == self.said["silence_ms"] == self.event("stream")["data"]["waited_ms"],
             f"{self.name}: the caller waited {self.gap} ms, and rounds.jsonl says {self.said['silence_ms']}")
        need(max(self.gaps) < self.gap and self.panic < stopped["t_ms"], f"{self.name}: the silence is not after the panic")
        need(stopped["data"]["reason"] == "new_start" and new["data"]["boot"] not in {boot for boot, _ in self.life},
             f"{self.name}: the new connection met no other start of the machine")
        # The old connection was open as long as the caller waited, and then it was not.
        *open_, last = self.tcp
        need(len(self.ends(open_)) == 1 and open_[-1]["t_ms"] >= stopped["t_ms"], f"{self.name}: the caller had more than one connection")
        (socket, _, state), = self.ends(open_)
        need(last["from_caller"]["socket"] == socket and last["from_caller"]["state"] != state, f"{self.name}: the old connection did not end")
        self.empty = self.event("inspection")["data"]["devices"]["kept"][0] == 0
        version = re.match(r"vx (\d[\d.]*), built from [0-9a-f]{40}", self.meta["virtax"])
        need(version and self.meta["provenance"]["build"] is None, f"{self.name}: this is not virtax alone")
        self.virtax = version[1]

    def rest(self):
        return {name: self.judged(name)["silence_ms"] for name in self.crashes if name != self.name}


def text(x, y, words, look, fill=None, **more):
    # As a style: the colour that all text has is one too, and would win over an attribute.
    more = (f' style="fill:{fill}"' if fill else "") + "".join(f' {key.replace("_", "-")}="{value}"' for key, value in more.items())
    return f'<text x="{x:g}" y="{y:g}" class="{look}"{more}>{escape(words)}</text>'


def box(x, y, width, height, fill, **more):
    more = "".join(f' {key.replace("_", "-")}="{value}"' for key, value in more.items())
    return f'<rect x="{x:g}" y="{y:g}" width="{width:g}" height="{height:g}" fill="{fill}"{more}/>'


def lines(x, y, step, words, look, wide):
    """A sentence in lines of at most `wide` signs, and where the next one would stand."""
    broken = textwrap.wrap(words, wide)
    return [text(x, y + i * step, line, look) for i, line in enumerate(broken)], y + len(broken) * step


def looks():
    light, dark = ("".join(f"--{name}:{both[i]};" for name, both in LOOKS.items()) for i in (0, 1))
    return f":root{{{light}}}\n@media {DARK}{{:root{{{dark}}}}}\n"


def chart_svg(title, alt, parts, size=(W, H)):
    """A chart in both looks."""
    return svg("var(--paper)", "var(--ink)", title, alt, parts, ("Anybody", "Instrument Sans"), size, looks(), "var(--paper)")


def svg(ground, ink, title, alt, parts, faces=tuple(FACES), size=(W, H), colours="", halo=FROST):
    """The whole picture, with its letters in it: a page of GitHub loads nothing for a picture."""
    wide, high = size
    style = "".join(
        f'@font-face{{font-family:"{name}";{FACES[name][1]};src:url(data:font/woff2;base64,'
        f'{base64.b64encode((FONTS / FACES[name][0]).read_bytes()).decode()}) format("woff2")}}\n' for name in faces)
    style += colours + (
        f'text{{fill:{ink};font-family:"Instrument Sans",system-ui,sans-serif;font-variant-numeric:tabular-nums}}\n'
        '.head{font:800 80px "Anybody","Arial Narrow",sans-serif;font-stretch:72%}\n'
        '.name{font:800 44px "Anybody","Arial Narrow",sans-serif;font-stretch:72%}\n'
        f'{".less{font-size:74px}" * (wide == NARROW)}'
        '.lead{font-size:31px;font-weight:500}.big{font-size:38px;font-weight:700}.note{font-size:28px;font-weight:600}\n'
        f'.halo{{paint-order:stroke;stroke:{halo};stroke-width:10px;stroke-linejoin:round}}\n'
        '.tick{font-size:26px;font-weight:600}.small{font-size:24px;font-weight:500}\n'
        '.mono{font:400 22px "Martian Mono",ui-monospace,monospace;white-space:pre}\n')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {wide:g} {high:g}" width="{wide:g}" height="{high:g}" role="img" aria-labelledby="title alt">\n'
            f'<!-- Made by tests/pictures/draw.py. The letters are under the SIL Open Font License 1.1: tests/pictures/fonts/ -->\n'
            f'<title id="title">{escape(title)}</title>\n<desc id="alt">{escape(alt)}</desc>\n<style>\n{style}</style>\n'
            f'{box(0, 0, wide, high, ground)}\n' + "\n".join(parts) + "\n</svg>\n")


RAW = ("rounds.jsonl", "caller.jsonl", "guest.jsonl", "events.jsonl", "tcp.jsonl", "meta.json")


@functools.lru_cache(maxsize=None)
def unpacked(path, _changed):
    with tarfile.open(path) as archive:
        return {m.name: archive.extractfile(m).read().decode() for m in archive if m.isfile() and m.name.rsplit("/", 1)[-1] in RAW}


def raw_files(path):
    """The raw files in a folder or an archive, by their names."""
    if path.is_file():
        return unpacked(path, path.stat().st_mtime_ns)
    return {file.relative_to(path).as_posix(): read(file) for file in sorted(path.rglob("*")) if file.name in RAW}


class Silence:
    """The open connection of one machine during a crash: how long nothing came, and whether it went on."""

    def __init__(self, where, said, files, folder):
        def of(name):
            need(folder + name in files, f"{where}: {folder}{name} is not there")
            return files[folder + name]

        where = f"{where}, {folder}"
        asked, answers, events, tcp = ([json.loads(line) for line in of(f"{name}.jsonl").splitlines()] for name in ("caller", "guest", "events", "tcp"))
        meta = json.loads(of("meta.json"))
        need([answer["count"] for answer in answers] == list(range(1, len(answers) + 1)) and len({answer["boot"] for answer in answers}) == 1,
             f"{where}: the answers are not those of one start, numbered without a gap")
        need(len({row["from_caller"]["socket"] for row in tcp}) == 1, f"{where}: the caller had more than one connection")
        open_ = len(asked) - len(answers)
        reasons = set(said["reasons"])
        self.lived = said["verdict"] == "PASS"
        if self.lived:
            need(open_ == 0 and reasons == {"crash_survived"}, f"{where}: the judges say PASS, and the raw files do not")
        else:
            need(open_ == 1 and said["verdict"] == "FAIL" and {"guest_restarted", "connection_reset"} <= reasons,
                 f"{where}: it ended in another way than the picture tells: {', '.join(sorted(reasons))}")
        # As the judges count it: around the request that waited longest. One without an answer waited until the caller gave up.
        times = [answer["t_ms"] for answer in answers]
        if not self.lived:
            stopped = [event["t_ms"] for event in events if event["step"] == "traffic_stopped"]
            need(len(stopped) == 1, f"{where}: events.jsonl does not say when the caller gave up")
            times += stopped
        self.ms = max((times[i] - asked[i]["t_ms"], times[i] - times[i - 1]) for i in range(1, len(asked)))[1]
        need(self.ms == said["silence_ms"], f"{where}: {self.ms} ms without an answer, and rounds.jsonl says {said['silence_ms']}")
        version = re.match(r"vx ([\d.]+)(?:\+ayw\.([0-9a-f]{12}))?, built from ", meta["virtax"])
        need(version, f"{where}: which build it was is not clear")
        self.virtax, self.build, self.cpu = version[1], version[2], meta["provenance"]["cpu"]


def silences(path):
    """Each crash in a folder or an archive."""
    files = raw_files(path)
    where = f"results/{path.parent.name}/{path.name}"
    found = []
    for name in sorted(files):
        if name.rsplit("/", 1)[-1] == "rounds.jsonl":
            for said in map(json.loads, files[name].splitlines()):
                if said["case"] == "panic":
                    found.append(Silence(where, said, files, f"{name[:-len('rounds.jsonl')]}{said['round']}-panic/"))
    need(found, f"{where} holds no crash")
    return found


def upto(least, step, needed):
    while least < needed:
        least += step
    return least


def at(value):
    return f"{value:.2f}".rstrip("0").rstrip(".")


class Chart:
    """Answers counted over time, on axes that begin at 0."""

    def __init__(self, left, right, top, bottom, high, long):
        self.left, self.right, self.top, self.bottom, self.high, self.long = left, right, top, bottom, high, long

    def x(self, ms):
        return self.left + ms / (self.long * 1000) * (self.right - self.left)

    def y(self, count):
        return self.bottom - count / self.high * (self.bottom - self.top)

    def axes(self, seconds):
        parts = []
        for count in range(0, self.high + 1, STEP_ANSWERS):
            parts.append(f'<path d="M{self.left} {at(self.y(count))}H{self.right}" stroke="var(--{"axis" if count == 0 else "grid"})" stroke-width="2"/>')
            parts.append(text(self.left - 18, self.y(count) + 9, n(count), "tick", text_anchor="end"))
        for second in range(0, self.long + 1, seconds):
            words = f"{second} s" if second == self.long else str(second)
            parts.append(text(self.x(second * 1000), self.bottom + 40, words, "tick", text_anchor="end" if second == self.long else "middle"))
        return parts

    def silence(self, begin, end):
        return box(self.x(begin), self.top, self.x(end) - self.x(begin), self.bottom - self.top, "var(--silence)")

    def panic(self, ms):
        return f'<path d="M{at(self.x(ms))} {self.top}V{self.bottom}" stroke="var(--panic)" stroke-width="5" stroke-dasharray="14 9"/>'

    def line(self, answers, lift=None):
        """Each count holds until the next answer. Over the silence, ahead of the answer `lift`, there is no line."""
        line, now = "", None
        for answer in answers:
            here = at(self.x(answer["t_ms"])), at(self.y(answer["count"]))
            line += f"M{here[0]} {here[1]}" if now is None or answer is lift else f"H{here[0]}V{here[1]}"
            now = answer
        return f'<path d="{line}" fill="none" stroke="var(--ink)" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"/>'

    def dot(self, answer):
        return f'<circle cx="{at(self.x(answer["t_ms"]))}" cy="{at(self.y(answer["count"]))}" r="10" fill="{TEAL}" stroke="var(--ink)" stroke-width="4"/>'


def contrast_picture(r, p):
    """The crash with virtax alone beside the one with ours, each on its own time, on axes of one size."""
    need((r.cpu, r.virtax, r.planted) == (p.cpu, p.virtax, p.planted), f"{p.where()} and {r.where()} are not the same crash of the same kind of server")
    last, before, after = r.answers[-1], r.answers[r.at], r.answers[r.at + 1]
    high = upto(MOST_ANSWERS, STEP_ANSWERS, max(last["count"], len(p.answers)))
    long = upto(MOST_S, 2 * STEP_S, last["t_ms"] / 1000)
    title = "Same panic. With my build, the machine goes on."
    alt = ("The answers of one machine to a caller on another server. With virtax alone they stop "
           f"at {n(len(p.answers))} when the server's Linux panics, and the connection is reset. With As You Were "
           f"they stop at {n(before['count'])} for {n(r.gap)} ms, go on with {n(after['count'])} and rise to {n(last['count'])}.")

    def half(chart, crash, name):
        """One of the two charts, with what stands above it."""
        rounds, left, right, top, end = len(crash.crashes), chart.left, chart.right, chart.top, p.answers[-1]
        begin, until = (before["t_ms"], after["t_ms"]) if crash is r else (end["t_ms"], long * 1000)
        parts = [text(left, top - 134, name, "name"),
                 text(left, top - 94, f"The machine went on in {crash.went} of {rounds} round{'s' * (rounds > 1)}.", "tick"),
                 chart.silence(begin, until), *chart.axes(2 * STEP_S),
                 text(left - 18, top - 28, "answers", "tick", text_anchor="end"),
                 chart.panic(crash.panic), text(chart.x(crash.panic) - 14, top + 36, "panic", "note", text_anchor="end"),
                 chart.line(crash.answers, after if crash is r else None),
                 text(right, top - 22, f"no answer for {n(crash.gap)} ms" if crash is r else f"no answer for {crash.gap / 1000:.0f} s, then a new start", "big",
                      style=f"font-size:{34 if right - left >= 590 else 31}px", text_anchor="end")]
        if crash is r:
            return parts + [
                *(chart.dot(answer) for answer in (before, after, last)),
                text(chart.x(before["t_ms"]) - 30, chart.y(before["count"]) - 16, n(before["count"]), "big halo", text_anchor="end"),
                text(chart.x(after["t_ms"]) + 20, chart.y(after["count"]) + 38, n(after["count"]), "big halo"),
                text(right, chart.y(last["count"]) + 100, n(last["count"]), "big halo", text_anchor="end")]
        middle, height = (chart.x(end["t_ms"]) + right) / 2, (top + chart.bottom) / 2 + 30
        return parts + [
            # The silence is longer than the chart.
            f'<path d="M{right - 34} {height - 24:g}l24 24l-24 24" fill="none" stroke="var(--ink)" stroke-width="7" stroke-linejoin="round" stroke-linecap="round"/>',
            text(middle, top + 92, "The machine started again.", "tick", text_anchor="middle"),
            text(middle, top + 130, "The connection was reset.", "tick", text_anchor="middle"),
            chart.dot(end),
            text(chart.x(end["t_ms"]) - 26, chart.y(end["count"]) - 22, n(end["count"]), "big halo", text_anchor="end")]

    names, wide = (f"virtax v{p.virtax} alone", "with As You Were"), 590
    left, right = (Chart(x, x + wide, 388, 782, high, long) for x in (182, W - EDGE - wide))
    parts = [text(EDGE, 126, title, "head", style="font-size:75px"),
             text(EDGE, 178, "Answers that one machine gave to a caller on another server, over one open connection", "lead"),
             *half(left, p, names[0]), *half(right, r, names[1])]
    server = f"a real server with an {r.cpu}, {'with the same seed and ' if r.seed == p.seed else ''}on the same axes"
    foot = [f"Two crashes of {server}. The left silence goes on past them."]
    lower = "line is lower because the test had that machine wait before every second answer. That is not virtax."
    if p.waits != r.waits:
        foot.append(f"The {'left' if p.waits else 'right'} {lower}")
    foot += [f"Left: {p.where()}, {p.day}. {brief(p)}", f"Right: {r.where()}, {r.day}, build {r.build}. {brief(r)}"]
    parts += [text(EDGE, 872 + i * 32, line, "small") for i, line in enumerate(foot)]

    upper, under = (Chart(156, NARROW - SIDE, top, top + 330, high, long) for top in (466, 1064))
    small = [*(text(SIDE, y, line, "head", style="font-size:62px") for y, line in ((92, "Same panic. With my build,"), (166, "the machine goes on."))),
             text(SIDE, 226, "Answers of one machine to a caller on", "lead"), text(SIDE, 262, "another server, over one open connection", "lead"),
             *half(upper, p, names[0]), *half(under, r, names[1])]
    foot = [f"Two crashes of {server}. The upper silence goes on past them."]
    if p.waits != r.waits:
        foot.append(f"The {'upper' if p.waits else 'lower'} {lower}")
    foot += [f"{p.where()}, and {r.where()} with my build {r.build}. {brief(r)}"]
    y = under.bottom + 96
    for sentence in foot:
        more, y = lines(SIDE, y, 32, sentence, "small", 54)
        small += more
    return chart_svg(title, alt, parts), alt, chart_svg(title, alt, small, (NARROW, y))


def brief(r):
    """The silence in the other rounds of this kind, in few words."""
    rest = r.rest()
    if not rest:
        return "The series has no other of this kind."
    known = {name: ms for name, ms in rest.items() if ms is not None}
    if len(known) < len(rest) or len(rest) > 3:
        more = f", {len(rest) - len(known)} without a comeback" if len(known) < len(rest) else ""
        return f"No answer in the other {len(rest)}: " + (f"{n(min(known.values()))} to {n(max(known.values()))} ms" if known else "for good") + f"{more}."
    return f"No answer in the other{f' {len(rest)}' if len(rest) > 1 else ''} for {' and '.join(', '.join(map(n, rest.values())).rsplit(', ', 1))} ms."


def crashes_elsewhere(root):
    """The facts on the judged crashes that the picture of all silences leaves out."""
    facts = json.loads(read(root / "results/facts.json"))
    need(set(ELSEWHERE) <= set(facts), "results/facts.json does not say how the crashes on public computers ended")
    carried, lost, *asked = (facts[name] for name in ELSEWHERE)
    need(carried["commit"] == lost["commit"], "the crashes on public computers are not of one build")
    need(carried["n"] == lost["n"] == carried["value"] + lost["value"], "some crashes on public computers neither carried on nor were lost")
    return carried, lost, *asked


def silence_groups(r, p, root):
    """The connections of the counted crashes, by the kind of crash: its words, those with virtax alone, and ours."""
    real = [[r.series / name for name in r.crashes], [p.series / name for name in p.crashes]]
    for places in EARLIER:
        need(not {r.series.name, p.series.name} & set(places), f"the crashes of {' and '.join(places)} would be drawn twice")
        for side, kind, place in zip(real, (Round, Plain), places):
            before = kind(root / "results" / place)
            need(before.cpu == r.cpu, f"results/{place} is of another server than {r.where()}")
            side += [before.series / name for name in before.crashes]
    groups = [("a real server crashes", *real)]
    for words, *both in COUNTED:
        found = [[(place, sorted((root / "results").glob(place))) for place in places] for places in both]
        for place, paths in sum(found, []):
            need(paths, f"results/{place} is not there")
        groups.append((words, *([path for _, paths in side for path in paths] for side in found)))
    groups = [(words, *(sorted((one for path in paths for one in silences(path)), key=lambda one: one.ms) for paths in (alone, ours)))
              for words, ours, alone in groups]
    alone, ours = ([one for group in groups for one in group[side]] for side in (1, 2))
    need(all(one.lived and one.build for one in ours) and not any(one.lived or one.build for one in alone),
         "a machine of ours did not go on, or one of virtax alone did: the picture has to be told anew")
    return groups


def silences_picture(r, groups, root):
    """Each connection of the counted crashes as one line, as long as its silence, with its ending."""
    alone, ours = ([one for group in groups for one in group[side]] for side in (1, 2))
    need({one.virtax for one in alone + ours} == {r.virtax} and all(one.cpu.startswith("AMD ") for one in alone + ours),
         "the crashes are not all with one release of virtax and on processors by AMD")
    builds = [sorted({one.build for one in side}) for side in (groups[0][2], [one for group in groups[1:] for one in group[2]])]
    need([len(names) for names in builds] == [1 + len(EARLIER), 2],
         "the crashes are not from one build of ours for each series on the real server, and from two on virtual ones")
    real, virtual = (", ".join(names) for names in builds)

    carried, lost, *_ = crashes_elsewhere(root)

    title = "Each line is one open connection."
    longer = [one.ms for one in alone + ours if one.ms > LONG_S * 1000]
    need(not any(one.ms > LONG_S * 1000 for one in ours + [one for group in groups[1:] for one in group[1]]),
         "a line of ours or of a virtual server is longer than the axis")
    within = [one.ms for one in alone if one.ms not in longer]
    alt = ("How long nothing came over each open connection "
           f"when its server's Linux panicked. With virtax alone {n(len(alone))} lines, {n(len(within))} of {n(min(within))} to {n(max(within))} ms"
           + (f" and {len(longer)} of {n(min(longer))} to {n(max(longer))} ms" if len(longer) > 1 else f" and one of {n(longer[0])} ms" if longer else "") + ", each lost. With As You Were "
           f"{n(len(ours))} lines of {n(min(one.ms for one in ours))} to {n(max(one.ms for one in ours))} ms, and each went on.")
    label, gap = 34, 12

    def ending(x, y, lived, size):
        if lived:
            return f'<circle cx="{at(x)}" cy="{at(y)}" r="{at(size)}" fill="{TEAL}" stroke="var(--ink)" stroke-width="{at(size / 3)}"/>'
        return f'<path d="M{at(x - size)} {at(y - size)}l{at(2 * size)} {at(2 * size)}m0 {at(-2 * size)}l{at(-2 * size)} {at(2 * size)}" stroke="var(--panic)" stroke-width="{at(size * 0.6)}"/>'

    def half(side, left, right, top, bottom, step, rooms):
        """One of the two charts, with what stands above it. Each group has as many lines of room as `rooms` says."""
        name, whose, what = ((f"virtax v{r.virtax} alone", alone, "lost"), ("with As You Were", ours, "went on"))[side - 1]

        def x(ms):
            return left + ms / (LONG_S * 1000) * (right - left)

        parts = [text(left, top - 78, name, "name"), ending(left + 10, top - 43, side == 2, 9),
                 text(left + 32, top - 34, f"{what}: {n(len(whose))} of the {n(len(whose))} drawn here", "tick")]
        for second in range(0, LONG_S + 1, 4):
            parts.append(f'<path d="M{at(x(second * 1000))} {at(top)}V{at(bottom)}" stroke="var(--{"axis" if second == 0 else "grid"})" stroke-width="2"/>')
            parts.append(text(x(second * 1000), bottom + 34, f"{second} s" if second == LONG_S else str(second), "tick",
                              text_anchor="end" if second == LONG_S else "middle" if second else "start"))
        y = top
        # Many lines lie close together, and each one has to stay a line.
        thick, dot = min(3, 0.45 * step), min(4.5, 0.8 * step)
        for (words, *sides), room in zip(groups, rooms, strict=True):
            parts.append(text(left + 14, y + 25, words, "small halo"))
            past = [one.ms for one in sides[side - 1] if one.ms > LONG_S * 1000]
            for i, one in enumerate(sides[side - 1]):
                here = y + label + (i + 0.5) * step
                if one.ms <= LONG_S * 1000:
                    parts += [f'<path d="M{left} {at(here)}H{at(x(one.ms))}" stroke="var(--ink)" stroke-width="{at(thick)}"/>', ending(x(one.ms), here, one.lived, dot)]
                else:
                    parts.append(f'<path d="M{left} {at(here)}H{right - 14}" stroke="var(--ink)" stroke-width="{at(thick)}"/>')
            if past:
                # They stand last in their group. One arrow for all of them, and below it when they were lost.
                here, high = y + label + (len(sides[side - 1]) - len(past) / 2) * step, max(9, len(past) * step / 2 + 3)
                parts += [f'<path d="M{right - 16} {at(here - high)}l14 {at(high)}l-14 {at(high)}" fill="none" stroke="var(--ink)" stroke-width="4"/>',
                          text(right, here + high + 25, f"lost after {past[0] / 1000:.0f}{f' to {past[-1] / 1000:.0f}' if len(past) > 1 else ''} s", "note halo", text_anchor="end")]
            y += label + room * step + gap
        if side == 2:
            parts += [text(right, top + 238, f"{n(min(one.ms for one in ours))} to {n(max(one.ms for one in ours))} ms", "big halo", text_anchor="end"),
                      text(right, top + 276, "and then the next answer", "tick halo", text_anchor="end"),
                      text(right, top + 310, "on the same connection", "tick halo", text_anchor="end")]
        return parts

    ends = "With virtax alone a line ends when the caller's connection broke, or when a new one met a machine that had started again."
    builds = f"Ordered panics, AMD processors. My builds: {real} (real server), {virtual} (virtual)."
    more = (f"Not drawn: {n(carried['n'])} judged crashes of my build {carried['commit'][:12]} on public computers. {n(carried['value'])} carried on, "
            f"{n(lost['value'])} {'was' if lost['value'] == 1 else 'were'} lost.")
    top, bottom, wide = 322, 840, 700
    rooms = [max(len(one), len(other)) for _, one, other in groups]
    step = (bottom - top - len(groups) * label - (len(groups) - 1) * gap) / sum(rooms)
    parts = [text(EDGE, 126, title, "head"),
             text(EDGE, 178, "How long nothing came over it when the server's Linux panicked, and how that ended", "lead"),
             *half(1, EDGE, EDGE + wide, top, bottom, step, rooms), *half(2, W - EDGE - wide, W - EDGE, top, bottom, step, rooms),
             *(text(EDGE, 912 + i * 32, line, "small") for i, line in enumerate((ends, builds, more)))]

    small, y, step = [text(SIDE, 92, "Each line is one", "head less"), text(SIDE, 172, "open connection.", "head less"),
                      text(SIDE, 226, "How long nothing came over it when the", "lead"),
                      text(SIDE, 262, "server's Linux panicked, and how that ended", "lead")], 410, 7
    for side in (1, 2):
        # The lines that are longer than the axis have their words below them.
        rooms = [max(4, len(group[side]) + 3 * any(one.ms > LONG_S * 1000 for one in group[side])) for group in groups]
        under = y + len(groups) * label + (len(groups) - 1) * gap + sum(rooms) * step
        small += half(side, SIDE, NARROW - SIDE, y, under, step, rooms)
        y = under + 192
    y -= 114
    for sentence in (ends, builds, more):
        broken, y = lines(SIDE, y, 32, sentence, "small", 54)
        small += broken
    return chart_svg(title, alt, parts), alt, chart_svg(title, alt, small, (NARROW, y))


def answers_picture(r):
    last, before, after = r.answers[-1], r.answers[r.at], r.answers[r.at + 1]
    high = upto(MOST_ANSWERS, STEP_ANSWERS, last["count"])
    long = upto(MOST_S, STEP_S, last["t_ms"] / 1000)
    top = 282
    chart = Chart(190, W - EDGE, top, 806, high, long)
    x, y = chart.x, chart.y
    title = "The server crashed. The connection went on."
    # The machine can answer until the crashing processor has stopped the others, and that writes the panic's lines first.
    rises = (f"The server's Linux panics, the count still rises to {n(before['count'])}" if before["t_ms"] > r.panic else
             f"The count rises to {n(before['count'])}, the server's Linux panics")
    alt = (f"A chart of the answers that one machine gave to a caller on another server, counted over one open connection. "
           f"{rises}, no answer comes for {n(r.gap)} ms, "
           f"and the count goes on with {n(after['count'])} and rises to {n(last['count'])}.")
    parts = [
        text(EDGE, 126, title, "head"),
        text(EDGE, 178, "Answers that one machine gave to a caller on another server, over one open connection", "lead"),
        chart.silence(before["t_ms"], after["t_ms"]),
        *chart.axes(STEP_S),
        text(EDGE, top - 26, "answers", "tick"),
        chart.panic(r.panic),
        text(x(r.panic) - 20, top + 42, "the server's Linux panics", "note", text_anchor="end"),
        text((x(before["t_ms"]) + x(after["t_ms"])) / 2, top - 22, f"no answer for {n(r.gap)} ms", "big", text_anchor="middle"),
        chart.line(r.answers, after),
        *(chart.dot(answer) for answer in (before, after, last)),
        text(x(before["t_ms"]) - 34, y(before["count"]) - 16, n(before["count"]), "big halo", text_anchor="end"),
        text(x(after["t_ms"]) + 22, y(after["count"]) + 38, n(after["count"]), "big halo"),
        text(chart.right, y(last["count"]) + 74, n(last["count"]), "big halo", text_anchor="end"),
        text(EDGE, 896, f"The whole round, each answer drawn. The axes go from 0 to {n(high)} answers and from 0 to {long} seconds.", "small"),
        text(EDGE, 930, r.source(), "small"),
        text(EDGE, 964, f"This is {r.where()}. {others(r)}", "small"),
    ]
    return chart_svg(title, alt, parts), alt


def others(r):
    """The other crashes of the series, so that this one is not taken for all of them."""
    rest = r.rest()
    if not rest:
        return "The series has no other."
    each = ", ".join(f"{name}: {n(ms)} ms" if ms is not None else f"{name}: the machine did not go on" for name, ms in rest.items())
    if len(each) <= 60:
        return f"The silence in the others of the series: {each}."
    # Too many for one line.
    went = [ms for ms in rest.values() if ms is not None]
    lost = f"After {len(rest) - len(went)} of the other {len(rest)} the machine did not go on. " if len(went) < len(rest) else ""
    return lost + (f"The silence in the other {len(went)}: {n(min(went))} to {n(max(went))} ms." if went else "")


def console_lines(r):
    """The lines that are shown, in three parts, with a count of what was left out between them."""
    groups, at, now = [], 0, 0
    for title, patterns in SHOWN:
        part = []
        for pattern in patterns:
            pattern = pattern.replace("{machine}", re.escape(r.machine))
            hits = [(i, m[0]) for i, line in enumerate(r.console) if (m := re.search(pattern, line))]
            need(len(hits) == 1, f"{r.name}: console.txt has {len(hits)} lines like: {pattern}")
            now, words = hits[0]
            need(now >= at, f"{r.name}: console.txt has them in another order: {pattern}")
            if now > at:
                part.append((None, now - at))
            whole = r.console[now].endswith(words)
            if len(words) > COLUMNS or not whole:
                words = words if len(words) <= COLUMNS - 6 else words[:COLUMNS - 5].rsplit(" ", 1)[0]
                words += " [...]"
            part.append((words, 0))
            at = now + 1
        groups.append((title, part))
    if len(r.console) > at:
        groups[-1][1].append((None, len(r.console) - at))
    # What was left out ahead of a part belongs to the end of the one before it.
    for (_, one), (_, two) in zip(groups, groups[1:]):
        if two[0][0] is None:
            one.append(two.pop(0))
    return groups


def console_picture(r):
    title = "The server's console, around the crash"
    alt = ("Lines from the serial console of a real server, set as light text on a dark ground, in three parts. The server's Linux "
           "says \"Kernel panic\". A second Linux starts and says that all processors of the dead one stopped. It brings back the "
           "drives, the storage server and the network, and then: the machine goes on.")
    parts = [text(EDGE, 122, title, "head"),
             text(EDGE, 170, f"Word for word from {r.where()}/console.txt. What was cut is marked.", "lead", fill=SOFT)]
    said, y = console_lines(r), 196
    # The lines stand a little closer when there are more of them, but not so close that they touch.
    size, step = 22 * WIDE, min(31, (940 - y - 56 * len(said)) // sum(len(lines) for _, lines in said))
    for title_of_part, lines in said:
        y += 14
        height = 42 + step * len(lines)
        parts.append(box(EDGE, y, 6, height, CORAL if "panics" in title_of_part else TEAL))
        parts.append(text(EDGE + 26, y + 26, title_of_part, "note"))
        y += 42
        for words, cut in lines:
            if words is None:
                parts.append(text(EDGE + 26, y + 23, f"... {n(cut)} line{'s' * (cut != 1)} left out", "mono", fill=SOFT))
            else:
                look = CORAL if "Kernel panic" in words else TEAL if r.machine in words else None
                long = len(words) * size
                if look:
                    parts.append(box(EDGE + 18, y, long + 16, step - 1, look))
                # The length is written down, so that the columns stand also where these letters are not loaded.
                parts.append(text(EDGE + 26, y + 23, words, "mono", fill=INK if look else FROST, textLength=f"{long:.1f}"))
            y += step
    parts.append(text(EDGE, 976, r.source(), "small", fill=SOFT))
    need(step >= 28 and y <= 940, "the lines of the console do not fit into the picture")
    return svg(INK, FROST, title, alt, parts), alt


def told(path):
    """What a recorded terminal was told (asciicast v2), without its colours, and the second of each sign."""
    need(path.is_file(), f"{path.as_posix()} is not there")
    head, *events = map(json.loads, path.read_text(encoding="ascii").splitlines())
    signs = [(sign, at) for at, kind, words in events if kind == "o" for sign in words]
    whole = "".join(sign for sign, _ in signs)
    left_out = {i for hit in re.finditer(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|[\r\x07]", whole) for i in range(*hit.span())}
    signs = [one for i, one in enumerate(signs) if i not in left_out]
    return head["start_utc"], "".join(sign for sign, _ in signs), [at for _, at in signs]


class Session:
    """One session of psql, recorded while the Linux of its machine's server panicked, with that server's console on the same clock.
    A moment is counted from the last sign of "Kernel panic - not syncing" on the console, and an answer from its first sign."""

    ROW = re.compile(r" (\S[^|]*\S) +\| +(\d+) \| +(\d+)")

    def __init__(self, path):
        self.path = path
        (start, said, when), (other, console, seen) = told(path / "psql.cast"), told(path / "console.cast")
        need(start == other, f"{path.name}: the terminal and the console have two clocks")
        need(not re.search(r"[^\t\n -~]", said), f"{path.name}: psql.cast has signs that this program does not know how to show")
        panics = [hit.end() - 1 for hit in re.finditer("Kernel panic - not syncing", console)]
        need(len(panics) == 1, f"{path.name}: the console shows {len(panics)} panics")
        panic, self.day, self.lines, at = seen[panics[0]], date.fromisoformat(start[:10]), [], 0
        for line in said.split("\n"):
            self.lines.append((round((when[min(at, len(when) - 1)] - panic) * 1000), line.expandtabs(8).rstrip()))
            at += len(line) + 1
        need(sum("Kernel panic" in line for _, line in self.lines) == 1, f"{path.name}: psql.cast does not show the panic once")
        self.panic = next(i for i, (_, line) in enumerate(self.lines) if "Kernel panic" in line)
        self.rows = [(i, hit.groups()) for i, (_, line) in enumerate(self.lines) if (hit := self.ROW.fullmatch(line))]
        need(self.rows and self.rows[0][0] < self.panic, f"{path.name}: no row was read before the panic")

    def find(self, words):
        """The one line after the panic that begins so: its place and its moment."""
        hits = [(i, ms) for i, (ms, line) in enumerate(self.lines) if i > self.panic and line.startswith(words)]
        need(len(hits) == 1, f"{self.path.name}: {len(hits)} lines after the panic begin with: {words}")
        return hits[0]

    def where(self):
        return f"results/{self.path.parent.name}/{self.path.name}/psql.cast"


def seconds(ms):
    """1127 becomes 1.13. A half goes up."""
    return f"{(ms + 5) // 10 / 100:.2f}"


def commit_picture(folder):
    """The same words typed into psql on two servers that panic: virtax alone above, As You Were below."""
    lost, kept = Session(folder / "plain"), Session(folder / "ours")
    about = json.loads(read(folder / "about.json"))
    gone, _ = lost.find("You are currently not connected to a database.")
    _, broke = lost.find("server closed the connection unexpectedly")
    done, answered = kept.find("COMMIT")
    need(len(lost.rows) == 1 and not any(line == "COMMIT" for _, line in lost.lines), "with virtax alone the transaction was not lost: tell the picture anew")
    need(len(kept.rows) == 2 and kept.rows[1][0] > done and kept.rows[0][1] == kept.rows[1][1], "the row, the transaction or the process is another one after the panic")
    need(lost.rows[0][1][0] == kept.rows[0][1][0], "the two sessions did not write the same row")
    _, number, process = kept.rows[0][1]
    title = "The same panic, the same COMMIT"
    alt = (f"Two sessions of psql in which the same is typed while the Linux of the machine's server panics. With virtax v{about['virtax']} alone "
           f"COMMIT gets no answer: the connection is lost {seconds(broke)} s after the panic, and psql says that it is not connected to a database. "
           f"With As You Were COMMIT is answered {seconds(answered)} s after the panic, and the row is there, with the same transaction, {number}, and the same process, {process}.")
    dead = ("server closed the connection", "You are currently not connected")
    halves = ((lost, f"virtax v{about['virtax']} alone", f"connection lost, {seconds(broke)} s after the panic", CORAL, lost.panic - 1, gone),
              (kept, "with As You Were", f"COMMIT, {seconds(answered)} s after the panic", TEAL, kept.rows[0][0] - 3, kept.rows[1][0]))

    def windows(x, y, letter, step, columns, narrow=False):
        """Both sessions, one above the other, and where the next thing would stand. On a narrow screen a long line goes on in the next row."""
        parts, under = [], 48 * narrow
        for session, name, ends, colour, first, last in halves:
            shown = [(f"... {n(first)} lines before", None, SOFT)]
            for _, line in session.lines[first:last + 1]:
                look = CORAL if "Kernel panic" in line or line.startswith(dead) else TEAL if line == "COMMIT" or Session.ROW.fullmatch(line) and session is kept else None
                indent = " " * (len(line) - len(line.lstrip()) or 4)
                broken = textwrap.wrap(line, columns, subsequent_indent=indent, break_on_hyphens=False, break_long_words=False) if narrow else [line]
                shown += [(piece, look, INK if look else FROST) for piece in broken or [""]]
            need(all(len(line) <= columns for line, *_ in shown), f"{session.path.name}: a line is too long for the picture")
            parts += [box(x, y + 14, 6, 62 + under + step * len(shown), colour), text(x + 26, y + 52, name, "name"),
                      text(x + 26, y + 98, ends, "name", fill=f"{colour};font-size:38px") if narrow else text(W - x, y + 52, ends, "name", fill=colour, text_anchor="end")]
            y += 76 + under
            for line, look, ink in shown:
                long = len(line) * letter * WIDE
                if look:
                    parts.append(box(x + 18, y, long + 16, step - 1, look))
                if line:
                    parts.append(text(x + 26, y + step - 8, line, "mono", fill=f"{ink};font-size:{letter}px", textLength=f"{long:.1f}"))
                y += step
            y += 14
        return parts, y

    both, y = windows(EDGE, 196, 22, 31, COLUMNS)
    foot = [f"Word for word from {lost.where()} and {kept.where()}, {kept.day}, build {about['build'][:12]}.",
            "A program typed. The seconds count from the panic's line on each server's own console."]
    parts = [text(EDGE, 122, title, "head"), text(EDGE, 170, "Typed into psql, connected to Postgres in a machine of virtax. Two virtual servers", "lead", fill=SOFT),
             *both, *(text(EDGE, y + 44 + i * 32, line, "small", fill=SOFT) for i, line in enumerate(foot))]

    both, under = windows(SIDE, 290, 20, 29, 44, narrow=True)
    small = [text(SIDE, 92, "The same panic,", "head less"), text(SIDE, 172, "the same COMMIT", "head less"),
             text(SIDE, 226, "Typed into psql, connected to Postgres in", "lead", fill=SOFT), text(SIDE, 262, "a machine of virtax. Two virtual servers", "lead", fill=SOFT), *both]
    under += 44
    for line in [line for sentence in foot for line in textwrap.wrap(sentence, 52, break_on_hyphens=False)]:
        small.append(text(SIDE, under, line, "small", fill=SOFT))
        under += 32
    return svg(INK, FROST, title, alt, parts, size=(W, y + 104)), alt, svg(INK, FROST, title, alt, small, size=(NARROW, under))


def how_picture(root):
    for places in STEPS.values():
        for file, name in places:
            need(name in read(root / file), f"{file} has no {name} any more: the drawing of a comeback has to change")
    title = "The Linux goes. The memory stays."
    alt = ("A drawing in three parts: before, the panic, after. A caller has one connection to the server through all three, "
           "with a pause at the panic. The server's Linux runs virtax while a second Linux waits, then it panics and "
           "jumps, then the second Linux runs virtax. One band of memory with the machines in it goes through all three.")
    wide, gap = 456, 52
    at = [EDGE + i * (wide + gap) for i in range(3)]
    top, foot = 340, 678
    parts = [text(EDGE, 126, title, "head"),
             text(EDGE, 174, "How the machines of a server outlive a panic of its Linux", "lead")]
    # The connection.
    parts += [
        f'<path d="M{EDGE} 264H{at[1] + 60}M{at[2] - 60} 264H{W - EDGE}" stroke="{INK}" stroke-width="8"/>',
        f'<path d="M{at[1] + 72} 264H{at[2] - 72}" stroke="{INK}" stroke-width="8" stroke-dasharray="4 18"/>',
        text(at[0], 246, "a caller, connected", "note"),
        text(at[1] + wide / 2, 246, "no answer for a while", "note", text_anchor="middle"),
        text(W - EDGE, 246, "the same connection", "note", text_anchor="end"),
    ]
    columns = [
        ("Before", SERVER, FROST, ["The server's Linux runs", "virtax and its machines."], ["A second Linux is loaded", "into memory of its own,", "and waits."]),
        ("The panic", CORAL, INK, ["Each processor writes", "down what it holds of", "a machine."], ["One jumps into the", "second Linux. No restart,", "so the memory stays."]),
        ("After", TEAL, INK, ["The second Linux silences", "the cards and checks", "the server."], ["It brings back network", "and storage. Machines", "go on where they stood."]),
    ]
    for x, (name, fill, ink, *blocks) in zip(at, columns):
        parts.append(box(x, top - 40, wide, foot - top + 40, fill, rx="10"))
        parts.append(text(x + 28, top + 22, name, "name", fill=ink))
        for start, lines in zip((78, 222), blocks):
            parts += [text(x + 28, top + start + i * 38, line, "tick", fill=ink) for i, line in enumerate(lines)]
    for x in (at[1], at[2]):
        parts.append(f'<path d="M{x - gap + 12} {(top + foot) / 2 - 22}l26 22l-26 22" fill="none" stroke="{INK}" stroke-width="8" stroke-linejoin="round" stroke-linecap="round"/>')
    # The memory, with the machines in it, under all three.
    parts += [
        box(EDGE, 700, W - 2 * EDGE, 222, INK, rx="10"),
        text(EDGE + 28, 754, "Memory that both leave alone", "name", fill=FROST),
        text(W - EDGE - 28, 752, "with the state of devices and open disk requests", "note", fill=SOFT, text_anchor="end"),
    ]
    for x, words, runs in zip(at, ("the machines run", "they stand still", "they run on"), (True, False, True)):
        inset = 28
        parts.append(box(x + inset, 790, wide - 2 * inset, 102, TEAL if runs else "none", stroke=TEAL, stroke_width="4", rx="6"))
        parts.append(text(x + wide / 2, 852, words, "big", fill=INK if runs else FROST, text_anchor="middle"))
    foot = "When a check of the server fails, no machine goes on and it restarts as usual. docs/DESIGN.md names the code of each step."
    parts.append(text(EDGE, 966, foot, "small"))

    # On a narrow screen the time goes down. The caller's connection is a line on the left, and the memory a band on the right.
    high, pitch, first = 304, 368, 330
    left, beside, end = SIDE + 32, 366, NARROW - SIDE
    band, floor = left + beside + 10, first + 3 * pitch - 24
    small = [text(SIDE, 92, "The Linux goes.", "head less"), text(SIDE, 172, "The memory stays.", "head less"),
             text(SIDE, 222, "How the machines of a server", "lead"), text(SIDE, 258, "outlive a panic of its Linux", "lead"),
             box(band, first, end - band, floor - first + 60, INK, rx="10"), box(SIDE, floor, end - SIDE, 126, INK, rx="10"),
             text(SIDE + 24, floor + 56, "Memory that both leave alone", "name", fill=f"{FROST};font-size:40px"),
             text(SIDE + 24, floor + 98, "with the state of devices and open disk requests", "note", fill=f"{SOFT};font-size:24px")]
    calls = ("a caller, connected", "no answer for a while", "the same connection")
    for i, ((name, fill, ink, *blocks), said, words) in enumerate(zip(columns, calls, ("the machines run", "they stand still", "they run on"))):
        y, waits = first + i * pitch, i == 1
        small += [f'<path d="M{SIDE + 6} {y - 32 + 14 * waits}V{y + high + 28 - 12 * waits}" stroke="{INK}" stroke-width="8"{waits * ' stroke-dasharray="4 18"'}/>',
                  text(left, y - 12, said, "note"), box(left, y, beside, high, fill, rx="10"), text(left + 22, y + 52, name, "name", fill=ink)]
        for start, block in zip((94, 94 + 34 * len(blocks[0]) + 18), blocks):
            small += [text(left + 22, y + start + n * 34, line, "tick", fill=ink) for n, line in enumerate(block)]
        small += [box(band + 12, y + 12, end - band - 24, high - 24, "none" if waits else TEAL, stroke=TEAL, stroke_width="4", rx="6"),
                  text((band + end) / 2, y + high / 2 + 9, words, "big", fill=f"{FROST if waits else INK};font-size:24px", text_anchor="middle")]
    rows = textwrap.wrap(foot, 56, break_on_hyphens=False)
    small += [text(SIDE, floor + 166 + i * 32, line, "small") for i, line in enumerate(rows)]
    size = NARROW, floor + 166 + 32 * len(rows)
    return svg(FROST, INK, title, alt, parts, ("Anybody", "Instrument Sans")), alt, svg(FROST, INK, title, alt, small, ("Anybody", "Instrument Sans"), size)


def browser():
    named = os.environ.get("BROWSER")
    names = [named] if named else ["google-chrome", "chromium", "chromium-browser", "chrome", "msedge"]
    found = [shutil.which(name) for name in names]
    for folder in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = Path(os.environ.get(folder, "/nowhere"))
        found += [str(p) for p in (base / "Google/Chrome/Application/chrome.exe", base / "Microsoft/Edge/Application/msedge.exe") if p.is_file()]
    found.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    found = [path for path in found if path and Path(path).is_file()]
    need(found, "no Chrome, Chromium or Edge is here for the PNG files: name one in $BROWSER, or leave them out with --no-png")
    return found[0]


def browse(program, *words, **how):
    """Runs the browser without a window, with a profile and a temporary folder of its own. Both lie in the system's folder:
    on Linux Chrome makes a socket in the temporary one, and ends at once when the path of it has over 107 characters."""
    with tempfile.TemporaryDirectory(prefix="ayw-", ignore_cleanup_errors=True) as own:
        return subprocess.run([program, "--headless", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                               "--disable-background-networking", "--disable-component-update", "--disable-gpu",
                               f"--user-data-dir={Path(own, 'profile')}", *words],
                              check=True, env=dict(os.environ, TEMP=own, TMP=own, TMPDIR=own), **how)


def png(picture, program, room):
    """The picture as a browser shows it, with the hash of its SVG in it, so that a check sees an old one."""
    source, target = room / "picture.svg", room / "picture.png"
    size = tuple(map(int, re.search(r'viewBox="0 0 (\d+) (\d+)"', picture).groups()))
    # For posts it is the light one, whatever the setting of this computer is.
    source.write_text(picture.replace(DARK, "not all"), encoding="utf-8", newline="\n")
    target.unlink(missing_ok=True)
    subprocess.run([program, "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    f"--user-data-dir={room / 'profile'}", f"--window-size={size[0]},{size[1]}", f"--screenshot={target}", source.as_uri()],
                   capture_output=True, timeout=120)
    need(target.is_file(), f"{program} made no picture")
    data = target.read_bytes()
    need(data[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", data[16:24]) == size, f"{program} made a picture of another size")
    note = b"tEXtSource\0sha256 of the SVG: " + hashlib.sha256(picture.encode()).hexdigest().encode()
    return data[:33] + struct.pack(">I", len(note) - 4) + note + struct.pack(">I", zlib.crc32(note)) + data[33:]


MARKS = "<!-- made by tests/pictures/draw.py -->", "<!-- end of what draw.py made -->"
QUOTE = '"'
SUMMED = "<!-- not a result: counted from the raw files -->"
READ = "<!-- not a result: two sessions, read from their recordings -->"


def page_parts(r, alts):
    """What stands in the places of each page, from top to bottom. A narrow screen gets the narrow drawing."""
    def place(name, mark, at="pictures"):
        image = f'<img alt="{escape(alts[name], {QUOTE: "&quot;"})}" src="{at}/{name}.svg"> {mark}'.rstrip()
        source = f'<source media="(max-width: 640px)" srcset="{at}/{name}-narrow.svg">'
        return "\n".join([MARKS[0], "", "<picture>", source, image, "</picture>", "", MARKS[1]])
    return {"README.md": [place("how", "", at="docs/pictures")],
            "docs/EARLIER-BUILDS.md": [place("contrast", f"<!-- fact: {r.fact} -->"), place("commit", READ), place("silences", SUMMED)]}


def put(text, parts, name="README.md"):
    pieces = re.split(f"({re.escape(MARKS[0])}.*?{re.escape(MARKS[1])})", text, flags=re.S)
    need(len(pieces) == 2 * len(parts) + 1, f"{name} has {len(pieces) // 2} places for the pictures, and not {len(parts)}")
    pieces[1::2] = parts
    return "".join(pieces)


def command(r, p):
    """What makes these pictures again."""
    words = [f"results/{r.series.name}"]
    if p.series != r.series:
        words += ["--plain", f"results/{p.series.name}"]
    if r.name != next(iter(r.crashes)):
        words += ["--round", r.name]
    return "python3 tests/pictures/draw.py " + " ".join(words)


def page(r, p, alts, elsewhere):
    """docs/pictures/README.md: what one sees on each picture, for whoever does not see it, and where it is from."""
    carried, lost, short, soonest, latest = elsewhere
    late = ", and the machine still answered for a moment after it" if r.answers[r.at]["t_ms"] > r.panic else ""
    pace = ""
    if p.waits != r.waits:
        slow, fast = ("left", "right") if p.waits else ("right", "left")
        pace = (f"The {slow} line is lower than the {fast} one before the crash too. That comes from the test: the seed of a round says who speaks next, and in "
                "the lower one the machine spoke every second time of itself, after a wait that the caller asked for "
                "([`tests/rounds/witness.py`](../../tests/rounds/witness.py), `talk`). So the heights say nothing about the speed of virtax or of my build.\n\n")
    empty = ("The new start found its file of numbers empty. That virtax alone loses writes there is its documented design, as "
             "[EARLIER-BUILDS.md](../EARLIER-BUILDS.md#on-a-real-server) says.\n\n") if p.empty else ""
    files = "`caller.jsonl`, `guest.jsonl`, `tcp.jsonl`, `events.jsonl`, `meta.json`"
    return f"""# Pictures

Made by `{command(r, p)}`, and not by hand. Each is there as SVG and, for posts, as PNG. `contrast`, `commit`, `how` and `silences` are there a second time for narrow screens: [`contrast-narrow.svg`](contrast-narrow.svg), [`commit-narrow.svg`](commit-narrow.svg), [`how-narrow.svg`](how-narrow.svg) and [`silences-narrow.svg`](silences-narrow.svg). They say the same in shorter small print.

## contrast

![contrast, told in words below](contrast.svg)

{alts['contrast']} <!-- fact: {r.fact} -->

On the left the caller waited {n(p.gap)} ms on the open connection. Then a new connection met another boot ID, so the machine had started again, and the old connection was reset. The judges' words for it are {", ".join(f"`{reason}`" for reason in p.said["reasons"])}, and the plan of the round expected `{p.meta["trial"]["reason"]}` before the crash. <!-- not a result: from judged/rounds.jsonl, one crash of virtax alone -->

{empty}{pace}Each half has the time of its own round, and its panic stands where the console showed it in that round.

From `{p.raw()}` and `{r.raw()}` ({files}), with `judged/rounds.jsonl` of both rounds and `again.txt` of {"both series" if p.series != r.series else "the series"}.

## commit

![commit, told in words below](commit.svg)

{alts['commit']} {READ}

One session of each kind, each on a virtual server of its own. They show what somebody at `psql` sees, and are no measurement: how often a machine went on stands in the tables of [EARLIER-BUILDS.md](../EARLIER-BUILDS.md). A program typed the words, and the key that crashes the server is in [`tests/rounds/psql.sh`](../../tests/rounds/psql.sh). On a real server the connection of virtax alone was lost much later: `contrast` shows it.

From `{PAIR}/plain` and `{PAIR}/ours` (`psql.cast`, `console.cast`, asciicast v2: each line has its second), with `about.json`. The console is kept to the end of the panic's line.

## silences

![silences, told in words below](silences.svg)

{alts['silences']} {SUMMED}

These are the crashes in the tables of [EARLIER-BUILDS.md](../EARLIER-BUILDS.md) and [MORE-TESTS.md](../MORE-TESTS.md) for which one program, the witness of [`tests/rounds`](../../tests/rounds/README.md), wrote down every question and answer. With As You Were a line goes from the last answer before the silence to the next one on the same connection. With virtax alone it ends when the caller's connection broke, or when a new connection met a machine that had started again. That moment comes from how the caller asks, so it is not the time that a start takes.

What is not in it: the three rounds of virtax alone in the left column of the table of virtual servers, because another program with files of another form made them; the six with `psql`, `redis-cli` and `curl`, because no judge wrote down a silence there to hold the raw files against; the hung servers of `results/ways-to-die`, because there the old connection was not asked while the server hung; the four crashes of `results/rented-traps-1` and the one of `results/rented-commit-1`, because there no caller asked all the time; and the six other runs in which three servers with virtax alone crashed ([`docs/CLUSTER-TEST.md`](../CLUSTER-TEST.md)), because the tables of those two pages do not have them. No machine went on in those six. <!-- not a result: which crashes are not in the picture -->

Also not in it, with As You Were:

- The 3 crashes of [`results/rented-3`](../../results/rented-3/README.md) and the 100 of [`results/rented-4`](../../results/rented-4/README.md), with the 100-round build. On the rented server virtax alone was crashed beside the two builds that are drawn here, and not beside the 100-round build. So these crashes would have no line of virtax alone to stand against. The machine went on in 3 of 3 and in 100 of 100, and its caller heard nothing for 1,860 to 3,367 ms and for 1,842 to 3,535 ms. [`hundred-real`](#hundred-real) draws the 100. <!-- fact: rented-3-went-on-metal-de53afe1-de53afe1, rented-4-went-on-after-100, rented-3-silence-e-1, rented-3-silence-e-3, rented-4-silent-after-100 --> The crashes of `results/rented-5`, `results/rented-6` and `results/rented-7`, with later builds, are left out for the same reason.
- {n(carried['n'])} judged crashes of `./try` on public computers of GitHub, with my build {carried['commit'][:12]}. `./try` writes files of another form, and most of these are only in the public runs. In {n(carried['value'])} of {n(carried['n'])} the machine and its caller's connection carried on, and {n(lost['value'])} of {n(lost['n'])} is lost: [`results/github-ours`](../../results/github-ours/README.md) lists them, and has the files of the lost one. In {n(short['value'])} of {n(short['n'])} that carried on I asked that connection only until {soonest['value']} to {latest['value']} s after the crash, so a loss as late as this one would not have shown there. <!-- fact: {", ".join(ELSEWHERE)} -->
- Rounds in which I planted a fault, took a card away or left a part of mine out, and the machine did not go on: `results/rented-controls-1`, `results/rented-controls-2`, `results/late-monitor`, server 3 of `results/cluster-ours-one-normal`, `results/card-taken-away`.
- Trials with programs that were still being changed. [`results/vx/orders.txt`](../../results/vx/orders.txt) lists them, with those in which a machine did not go on.

The picture does not show how long a silence a connection can stand.

From {", ".join(f"`results/{place}`" for _, *both in COUNTED for places in both for place in places)}, and `judged/` in the folders of {", ".join(f"`results/{name}`" for name in dict.fromkeys([r.series.name, p.series.name, *sum(EARLIER, ())]))} whose kind in `order.txt` is `ours` or `plain`.

## answers

![answers, told in words below](answers.svg)

{alts['answers']} <!-- fact: {r.fact} -->

The line of the panic stands where the server's console showed it{late}. The line of the answers gets flatter along the round, before the crash too. One reason is known: the machine reads back its whole file of numbers before each answer ([`tests/rounds/README.md`](../../tests/rounds/README.md)). This round does not show whether the comeback adds to that.

From `{r.raw()}` ({files}), `{r.where()}/judged/rounds.jsonl` and `results/{r.series.name}/again.txt`.

## console

![console, told in words below](console.svg)

{alts['console']}

From `{r.where()}/console.txt`.

## how

![how, told in words below](how.svg)

{alts['how']}

From [`docs/DESIGN.md`](../DESIGN.md). The program looks for the code of each step before it draws.
""" + separate_pictures()


def separate_pictures():
    """The pictures with programs of their own, independent of the rented rounds."""
    return """
## moving

<picture>
<source media="(max-width: 640px)" srcset="moving-narrow.svg">
<img alt="Two panics of a real server's Linux, seen by a caller on another server. With virtax v0.1.19 alone the connection is lost: answer 672 is the last, the caller waits 68,465 ms, and a TCP reset comes later. With As You Were, build 59704e324c85, answer 637 comes 1,931 ms after answer 636, on the same TCP connection. The VM keeps running." src="moving.svg"> <!-- not a result: read from the raw files of the two rounds by tests/pictures/moving.py -->
</picture>

It plays both rounds of [contrast](#contrast) side by side on one clock, wide or [for a narrow screen](moving-narrow.svg). Both are from the same rented server. The dashed line is the panic on the server's console. The grey band is the time in which the caller heard nothing. Both charts have the same scale and begin one second before the picture does.

The large words say what became of the caller's connection. The caller runs on another server, and the silence is the time on its clock between two answers. A few answers still came after the panic's line on the console, so the silence begins a little after the dashed line.

The small number in each chart is the last answer that had come at that moment. A screen can skip answers between two of its pictures. The replay stops after 11 seconds and holds the result for 5 seconds. The left caller waited 68,465 ms in all, and the reset came later. [The still](contrast.svg) shows the round on the right to its last answer. <!-- not a result: the window of the replay, and the wait in the files of the plain round -->

Who has asked their system for less motion sees the result and no movement. The picture printed by itself is that result too, and a printed page shows the moment at which it was printed. The picture has no script and loads nothing.

`python3 tests/pictures/moving.py` draws both sizes from the raw files, and `--check` compares them byte for byte. `python3 tests/pictures/test_moving_picture.py` reads the times back out of the finished pictures, holds them against the files and tries spoiled copies.

## two-seconds

![two-seconds, told in words below](two-seconds.svg)

The bars are the three crashes of `results/rented-2`, from the caller's last answer to its next one. <!-- not a result: what the picture shows --> The start of the second Linux takes the longest part, the wait for the network the next. Between them virtax's worker is told of the machines, the drives come up and the storage server starts.

From [`results/rented-2/two-seconds.txt`](../../results/rented-2/two-seconds.txt). A program of its own makes it, wide and narrow: `python3 tests/pictures/two_seconds.py`.

## kubernetes

![kubernetes, told in words below](kubernetes.svg)

A small Kubernetes in two machines of one virtual server whose Linux crashed, once with each build. With virtax alone both nodes started again and Kubernetes mended itself: each of its three containers was started a second time, the open transaction of `psql` and the counter in the memory of Redis were gone, and so were the rows of the last seconds. With As You Were both nodes are in the Linux that they had, each container is the one from before, `psql` committed its transaction, and Redis counted on without a gap.

These are the topmost round of each kind in the list of orders. How often it went so stands in [`results/k3s`](../../results/k3s/README.md). That the rows of the last seconds are gone with virtax alone is how virtax is meant to work: its flush waits neither for the worker's own disk nor for the pool.

From `results/k3s/1-plain` and `results/k3s/1-ours` (`events.jsonl`, `kube.jsonl`, `clients.jsonl`, `old.json`), with `orders.jsonl`. A program of its own makes it, wide, [narrow](kubernetes-narrow.svg) and as PNG: `python3 tests/pictures/kubernetes.py results/k3s`.

## squares

![squares, told in words below](squares.svg)

One square for each crash that the build I hand in went through on two rented servers, in three groups: 20 of [`rented-11`](../../results/rented-11/README.md), a trial with two crashes in each round, 25 of [`rented-12`](../../results/rented-12/README.md), the counted series, in which the server died in five other ways, and 100 of [`rented-13`](../../results/rented-13/README.md), fifty rounds of two crashes on a third server, of another kind. The number is how long a caller heard nothing, in seconds. Two callers were counted, one that asks for each line and one that only listens, and the square has the longer of their two silences. <!-- not a result: what the picture shows -->

143 of the 145 crashes are held. The two squares with an outline are hangs, and they are not held: my third counter could not explain a jump of the machine's clock there. Their silences are the longest, 60,631 and 61,962 ms. [What was not held](../../results/rented-12/README.md#what-was-not-held) has the rest. On the third server all are held, and the silences after the first crash of a round were 7,895 to 14,692 ms long: its second Linux [waits 5 s for a USB controller](../../results/rented-13/README.md#why-the-first-silence-is-longer-here) there. <!-- not a result: counted again from the files of each round by tests/pictures/test_squares_picture.py -->

The scale is fixed, from 0 to 62 s, and the same for all three groups. The longer the silence, the further its colour is from the background: darker on the light one, lighter on the dark one. Its colour changes faster up to 4 s, so that the short silences can be told apart. The connection of the load is not in the picture. In `rented-12` it was silent for up to 3,982 ms, and in the hangs for up to 39,425 ms. <!-- not a result: the scale of the picture, and two numbers of the page of rented-12 -->

From `what.txt`, `order.txt` and the `rounds.jsonl`, `word.txt`, `way-word.txt` and `third-count.txt` of each round. A program of its own makes it, wide and [narrow](squares-narrow.svg): `python3 tests/pictures/squares.py`, and `--check` compares both byte for byte. <!-- not a result: what the picture is made from -->

## hundred-real

![hundred-real, told in words below](hundred-real.svg)

One bar for each of the 100 crashes of the rented server, in four groups by load, and in each group in the order played. A bar is the time in which the caller heard nothing. The machine went on after each crash, in 25 of 25 with each load. The silences are 1,842 to 3,535 ms long, half of them 2,121.5 ms or less. <!-- fact: rented-4-went-on-after-100, rented-4-idle-after-100, rented-4-net-after-100, rented-4-disk-after-100, rented-4-eight-after-100, rented-4-silent-after-100, rented-4-silent-half-after-100 -->

In 10 of 100 rounds the caller heard nothing for more than three seconds. <!-- fact: rented-4-over-three -->
The machine was not away for longer in them: it was sending again after 2.43 s at the latest. <!-- fact: rented-4-again -->
[The report](../../results/rented-4/README.md#why-ten-rounds-were-silent-for-longer) says how the caller's TCP makes the rest of the wait.

The scale is fixed, from 0 to 4,000 ms. The bars say nothing about other servers, and give no limit for the next crash. <!-- not a result: the height of the charts -->

From `results/rented-4` (`order.txt`, and the files that [`count.py`](../../results/rented-4/count.py) reads), held against `results/facts.json`. A program of its own makes it, wide and [narrow](hundred-real-narrow.svg): `python3 tests/pictures/hundred_real.py`, and `--check` compares both byte for byte.

## hundred

![hundred, told in words below](hundred.svg)

The virtual machine started once. Both TCP connections stayed open through 100 crashes. Two virtual servers on one computer took turns crashing. After a crash virtax moved the machine to the other server, as planned. <!-- fact: hundred-held -->

A pair of bars shows the time between two lines at one crash, in milliseconds. On the left the caller asks for each line. On the right it only listens. Both waits were longest at crash 2. The caller waited 2.937 s on the left and 3.057 s on the right. <!-- fact: hundred-asks-silent-s, hundred-listens-silent-s -->

The [strip](hundred-strip.svg) shows the same pairs without the table of times, on the fixed scale of [hundred-real](#hundred-real), so that the two hundreds can be compared by eye. On a narrow screen see the [full picture](hundred-narrow.svg) or the [strip](hundred-strip-narrow.svg).

The bars leave out the controls, the trial and the waits during moves and restarts. The times say how long the caller went without a line. They give no limit for the next crash.

From [`results/hundred/hundred-1`](../../results/hundred/hundred-1) (`panics.txt`, `asks.txt.xz`, `listens.txt.xz`, `numbers.txt.xz`, `asks.pcap.xz` and `listens.pcap.xz`). The build and date come from [`orders.txt`](../../results/hundred/orders.txt), with the first crash checked against `rounds.txt` and the [series report](../../results/hundred/README.md). The tests compare the bars with `rounds.txt` and the counts with `second-count.txt`.

A program of its own makes both pictures, wide and narrow. Run `python3 tests/pictures/hundred.py` to draw them or `python3 tests/pictures/hundred.py --check` to compare them byte for byte.
"""


def make(series, name=None, plain=None, pngs=True, root=ROOT):
    """Everything that is to be written, by its name. Nothing is written yet."""
    r = Round(series, name)
    p = Plain(plain or series)
    groups = silence_groups(r, p, root)
    drawn = {"contrast": contrast_picture(r, p), "commit": commit_picture(root / PAIR), "silences": silences_picture(r, groups, root), "answers": answers_picture(r), "console": console_picture(r), "how": how_picture(root)}
    alts = {name: alt for name, (_, alt, *_) in drawn.items()}
    out = {f"{name}{end}.svg": picture.encode() for name, (wide, _, *narrow) in drawn.items() for end, picture in zip(("", "-narrow"), (wide, *narrow))}
    if pngs:
        program = browser()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as room:
            out |= {f"{name}.png": png(picture, program, Path(room)) for name, (picture, *_) in drawn.items()}
    out["README.md"] = page(r, p, alts, crashes_elsewhere(root)).encode()
    return out, page_parts(r, alts)


def main(args=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("series", type=Path)
    p.add_argument("--plain", type=Path)
    p.add_argument("--round")
    p.add_argument("--to", type=Path)
    p.add_argument("--no-png", action="store_true")
    args = p.parse_args(args)
    try:
        out, parts = make(args.series.resolve(), args.round, args.plain and args.plain.resolve(), not args.no_png)
        pages = {} if args.to else {name: put(read(ROOT / name), places, name) for name, places in parts.items()}
    except Refused as why:
        print(f"no picture: {why}")
        return 1
    except (KeyError, IndexError, TypeError, ValueError, OSError) as why:
        print(f"no picture: a field is missing or has another form: {type(why).__name__}: {why}")
        return 1
    target = args.to or ROOT / "docs/pictures"
    target.mkdir(parents=True, exist_ok=True)
    for name, data in out.items():
        (target / name).write_bytes(data)
    for name, text in pages.items():
        (ROOT / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(out)} files in {target.name}/" + ("" if args.to else f", and their places in {' and '.join(pages)}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
