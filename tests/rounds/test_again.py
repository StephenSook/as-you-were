"""What again.py writes about kept crashes comes out of their raw files, not out of what was written before."""
import json
from pathlib import Path
import shutil

import pytest

import again

RESULTS = Path(__file__).resolve().parents[2] / "results"


@pytest.fixture
def two(tmp_path):
    """One crash that the judges cannot decide and that was set aside, and one after which the machine went on."""
    for name in ("superseded/vx-a-2", "vx/e-2"):
        shutil.copytree(RESULTS / name / "judged", tmp_path / name / "judged")
    return tmp_path / "vx"


def facts(text):
    return {f["id"]: f["value"] for f in (json.loads(line[5:]) for line in text.splitlines() if line.startswith("FACT "))}


def test_the_silence_and_the_wait_after_it_are_two_numbers(two, checker):
    """A request that was on its way in the crash waits for the whole silence. It says nothing of what came later."""
    text = again.again(two, checker)
    assert facts(text) == {"vx-silence-e-2": 2486, "vx-later-e-2": 951, "vx-went-on": 1}


def test_a_crash_that_was_set_aside_still_counts(two, checker):
    text = again.again(two, checker)
    assert [line.split()[:3] for line in text.splitlines() if line.startswith(("a-2", "e-2"))] == [
        ["a-2*", "INCOMPLETE", "INCOMPLETE"], ["e-2", "PASS", "PASS"]]
    assert '"value": 1, "unit": "crashes after which the machine went on, as both judges say", "n": 2' in text


def test_a_caller_that_stopped_asking_says_nothing_of_later(two, checker, monkeypatch):
    monkeypatch.setattr(again, "UNTIL", 60_000)
    assert "vx-later-e-2" not in facts(again.again(two, checker))


def test_a_lost_answer_is_seen(two, checker):
    answers, = (two / "e-2/judged").glob("*-panic/guest.jsonl")
    lines = answers.read_text().splitlines(keepends=True)
    answers.write_text("".join(lines[:60] + lines[61:]))
    assert facts(again.again(two, checker)) == {"vx-went-on": 0}


def test_a_number_that_somebody_typed_is_seen(two):
    again.main(two, False)
    again.main(two, True)
    file = two / "again.txt"
    file.write_text(file.read_text().replace("2486", "1486"))
    with pytest.raises(SystemExit, match="differs"):
        again.main(two, True)


def test_a_folder_without_a_crash(tmp_path, checker):
    with pytest.raises(ValueError, match="no crash"):
        again.again(tmp_path, checker)
