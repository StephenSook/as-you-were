# SPDX-License-Identifier: Apache-2.0
"""What the page of the played series says, against its raw files: counted again here, and held against the plan."""
import json
import lzma
from pathlib import Path
import re
import statistics
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import page  # noqa: E402

PLAYED = HERE.parents[1] / "results/hundred"
# What the second counter has to say of the machine, of the connection that asks and of the one that listens.
BEFORE = {"-control-second": ["LOST", "LOST", "LOST"], "-control-network": ["HELD", "HELD", "LOST"], "-trial": ["HELD", "HELD", "HELD"]}
COUNTED = sorted(one.parent for one in PLAYED.glob("*/second-count.txt"))
SERIES = [one for one in COUNTED if not one.name.endswith(tuple(BEFORE))]


def rounds_of(folder):
    return [json.loads(line) for line in (folder / "rounds.jsonl").read_text().splitlines()]


def test_there_is_a_series_with_what_came_before_it():
    assert SERIES
    assert {one.name + end for one in SERIES for end in BEFORE} | {one.name for one in SERIES} == {one.name for one in COUNTED}


@pytest.mark.parametrize("folder", COUNTED, ids=lambda one: one.name)
def test_the_second_counter_says_the_same_again(folder):
    again = subprocess.run([sys.executable, "-I", str(HERE / "count.py"), str(folder)], capture_output=True, text=True)
    assert again.stdout == (folder / "second-count.txt").read_text()
    said = re.findall(r"^(HELD|LOST): ", again.stdout, re.M)
    assert all(said == want for end, want in BEFORE.items() if folder.name.endswith(end))


@pytest.mark.parametrize("folder", SERIES, ids=lambda one: one.name)
def test_the_rounds_are_those_of_the_plan(folder):
    plan = {int(number): (server, int(processor)) for number, server, processor in
            re.findall(r"(\d+) ([AB]) +\d+ s p([01])", (PLAYED / "orders.txt").read_text())}
    assert sorted(plan) == list(range(1, 101))
    rounds = rounds_of(folder)
    assert [one["round"] for one in rounds] == list(range(1, len(rounds) + 1))
    assert all(plan[one["round"]] == (one["server"], one["processor"]) for one in rounds)
    assert len({tuple(one["connections"]) for one in rounds}) == 1


@pytest.mark.parametrize("folder", SERIES, ids=lambda one: one.name)
def test_its_page_has_the_tables_of_its_rounds(folder):
    assert page.page(folder) in (PLAYED / "README.md").read_text()


@pytest.mark.parametrize("folder", SERIES, ids=lambda one: one.name)
def test_the_facts_are_those_of_its_rounds(folder):
    assert page.facts(folder) == (folder / "facts.txt").read_text()
    facts = {one["id"]: one for one in (json.loads(line[5:]) for line in page.facts(folder).splitlines())}
    rounds = rounds_of(folder)
    assert facts["hundred-held"]["value"] == facts["hundred-held"]["n"] == len(rounds)
    for name, silent in ("asks", "silent_ms"), ("listens", "listener_silent_ms"):
        waits = [one[silent] for one in rounds]
        fact = facts[f"hundred-{name}-silent-s"]
        assert (fact["value"], fact["worst"]) == (statistics.median(waits) / 1000, max(waits) / 1000)


def test_a_round_that_did_not_hold_is_not_counted_as_held(tmp_path):
    for file in "rounds.jsonl", "own-count.txt":
        (tmp_path / file).write_bytes((SERIES[0] / file).read_bytes())
    said = tmp_path / "second-count.txt"
    said.write_text((SERIES[0] / said.name).read_text().replace("\nHELD\n", "\nLOST\n"))
    with pytest.raises(SystemExit):
        page.facts(tmp_path)


def test_the_page_says_what_each_of_the_three_programs_said():
    folder = PLAYED / "hundred-1"
    own, second = (folder / "own-count.txt").read_text(), (folder / "second-count.txt").read_text()
    third, rounds = lzma.open(folder / "third-count.txt.xz", "rt").read(), rounds_of(folder)
    said = {"the loop": [], "the second": [], "the third": []}
    for name, silent in ("asks", "silent_ms"), ("listens", "listener_silent_ms"):
        waits = [one[silent] for one in rounds]
        said["the loop"] += [re.search(rf"^{name}: HELD: (\S+) lines", own, re.M)[1], min(waits), statistics.median(waits), max(waits)]
        lines, least, most, middle = re.search(rf"The connection that {name}: (\S+) lines.*\n  100 silences at a panic, from (\S+) to (\S+) ms, "
                                               r"the middle (\S+)\. ", second).groups()
        said["the second"] += [lines, least, middle, most]
        said["the third"] += [re.search(rf"^{name} rows=(\d+) .* missing=0 duplicate=0 ", third, re.M)[1],
                              *re.search(rf"^{name} lines ms .* min/median/max=(\S+)/(\S+)/(\S+) ", third, re.M).groups()]
    for who, numbers in said.items():
        row, = re.findall(rf"^\| {who} [^|]*\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|", (PLAYED / "README.md").read_text(), re.M)
        assert re.findall(r"[\d,]*\d", " ".join(row)) == [f"{int(float(str(one).replace(',', '')) + 0.5):,}" for one in numbers]
    assert own.count("HELD") == 2 and second.endswith("\nHELD\n") and third.endswith("HELD through 100\n")
