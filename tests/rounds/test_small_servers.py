# SPDX-License-Identifier: Apache-2.0
"""The page of the two plays on small servers, against their raw files: each number of its tables is made here again."""
import json
import lzma
from pathlib import Path
import re
import subprocess
import sys

import pytest

TESTS = Path(__file__).resolve().parents[1]
SIZE = TESTS.parent / "results/again/size"
PAGE = (SIZE / "README.md").read_text()
FOLDERS = sorted(one for one in SIZE.iterdir() if one.is_dir())
MIB = 1 << 20


def said(*command):
    return subprocess.run([sys.executable, "-I", *map(str, command)], capture_output=True, text=True).stdout


def rows(title):
    """The rows of the table below a heading of the page, each as a list of its cells."""
    part = PAGE.split(f"## {title}\n", 1)[1] if title else PAGE
    table = re.search(r"^\|.*\|$(?:\n^\|.*\|$)*", part, re.M)[0].splitlines()
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in table[2:]]


def mib(text):
    return int(text.replace(",", ""))


def grown(folder):
    """What raise grow said after each crash: the memory of the Linux that woke, and when the place was found and the load done."""
    packed = folder / "second-linux.txt.xz"
    if packed.exists():
        with lzma.open(packed, "rt") as file:
            text = file.read()
    else:
        text = (folder / "at-the-loss-A-raise.txt").read_text()
    has = re.findall(r"this Linux has (\d+) MiB", text)
    enough = re.findall(r" (\d+) ms: enough$", text, re.M)
    loaded = re.findall(r" (\d+) ms: loaded$", text, re.M)
    return has, enough, loaded


def test_each_folder_is_on_the_page():
    assert {one.name for one in FOLDERS} == {"7680-mib", "8960-mib"}
    assert [row[0] for row in rows("")] == [f"[`{name}`]({name})" for name in ("8960-mib", "7680-mib")]


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda one: one.name)
def test_the_second_counter_says_the_same_again(folder):
    again = said(TESTS / "hundred/count.py", folder)
    assert again == (folder / "second-count.txt").read_text()
    assert re.findall(r"^(HELD|LOST)", again, re.M)[-1] == "HELD"


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda one: one.name)
def test_the_server_had_the_size_on_the_page(folder):
    ready = (folder / "ready.txt").read_text()
    size = int(re.match(r"\d\d:\d\d:\d\d a new server of (\d+) MiB\n", ready)[1])
    row, = [row for row in rows("") if row[0].startswith(f"[`{folder.name}`]")]
    assert row[1] == ready[:5] and row[2] == f"{size:,} MiB, 4 processors" and folder.name == f"{size}-mib"
    assert "1952 MiB are set aside for the second Linux" in ready and "192.168." not in ready
    high, low = re.search(r" crashkernel=(\d+)M,high crashkernel=(\d+)M,low ", (folder / "server-before.txt").read_text()).groups()
    assert row[3] == f"{int(high):,} and {int(low):,}" and int(high) + int(low) == 1952
    for when in ("before", "restarted"):
        assert (folder / f"server-status-{when}.txt").read_text().startswith("protected against a crash of this server's Linux: yes")


def test_the_larger_one_has_each_crash_as_it_was_written_down():
    folder = SIZE / "8960-mib"
    written = [json.loads(line) for line in (folder / "rounds.jsonl").read_text().splitlines()]
    assert rows("The crashes of the server with 8,960 MiB") == [
        [str(one["crash"]), one["panic_utc"][:8], f"{one['processor']} of {one['of']}", f"{one['silent_ms']:,}",
         f"{one['listener_silent_ms']:,}", f"{one['after_panic_ms']['protected'] / 1000:.1f}", str(one["processors"]),
         f"{one['away_mib']:,.0f}", f"{sum(left['bytes'] for left in one['left']) / MIB:,.0f}"] for one in written]
    assert [one["wrong"] for one in written] == [[], []]
    assert "whole again after 2 of 2 crashes in a row" in (folder / "whole.txt").read_text()
    assert (folder / "server-status-after.txt").read_text().startswith("protected against a crash of this server's Linux: yes")


def test_the_smaller_one_found_no_place_after_its_crash():
    folder = SIZE / "7680-mib"
    words = "NOT PROTECTED: nowhere are 1952 MiB free in one piece or two for the next second Linux"
    assert (folder / "stopped.txt").read_text().startswith("LOST in round 1 at ") and words in (folder / "stopped.txt").read_text()
    assert words in (folder / "server-status-after.txt").read_text()
    assert len((folder / "panics.txt").read_text().splitlines()) == 1 and f'"{words[15:]}"' in PAGE


def test_what_raise_grow_did_is_on_the_page():
    table = rows("What raise grow did after each crash")
    for folder in FOLDERS:
        has, enough, loaded = grown(folder)
        size = folder.name.split("-")[0]
        mine = [row for row in table if row[0] == f"{int(size):,} MiB"]
        assert [row[1] for row in mine] == [str(number) for number in range(1, len(has) + 1)]
        assert [mib(row[2]) for row in mine] == [int(one) for one in has]
        assert [row[3] for row in mine] == [f"{int(one):,}" for one in enough] + ["none"] * (len(has) - len(enough))
        assert [row[4] for row in mine] == [f"{int(one):,}" for one in loaded] + ["none"] * (len(has) - len(loaded))
