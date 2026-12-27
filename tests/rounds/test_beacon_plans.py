# SPDX-License-Identifier: Apache-2.0
"""The plans of the rows whose moments a public beacon picks (results/again/beacon): are they the ones that the page names, and do they say
what the program does?"""
import hashlib
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/chain"))
import beacon  # noqa: E402

PAGE = ROOT / "results/again/beacon"
SUMS = {name: hashlib.sha256((PAGE / name).read_bytes()).hexdigest() for name in ("third-ten-plan.txt", "day-plan.txt")}
TEXTS = {name: " ".join((PAGE / name).read_text().split()) for name in SUMS}


def test_the_page_names_both_plans_by_their_hashes_and_the_day_names_the_ten():
    page = (PAGE / "README.md").read_text()
    assert dict(re.findall(r"^\| \[`(.+?)`\]\(\1\) \| ([0-9a-f]{64}) \|", page, re.M)) == SUMS
    assert SUMS["third-ten-plan.txt"] in TEXTS["day-plan.txt"]


def test_the_rule_in_the_plan_is_the_one_of_the_program():
    text = TEXTS["third-ten-plan.txt"]
    least, most = beacon.LEAD + beacon.GRACE, beacon.LEAD + beacon.PERIOD - 1 + beacon.GRACE + beacon.PAUSES - 1
    for words in (f"the first round that is due {beacon.LEAD} s later or more", f"a new signed random number every {beacon.PERIOD} s", f"not there yet ({beacon.TOO_EARLY})",
                  f"divided by {beacon.PAUSES}, in seconds. It counts from {beacon.GRACE} s after", f"without its rest) divided by {beacon.PROCESSORS}",
                  f"a crash comes {least} to {most + 1} s after its round was named", f"After {beacon.WAIT} s without an answer the row ends"):
        assert words in text, words
    assert f"longest wait of {beacon.WAIT} s" in TEXTS["day-plan.txt"]


def test_the_beacons_program_is_the_one_that_is_listed():
    listed = dict(line.split("  ", 1)[::-1] for line in (PAGE / "programs.txt").read_text().splitlines())
    for name in ("tests/chain/beacon.py", "tests/chain/chain.py", "tests/chain/chain.sh"):
        assert listed[name] == hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), name
