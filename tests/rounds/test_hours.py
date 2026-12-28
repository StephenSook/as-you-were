# SPDX-License-Identifier: Apache-2.0
"""tests/chain/hours.py: the line at the top and the times by the hour of a long row, from its files."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
TEN = ROOT / "results/again/beacon/ten"


def said(folder):
    done = subprocess.run([sys.executable, "-I", ROOT / "tests/chain/hours.py", folder], capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


@pytest.fixture
def row(tmp_path):
    """The third ten, but its crashes 6 to 10 came 71 minutes later. Changes what a test wants changed."""
    folder = tmp_path / "row"
    shutil.copytree(TEN, folder)

    def change(name, make=None, later=71 * 60):
        its = [json.loads(line) for line in (TEN / name).read_text().splitlines()]
        for one in its:
            if name == "draws.jsonl" and one["crash"] > 5:
                for moment in ("named", "due", "came"):
                    one[moment] += later
        its = make(its) if make else its
        (folder / name).write_text("".join(json.dumps(one) + "\n" for one in its))
    change("draws.jsonl")
    meta = json.loads((TEN / "meta.json").read_text())
    (folder / "meta.json").write_text(json.dumps(dict(meta, hours=1.2, crashes_asked=100000)))
    return folder, change


def table(text):
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in text.splitlines() if line.startswith("| ") and line[2].isdigit()]


def test_a_row_that_the_clock_ended_says_so_in_one_line(row):
    code, text = said(row[0])
    assert code == 0 and text.splitlines()[0] == ("**10 crashes in 1.3 hours, and the machine and both connections went on through all of them. "
                                                  "The server was protected again after each one and whole after 10 of 10. The clock ended the row.**")


def test_a_row_that_had_all_its_crashes_does_not_name_the_clock():
    first = said(TEN)[1].splitlines()[0]
    assert first.endswith("whole after 10 of 10. It had all the crashes that were asked for.**") and "clock" not in first


def test_a_row_that_ended_with_no_reason_in_its_files_says_that(row):
    folder, _ = row
    meta = json.loads((folder / "meta.json").read_text())
    (folder / "meta.json").write_text(json.dumps(dict(meta, hours=24)))
    first = said(folder)[1].splitlines()[0]
    assert first.endswith("Its files do not say why it ended.**") and "clock" not in first


def test_each_hour_has_its_crashes_and_its_times(row):
    hours = table(said(row[0])[1])
    # Hour, crashes, silence: middle and most, protected again: middle and most, most that stays away, not whole
    assert [one[:8] for one in hours] == [["1", "5", "1,700", "1,879", "5.9", "8.7", "352", "0"], ["2", "5", "1,692", "1,756", "5.4", "5.8", "256", "0"]]


def test_an_hour_without_a_crash_is_not_left_out(row):
    folder, change = row
    change("draws.jsonl", later=3 * 3600)
    assert [one[:2] for one in table(said(folder)[1])] == [["1", "5"], ["2", "0"], ["3", "0"], ["4", "5"]]


def test_a_row_that_a_fault_ended_says_which_and_never_that_all_was_held(row):
    folder, change = row
    change("rounds.jsonl", lambda its: its[:-1])
    (folder / "stopped.txt").write_text("LOST in round 10 at 05:20:11.396 UTC: the connection that asks ended: ConnectionResetError\n")
    (folder / "second-count.txt").write_text((TEN / "second-count.txt").read_text().replace("\nHELD\n", "\nLOST\n"))
    first = said(folder)[1].splitlines()[0]
    assert first == ("**9 crashes in 1.3 hours, and then the row ended. The server was protected again after each of these and whole after 9 of 9. "
                     "LOST in round 10 at 05:20:11.396 UTC: the connection that asks ended: ConnectionResetError**")
    assert "went on through all" not in first and "clock" not in first


def test_a_counter_that_does_not_say_held_is_heard_even_when_the_clock_ended_the_row(row):
    folder, _ = row
    (folder / "second-count.txt").write_text((TEN / "second-count.txt").read_text().replace("\nHELD\n", "\nLOST\n"))
    first = said(folder)[1].splitlines()[0]
    assert "went on through all" not in first and "A counter does not say HELD" in first


def test_a_server_that_was_not_whole_is_counted_in_the_line_and_in_its_hour(row):
    folder, change = row
    change("rounds.jsonl", lambda its: [dict(one, wrong=["one processor more is missing"] if one["crash"] in (2, 7) else []) for one in its])
    text = said(folder)[1]
    assert "whole after 8 of 10" in text.splitlines()[0] and [one[7] for one in table(text)] == ["1", "1"]


def test_the_longest_wait_for_the_beacon_is_told_and_a_wrong_draw_is_named(row):
    folder, change = row
    change("draws.jsonl", later=0)  # The moments of a real row, because each number has its own.
    text = said(folder)[1]
    assert "The longest wait for a number of the beacon was 0.25 s after it was due, and 0 questions had no answer. 10 draws, none wrong." in text

    def other(its):
        its[3]["pause"] += 1
        its[4]["missed"] = 2
        return its
    change("draws.jsonl", other, later=0)
    text = said(folder)[1]
    assert "2 questions had no answer. 10 draws, wrong: crash 4" in text


def test_rounds_and_draws_that_do_not_fit_together_are_no_table(row):
    folder, change = row
    change("rounds.jsonl", lambda its: its[1:])
    code, text = said(folder)
    assert code != 0 and "the rounds and the draws do not fit together" in text and "|" not in text
