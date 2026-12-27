# SPDX-License-Identifier: Apache-2.0
"""Four rows of crashes on virtual servers with the next release (results/again/ten-joined): does the page say what the files say, and does it
name every limit of the plans that was crossed?"""

import hashlib
import json
import lzma
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "results/again/ten-joined"
TEXT = (PAGE / "README.md").read_text(encoding="utf-8")
SAID = " ".join(TEXT.split())
ROWS = {re.match(r"\| \[`(.+?)`\]", line)[1]: [cell.strip() for cell in line.strip("|").split("|")] for line in TEXT.splitlines() if re.match(r"\| \[`[a-z]+(-\d+)?`\]", line)}
# What the plans had said: silent at most, protected again within, at most away. In ms, ms and MiB, first for crash 1 and then for all others.
LIMITS = {"three-10240": ((3500, 11000, 481), (2500, 8000, 257)), "ten": ((3500, 11000, 481), (2300, 8000, 257))}


def rounds(name):
    return [json.loads(line) for line in (PAGE / name / "rounds.jsonl").read_text().splitlines()]


def made(folder):
    """What the program for these pages makes of the files of one row."""
    return subprocess.run([sys.executable, "tests/chain/page.py", str(folder.relative_to(ROOT))], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def crossed(name):
    """Each limit that a crash of this row went over: the crash, what it was about, what came, and by how much."""
    found = []
    for one in rounds(name):
        limits = LIMITS[name][one["crash"] > 1]
        came = max(one["silent_ms"], one["listener_silent_ms"]), one["after_panic_ms"]["protected"], one["away_mib"]
        found += [(one["crash"], what, was, was - limit) for what, was, limit in zip(("silent", "protected", "away"), came, limits) if was > limit]
    return found


def test_the_plans_are_the_public_ones_and_have_the_limits_of_this_test():
    texts = {}
    for line in TEXT.splitlines():
        if found := re.match(r"\| \[`(ten-plan.*?\.txt)`\]\(\1\) \| ([0-9a-f]{64}) \|", line):
            data = (PAGE / found[1]).read_bytes()
            assert hashlib.sha256(data).hexdigest() == found[2]
            texts[found[1]] = " ".join(data.decode().split())
    assert sorted(texts) == ["ten-plan-2.txt", "ten-plan-3.txt", "ten-plan.txt"]
    assert "silent at most 3500, 2500, 2500 ms, protected again within 11, 8, 8 s, at most 481, 257, 257 MiB away" in texts["ten-plan-2.txt"]
    assert "Crash 1: silent at most 3.5 s, protected again within 11 s. All others: silent at most 2.3 s, protected again within 8 s." in texts["ten-plan-3.txt"]


def test_every_crossed_limit_is_named_beside_its_row_and_there_is_no_other():
    assert crossed("three-10240") == [(1, "silent", 3657, 157)] and "crash 1 was silent for 3,657 ms, and the plan had said at most 3,500" in ROWS["three-10240"][5]
    assert crossed("ten") == [(1, "protected", 11004, 4)] and "after crash 1 this virtual server was protected again in 11.004 s, and the plan had said within 11" in ROWS["ten"][5]
    assert all(ROWS[name][5].startswith("**yes, one:**") for name in LIMITS)
    first = {name: re.search(r"^(?:  1|LOST in round 2).*?silent ([\d,]+) and ([\d,]+) ms", (PAGE / name / "rounds.txt").read_text(), re.M).groups() for name in ("three-10240", "control", "ten")}
    longest = {name: max(both, key=lambda one: int(one.replace(",", ""))) for name, both in first.items()}
    longest["three-8960"] = max(re.findall(r"silences at a panic, from .*? to ([\d,]+) ms", (PAGE / "three-8960/second-count.txt").read_text()), key=lambda one: int(one.replace(",", "")))
    assert f"was {longest['three-8960']}, {longest['three-10240']}, {longest['control']} and {longest['ten']} ms" in SAID
    assert f"it was {max(json.loads((PAGE.parent / 'ten/rounds.jsonl').read_text().splitlines()[0])[key] for key in ('silent_ms', 'listener_silent_ms')):,} ms" in SAID
    assert not re.search(r"\bgreen\b", TEXT, re.I) and ROWS["three-8960"][4] == "**after 0 of 1. RED**"


def test_every_sentence_about_being_protected_again_is_about_virtual_servers():
    """And the one that is about a real server says that it was not."""
    sentences = [one for one in re.split(r"(?<=[.:|]) ", SAID) if "protected again" in one and "protected again after, s" not in one]
    others = [one for one in sentences if not re.search(r"virtual|a real one is", one)]
    assert len(sentences) >= 9 and len(others) == 1, others
    assert re.search(r"The machines went on after each of \w+ crashes, but the server was not protected again after any of them\.", others[0])
    assert SAID.index("tried on a real server") < SAID.index("| Row |")
    assert "**No real server is among them, and nothing here says that a real one is protected again after a crash.**" in SAID


@pytest.mark.parametrize("name", ["three-10240", "ten"])
def test_the_table_of_a_row_is_what_the_page_program_makes_of_its_files(name):
    lines = [line for line in made(PAGE / name).splitlines() if re.match(r"\| \d+ \| \d\d:", line)]
    assert len(lines) == len(rounds(name)) and "\n".join(lines) in TEXT
    assert all(not one["wrong"] and all(piece["why"] for piece in one["left"]) for one in rounds(name))
    assert f"whole again after {len(lines)} of {len(lines)} crashes in a row" in (PAGE / name / "whole.txt").read_text()


def test_three_programs_say_the_same_of_each_row():
    for name, third in {"three-8960": "HELD through 1", "three-10240": "HELD through 3", "ten": "HELD through 10", "control": "LOST panic 2,"}.items():
        word = "LOST" if name == "control" else "HELD"
        own, second = ((PAGE / name / file).read_text() for file in ("own-count.txt", "second-count.txt"))
        assert re.findall(r"^(?:asks|listens): (HELD|LOST)", own, re.M) == [word] * 2 and second.splitlines()[-1] == word
        said = lzma.open(PAGE / name / "third-count.txt.xz", "rt").read().strip().splitlines()
        assert any(line.startswith(third) for line in said[-2:]), name
    lines = [int(one.replace(",", "")) for one in re.findall(r"HELD: ([\d,]+) lines", (PAGE / "ten/own-count.txt").read_text())]
    assert f"None of the {sum(lines):,} lines" in SAID
    assert f"In {re.search(r'looked at its memory (\d+) times', (PAGE / 'ten/second-count.txt').read_text())[1]} looks" in SAID


def test_the_red_row_and_the_warning_before_it():
    folder = PAGE / "three-8960"
    why = "NOT PROTECTED: nowhere are 2080 MiB free in one piece or two for the next second Linux"
    assert why in (folder / "stopped.txt").read_text() and why in SAID and not (folder / "rounds.jsonl").exists()
    notes = {name: re.findall(r"^note  next crash +(.*)$", (PAGE / name / "server.txt").read_text(), re.M) for name in ROWS}
    assert {name: len(its) for name, its in notes.items()} == {"three-8960": 1, "three-10240": 0, "control": 0, "ten": 0}
    assert notes["three-8960"][0].startswith(re.search(r'before the first crash that this can happen: "(.+?)"', SAID)[1])
    # The largest free pieces on both sides of 4 GiB: the memory before the crash without the place in which the second Linux woke.
    look = json.loads((folder / "looks/0.json").read_text())
    free = []
    for begin, end in sorted(look["memory"]):
        for its, to in sorted(look["place"]):
            if begin <= its < end:
                free.append((begin, its))
                begin = to
        free.append((begin, end))
    below, above = (max((end - begin) / 2**20 for begin, end in free if (begin >= 1 << 32) == high) for high in (False, True))
    assert (int(below), int(above)) == (1327, 736) and below + above < 2080 and "1,327: that is 2,063 together" in SAID


def test_the_servers_had_one_build_and_the_sizes_of_the_page():
    programs = set()
    for name, row in ROWS.items():
        said = (PAGE / name / "server.txt").read_text()
        mib, kept = re.match(r"([\d,]+) MiB, (\d) GiB kept", row[1]).groups()
        assert f"a new server of {mib.replace(',', '')} MiB" in said and f"At the next start {kept} GiB at" in said
        assert ("ended with 0, faults 0" in said) == (name != "three-8960")
        programs.add(tuple(re.findall(r"^([0-9a-f]{64})  /usr/lib/raise/raise", said, re.M)))
    assert set(ROWS) == {one.name for one in PAGE.iterdir() if one.is_dir()} and len(programs) == 1 and len(next(iter(programs))) == 5


def test_both_tens_stand_side_by_side_with_their_own_numbers():
    for what, line in (("to an answer of the machine", "| to an answer of the machine"), ("to a virtual server that calls itself protected again", "| to a server that calls itself protected again")):
        both = []
        for folder in (PAGE.parent / "ten", PAGE / "ten"):
            its = next(one for one in made(folder).splitlines() if one.startswith(line))
            both.append(", ".join(cell.strip() for cell in its.strip("|").split("|")[1:]))
        assert f"| {what} | {both[0]} | {both[1]} |" in TEXT, both
    load = [one["load"][0] for one in rounds("ten")]
    assert f"The load of the computer was {min(load):.1f} to {max(load):.1f}." in SAID
    before = [one["load"][0] for one in map(json.loads, (PAGE.parent / "ten/rounds.jsonl").read_text().splitlines())]
    assert f"was {min(before):.1f} to {max(before):.1f} then and {min(load):.1f} to {max(load):.1f} now" in SAID
