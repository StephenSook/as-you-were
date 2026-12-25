"""signal/judge.py: a question that only the next one brought up must not pass for one that the machine saw by itself."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
PLANTED = 'Kernel panic - not syncing: planted: processor 1 has a machine\'s at "ring", eventfd_signal_mask+0x0, for the 1th time\n'


def folder(to, late, console=PLANTED, crash_answered=False, boot="b"):
    """late: what the answers after the crash say of when each question came in"""
    said = [{"asked": 1}, {"answer": {"q": 1, "came": {"1": 5.0}, "longest": [0.05, 3.0], "boot": "a"}}, {"asked": 1000}]
    if crash_answered:
        said.append({"answer": {"q": 1000, "came": {"1": 5.0, "1000": 6.0}, "longest": [0.05, 3.0], "boot": "a"}})
    said.append({"asked": 1001})
    said += [{"answer": {"q": 1001 + i, "came": came, "longest": [4.0, 11.0], "boot": boot}} for i, came in enumerate(late)]
    (to / "asked.jsonl").write_text("".join(json.dumps({"at": 0.0} | row) + "\n" for row in said))
    (to / "question.txt").write_text("1000\n")
    (to / "console.txt").write_text(console)
    return to


def judged(to):
    ended = subprocess.run([sys.executable, "-I", HERE / "signal" / "judge.py", to], capture_output=True, text=True, check=False)
    return ended.returncode, ended.stdout.split("|")[1]


@pytest.mark.parametrize(("late", "word", "code"), [
    ([{"1": 5.0, "1000": 11.1, "1001": 45.0}], "SEEN BY ITSELF", 0),
    ([{"1": 5.0, "1000": 45.0, "1001": 45.001}], "ONLY WITH THE NEXT", 1),
    ([{"1": 5.0, "1001": 45.0}, {"1": 5.0, "1001": 45.0, "1002": 46.0}], "NEVER SEEN", 1),
    ([], "NO ANSWER", 1),
])
def test_what_the_machine_says_decides(tmp_path, late, word, code):
    assert judged(folder(tmp_path, late, boot="a")) == (code, word)


def test_another_start_of_the_machine_is_no_answer(tmp_path):
    assert judged(folder(tmp_path, [{"1001": 45.0}])) == (1, "NO ANSWER")


@pytest.mark.parametrize("wrong", [
    {"console": 'planted: a machine\'s processor came to "ring" 0 times, not 1\n'},
    {"console": "Kernel panic - not syncing: something else\n"},
    {"crash_answered": True},
])
def test_a_crash_elsewhere_is_no_round(tmp_path, wrong):
    assert judged(folder(tmp_path, [{"1000": 11.1, "1001": 45.0}], boot="a", **wrong)) == (2, "NO ROUND")


def test_the_places_are_five_functions():
    lines = (HERE / "signal" / "places").read_text().splitlines()
    assert [re.split(r"  +| ", line)[0] for line in lines if line and line[0] != "#"] == ["ring", "word", "read", "apic", "waits"]
