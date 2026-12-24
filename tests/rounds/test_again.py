"""What again.py writes about kept crashes comes out of their raw files, not out of what was written before."""
import json
from pathlib import Path
import shutil

import pytest

import again
from conftest import renew

RESULTS = Path(__file__).resolve().parents[2] / "results"


@pytest.fixture
def two(tmp_path):
    """One crash that the judges cannot decide and that was set aside, and one after which the machine went on. Their
    files are given the form of today, so this is a test of again.py and no result."""
    for kept, name in (("vx-a-2", "superseded/vx-a-2"), ("vx-e-2", "vx/e-2")):
        renew(crash(shutil.copytree(RESULTS / "superseded" / kept / "judged", tmp_path / name / "judged")))
    return tmp_path / "vx"


def crash(judged):
    folder, = judged.glob("*-panic")
    return folder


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


def test_a_crash_in_an_older_form_is_named_and_makes_no_number(two, checker):
    shutil.copytree(RESULTS / "superseded/vx-g-1/judged", two.parent / "superseded/vx-g-1/judged")
    text = again.again(two, checker)
    assert facts(text) == {"vx-silence-e-2": 2486, "vx-later-e-2": 951, "vx-went-on": 1}
    assert '"n": 2' in text and "than their files have: g-1\n" in text
    shutil.rmtree(two / "e-2")
    shutil.rmtree(two.parent / "superseded/vx-a-2")
    assert facts(again.again(two, checker)) == {}


def test_a_failure_in_an_older_form_still_counts(two, checker):
    kept = shutil.copytree(RESULTS / "superseded/vx-g-1/judged", two / "g-1/judged")
    lose(crash(kept) / "guest.jsonl")
    text = again.again(two, checker)
    assert facts(text)["vx-went-on"] == 1 and '"n": 3' in text


def test_a_round_that_broke_off_is_named_and_makes_no_number(two, checker):
    """The judges have nothing to read then. What became of its machines stands beside it, in words."""
    kept = shutil.copytree(RESULTS / "superseded/vx-memory/judged", two / "memory/judged")
    assert not (crash(kept) / "meta.json").exists()
    text = again.again(two, checker)
    assert [line.split() for line in text.splitlines() if line.startswith("memory")] == [
        ["memory", *["-"] * 6, "broke_off"]]
    assert "Broke off, so the judges have no word on it: memory\n" in text
    assert facts(text) == {"vx-silence-e-2": 2486, "vx-later-e-2": 951, "vx-went-on": 1} and '"n": 2' in text


def lose(answers):
    """One answer in the middle never came."""
    lines = answers.read_text().splitlines(keepends=True)
    answers.write_text("".join(lines[:60] + lines[61:]))


def test_a_caller_that_stopped_asking_says_nothing_of_later(two, checker, monkeypatch):
    monkeypatch.setattr(again, "UNTIL", 60_000)
    assert "vx-later-e-2" not in facts(again.again(two, checker))


def test_a_lost_answer_is_seen(two, checker):
    lose(crash(two / "e-2/judged") / "guest.jsonl")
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
