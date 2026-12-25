"""The starts of results/started-twice, counted again from what each one wrote down, and the same with one thing in it changed."""
import collections
from pathlib import Path
import shutil

import pytest

import started_sum

RECORDED = Path(__file__).resolve().parents[2] / "results/started-twice"


@pytest.fixture
def raw(tmp_path):
    return started_sum.unpacked(RECORDED, tmp_path / "raw")


def change(path, old, new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def test_the_recorded_starts_are_counted_again(raw):
    assert started_sum.starts(raw) == (RECORDED / "starts.txt").read_text()
    assert started_sum.differs(raw, RECORDED) == []


def test_how_often_the_program_was_started(raw):
    """A program that finds its port in use was started a second time: nothing else in the machine takes that port."""
    counted = collections.Counter()
    for line in started_sum.starts(raw).splitlines()[1:]:
        _, side, _, drive, runs, _, used, *_ = line.split(" | ")
        counted[side, drive, "twice" if used == "yes" or runs == "2" else {"1": "once"}[runs]] += 1
    assert counted == {("virtax alone", "slow", "twice"): 10, ("our build", "slow", "once"): 10,
                       ("virtax alone", "fast", "once"): 10, ("our build", "fast", "once"): 10}


@pytest.mark.parametrize("name,old,new", [
    ("o2-play-1-slow/said", "=== /started\n", "=== /started\n01234567-89ab-cdef-0123-456789abcdef\n"),
    ("s1-1-slow/said", "did not answer within", "answered within"),
    ("s1-1-fast/said", "took_ms=", "took_ms=1"),
    ("d1-1-slow/result", "the machine is stopped", "the machine is running")])
def test_one_changed_line_of_a_start_is_seen(raw, name, old, new):
    change(raw / "slow" / name, old, new)
    try:
        said = started_sum.starts(raw)
    except ValueError as error:
        assert name.split("/")[0] in str(error)
    else:
        assert said != (RECORDED / "starts.txt").read_text()
    assert started_sum.differs(raw, RECORDED)


def test_a_second_start_in_the_log_of_our_build_is_seen(raw):
    change(raw / "slow/o2-play-1-slow/said", "INFO the command runs", "INFO the command runs INFO the command runs")
    with pytest.raises(ValueError, match="o2-play-1-slow"):
        started_sum.starts(raw)


@pytest.mark.parametrize("name", ["slow/s1-3-fast", "slow/o2-door-5-slow"])
def test_a_start_that_is_missing_is_refused(raw, name):
    shutil.rmtree(raw / name)
    with pytest.raises(ValueError, match="40"):
        started_sum.starts(raw)


def test_one_start_more_than_the_series_has_is_refused(raw):
    shutil.copytree(raw / "slow/s1-3-fast", raw / "slow/s1-6-fast")
    with pytest.raises(ValueError, match="40"):
        started_sum.starts(raw)


def test_what_a_start_printed_and_the_two_beside_them_are_those_of_the_archive(raw):
    change(raw / "o2-extra.txt", "RESULT", "result")
    change(raw / "slow/d1-2-fast.txt", "RESULT", "RESULT ")
    assert {"restart-and-sleep.txt", "plays/d1-2-fast.txt"} <= set(started_sum.differs(raw, RECORDED))
