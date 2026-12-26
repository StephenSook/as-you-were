"""Read the clocks and the visible numbers back from the two finished images."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "tests/pictures/moving.py"
IMAGES = ROOT / "docs/pictures"
LEFT = Path("rented-controls-2/d-makers-1/judged/1-panic")
RIGHT = Path("rented-2/b-1/judged/1-panic")
SVG = "{http://www.w3.org/2000/svg}"


def rows(file):
    return [json.loads(line) for line in file.read_bytes().splitlines()]


def recorded(folder):
    path = ROOT / "results" / folder
    panic, = [row["data"]["seen_ms"] for row in rows(path / "events.jsonl") if row["step"] == "panic"]
    return [(row["t_ms"] - panic, row["count"]) for row in rows(path / "guest.jsonl")]


def run(*args):
    return subprocess.run([sys.executable, PROGRAM, *args], cwd=ROOT, capture_output=True, text=True)


def element(tree, name):
    node, = tree.findall(f".//*[@id='{name}']")
    return node


def words(tree):
    return " ".join(t.text for t in tree.iter(SVG + "text"))


class MovingPicture(unittest.TestCase):
    def setUp(self):
        self.wide, self.phone = [
            ET.parse(IMAGES / filename).getroot() for filename in ("moving.svg", "moving-narrow.svg")
        ]

    def clock(self, tree, name, prop="opacity", timing="step-end"):
        # Use the duration and selector actually attached to the visible element.
        element(tree, name)
        css = tree.findtext(SVG + "style")
        key, duration, easing = re.search(
            rf"#{name}\s*\{{animation:([\w-]+) (\d+)ms (\S+) infinite\}}", css
        ).groups()
        self.assertEqual(int(duration), 14000)
        self.assertEqual(easing, timing)
        body = css.split(f"@keyframes {key}{{")[1].split("}}")[0] + "}"
        frames = re.findall(r"([\d.]+)%\{([^}]+)\}", body)
        self.assertTrue(frames)
        result = []
        for percent, declaration in frames:
            time = float(percent) * int(duration) / 100
            self.assertAlmostEqual(time, round(time), delta=0.001)
            self.assertTrue(declaration.startswith(prop + ":"))
            result.append((round(time), declaration.split(":")[1]))
        return result

    def test_every_change_and_the_silence(self):
        for tree in (self.wide, self.phone):
            self.assertEqual(self.clock(tree, "panic"), [(0, "0"), (2500, "1")])
            self.assertEqual(self.clock(tree, "outcome"), [(0, "0"), (11000, "1")])
            self.assertEqual(self.clock(tree, "live"), [(0, "1"), (11000, "0")])
            for side, folder in (("left", LEFT), ("right", RIGHT)):
                log = recorded(folder)
                expected = [(0, max(n for t, n in log if t <= -2500))]
                expected += [(t + 2500, n) for t, n in log if -2500 < t <= 8500]
                # One text row per answer. Undo the translation to find the row in the window.
                strip = element(element(tree, "live"), side)
                labels = {int(t.get("y")): int(t.text.replace(",", "")) for t in strip}
                seen = []
                for time, move in self.clock(tree, side, "transform"):
                    offset = int(re.fullmatch(r"translateY\((-?\d+)px\)", move)[1])
                    seen.append((time, labels[-offset]))
                self.assertGreater(len(seen), 400)
                self.assertEqual(seen, expected)
                index = 0 if side == "left" else 1
                self.assertEqual(element(tree, "outcome")[index].text, f"{seen[-1][1]:,}")
                self.assertEqual(len(labels), len(seen))
                if side == "right":
                    times = {n: t for t, n in seen}
                    gap, before, after = max((b - a, m, n) for (a, m), (b, n) in zip(log, log[1:]))
                    self.assertEqual((gap, before, after), (1931, 636, 637))
                    self.assertAlmostEqual(times[after] - times[before], gap, delta=1)
                    for marker, number in (("oursStop", before), ("oursStart", after)):
                        self.assertEqual(words(element(tree, marker)), str(number))
                        self.assertEqual(self.clock(tree, marker), [(0, "0"), (times[number], "1")])
                    self.assertEqual(self.clock(tree, "kept"), [(0, "0"), (times[after], "1")])
                    self.assertEqual(self.clock(tree, "quiet"), [(0, "0"), (times[before], "1"), (times[after], "0")])
                else:
                    last, number = seen[-1]
                    self.assertEqual(words(element(tree, "plainStop")), str(number))
                    self.assertEqual(self.clock(tree, "plainStop"), [(0, "0"), (last, "1")])
                    self.assertEqual(self.clock(tree, "waiting"), [(0, "0"), (last, "1"), (11000, "0")])
                    events = rows(ROOT / "results" / LEFT / "events.jsonl")
                    stopped, = [e["t_ms"] for e in events if e["step"] == "traffic_stopped"]
                    wait = stopped - rows(ROOT / "results" / LEFT / "guest.jsonl")[-1]["t_ms"]
                    self.assertIn(f"{wait:,} ms", words(element(tree, "outcome")))

    def test_trace_and_reveal_follow_the_recording(self):
        for tree in (self.wide, self.phone):
            charts = [svg for svg in tree.findall(SVG + "svg") if svg.find(SVG + "path") is not None]
            self.assertEqual(len(charts), 2)
            for chart, name, folder in zip(charts, ("plain", "ours"), (LEFT, RIGHT)):
                window = int(chart.get("width"))
                # The scale ends 8 px before the window does. A trace that ends on its edge shines through the cover.
                width = window - 8
                path = chart.find(SVG + "path").get("d")
                points = re.findall(r"([MH])([\d.]+)[ V]([\d.]+)", path)
                expected = [(t, n) for t, n in recorded(folder) if -3500 <= t <= 8500]
                self.assertEqual(len(points), len(expected))
                for i, ((move, x, y), (time, count)) in enumerate(zip(points, expected)):
                    self.assertEqual(move, "M" if not i or (folder == RIGHT and count == 637) else "H")
                    self.assertAlmostEqual(float(x) * 12000 / width - 3500, time, delta=0.25)
                    self.assertAlmostEqual((230 - float(y)) * 1400 / 230, count, delta=0.04)
                cover = element(chart, name)
                self.assertEqual(cover.get("transform"), f"translate({width})")
                sweep = self.clock(tree, name, "transform", "linear")
                self.assertEqual(sweep, [(0, f"translateX({width / 12:.4f}px)"),
                                         (11000, f"translateX({width}px)"), (14000, f"translateX({width}px)")])

    def test_same_words_and_last_frame_without_motion(self):
        self.assertEqual(words(self.wide), words(self.phone))
        self.assertEqual(self.wide.findtext(SVG + "desc"), self.phone.findtext(SVG + "desc"))
        self.assertLess(int(self.phone.get("width")), int(self.wide.get("width")))
        for tree in (self.wide, self.phone):
            css = tree.findtext(SVG + "style")
            base, motion = css.split("@media (prefers-reduced-motion: no-preference){")
            self.assertNotIn("animation:", base)
            self.assertTrue(motion.strip().endswith("}"))
            self.assertEqual(element(tree, "live").get("opacity"), "0")
            for name in ("panic", "kept", "outcome", "plainStop", "oursStop", "oursStart"):
                self.assertEqual(element(tree, name).get("opacity", "1"), "1")
                self.assertEqual(self.clock(tree, name)[-1][1], "1")
            for name in ("quiet", "waiting", "leftUp", "rightUp"):
                self.assertEqual(element(tree, name).get("opacity"), "0")
                self.assertEqual(self.clock(tree, name)[-1][1], "0")
            ending = " ".join(words(element(tree, name)) for name in ("outcome", "kept", "oursStop", "oursStart"))
            for term in ("672", "68,465 ms", "reset", "skipped", "636", "637", "1,931 ms", "Same TCP"):
                self.assertIn(term, ending)
            self.assertIn("virtax v0.1.19 alone", words(tree))
            self.assertIn("As You Were", words(tree))

    def test_self_contained(self):
        for tree in (self.wide, self.phone):
            for node in tree.iter():
                self.assertIn(node.tag.removeprefix(SVG), {
                    "svg", "g", "style", "title", "desc", "path", "circle", "rect", "text", "line"
                })
                for attr in node.attrib:
                    self.assertFalse(attr.lower().startswith("on") or attr.endswith(("href", "src")))
            body = ET.tostring(tree, encoding="unicode").replace(SVG[1:-1], "")
            self.assertNotRegex(body.lower(), r"@import|javascript:|https?:|url\((?!data:font/woff2;base64,)")

    def test_check_and_alt(self):
        for file in ("moving.svg", "moving-narrow.svg"):
            self.assertLess((IMAGES / file).stat().st_size, 300000)
        check = run("--check")
        self.assertEqual(check.returncode, 0, check.stderr)
        alt = self.wide.findtext(SVG + "desc")
        self.assertIn(alt, check.stdout)
        for page in ("README.md", "docs/pictures/README.md"):
            self.assertIn(f'alt="{alt}"', (ROOT / page).read_text(encoding="utf-8"), page)


class DamagedRecordings(unittest.TestCase):
    def test_reject_changed_files_before_writing(self):
        for fault in ("extra", "missing", "early", "late", "swapped", "survived"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                copy = Path(tmp)
                target = copy / "pictures"
                for side in (LEFT, RIGHT):
                    series = Path(side.parts[0])
                    shutil.copytree(ROOT / "results" / series, copy / series)
                args = ("--results", copy, "--to", target)
                good = run(*args)
                self.assertEqual(good.returncode, 0, good.stderr)
                output = target / "moving.svg"
                self.assertEqual(output.read_bytes(), (IMAGES / output.name).read_bytes())
                output.write_bytes(b"keep this")
                self.assertEqual(run(*args, "--check").returncode, 1)
                if fault == "swapped":
                    (copy / LEFT).rename(copy / "hold")
                    (copy / RIGHT).rename(copy / LEFT)
                    (copy / "hold").rename(copy / RIGHT)
                else:
                    if fault in ("extra", "missing"):
                        file = copy / RIGHT / "guest.jsonl"
                        data = rows(file)
                        if fault == "extra":
                            data.append(dict(data[-1], count=len(data) + 1, t_ms=data[-1]["t_ms"] + 1))
                        else:
                            data.pop(635)
                    elif fault == "survived":
                        file = copy / LEFT.parent / "rounds.jsonl"
                        data = rows(file)
                        next(r for r in data if r["case"] == "panic").update(verdict="PASS", observed="crash_survived")
                    else:
                        file = copy / (LEFT if fault == "early" else RIGHT) / "events.jsonl"
                        data = rows(file)
                        panic = next(r for r in data if r["step"] == "panic")
                        shift = -1000 if fault == "early" else 1000
                        panic["t_ms"] += shift
                        panic["data"]["seen_ms"] += shift
                    file.write_text("".join(json.dumps(r) + "\n" for r in data), encoding="utf-8")
                bad = run(*args)
                self.assertEqual(bad.returncode, 1)
                self.assertIn("no picture:", bad.stderr)
                self.assertEqual(output.read_bytes(), b"keep this")


if __name__ == "__main__":
    unittest.main()
