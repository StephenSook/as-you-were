"""A round of anew.sh passes only with all its parts, all its ways and every attempt."""

import copy
import json
import pathlib
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import anew

ROUND = HERE.parents[1] / "results" / "net" / "anew-3"
SERVERS = ["62", "60"]


@pytest.fixture
def played():
    """A real round that passed."""
    programs = [json.loads(line) for line in (ROUND / "programs.txt").read_text().splitlines()]
    return json.loads((ROUND / "told.json").read_text()), programs


def test_a_round_with_everything_passes_and_one_with_a_loss_does_not(played):
    assert anew.judge(*played, SERVERS)[1] == []
    second = ROUND.parent / "anew-2"
    command = [sys.executable, "-I", HERE / "anew.py", "judge", second / "told.json", second / "programs.txt", *SERVERS]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    assert (done.returncode, done.stdout.splitlines()[-1]) == (1, "FAIL"), done


def test_an_empty_record_is_no_pass(played):
    told, programs = played
    assert anew.judge({}, programs, SERVERS)[1]
    assert anew.judge(told, [], SERVERS)[1]
    assert anew.judge({}, [], SERVERS)[1]


def test_each_part_and_each_way_has_to_be_there(played):
    told, programs = played
    for name in told:
        assert anew.judge({one: part for one, part in told.items() if one != name}, programs, SERVERS)[1], name
        for way in anew.HELD + anew.NEW:
            less = copy.deepcopy(told)
            del less[name][way]
            assert anew.judge(less, programs, SERVERS)[1], (name, way)
    for at in range(len(programs)):
        assert anew.judge(told, programs[:at] + programs[at + 1 :], SERVERS)[1], programs[at]


def test_each_way_has_to_feel_the_cut(played):
    told, programs = played
    for way in anew.HELD + anew.NEW:
        less = copy.deepcopy(told)
        less["planted"][way] = less["still"][way]
        assert anew.judge(less, programs, SERVERS)[1], way


def test_an_attempt_of_the_machine_that_never_came_is_counted():
    def failed(*arrived):
        return [error for *_, error in anew.by_numbers(list(arrived), 10.0) if error]

    whole = [(9.0, 1, 0.0, 0), (9.1, 2, 0.01, 0), (9.2, 3, 0.01, 0), (10.1, 4, 0.01, 0)]
    assert failed(*whole) == []
    assert failed(whole[0], whole[2], whole[3]) == ["number 2 never came"]
    # One that only took longer than those after it has come.
    assert failed(whole[0], whole[2], whole[1], whole[3]) == []
    # Without one after the end the last ones can be missing.
    assert len(failed(*whole[:3])) == 1
    assert len(failed()) == 1


def test_an_attempt_that_has_not_ended_is_a_failed_one():
    assert anew.new_ones([(1.0, 0.0, 0, "it has not ended")], 0.0, 2.0)["failed"] == 1
