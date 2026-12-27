"""The longest wait of a connection that was open at the crash: the kept list is what the files say, and a round that cannot say
it is an error."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

import longest_wait

ROOT = Path(__file__).resolve().parents[2]
SERIES = ROOT / "results/rented-3"


@pytest.fixture
def copy(tmp_path):
    for part in ("old-connection", "judged"):
        shutil.copytree(SERIES / "e-2" / part, tmp_path / "e-2" / part)
    return tmp_path / "e-2"


def change(path, new):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    path.write_text("".join(json.dumps(row) + "\n" for row in new(rows)), encoding="utf-8")


@pytest.mark.parametrize("series", ["rented-2", "rented-3"])
def test_the_kept_list_is_what_the_files_say(series):
    folder = ROOT / "results" / series
    run = subprocess.run([sys.executable, "-I", ROOT / "tests/rounds/longest_wait.py", folder], capture_output=True, text=True)
    assert run.returncode == 0 and run.stdout == (folder / "longest-wait.txt").read_text(), run.stderr


def test_the_wait_of_the_old_connection_is_the_one_that_the_round_was_told():
    for name in ("rented-2/b-1", "rented-2/b-2", "rented-2/b-3", "rented-3/e-1", "rented-3/e-2", "rented-3/e-3"):
        folder = ROOT / "results" / name
        said = (folder / "old.txt").read_text(encoding="utf-8")
        assert f"silent for {longest_wait.look(folder)[1] / 1000:.2f} s until" in said


def test_an_answer_that_is_missing_is_an_error(copy):
    assert longest_wait.look(copy) == (2036, 3450)
    change(copy / "old-connection/rows.jsonl", lambda rows: [row for row in rows if row[:1] != ["old"] or row[2] != 3000])
    with pytest.raises(longest_wait.Broken, match="not asked over one connection to the end"):
        longest_wait.look(copy)


def test_a_connection_without_its_end_is_an_error(copy):
    change(copy / "old-connection/rows.jsonl", lambda rows: rows[:-1])
    with pytest.raises(longest_wait.Broken, match="not asked over one connection to the end"):
        longest_wait.look(copy)


def test_a_machine_that_did_not_go_on_has_no_wait(copy):
    change(copy / "judged/rounds.jsonl", lambda rows: [dict(row, verdict="FAIL") if row["case"] == "panic" else row for row in rows])
    with pytest.raises(longest_wait.Broken, match="did not go on"):
        longest_wait.look(copy)


def test_a_folder_without_such_a_round_is_an_error(tmp_path):
    with pytest.raises(longest_wait.Broken, match="no round with an old connection"):
        longest_wait.main(tmp_path)
