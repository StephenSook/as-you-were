"""Check the printed table and plant a wrong value in a copy of the page."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tests/zeros.py"


class Zeros(unittest.TestCase):
    def test_counts_and_links(self):
        facts = json.loads((ROOT / "results/facts.json").read_text(encoding="utf-8"))
        printed = subprocess.check_output([sys.executable, SCRIPT], cwd=ROOT, text=True)
        rows = {}
        for row in printed.splitlines()[2:]:
            _, name, value, tries, _, link, _ = row.split("|")
            name = name.strip(" `")
            self.assertNotIn(name, rows)
            self.assertEqual(value.strip(), str(facts[name]["value"]))
            target = re.search(r"\]\(([^)#]+)", link)[1]
            self.assertTrue((ROOT / "docs" / target).is_file(), target)
            rows[name] = int(tries)
        self.assertEqual(rows["forgets-2-blocks-lost"], facts["forgets-2-blocks-confirmed"]["value"])
        self.assertEqual(rows["ours-public-lost"], facts["ours-public-lost"]["n"])
        self.assertNotIn("control-plain", rows)
        self.assertNotIn("forgets-no-flush-that-lost", rows)

    def test_wrong_value(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            root = Path(folder)
            (root / "results").mkdir()
            shutil.copyfile(ROOT / "results/facts.json", root / "results/facts.json")
            page = root / "docs/TESTS.md"
            page.parent.mkdir()
            text = (ROOT / "docs/TESTS.md").read_text(encoding="utf-8")
            page.write_text(text, encoding="utf-8")
            command = [sys.executable, SCRIPT, "--check"]
            subprocess.run(command, cwd=root, check=True)
            wrong, count = re.subn(r"(?<=`age-bad` \| )\d+", lambda m: str(int(m[0]) + 1), text)
            self.assertEqual(count, 1)
            page.write_text(wrong, encoding="utf-8")
            run = subprocess.run(command, cwd=root, capture_output=True, text=True)
            self.assertEqual(run.returncode, 1)
            self.assertIn("docs/TESTS.md differs", run.stderr)
            print(f"Wrong age-bad value, exit {run.returncode}: {run.stderr.strip()}")


if __name__ == "__main__":
    unittest.main()
