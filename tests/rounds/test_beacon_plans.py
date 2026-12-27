# SPDX-License-Identifier: Apache-2.0
"""The plans of the rows whose moments a public beacon picks (results/again/beacon): are they the ones that the page names, and do they say
what the program does?"""
import hashlib
from pathlib import Path
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/chain"))
import beacon  # noqa: E402

PAGE = ROOT / "results/again/beacon"
SUMS = {name: hashlib.sha256((PAGE / name).read_bytes()).hexdigest() for name in ("third-ten-plan.txt", "day-plan.txt", "third-ten-plan-2.txt", "day-plan-2.txt")}
TEXTS = {name: " ".join((PAGE / name).read_text().split()) for name in SUMS}


def test_the_page_names_every_plan_by_its_hash_and_the_day_names_the_ten():
    page = (PAGE / "README.md").read_text()
    assert dict(re.findall(r"^\| \[`(.+?)`\]\(\1\) \| ([0-9a-f]{64}) \|", page, re.M)) == SUMS
    assert SUMS["third-ten-plan.txt"] in TEXTS["day-plan.txt"] and SUMS["third-ten-plan-2.txt"] in TEXTS["day-plan-2.txt"]
    # These two were public at 21:12:18 UTC on 27 December 2026 and are not changed.
    assert SUMS["third-ten-plan.txt"].startswith("1c67f934aac2ea6c") and SUMS["day-plan.txt"].startswith("6321dabdc57dd8e8")


def test_the_second_texts_change_only_the_build_and_what_is_said_about_it():
    for old, new in (("third-ten-plan.txt", "third-ten-plan-2.txt"), ("day-plan.txt", "day-plan-2.txt")):
        assert SUMS[old] in TEXTS[new], "it says which text it takes the place of"
        before, after = ((PAGE / name).read_text().split("\n\n") for name in (old, new))
        why = [one for one in after if one.startswith("WHY THERE IS A SECOND TEXT")]
        assert len(why) == 1 and len(after) == len(before) + 1
        after.remove(why[0])
        other = {one.splitlines()[0] for one, two in zip(before, after) if one != two}
        assert other <= {before[0].splitlines()[0], "THE BUILD", "A TRIAL BEFORE", 'THE BUILD, THE PROGRAMS, "HELD" AND "WHOLE"', "2. THE TEN"}, other
        # Of the ten only the words on where the limits come from differ, and no number of the limits.
        ten = [one.split("  WHERE THE LIMITS COME FROM\n") for both in (before, after) for one in both if one.startswith("2. THE TEN")]
        assert not ten or (ten[0][0] == ten[1][0] and "each crash: silent at most 4.3 s, protected again within 13 s" in ten[0][0])
        assert not ten or re.findall(r"\b\d+(?:\.\d+)?\b(?= s| to|\n? *to)", ten[0][1]) == re.findall(r"\b\d+(?:\.\d+)?\b(?= s| to|\n? *to)", ten[1][1])


@pytest.mark.parametrize("ten, day", [("third-ten-plan.txt", "day-plan.txt"), ("third-ten-plan-2.txt", "day-plan-2.txt")])
def test_the_rule_in_the_plan_is_the_one_of_the_program(ten, day):
    text = TEXTS[ten]
    least, most = beacon.LEAD + beacon.GRACE, beacon.LEAD + beacon.PERIOD - 1 + beacon.GRACE + beacon.PAUSES - 1
    for words in (f"the first round that is due {beacon.LEAD} s later or more", f"a new signed random number every {beacon.PERIOD} s", f"not there yet ({beacon.TOO_EARLY})",
                  f"divided by {beacon.PAUSES}, in seconds. It counts from {beacon.GRACE} s after", f"without its rest) divided by {beacon.PROCESSORS}",
                  f"a crash comes {least} to {most + 1} s after its round was named", f"After {beacon.WAIT} s without an answer the row ends"):
        assert words in text, words
    assert f"longest wait of {beacon.WAIT} s" in TEXTS[day]


def test_the_beacons_program_is_the_one_that_is_listed():
    listed = dict(line.split("  ", 1)[::-1] for line in (PAGE / "programs.txt").read_text().splitlines())
    for name in ("tests/chain/beacon.py", "tests/chain/chain.py", "tests/chain/chain.sh"):
        assert listed[name] == hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), name
