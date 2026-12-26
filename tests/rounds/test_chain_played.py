# SPDX-License-Identifier: Apache-2.0
"""What the page of the crashes in a row says, against its raw files: counted again here, and held against the plan."""
from datetime import datetime
import json
import lzma
from pathlib import Path
import re
import statistics
import subprocess
import sys

import pytest

TESTS = Path(__file__).resolve().parents[1]
PLAYED = TESTS.parent / "results/again"
# What the second counter has to say of the machine, of the connection that asks and of the one that listens.
BEFORE = {"control": ["LOST", "LOST", "LOST"], "trial": ["HELD", "HELD", "HELD"]}
COUNTED = sorted(one.parent for one in PLAYED.glob("*/second-count.txt"))
SERIES = [one for one in COUNTED if one.name not in BEFORE]


def said(*command):
    return subprocess.run([sys.executable, "-I", *map(str, command)], capture_output=True, text=True).stdout


def rounds_of(folder):
    return [json.loads(line) for line in (folder / "rounds.jsonl").read_text().splitlines()]


def test_there_is_a_series_with_what_came_before_it():
    assert {one.name for one in COUNTED} == {"ten", *BEFORE}


@pytest.mark.parametrize("folder", COUNTED, ids=lambda one: one.name)
def test_the_second_counter_says_the_same_again(folder):
    again = said(TESTS / "hundred/count.py", folder)
    assert again == (folder / "second-count.txt").read_text()
    assert re.findall(r"^(HELD|LOST): ", again, re.M) == BEFORE.get(folder.name, ["HELD"] * 3)


@pytest.mark.parametrize("folder", [one for one in COUNTED if one.name != "control"], ids=lambda one: one.name)
def test_what_the_server_had_is_counted_the_same_again(folder):
    again = said(TESTS / "rounds/next/whole.py", "judge", folder / "looks", len(rounds_of(folder)))
    assert again == (folder / "whole.txt").read_text()


@pytest.mark.parametrize("folder", SERIES, ids=lambda one: one.name)
def test_the_rounds_are_those_of_the_plan(folder):
    plan = {int(number): (int(pause), int(processor)) for number, pause, processor in
            re.findall(r"(\d+) +(\d+) s  (\d)\b", (PLAYED / "orders.txt").read_text())}
    assert sorted(plan) == list(range(1, 11))
    rounds = rounds_of(folder)
    assert [one["crash"] for one in rounds] == list(range(1, len(rounds) + 1))
    assert all(one["processor"] == plan[one["crash"]][1] % one["of"] for one in rounds)
    at = [datetime.strptime(one["panic_utc"], "%H:%M:%S.%f") for one in rounds]
    for one, before, then in zip(rounds[1:], at, at[1:]):
        # The panic itself comes a little after its order.
        assert 0 <= (then - before).total_seconds() % 86400 - plan[one["crash"]][0] - one["late_s"] < 1.5
    assert len({tuple(one["connections"]) for one in rounds}) == 1


@pytest.mark.parametrize("folder", SERIES, ids=lambda one: one.name)
def test_no_other_start_of_the_server_is_in_it(folder):
    """Each Linux after the first names the one that died before it, and none of them was started in the usual way."""
    looks = [json.loads((folder / f"looks/{number}.json").read_text()) for number in range(len(rounds_of(folder)) + 1)]
    assert " raise.boot=" not in looks[0]["line"]
    assert all(f" raise.boot={before['boot']} " in then["line"] + " " for before, then in zip(looks, looks[1:]))


@pytest.mark.parametrize("folder", SERIES, ids=lambda one: one.name)
def test_its_page_has_the_tables_of_its_rounds(folder):
    tables = said(TESTS / "chain/row_page.py", folder)
    assert "| crash |" in tables and tables.strip() in (PLAYED / "README.md").read_text()


@pytest.mark.parametrize("folder", SERIES, ids=lambda one: one.name)
def test_the_facts_are_those_of_its_rounds(folder):
    text = said(TESTS / "chain/row_page.py", folder, "facts")
    assert text and text == (folder / "facts.txt").read_text()
    facts, rounds = {one["id"]: one for one in (json.loads(line[5:]) for line in text.splitlines())}, rounds_of(folder)
    assert facts["again-held"]["value"] == facts["again-held"]["n"] == len(rounds)
    assert f"whole again after {facts['again-whole']['value']} of {len(rounds)} crashes in a row" in (folder / "whole.txt").read_text()


def test_a_round_that_did_not_hold_is_not_counted_as_held(tmp_path):
    for file in "rounds.jsonl", "own-count.txt":
        (tmp_path / file).write_bytes((SERIES[0] / file).read_bytes())
    (tmp_path / "second-count.txt").write_text((SERIES[0] / "second-count.txt").read_text().replace("\nHELD\n", "\nLOST\n"))
    assert said(TESTS / "chain/row_page.py", tmp_path, "facts") == ""


def test_the_page_says_what_each_of_the_three_programs_said():
    folder = PLAYED / "ten"
    own, second = (folder / "own-count.txt").read_text(), (folder / "second-count.txt").read_text()
    third, rounds = lzma.open(folder / "third-count.txt.xz", "rt").read(), rounds_of(folder)
    table = {"the loop": [], "the second": [], "the third": []}
    for name, silent in ("asks", "silent_ms"), ("listens", "listener_silent_ms"):
        waits = [one[silent] for one in rounds]
        table["the loop"] += [re.search(rf"^{name}: HELD: (\S+) lines", own, re.M)[1], min(waits), statistics.median(waits), max(waits)]
        lines, least, most, middle = re.search(rf"The connection that {name}: (\S+) lines.*\n  {len(rounds)} silences at a panic, from (\S+) to (\S+) ms, "
                                               r"the middle (\S+)\. ", second).groups()
        table["the second"] += [lines, least, middle, most]
        table["the third"] += [re.search(rf"^{name} rows=(\d+) .* missing=0 duplicate=0 ", third, re.M)[1],
                               *re.search(rf"^{name} lines ms .* min/median/max=(\S+)/(\S+)/(\S+) ", third, re.M).groups()]
    for who, numbers in table.items():
        row, = re.findall(rf"^\| {who} [^|]*\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|", (PLAYED / "README.md").read_text(), re.M)
        assert re.findall(r"[\d,]*\d", " ".join(row)) == [f"{int(float(str(one).replace(',', '')) + 0.5):,}" for one in numbers]
    assert own.count("HELD") == 2 and second.endswith("\nHELD\n") and third.endswith(f"HELD through {len(rounds)}\n")


def test_the_round_with_uefi_is_judged_the_same_again():
    folder, page = PLAYED / "uefi", (PLAYED / "uefi/README.md").read_text()
    judged = said(TESTS / "rounds/still/count.py", *sorted((folder / "row").glob("*-1")))
    assert re.findall(r"^TOTAL (\w+): (\d+) as it has to be, 0 wrong, 0 not complete$", judged, re.M) == [("again", "1"), ("twice", "1")]
    third = (folder / "row/again-1/third.txt").read_text()
    assert re.findall(r"^written: (\d+) bytes of that page, from \S+ on, all zeros$", third, re.M) == ["16"]
    # What came after these two crashes is not judged by it, and the page says that.
    by_hand, = re.findall(r"^2026-12-26T(\S+)Z reset by hand", (folder / "hang.txt").read_text(), re.M)
    assert by_hand in page
