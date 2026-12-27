# SPDX-License-Identifier: Apache-2.0
"""Two servers three minutes after a crash (results/again/after): does the page say what the raw files say?"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "results/again/after"
TEXT = (PAGE / "README.md").read_text(encoding="utf-8")
ROWS = {re.match(r"\| \[`(.+?)`\]", line)[1]: [cell.strip() for cell in line.strip("|").split("|")] for line in TEXT.splitlines() if line.startswith("| [`")}


def read(name, file):
    return (PAGE / name / file).read_text(encoding="utf-8")


def test_both_rounds_are_on_the_page():
    assert set(ROWS) == {one.name for one in PAGE.iterdir() if one.is_dir()} == {"processor-0", "processor-1"}


@pytest.mark.parametrize("name", ["processor-0", "processor-1"])
def test_each_question_of_the_test_was_answered_as_it_has_to_be(name):
    said, number = read(name, "checks.txt").splitlines(), name[-1]
    assert said[0] == f"PLANTED: a panic on processor {number} of 4" and "and now 3 minutes" in said and said[-1] == "0 failed"
    answers = [line for line in said if line.startswith(("ok ", "FAIL "))]
    # after.sh has thirteen questions, and one of two about the processors is asked in each round.
    asked = re.findall(r"^\s*check '([^']+)'", (ROOT / "tests/qemu/after.sh").read_text(encoding="utf-8"), re.M)
    apart = {"0": "all processors run", "1": "the processor that stays out is named"}
    assert {line[6:] for line in answers} == set(asked) - {apart["1" if number == "0" else "0"]}
    assert len(answers) == 12 and all(line.startswith("ok ") for line in answers)


@pytest.mark.parametrize("name", ["processor-0", "processor-1"])
def test_the_row_has_what_raise_status_said(name):
    status, row = read(name, "status.txt"), ROWS[name]
    assert status.startswith("protected against a crash of this server's Linux: yes\n") and "NOT PROTECTED" not in status + read(name, "watch.txt")
    assert re.search(r"started \S+T(\S+)Z, as a second Linux after a crash", status)[1] == row[1]
    assert re.search(r"since then it was (\S+) s without a second Linux", status)[1] == row[4] and row[3] == "0"
    assert re.search(r"whole looks of raise-watch since then: (\d+)", status)[1] == row[6]
    assert "with 1 of 1 machines" in status and "350 MiB of its memory stay away" in status and "350 MiB of memory stay away" in TEXT
    assert ("note: 3 of 4 processors run" in status) == (row[5] == "3 of 4") == (name == "processor-1")


def test_the_servers_had_one_build_that_differs_in_one_program_from_the_joined_one():
    hashes = {name: dict(reversed(line.split()) for line in re.findall(r"^[0-9a-f]{64}  /usr/lib/raise/\S+$", text, re.M))
              for name, text in (("joined", (PAGE.parent / "first-crash/joined/server.txt").read_text()), *((name, read(name, "server.txt")) for name in ROWS))}
    assert hashes["processor-0"] == hashes["processor-1"] and len(hashes["joined"]) == 5
    assert [one for one, its in hashes["joined"].items() if hashes["processor-0"][one] != its] == ["/usr/lib/raise/raise"]
    for name in ROWS:
        assert "a new server of 8448 MiB" in read(name, "server.txt") and "140000000-17fffffff : Persistent Memory" in read(name, "server.txt")


def test_when_virtax_said_not_protected_and_when_the_first_look_came():
    said, ready = {}, {}
    for name in ROWS:
        lines = read(name, "journal-lines.txt").splitlines()
        at = [(float(re.match(r"\[ *([\d.]+)\]", line)[1]), line) for line in lines]
        [said[name]] = [when for when, line in at if "not protected: whether this server is ready for a crash is not known" in line]
        look = [when for when, line in at if " raise[" in line]
        assert len(look) == 4 and 20 < look[0] < look[-1] < 22 and round(look[0]) == 21
        # The line of the worker names the machine of this round.
        machine = re.search(r"machine (mch_\w+) goes on", read(name, "steps.txt"))[1]
        assert sum(f"id={machine}" in line for line in lines) == 1
        ready[name] = ROWS[name][4]
    text = " ".join(TEXT.split())
    assert f"about the machine {said['processor-1']:.1f} s after the start of the second Linux, and {said['processor-0']:.1f} s in the other round" in text
    assert f"later than the {ready['processor-1']} and {ready['processor-0']} s in the table" in text
