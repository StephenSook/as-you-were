# SPDX-License-Identifier: Apache-2.0
"""tests/chain/hours.py: the line at the top and the times by the hour of a long row, from its files, also when it ended badly."""
import json
import lzma
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
TEN = ROOT / "results/again/beacon/ten"
AT_10 = "LOST in round 10 at 05:20:11.396 UTC: the connection that asks ended: ConnectionResetError"


def said(folder):
    done = subprocess.run([sys.executable, "-I", ROOT / "tests/chain/hours.py", folder], capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def line(folder):
    code, text = said(folder)
    assert code == 0, text
    first = text.splitlines()[0]
    assert first.startswith("**") and first.endswith("**")
    return first.strip("*")


def lines(name):
    return [json.loads(one) for one in (TEN / name).read_text().splitlines()]


def write(folder, name, its):
    (folder / name).write_text("".join(json.dumps(one) + "\n" for one in its))


def later(seconds, first=6):
    """The draws of the ten, but from this crash on they came that much later."""
    return [dict(one, **{moment: one[moment] + seconds for moment in ("named", "due", "came")}) if one["crash"] >= first else one for one in lines("draws.jsonl")]


def third(folder, text):
    (folder / "third-count.txt.xz").write_bytes(lzma.compress(text.encode()))


@pytest.fixture
def row(tmp_path):
    """The third ten, but its crashes 6 to 10 came 71 minutes later, and it was asked for 1.2 hours."""
    folder = tmp_path / "row"
    shutil.copytree(TEN, folder)
    write(folder, "draws.jsonl", later(71 * 60))
    (folder / "meta.json").write_text(json.dumps(dict(json.loads((TEN / "meta.json").read_text()), hours=1.2, crashes_asked=100000)))
    return folder


@pytest.fixture
def lost(row):
    """The same, but the tenth crash took the machine: the loop has nine of them, and nobody says that it held."""
    write(row, "rounds.jsonl", lines("rounds.jsonl")[:9])
    (row / "stopped.txt").write_text(AT_10 + "\n")
    for name in ("own-count.txt", "second-count.txt"):
        (row / name).write_text((TEN / name).read_text().replace("HELD", "LOST"))
    third(row, "Uncertain panic 10 listens return time unknown\nLOST panic 10, asks ConnectionResetError\n")
    return row


def table(text):
    return [[cell.strip() for cell in one.strip("|").split("|")] for one in text.splitlines() if one.startswith("| ") and one[2].isdigit()]


# ---- Rows that went well.

def test_a_row_that_the_clock_ended_says_so_in_one_line(row):
    assert line(row) == ("10 crashes in 1 h 16 min, and the machine and both connections went on through all of them. "
                         "The server was protected again after each one and whole after 10 of 10. The clock ended the row.")


def test_a_row_that_had_all_its_crashes_does_not_name_the_clock():
    assert line(TEN).endswith("whole after 10 of 10. It had all the crashes that were asked for.")


def test_a_row_that_ended_with_no_reason_in_its_files_says_that(row):
    (row / "meta.json").write_text(json.dumps(dict(json.loads((row / "meta.json").read_text()), hours=24)))
    assert line(row).endswith("Its files do not say why it ended.")


def test_minutes_are_told_so_that_no_row_is_rounded_up_to_its_end(row):
    write(row, "draws.jsonl", later(23 * 3600 + 53 * 60))
    assert line(row).startswith("10 crashes in 23 h 58 min, ")


def test_each_hour_has_its_crashes_and_its_times(row):
    # Hour, crashes, silence: middle and most, protected again: middle and most, most that stays away, not whole
    assert [one[:8] for one in table(said(row)[1])] == [["1", "5", "1,700", "1,879", "5.9", "8.7", "352", "0"], ["2", "5", "1,692", "1,756", "5.4", "5.8", "256", "0"]]


def test_an_hour_without_a_crash_is_not_left_out(row):
    write(row, "draws.jsonl", later(3 * 3600))
    assert [one[:2] for one in table(said(row)[1])] == [["1", "5"], ["2", "0"], ["3", "0"], ["4", "5"]]


def test_a_server_that_was_not_whole_is_counted_in_the_line_and_in_its_hour(row):
    write(row, "rounds.jsonl", [dict(one, wrong=["one processor more is missing"] if one["crash"] in (2, 7) else []) for one in lines("rounds.jsonl")])
    assert "whole after 8 of 10" in line(row) and [one[7] for one in table(said(row)[1])] == ["1", "1"]


# ---- Rows that a fault ended.

def test_the_crash_that_ended_the_row_is_counted_and_is_not_among_those_that_held(lost):
    first = line(lost)
    assert first == ("10 crashes in 1 h 16 min: the program that played them counted 9 as held, and then the row ended. The server was protected again after each of the 9 and whole after 9 of 9. "
                     f"It wrote: {AT_10}. It calls a crash a round. "
                     "Of the three counts the loop's own says LOST, the second says LOST, the third says LOST.")
    assert "went on through all" not in first and "clock" not in first


def test_a_fault_at_the_first_crash_has_its_line_too(lost):
    write(lost, "draws.jsonl", lines("draws.jsonl")[:1])
    (lost / "rounds.jsonl").unlink()
    (lost / "panics.txt").write_text((TEN / "panics.txt").read_text().splitlines()[0] + "\n")
    (lost / "stopped.txt").write_text("LOST in round 1 at 04:03:40.001 UTC: no line came\n")
    code, text = said(lost)
    assert code == 0 and text.startswith("**1 crash in 0 h 0 min: the program that played them counted 0 as held, and then the row ended. It wrote: LOST in round 1 at 04:03:40.001 UTC: no line came. ")
    assert table(text) == [] and "longest silence" not in text


def test_a_row_that_ended_before_its_first_crash_has_its_line_too(lost):
    for name in ("rounds.jsonl", "draws.jsonl", "own-count.txt", "second-count.txt", "third-count.txt.xz"):
        (lost / name).unlink()
    (lost / "panics.txt").write_text("")
    (lost / "stopped.txt").write_text("NOT BEGUN in round 1 at 04:03:01.001 UTC: the machine does not answer\n")
    first = line(lost)
    assert first.startswith("0 crashes, and then the row ended. It wrote: NOT BEGUN in round 1 at 04:03:01.001 UTC: the machine does not answer. ")
    assert first.endswith("Of the three counts the loop's own is not there, the second is not there, the third is not there.")


def test_a_row_that_was_stopped_from_outside_has_its_line_without_the_files_of_its_end(row):
    for name in ("own-count.txt", "second-count.txt", "third-count.txt.xz", "meta.json", "whole.txt"):
        (row / name).unlink()
    first = line(row)
    assert first.startswith("10 crashes in 1 h 16 min: the program that played them counted 10 as held, and then the row ended. ") and "Its files do not say why it ended." in first and "went on through all" not in first
    assert "the loop's own is not there, the second is not there, the third is not there" in first


def test_a_row_whose_unit_was_ended_has_its_crashes_from_the_file_beside_it(row):
    """chain.sh puts panics.txt into the folder at its end. When it was ended itself, the file is still beside the folder."""
    for name in ("own-count.txt", "second-count.txt", "third-count.txt.xz", "meta.json", "whole.txt"):
        (row / name).unlink()
    (row / "panics.txt").rename(row.parent / "row.panics")
    assert line(row).startswith("10 crashes in 1 h 16 min: the program that played them counted 10 as held, and then the row ended. ")


def test_a_row_without_any_file_of_its_panics_does_not_say_that_there_were_none(row):
    (row / "panics.txt").unlink()
    first = line(row)
    assert first.startswith("At least 10 crashes in 1 h 16 min: the program that played them counted 10 as held, and then the row ended. ") and "went on through all" not in first
    assert "The file with the panics of the console is not there." in first


def test_a_counter_that_could_not_count_is_not_said_to_have_counted_a_loss(lost):
    (lost / "second-count.txt").write_text("NOT COUNTED: FileNotFoundError: numbers.txt\n")
    third(lost, "Run row\nNOT KNOWN bad numbers.txt.gz, no end\n")
    assert line(lost).endswith("Of the three counts the loop's own says LOST, the second says NOT COUNTED: FileNotFoundError: numbers.txt, the third says NOT KNOWN bad numbers.txt.gz, no end.")


def test_a_crash_that_waited_for_the_beacon_is_timed_when_it_came(row):
    """The last number was named shortly before the hours were over, and it came 500 s late."""
    draws, rounds = later(71 * 60), lines("rounds.jsonl")
    draws[-1]["came"] = draws[-1]["due"] + 500
    rounds[-1]["late_s"] = round(500 - 2 - draws[-1]["pause"], 1)
    write(row, "draws.jsonl", draws)
    write(row, "rounds.jsonl", rounds)
    first = line(row)
    assert first.startswith("10 crashes in 1 h 25 min, ") and first.endswith("The clock ended the row.")
    write(row, "rounds.jsonl", rounds[:9])  # The same crash, when it took the machine and has no entry.
    (row / "stopped.txt").write_text(AT_10)
    assert line(row).startswith("10 crashes in 1 h 25 min: ")


@pytest.mark.parametrize("name, says", [("own-count.txt", "the loop's own says LOST, the second says HELD, the third says HELD"), ("second-count.txt", "the loop's own says HELD, the second says LOST, the third says HELD"),
                                        ("third-count.txt.xz", "the loop's own says HELD, the second says HELD, the third says LOST")])
def test_one_counter_that_says_lost_is_enough_to_say_so(row, name, says):
    if name == "third-count.txt.xz":
        third(row, "LOST panic 4, listens a line twice\n")
    else:
        (row / name).write_text((TEN / name).read_text().replace("HELD", "LOST", 1) if name == "own-count.txt" else (TEN / name).read_text().replace("\nHELD\n", "\nLOST\n"))
    first = line(row)
    assert "went on through all" not in first and says in first


def test_a_third_counter_that_is_missing_or_counted_fewer_crashes_is_told(row):
    third(row, "HELD through 9\n")
    assert "went on through all" not in line(row) and "the third says HELD through 9 of 10" in line(row)
    (row / "third-count.txt.xz").unlink()
    assert "went on through all" not in line(row) and "the third is not there" in line(row)


def test_a_panic_that_the_loop_did_not_play_is_no_row_that_held(row):
    with (row / "panics.txt").open("a") as file:
        file.write("1 2 A\n")
    assert line(row).startswith("11 crashes in 1 h 16 min: the program that played them counted 10 as held, and then the row ended. ")


def test_a_row_that_the_beacon_ended_says_so_although_all_was_held(row):
    (row / "stopped.txt").write_text("LOST in round 11 at 05:31:02.000 UTC: TimeoutError: no answer of the beacon for 600 s after round 35209999 was due\n")
    first = line(row)
    assert first.startswith("10 crashes in 1 h 16 min: the program that played them counted 10 as held, and then the row ended. ")
    assert "no answer of the beacon for 600 s" in first and first.endswith("the loop's own says HELD, the second says HELD, the third says HELD.")


def test_a_last_crash_that_the_loop_did_not_finish_is_not_counted_as_held(row):
    write(row, "rounds.jsonl", lines("rounds.jsonl")[:9])  # All three counters say HELD, for the connections were open. The server was not looked at any more.
    first = line(row)
    assert first.startswith("10 crashes in 1 h 16 min: the program that played them counted 9 as held, and then the row ended. ") and "Its files do not say why it ended." in first


def test_the_longest_silence_of_a_lost_row_is_said_of_the_crashes_that_held(lost, row):
    assert "The longest silence at the 9 crashes that held was 1,879 ms, at crash 1, 04:03:39.417 UTC." in said(lost)[1]


# ---- The beacon.

def test_the_longest_wait_for_the_beacon_is_told_and_a_wrong_draw_is_named(row):
    draws = lines("draws.jsonl")  # The moments of the real row, because each number has its own.
    write(row, "draws.jsonl", draws)
    assert "Of the numbers of the beacon that came, the longest wait was 0.25 s after one was due, and 0 questions had no answer. 10 draws, none wrong." in said(row)[1]
    draws[3]["pause"] += 1
    draws[4]["missed"] = 2
    write(row, "draws.jsonl", draws)
    assert "2 questions had no answer. 10 draws, wrong: crash 4" in said(row)[1]


def test_rounds_and_draws_that_do_not_fit_together_are_no_table(row):
    write(row, "rounds.jsonl", lines("rounds.jsonl")[1:])
    code, text = said(row)
    assert code != 0 and "the rounds and the draws do not fit together" in text and "|" not in text
