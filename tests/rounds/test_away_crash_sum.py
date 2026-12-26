# SPDX-License-Identifier: Apache-2.0
"""What away_crash_sum.py counts, over made-up rounds with a list, and over the recorded ones when there are any."""
import json
from pathlib import Path

import pytest

import away_crash
import away_crash_sum
from test_away_crash import good, reset, written

RECORDED = sorted(path.parent for path in (Path(__file__).resolve().parents[2] / "results/away-crash").glob("*/summary.txt"))
LIST = """How these rounds were ordered. 24 December 2026, times in UTC.
The list was written at 08:00:00.100. Tests of commit 0123abcd.
  a-1 away-crash NEW --from 61 --to 62 --seed 1
  a-2 away-crash NEW --from 62 --to 61 --seed 2
  08:01:00 a-1 begins
  08:06:00 a-1 ended with 0
  08:07:00 a-2 begins
  08:12:00 a-2 ended with 1
"""


@pytest.fixture
def series(tmp_path, monkeypatch):
    folder, packets = tmp_path / "results/away-crash/a", {}
    folder.mkdir(parents=True)
    (folder / "orders.txt").write_text(LIST)
    for name, utc, (files, got) in (("a-1", "2026-12-24T08:01:20Z", good()), ("a-2", "2026-12-24T08:07:20Z", reset())):
        files["meta"].update(utc=utc, seed=1, age=30.0, rest=12.0)
        (folder / name).mkdir()
        written(folder / name, files)
        packets[name] = got
    monkeypatch.setattr(away_crash, "packets", lambda path: packets[path.parent.name])
    return folder


def facts(text):
    rows = [json.loads(line.removeprefix("FACT ")) for line in text.splitlines() if line.startswith("FACT ")]
    return {row["id"].removeprefix("away-crash-a-"): (row["value"], row["n"], row["worst"]) for row in rows}


def test_each_round_that_came_to_its_crash_counts(series):
    text = away_crash_sum.summary(series)
    had = facts(text)
    assert had["went-on"] == (1, 2, None) and had["reset"] == (1, 2, None)
    assert had["silent-s"] == (3.1, 1, 3.1) and had["reset-s"] == (19.8, 1, 19.8) and had["missing"][1] == 2
    assert "PASS a-1" in text and "FAIL a-2: bytes_missing connection_ended reset" in text


def test_a_round_is_left_out_only_with_a_reason_in_the_list(series):
    orders, broke = series / "orders.txt", series / "a-2/broke_off.txt"
    broke.write_text("no second Linux\n")
    with pytest.raises(ValueError, match="the list says why it broke off"):
        away_crash_sum.summary(series)
    orders.write_text(LIST + "  a-2 broke off: a server had no second Linux\n")
    had = facts(away_crash_sum.summary(series))
    assert had["went-on"] == (1, 1, None) and had["reset"] == (0, 1, None)
    broke.unlink()
    with pytest.raises(ValueError, match="and of no other"):
        away_crash_sum.summary(series)


def test_a_round_that_is_missing_is_noticed(series):
    (series / "orders.txt").write_text(LIST + "  a-3 away-crash NEW --from 61 --to 62 --seed 3\n")
    with pytest.raises(ValueError, match="does not say where a-3 is"):
        away_crash_sum.summary(series)


@pytest.mark.parametrize("folder", RECORDED, ids=lambda path: path.name)
def test_the_recorded_rounds_say_what_their_summary_says(folder):
    assert away_crash_sum.summary(folder) == (folder / "summary.txt").read_text()
