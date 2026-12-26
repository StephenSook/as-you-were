# SPDX-License-Identifier: Apache-2.0
"""The page of the rounds on servers of another shape, against their raw files: each row of its tables is made here again."""
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

TESTS = Path(__file__).resolve().parents[1]
SHAPES = TESTS.parent / "results/again/shapes"
PAGE = (SHAPES / "README.md").read_text()
WITH_A_MACHINE = sorted(one.parent for one in SHAPES.glob("*/rounds.jsonl"))
MIB = 1 << 20


def said(*command):
    return subprocess.run([sys.executable, "-I", *map(str, command)], capture_output=True, text=True).stdout


def rounds_of(folder):
    return [json.loads(line) for line in (folder / "rounds.jsonl").read_text().splitlines()]


def named(one):
    return sum(left["bytes"] for left in one["left"]) / MIB


def test_each_folder_is_on_the_page():
    folders = {one.name for one in SHAPES.iterdir() if one.is_dir()}
    assert {"32-gib", "66-gib-before", "66-gib", "without-a-machine"} <= folders
    assert set(re.findall(r"^\| \[`([^`]+)`\]\(\1\) \|", PAGE, re.M)) == folders


@pytest.mark.parametrize("folder", WITH_A_MACHINE, ids=lambda one: one.name)
def test_the_second_counter_says_the_same_again(folder):
    again = said(TESTS / "hundred/count.py", folder)
    assert again == (folder / "second-count.txt").read_text()
    assert re.findall(r"^(HELD|LOST): ", again, re.M) == ["HELD"] * 3


@pytest.mark.parametrize("folder", WITH_A_MACHINE, ids=lambda one: one.name)
def test_the_page_has_each_crash_as_it_was_written_down(folder):
    rounds = rounds_of(folder)
    rows = [f"| `{folder.name}` | {one['crash']} | {one['silent_ms']:,} | {one['listener_silent_ms']:,} | "
            f"{one['after_panic_ms']['protected'] / 1000:.1f} | {one['processors']} | {one['away_mib']:,.0f} | {named(one):,.0f} | "
            f"{'WRONG' if one['wrong'] else 'right'} |" for one in rounds]
    assert re.findall(rf"^\| `{folder.name}` \|.*$", PAGE, re.M) == rows
    whole = sum(not one["wrong"] for one in rounds)
    summary, = re.findall(rf"^\| \[`{folder.name}`\].*$", PAGE, re.M)
    assert summary.endswith(f"| {len(rounds)} | held in all | {whole} of {len(rounds)}{'' if whole == len(rounds) else ', WRONG'} |")


@pytest.mark.parametrize("folder", WITH_A_MACHINE, ids=lambda one: one.name)
def test_what_stays_away_has_a_name_since_the_repair(folder):
    missing = [one["away_mib"] - named(one) for one in rounds_of(folder)]
    if folder.name == "66-gib-before":
        assert missing[0] < 1 and 256 < missing[1] < 257
    else:
        assert all(0 <= one < 1 for one in missing)


def test_a_crash_without_a_machine_is_written_down_for_none():
    folder = SHAPES / "without-a-machine"
    written = [json.loads(line) for line in (folder / "crashes.jsonl").read_text().splitlines()]
    assert [one["boot"] for one in written] == (folder / "died").read_text().split() and len(written) == 2
    assert [one["machine"] for one in written] == [None, None]
    assert all("status ends with 0" in (folder / f"steps-{number}.txt").read_text() for number in (1, 2))
