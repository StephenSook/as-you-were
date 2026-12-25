# SPDX-License-Identifier: Apache-2.0
"""What away_sum.py counts, over made-up rounds with a list, and over the recorded ones when there are any."""
import json
from pathlib import Path

import pytest

import away_sum
from test_away import good, stops, written

RECORDED = sorted(path.parent for path in (Path(__file__).resolve().parents[2] / "results/away").glob("*/summary.txt"))
LIST = """How these rounds were ordered. 24 December 2026, times in UTC.
The list was written at 08:00:00.100. Tests of commit 0123abcd.
  ours-1 away NEW release --from 61 --to 62 --seed 1 --settle 30
  ours-2 away NEW release --from 62 --to 61 --seed 2 --settle 0
  08:01:00 ours-1 begins
  08:06:00 ours-1 ended with 0
  08:07:00 ours-2 begins
  08:12:00 ours-2 ended with 1
"""


@pytest.fixture
def series(tmp_path):
    folder = tmp_path / "results/away/ours"
    folder.mkdir(parents=True)
    (folder / "orders.txt").write_text(LIST)
    for name, utc, change in (("ours-1", "2026-12-24T08:01:20Z", None), ("ours-2", "2026-12-24T08:07:20Z", stops)):
        files = good()
        files["meta"].update(utc=utc, seed=1, age=30.0, rest=12.0)
        if change:
            change(files)
        written(folder / name, files)
    return folder


def facts(text):
    rows = [json.loads(line.removeprefix("FACT ")) for line in text.splitlines() if line.startswith("FACT ")]
    return {row["id"]: (row["value"], row["n"]) for row in rows}


def test_a_round_that_stopped_counts_as_one_that_did_not_go_on(series):
    text = away_sum.summary(series)
    had = facts(text)
    assert had["away-ours-went-on"] == (1, 2) and had["away-ours-crash-silent-ms"] == (1950.0, 1)
    assert had["away-ours-new-answered"] == (54, 54) and had["away-ours-own-went-on"] == (0, 1)
    assert "FAIL ours-2: stopped" in text and "virtax refused to move the machine away" in text


def test_a_round_is_left_out_only_with_a_reason_in_the_list(series):
    orders, broke = series / "orders.txt", series / "ours-2/broke_off.txt"
    broke.write_text("no second Linux\n")
    with pytest.raises(ValueError, match="the list says why it broke off"):
        away_sum.summary(series)
    orders.write_text(LIST + "  ours-2 broke off: a server had no second Linux\n")
    text = away_sum.summary(series)
    assert facts(text)["away-ours-went-on"] == (1, 1) and "INCOMPLETE ours-2" in text
    broke.unlink()
    with pytest.raises(ValueError, match="and of no other"):
        away_sum.summary(series)


def test_a_round_that_is_missing_is_noticed(series):
    (series / "orders.txt").write_text(LIST + "  ours-3 away NEW release --from 61 --to 62 --seed 3 --settle 60\n")
    with pytest.raises(ValueError, match="does not say where ours-3 is"):
        away_sum.summary(series)


@pytest.mark.parametrize("folder", RECORDED, ids=lambda path: path.name)
def test_the_recorded_rounds_say_what_their_summary_says(folder):
    assert away_sum.summary(folder) == (folder / "summary.txt").read_text()
