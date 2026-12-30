# SPDX-License-Identifier: Apache-2.0
"""The 33 moments, in the file that the page reads and in the plan that people read."""
import contextlib
import hashlib
import io
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import plan  # noqa: E402


class Plan(unittest.TestCase):
    def test_the_file_is_what_the_program_makes(self):
        self.assertEqual(plan.FILE.read_text(encoding="utf-8"), plan.text())

    def test_it_has_33_moments_two_hours_apart(self):
        its = plan.read()
        self.assertEqual(list(its), ["schema", "plan", "ends_utc", "slots"])
        self.assertEqual((its["schema"], its["plan"], its["ends_utc"]), (1, "results/live-1/before.md", "2027-01-04T06:00:00Z"))
        self.assertEqual((len(its["slots"]), its["slots"][0], its["slots"][-1]), (33, "2027-01-01T12:00:00Z", "2027-01-04T04:00:00Z"))
        at = [datetime.fromisoformat(slot) for slot in its["slots"]]
        self.assertEqual({b - a for a, b in zip(at, at[1:])}, {timedelta(hours=2)})

    def test_another_file_is_refused(self):
        with tempfile.TemporaryDirectory() as room:
            path = Path(room) / "live-plan.json"
            for text in ("", "{}", plan.text().replace("T14:00", "T14:30"), plan.text().replace('"schema": 1', '"schema": 1, "more": 2')):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    plan.read(path)

    def test_check_finds_a_changed_file_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as room, contextlib.redirect_stdout(io.StringIO()):
            path = Path(room) / "live-plan.json"
            self.assertEqual(plan.main(["--check"], path), 1)
            self.assertFalse(path.exists())
            self.assertEqual(plan.main([], path), 0)
            self.assertEqual(plan.main(["--check"], path), 0)

    def test_the_round_of_the_beacon_is_due_ten_minutes_before(self):
        for slot in plan.read()["slots"]:
            self.assertEqual(plan.GENESIS + (plan.beacon(slot) - 1) * 3, plan.seconds(slot) - 600)

    def test_the_public_plan_stays_byte_for_byte(self):
        # It is public since 30 December 2026. What was added afterwards stands in changes.txt beside it, with its date.
        text = (HERE.parents[1] / "results/live-1/before.md").read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha256(text).hexdigest(), "63df9d00466f208b642341c9bf6927ce6fda005a73cd2bd2eb149438f6b9c116")

    def test_the_text_names_the_same_moments_and_rounds(self):
        text = (HERE.parents[1] / "results/live-1/before.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| (\d+) \| (\d{4}-\d\d-\d\d) (\d\d:\d\d) \| (\d+) \|$", text, re.M)
        self.assertEqual(rows, [(str(n), slot[:10], slot[11:16], str(plan.beacon(slot))) for n, slot in enumerate(plan.read()["slots"], 1)])


if __name__ == "__main__":
    unittest.main()
