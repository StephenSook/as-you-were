"""How long a round looked at the old connections after the crash, on made-up times and on the rounds of README.md."""
import json
from pathlib import Path

import pytest

import watched

ROOT = Path(__file__).parents[2]


def round_with(folder, crash, answers):
    folder.mkdir()
    (folder / "events.jsonl").write_text(json.dumps({"step": "panic", "t_ms": crash}) + "\n")
    (folder / "guest.jsonl").write_text("".join(json.dumps({"t_ms": t}) + "\n" for t in answers))
    return folder


def test_it_counts_from_the_end_of_the_silence_to_the_last_answer(tmp_path):
    # An answer that was on its way still comes 50 ms after the crash. That is not the comeback.
    assert watched.watched(round_with(tmp_path / "r", 1000, [100, 900, 1050, 3500, 3700, 9500]), 2450) == 6000


def test_the_same_pause_before_the_crash_is_not_the_silence(tmp_path):
    assert watched.watched(round_with(tmp_path / "r", 9000, [100, 2100, 8950, 10950, 11000]), 2000) == 50


def test_a_machine_that_did_not_answer_again_has_no_number(tmp_path):
    with pytest.raises(ValueError):
        watched.watched(round_with(tmp_path / "r", 1000, [100, 900]), 800)


def test_the_file_says_what_the_raw_files_say(monkeypatch):
    monkeypatch.chdir(ROOT)
    assert watched.TARGET.read_text(encoding="utf-8") == watched.told(Path("results"))
