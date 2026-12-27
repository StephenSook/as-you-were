# SPDX-License-Identifier: Apache-2.0
"""The table of results/again/steps is what the raw files say, and each place ended as tests/rounds/still/steps.txt wants it."""
import json
import lzma
from pathlib import Path
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/rounds/still"))
import steps  # noqa: E402

PAGE = ROOT / "results/again/steps"
TEXT = (PAGE / "README.md").read_text(encoding="utf-8")
ROWS = [[cell.strip(" `") for cell in line.strip("|").split("|")] for line in TEXT.splitlines() if re.match(r"\| `[a-z-]+` \| .* \| 27-\d{4}(?:, 27-\d{4})? \|$", line)]
WHERE = {words[0]: words[1:3] for words in steps.LIST if words and words[0][0] != "#"}


def said(folder):
    """What the loop wrote down at each place of this round."""
    found = [steps.LINE.fullmatch(line) for line in (folder / "steps.txt").read_text().splitlines()]
    assert all(found)
    return {one[1]: one.groups()[1:] for one in found}


def console(folder, step):
    return lzma.open(folder / f"{step}.console.txt.xz", "rt", errors="replace").read()


def test_the_table_has_each_place_once_in_the_order_of_the_list():
    assert [row[0] for row in ROWS] == list(steps.ENDS) and len(ROWS) == 15 and "All 15 ended as they have to." in TEXT


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row[0])
def test_a_place_ended_as_it_has_to_and_as_the_table_says(row):
    step, _, before, after, played = row
    assert (played == "27-0159, 27-0449") == (steps.ENDS[step] == "back")
    for name in played.split(", "):
        found = said(PAGE / name)[step]
        assert found == ("1", before, after)
        assert steps.wrong(step, steps.ENDS[step], found, PAGE / name) is None


def test_six_places_were_wrong_at_first_and_by_the_test_itself():
    wrong = []
    for name in ("27-0103", "27-0108"):
        for step, found in said(PAGE / name).items():
            if steps.wrong(step, steps.ENDS[step], found, PAGE / name) is None:
                continue
            wrong.append(step)
            text = console(PAGE / name, step)
            # The next Linux was there and had the kept memory, and the program of the test ended it.
            assert "raise-first: virtax's module found 1 regions and 1 layers of the dead Linux again" in text
            assert re.search(r"look: FAILED memory at 0x[0-9a-f]+: Operation not permitted", text)
            assert "raise-first: /next ended: exit status: 1" in text
    assert sorted(wrong) == sorted(step for step, ends in steps.ENDS.items() if ends == "back") == sorted(said(PAGE / "27-0159")) == sorted(said(PAGE / "27-0449"))
    assert len(wrong) == 6


@pytest.mark.parametrize("name", ["27-0103", "27-0108", "27-0159", "27-0449"])
def test_the_loop_wrote_down_what_the_console_says(name):
    folder = PAGE / name
    for step, (planted, before, after) in said(folder).items():
        how, where = WHERE[step]
        text = "\n".join(line for line in console(folder, step).splitlines() if "end Kernel panic" not in line)
        wanted = f"after the step {where}" if how == "program" else "in {}, call {}".format(*where.split(":")) if how == "kernel" else "after all of it"
        assert str(text.count(f"planted by a test: {wanted}")) == planted, step
        assert re.findall(r"still: protected: (yes|no)", text)[-1] == before, step
        assert ("raise-first: it went on in a second Linux" in text) == (after == "back"), step
        wakes = (folder / f"{step}.wake.jsonl").read_text().splitlines()
        assert len(wakes) == (steps.ENDS[step] == "back"), step


def test_how_often_the_server_said_it():
    gaps, last = [], []
    for path in PAGE.glob("*/*.console.txt.xz"):
        text = lzma.open(path, "rt", errors="replace").read()
        panic = float(re.search(r"\[ *([\d.]+)\] Kernel panic", text)[1])
        times = [float(at) for at in re.findall(r"\[ *([\d.]+)\] still: protected", text) if float(at) < panic]
        gaps += [after - before for before, after in zip(times, times[1:])]
        last.append(round((panic - times[-1]) * 1000))
    assert len(last) == 27 and f"The longest gap was {max(gaps):.1f} s, and the last word came {min(last)} to {max(last)} ms before" in TEXT


def test_the_first_repeat_had_another_layout_and_the_second_had_the_old_one():
    for name, step in [(name, step) for name in ("27-0103", "27-0108", "27-0159", "27-0449") for step, ends in steps.ENDS.items() if ends == "back" and step in said(PAGE / name)]:
        text = console(PAGE / name, step)
        start = int(re.search(r"elfcorehdr=(0x[0-9a-f]+)", text)[1], 16)
        assert (start == 0x1C0000000) == (name != "27-0159")
        if name in ("27-0103", "27-0108"):
            refused = int(re.search(r"look: FAILED memory at (0x[0-9a-f]+)", text)[1], 16)
            assert 39 <= (refused - start) >> 20 <= 272 and "marked pages whole" not in text


def test_raise_grow_noticed_what_the_kernel_had_missed():
    for name, blocks in (("27-0159", 10), ("27-0449", 6)):
        assert f"NOT PROTECTED: {blocks} blocks of memory are not in the list for the second Linux" in (PAGE / name / "unlisted.said.txt").read_text()
        assert "NOT PROTECTED" not in (PAGE / name / "end.said.txt").read_text()
        assert ["still: raise grow ended with 1" in console(PAGE / name, step) for step in ("unlisted", "end")] == [True, False]


def test_the_marked_pages_were_whole_where_it_came_back():
    for name, region in (("27-0159", "look: FAILED 0 of the 1 regions of kept memory are of this crash"),
                         ("27-0449", "look: 1 of 1 regions of kept memory of an older start have all their 64 pages as they were")):
        assert len(said(PAGE / name)) == 6
        for step in said(PAGE / name):
            text = console(PAGE / name, step)
            assert "look: marked pages whole: kept 1000, of the dead Linux 0" in text and region in text
            assert json.loads((PAGE / name / f"{step}.wake.jsonl").read_text())["found"]["regions"] == 1


def test_the_server_of_each_round():
    for name, size in (("27-0103", 2), ("27-0108", 2), ("27-0159", 1), ("27-0449", 2)):
        where = (PAGE / name / "where.txt").read_text()
        assert f"a kept region of {size} GiB, IOMMU: none" in where and "firmware: BIOS" in where


def test_two_of_the_programs_are_those_of_the_joined_build():
    hashes = {name: line for line, name in (one.split() for one in (PAGE / "27-0159/programs.txt").read_text().splitlines())}
    server = (PAGE.parent / "first-crash/joined/server.txt").read_text()
    assert [f"{hashes[name]}  /usr/lib/raise/{name}" in server for name in ("raise-first", "raise-state", "raise")] == [True, True, False]
    assert sorted(path.parent.name for path in PAGE.glob("*/programs.txt")) == ["27-0159", "27-0449"]
    assert (PAGE / "27-0159/programs.txt").read_text() == (PAGE / "27-0449/programs.txt").read_text()
