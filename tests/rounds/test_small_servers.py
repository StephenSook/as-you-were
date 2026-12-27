# SPDX-License-Identifier: Apache-2.0
"""The page of the plays on small servers, against their raw files: each number of its tables is made here again."""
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
# In the order of the page: which build each server had, and whether it was restarted at the end.
PLAYS = {"8960-mib": ("6db2bdf1b0", True), "8448-mib": ("cacfb9306c, `raise` of 376e6b61b1", False), "7680-mib": ("6db2bdf1b0", True),
         "7680-mib-low-part": ("d1fda1e7d5", True)}
MIB = 1 << 20
YES = "protected against a crash of this server's Linux: yes"


def said(*command):
    return subprocess.run([sys.executable, "-I", *map(str, command)], capture_output=True, text=True).stdout


def rows(title):
    """The rows of the table below a heading of the page, each as a list of its cells."""
    part = PAGE.split(f"## {title}\n", 1)[1] if title else PAGE
    table = re.search(r"^\|.*\|$(?:\n^\|.*\|$)*", part, re.M)[0].splitlines()
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in table[2:]]


def mib(text):
    return int(text.replace(",", ""))


def place(folder, crash):
    """Where the next second Linux got its place after a crash, in MiB above and below 4 GiB."""
    grown = json.loads((folder / f"looks/{crash}.json").read_text())["grown"]
    (_, high), (_, low) = grown["place"], grown["low"]
    return f"{high // MIB:,} and {low // MIB:,}"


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
    assert {one.name for one in FOLDERS} == set(PLAYS)
    assert [row[0] for row in rows("")] == [f"[`{name}`]({name})" for name in PLAYS]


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
    meta = json.loads((folder / "meta.json").read_text())
    build, restarted = PLAYS[folder.name]
    assert row[1] == build and row[2] == f"{int(meta['utc'][8:10])} December, {ready[:5]}"
    assert row[3] == f"{size:,} MiB, {meta['first']['processors']} processors" and folder.name.startswith(f"{size}-mib")
    assert "1952 MiB are set aside for the second Linux" in ready and "192.168." not in ready
    high, low = re.search(r" crashkernel=(\d+)M,high crashkernel=(\d+)M,low ", meta["first"]["line"]).groups()
    assert row[4] == f"{int(high):,} and {int(low):,}" and int(high) + int(low) == 1952
    crashes = len((folder / "panics.txt").read_text().splitlines())
    good = (folder / "whole.txt").read_text().count(": whole again; ")
    assert row[5] == str(crashes) and row[6] == "held"
    assert row[7] == f"after {good} of {crashes} crashes, and {'after the restart' if restarted else 'no restart was tried'}"
    said_before = "server-status-before.txt" if restarted else "server-before.txt"
    assert (folder / said_before).read_text().startswith(YES)
    assert (folder / "server-status-restarted.txt").exists() == restarted
    if restarted:
        assert (folder / "server-status-restarted.txt").read_text().startswith(YES)


def test_the_ones_that_were_whole_have_each_crash_as_it_was_written_down():
    table = rows("The crashes after which a server was protected again")
    whole = [name for name in PLAYS if (SIZE / name / "rounds.jsonl").exists()]
    assert [row[0] for row in table] == [f"`{name}`" for name in whole for _ in range(2)]
    for name in whole:
        check_whole(SIZE / name, [row[1:] for row in table if row[0] == f"`{name}`"])


def check_whole(folder, table):
    written = [json.loads(line) for line in (folder / "rounds.jsonl").read_text().splitlines()]
    assert table == [
        [str(one["crash"]), one["panic_utc"][:8], f"{one['processor']} of {one['of']}", f"{one['silent_ms']:,}",
         f"{one['listener_silent_ms']:,}", f"{one['after_panic_ms']['protected'] / 1000:.1f}", str(one["processors"]),
         f"{one['away_mib']:,.0f}", f"{sum(left['bytes'] for left in one['left']) / MIB:,.0f}"] for one in written]
    assert [one["wrong"] for one in written] == [[], []]
    assert "whole again after 2 of 2 crashes in a row" in (folder / "whole.txt").read_text()
    after = folder / ("server-status-after.txt" if PLAYS[folder.name][1] else "server-after.txt")
    assert YES in after.read_text().splitlines()


def test_the_smallest_one_found_no_place_after_its_crash_with_the_build_before():
    folder = SIZE / "7680-mib"
    words = "NOT PROTECTED: nowhere are 1952 MiB free in one piece or two for the next second Linux"
    assert (folder / "stopped.txt").read_text().startswith("LOST in round 1 at ") and words in (folder / "stopped.txt").read_text()
    assert words in (folder / "server-status-after.txt").read_text()
    assert len((folder / "panics.txt").read_text().splitlines()) == 1 and f'"{words[15:]}"' in PAGE


def test_the_newer_build_took_a_low_part_that_ends_inside_a_block():
    looks = SIZE / "7680-mib-low-part/looks"
    ends = []
    for crash in (1, 2):
        one = json.loads((looks / f"{crash}.json").read_text())
        start, size = one["grown"]["low"]
        ends.append((start + size) % one["block"] // MIB)
    assert ends == [0, 32] and "the low part of 672 MiB ends 32 MiB into a block of 128 MiB" in " ".join(PAGE.split())


@pytest.mark.parametrize("name, high", [("7680-mib", "1df000000-22cffffff"), ("7680-mib-low-part", "211000000-25effffff")])
def test_the_two_servers_of_7680_mib_began_with_another_place(name, high):
    assert f"  {high} : Crash kernel\n" in (SIZE / name / "server-before.txt").read_text()
    assert f"0x{high.split('-')[0]} on the {'first' if name == '7680-mib' else 'second'} one" in " ".join(PAGE.split())


def test_raise_status_names_what_raise_grow_named_rounded_down():
    folder = SIZE / "7680-mib-low-part"
    last = json.loads((folder / "rounds.jsonl").read_text().splitlines()[-1])
    named = sum(left["bytes"] for left in last["left"]) // MIB
    said = (folder / "server-status-after.txt").read_text()
    assert named == 222 and f"{named} MiB of its memory stay away" in said
    assert f"`raise status` names {named} MiB in its note" in PAGE and '"named", rounded down' in PAGE


def test_what_raise_grow_did_is_on_the_page():
    table = rows("What raise grow did after each crash")
    assert list(dict.fromkeys(row[0] for row in table)) == [f"`{name}`" for name in PLAYS]
    for folder in FOLDERS:
        has, enough, loaded = grown(folder)
        mine = [row for row in table if row[0] == f"`{folder.name}`"]
        assert [row[1] for row in mine] == [str(number) for number in range(1, len(has) + 1)]
        assert [mib(row[2]) for row in mine] == [int(one) for one in has]
        assert [row[3] for row in mine] == [f"{int(one):,}" for one in enough] + ["none"] * (len(has) - len(enough))
        assert [row[4] for row in mine] == [f"{int(one):,}" for one in loaded] + ["none"] * (len(has) - len(loaded))
        assert [row[5] for row in mine] == [place(folder, crash + 1) for crash in range(len(enough))] + ["none"] * (len(has) - len(enough))
