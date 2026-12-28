"""The waits of a row of crashes: the packets and the rounds say the same, a step that is missing is an error, and the page
says what the files say."""
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

import row_waits

ROOT = Path(__file__).resolve().parents[2]
ROW = ROOT / "results/rented-7/row"


@pytest.fixture
def copy(tmp_path):
    for name in ("rounds.jsonl", "second-linux.txt", "asks.pcap.xz"):
        shutil.copy(ROW / name, tmp_path / name)
    return tmp_path


def change(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert re.search(old, text, re.M), old
    path.write_text(re.sub(old, new, text, count=1, flags=re.M), encoding="utf-8")


def test_an_untouched_copy_reads_as_the_row_itself(copy):
    assert row_waits.look(copy) == row_waits.look(ROW)


def test_a_caller_whose_repeat_came_too_early_waits_for_the_next_one():
    found = row_waits.look(ROW)
    assert found[0]["asked"] == [50, 256, 464, 872, 1736, 3400] and found[0]["silent"] == 3401
    assert [len(row["asked"]) for row in found] == [6, 5, 5, 5, 5, 5]
    # Each repeat comes after about twice the pause before it.
    for row in found:
        pauses = [after - before for before, after in zip(row["asked"], row["asked"][1:])]
        assert all(1.9 < after / before < 2.2 for before, after in zip(pauses[1:], pauses[2:])), pauses


@pytest.mark.parametrize("name", row_waits.STEPS)
def test_a_step_that_is_missing_is_an_error(copy, name):
    # Of the last crash: no later one has the words then.
    text = (copy / "second-linux.txt").read_text(encoding="utf-8")
    at = text.index("---- round 6, ")
    left = re.sub(rf"^.*steps\.txt: +\d+ ms {row_waits.STEPS[name]}\n", "", text[at:], flags=re.M)
    assert left != text[at:]
    (copy / "second-linux.txt").write_text(text[:at] + left, encoding="utf-8")
    with pytest.raises(row_waits.Missing, match=f"{name} is not there"):
        row_waits.look(copy)


def test_another_silence_than_that_of_the_packets_is_an_error(copy):
    change(copy / "rounds.jsonl", r'"silent_ms": 1891\b', '"silent_ms": 1894')
    with pytest.raises(row_waits.Missing, match="crash 2: the packets say 1891 ms, and rounds.jsonl 1894"):
        row_waits.look(copy)


def test_a_crash_without_its_steps_is_an_error(copy):
    change(copy / "second-linux.txt", r"^---- round 3, ", "---- round 33, ")
    with pytest.raises(row_waits.Missing, match="crash 3: second-linux.txt has no steps of it"):
        row_waits.look(copy)


def test_the_list_that_is_written_after_the_comeback_is_not_taken_for_it(copy):
    """The network's program ends with the same word when it writes a list. The first one is of the comeback."""
    text = (copy / "second-linux.txt").read_text(encoding="utf-8")
    parts = re.split(r"(?m)^(?=---- round )", text)
    (copy / "second-linux.txt").write_text("".join(part + '/run/raise/net.txt:{"us":1}\n' if part.startswith("----") else part for part in parts),
                                           encoding="utf-8")
    assert row_waits.look(copy) == row_waits.look(ROW)


def test_the_program_ends_with_an_error_when_a_file_is_missing(copy):
    (copy / "asks.pcap.xz").unlink()
    run = subprocess.run([sys.executable, "-I", ROOT / "tests/rounds/row_waits.py", copy], capture_output=True, text=True)
    assert run.returncode == 1 and "asks.pcap.xz" in run.stderr and not run.stdout


def test_the_page_says_it():
    page = (ROOT / "docs/NUMBERS.md").read_text(encoding="utf-8")
    found = row_waits.look(ROW)
    cells = {name: f"{min(row[name] for row in found):,} to {max(row[name] for row in found):,} ms" for name in ("network", "goes", "own", "modules")}
    for name, what in dict(network="The network is there", goes="The machine goes on", own="The network's own steps, together",
                           modules="Of them, the loading of kernel modules").items():
        line, = (line for line in page.splitlines() if line.startswith(f"| {what} |"))
        assert line.split("|")[4].strip() == cells[name], line
