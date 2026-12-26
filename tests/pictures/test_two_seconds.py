"""Check the two drawings against the times in the first table."""
import contextlib
import html
import importlib.util
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("picture", HERE / "two_seconds.py")
picture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(picture)
SOURCE = (picture.ROOT / picture.SOURCE).read_text(encoding="utf-8")
NAMES = ("two-seconds.svg", "two-seconds-narrow.svg")
try:
    BROWSER = picture.draw.browser()
except picture.draw.Refused:
    BROWSER = None  # On GitHub there is one, and the test fails there without it.


def pictures():
    return [(picture.ROOT / "docs/pictures" / name).read_bytes() for name in NAMES]


class TwoSeconds(unittest.TestCase):
    def test_both_edges_add_up_and_each_step_has_its_width(self):
        # Read the printed times independently of the program and its FACT checks.
        rows = SOURCE.partition("\n\n")[0].splitlines()[1:]
        columns = list(zip(*(re.findall(r"\d[\d,]*(?: to \d+)?", row) for row in rows), strict=True))
        self.assertEqual(len(columns), 3)
        totals = [int(col[-1].replace(",", "")) for col in columns]
        for data in pictures():
            root = ET.fromstring(data)
            words = [t.text for t in root.findall("{*}text")]
            polygons = root.findall("{*}polygon")
            self.assertEqual(len(polygons), len(columns) * 8)
            points = [[float(pair.split(",")[0]) for pair in p.get("points").split()] for p in polygons]
            start = points[0][0]
            scale = (float(root.get("width")) - 2 * start) / max(totals)
            for i, (col, total) in enumerate(zip(columns, totals, strict=True)):
                self.assertIn(f"{total:,} ms", words)
                self.assertIn("To stop " + col[0], words)
                self.assertIn("To reply " + col[-2], words)
                early, late = map(int, col[0].split(" to "))
                short, long = map(int, col[-2].split(" to "))
                fixed = list(map(int, col[1:-2]))
                bar = points[i * 8:(i + 1) * 8]
                for durations, left, right in (([early, *fixed, long], 0, 1), ([late, *fixed, short], 3, 2)):
                    self.assertEqual(sum(durations), total)
                    at = start
                    for part, ms in zip(bar, durations, strict=True):
                        self.assertAlmostEqual(part[left], at, delta=0.0001)
                        at += ms * scale
                        self.assertAlmostEqual(part[right], at, delta=0.0001)

    def test_missing_extra_and_reordered_steps(self):
        lines = SOURCE.splitlines()
        for replacement in ([lines[3]], [lines[3], lines[4], "until another step    1    2    3"], [lines[4], lines[3]]):
            changed = "\n".join(lines[:3] + replacement + lines[5:])
            with self.subTest(replacement=replacement), self.assertRaisesRegex(picture.draw.Refused, "expected step"):
                picture.parse(changed)

    def test_each_end_of_a_range_must_fit_before_writing(self):
        before = next(line for line in SOURCE.splitlines() if line.startswith("until its first answer"))
        low, high = map(int, re.search(r"(\d+) to (\d+)", before).groups())
        for change in (f"{low + 1} to {high}", f"{low} to {high + 1}"):
            bad = SOURCE.replace(f"{low} to {high}", change, 1)
            with tempfile.TemporaryDirectory(dir=HERE) as folder, patch.object(picture.draw, "read", return_value=bad):
                target = Path(folder) / NAMES[0]
                target.write_bytes(b"keep this")
                error = io.StringIO()
                with contextlib.redirect_stderr(error):
                    self.assertEqual(picture.main(["--to", folder]), 1)
                self.assertIn("add up", error.getvalue())
                self.assertEqual(target.read_bytes(), b"keep this")
                self.assertFalse((target.parent / NAMES[1]).exists())

    def test_repeat_and_check_both_files(self):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            args = ["--to", folder]
            paths = [Path(folder) / name for name in NAMES]
            for _ in range(2):
                self.assertEqual(picture.main(args), 0)
                self.assertEqual([p.read_bytes() for p in paths], pictures())
                self.assertEqual(picture.main([*args, "--check"]), 0)
            for path in paths:
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                error = io.StringIO()
                with contextlib.redirect_stderr(error):
                    self.assertEqual(picture.main([*args, "--check"]), 1)
                self.assertIn(path.name, error.getvalue())
                self.assertEqual(path.read_bytes(), original + b" ")
                path.write_bytes(original)

    @unittest.skipUnless(BROWSER or os.environ.get("CI"), "no browser is here to measure with")
    def test_text_fits_in_both_themes(self):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            reports = measure(Path(folder))
        self.assertEqual(len(reports), 4)
        self.assertNotEqual(reports[0][0], reports[2][0])
        for (_, boxes), data in zip(reports, pictures() * 2, strict=True):
            root = ET.fromstring(data)
            width, height = int(root.get("width")), int(root.get("height"))
            self.assertEqual(len(boxes), len(root.findall("{*}text")))
            self.assertGreater(len(boxes), 0)
            for i, (label, left, top, right, bottom, size) in enumerate(boxes):
                self.assertTrue(0 <= left < right <= width and 0 <= top < bottom <= height, (width, boxes[i]))
                if width <= 390:
                    self.assertGreaterEqual(size * 390 / width, 11, label)
                for other, x, y, x2, y2, _ in boxes[:i]:
                    self.assertTrue(right <= x or x2 <= left or bottom <= y or y2 <= top, (width, label, other))


def measure(folder):
    # Like test_hundred_picture, wait for the embedded fonts, then measure the actual SVG text.
    page = folder / "test.html"
    script = """
    <script>
    document.fonts.ready.then(() => {
      const reports = [];
      for (const mode of ["not all", "all"]) {
        for (const sheet of document.styleSheets)
          for (const rule of sheet.cssRules)
            if (rule instanceof CSSMediaRule) rule.media.mediaText = mode;
        for (const svg of document.querySelectorAll("svg")) {
          const boxes = [...svg.querySelectorAll("text")].map(t => {
            const b = t.getBBox();
            return [t.textContent, b.x, b.y, b.x+b.width, b.y+b.height, parseFloat(getComputedStyle(t).fontSize)];
          });
          reports.push([getComputedStyle(svg.querySelector("rect")).fill, boxes]);
        }
      }
      const result = document.createElement("pre");
      result.textContent = JSON.stringify(reports);
      document.body.replaceChildren(result);
    });
    </script>"""
    page.write_text("<!doctype html><body>" + b"".join(pictures()).decode() + script, encoding="utf-8")
    run = subprocess.run([picture.draw.browser(), "--headless", "--no-first-run", "--no-default-browser-check",
                          "--disable-extensions", "--disable-background-networking", "--disable-component-update",
                          "--disable-gpu", f"--user-data-dir={folder / 'profile'}", "--virtual-time-budget=5000",
                          "--dump-dom", page.as_uri()], capture_output=True, check=True, timeout=30,
                         env=dict(os.environ, TEMP=str(folder), TMP=str(folder), TMPDIR=str(folder)))
    report = re.search(r"<pre>(.+)</pre>", run.stdout.decode())
    if not report:
        raise AssertionError("the browser did not return the measured boxes")
    return json.loads(html.unescape(report[1]))


if __name__ == "__main__":
    unittest.main()
