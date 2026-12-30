"""A list of runs that was written before they began, held against the runs that a folder shows. Both ways."""
import json
from pathlib import Path

import pytest

import ordered

RESULTS = Path(__file__).resolve().parents[2] / "results"
LISTS = [RESULTS / name / "orders.txt" for name in ("cluster-ours", "one-of-three")] + sorted(
    p for p in RESULTS.glob("three-*/orders.txt") if p.parent.name != "three-disks")  # That one is a plan.
TEXT = """How these runs were ordered. 24 December 2026, times in UTC.
The list was written at 10:00:01.500, before the first one began:

  a/one ours NEW release
  a/two ours NEW release
  a/three plain NEW

What the program wrote down:

  10:00:02 a/one begins, load 0.00
  10:05:00 a/one ended with 0
  10:05:10 a/two begins, load 0.00
  10:09:00 a/two ended with 1

  a/three is not here: it did not begin
"""


def show(folder, name, called, made):
    machines = [dict(name=f"{called}-{i}", phase="running", made=f"2026-12-24T{made}.{i}Z") for i in range(1, 9)]
    # The machine that was made from a point has no name of its own.
    machines.append(dict(name="", phase="running", made=f"2026-12-24T{made}.9Z"))
    (folder / name).mkdir(parents=True)
    (folder / name / "control.jsonl").write_text(json.dumps(dict(when="before", said={"ctl-1": dict(machine=machines)})) + "\n")


@pytest.fixture
def series(tmp_path):
    (tmp_path / "orders.txt").write_text(TEXT)
    show(tmp_path, "1", "one", "10:01:00")
    show(tmp_path, "2", "two", "10:06:00")
    return tmp_path


def test_each_run_is_found_in_the_list_and_each_of_the_list_is_accounted_for(series):
    assert ordered.match(series) == {"1": ("a/one", 0), "2": ("a/two", 1)}


@pytest.mark.parametrize("old,new,words", [
    ("  a/three is not here: it did not begin\n", "", "does not say where a/three is"),
    ("  a/two ours NEW release\n", "", "a/two"),
    ("  a/two ours", "  a/one ours", "ordered twice"),
    ("10:05:10 a/two begins", "10:07:10 a/two begins", "2 is no run that"),
    ("a/three is not here", "a/two is not here", "2 is no run that"),
    ("at 10:00:01.500", "at 10:00:03.500", "1 is no run that"),
    ("at 10:00:01.500", "earlier", "nobody knows when"),
    ("24 December", "23 December", "is no run that")])
def test_a_list_that_says_something_else_is_refused(series, old, new, words):
    assert TEXT.count(old) == 1
    (series / "orders.txt").write_text(TEXT.replace(old, new))
    with pytest.raises((ValueError, KeyError), match=words):
        ordered.match(series)


def past_midnight(series, line="  From here on it is 25 December 2026.\n"):
    """The second run begins one day later, and its machines were made then."""
    text = (series / "orders.txt").read_text()
    late = text.replace("  10:05:10 a/two begins", line + "  00:05:10 a/two begins").replace("10:09:00 a/two", "00:09:00 a/two")
    assert late.count("00:0") == text.count("00:0") + 2 and line in late
    (series / "orders.txt").write_text(late)
    path = series / "2/control.jsonl"
    path.write_text(path.read_text().replace("2026-12-24T10:06", "2026-12-25T00:06"))


def test_a_list_can_go_on_after_midnight(series):
    past_midnight(series)
    assert ordered.match(series) == {"1": ("a/one", 0), "2": ("a/two", 1)}


@pytest.mark.parametrize("line,words", [
    ("", "2 is no run that"), ("  From here on it is 26 December 2026.\n", "2 is no run that"),
    ("  From here on it is 24 December 2026.\n", "does not come after"), ("  From here on it is 23 December 2026.\n", "does not come after")])
def test_another_day_has_to_be_said_and_it_has_to_be_the_right_one(series, line, words):
    past_midnight(series, line)
    with pytest.raises(ValueError, match=words):
        ordered.match(series)


def test_a_run_that_nobody_ordered_is_refused(series):
    show(series, "3", "one", "10:20:00")
    with pytest.raises(ValueError, match="3 is no run that"):
        ordered.match(series)


def test_a_run_that_is_shown_twice_is_refused(series):
    show(series, "3", "one", "10:01:00")
    with pytest.raises(ValueError, match="is no run that"):
        ordered.match(series)


def test_a_run_that_was_left_out_is_noticed(series):
    (series / "2/control.jsonl").unlink()
    with pytest.raises(ValueError, match="does not say where a/two is"):
        ordered.match(series)


def test_two_folders_can_share_a_list(tmp_path):
    (tmp_path / "orders.txt").write_text(TEXT)
    show(tmp_path / "ours", "1", "one", "10:01:00")
    show(tmp_path / "plain", "1", "two", "10:06:00")
    assert ordered.match(tmp_path / "ours") == {"1": ("a/one", 0)}
    assert ordered.match(tmp_path / "plain") == {"1": ("a/two", 1)}


LATER = """24 December 2026
written at 11:00:00.500
  b/four ours NEW release
  11:00:01 b/four begins
  11:05:00 b/four ended with 0
"""


@pytest.fixture
def three(tmp_path):
    """Two series that share a list, and one that was ordered later and has its own beside it."""
    (tmp_path / "orders.txt").write_text(TEXT)
    show(tmp_path / "ours", "1", "one", "10:01:00")
    show(tmp_path / "plain", "1", "two", "10:06:00")
    show(tmp_path / "later", "1", "four", "11:01:00")
    (tmp_path / "later/orders.txt").write_text(LATER)
    return tmp_path


def test_a_series_with_a_list_of_its_own_is_held_against_that_one(three):
    assert {name: ordered.match(three / name) for name in ("ours", "plain", "later")} == {
        "ours": {"1": ("a/one", 0)}, "plain": {"1": ("a/two", 1)}, "later": {"1": ("b/four", 0)}}
    show(three / "later", "2", "five", "11:02:00")
    with pytest.raises(ValueError, match="2 is no run that .*later.orders.txt has"):
        ordered.match(three / "later")


@pytest.mark.parametrize("asked", ["ours", "plain", "later"])
def test_a_series_that_no_list_knows_is_refused(three, asked):
    """Whichever of them is asked about. Else a run could be shown there that nobody ordered."""
    (three / "later/orders.txt").unlink()
    with pytest.raises(ValueError, match="later.1 is no run that"):
        ordered.match(three / asked)


def test_a_list_of_its_own_takes_no_run_out_of_the_shared_one(three):
    """One that ended badly could go there."""
    (three / "plain/1").rename(three / "later/2")
    with pytest.raises(ValueError, match="does not say where a/two is"):
        ordered.match(three / "ours")


def test_without_a_list_there_is_nothing_to_say(tmp_path):
    show(tmp_path, "1", "one", "10:01:00")
    assert ordered.match(tmp_path) is None


def test_a_list_with_columns_and_one_that_takes_its_place(tmp_path):
    """As the 28 runs of tests/rounds/died.py were ordered: the first list was held back as a whole."""
    (tmp_path / "orders.txt").write_text("""How these runs were ordered. 26 December 2026.
The list, written at 09:47:07.973 with the tests of commit aaaaaaaaa, before its first run began.
  plain/triple-1       ways NEW triple            expected: the server starts again
  ours/triple-1        page NEW triple    release expected: the server starts again
  plain/triple-1 was held back: the test looked for another word
  ours/triple-1 was held back: the test looked for another word
The list, written at 10:23:10.343 with the tests of commit bbbbbbbbb, before its first run began.
  ours/triple-1        ways NEW triple    release expected: the server starts again
""")
    assert ordered.read(tmp_path / "orders.txt") == {"ours/triple-1": dict(written="2026-12-26T10:23:10.343", tests="bbbbbbbbb")}


def test_the_recorded_lists_can_be_read():
    assert all(run.get("why") or run["code"] == 0 for place in LISTS for run in ordered.read(place).values())


def test_machines_that_a_run_left_behind_are_not_those_of_the_next(series):
    path = series / "2/control.jsonl"
    row = json.loads(path.read_text().splitlines()[0])
    row["said"]["ctl-1"]["machine"].append(dict(name="one-1", phase="stopped", made="2026-12-24T07:00:00.1Z"))
    path.write_text(json.dumps(row) + "\n")
    assert ordered.match(series)["2"] == ("a/two", 1)
    row["said"]["ctl-1"]["machine"][-1]["phase"] = "running"
    path.write_text(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="machines of 2 runs"):
        ordered.match(series)


def test_a_run_that_was_held_back_can_be_ordered_again(tmp_path):
    text = """24 December 2026
written at 08:00:00.1, tests of commit 1111111
  a-1 elsewhere NEW
  b-1 elsewhere NEW
  08:00:01 a-1 begins
  08:00:09 a-1 ended with 2
  b-1 was held back: something was wrong with a-1
written at 09:00:00.1, tests of commit 2222222
  b-1 elsewhere NEW
  09:00:01 b-1 begins
  09:00:09 b-1 ended with 0
"""
    (tmp_path / "orders.txt").write_text(text)
    assert {name: run["tests"] for name, run in ordered.read(tmp_path / "orders.txt").items()} == {"a-1": "1111111", "b-1": "2222222"}
    (tmp_path / "orders.txt").write_text(text.replace("  b-1 was held", "  a-1 was held"))
    with pytest.raises(ValueError, match="a-1 began"):
        ordered.read(tmp_path / "orders.txt")
