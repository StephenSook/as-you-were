"""Does next/whole.py see when a server is not whole again after a crash, and refuse a row that shows nothing?"""
import json
from pathlib import Path
import subprocess
import sys

import pytest

JUDGE = Path(__file__).resolve().parent / "next/whole.py"
MIB = 1 << 20
BLOCK = 128 * MIB
END = 100 * BLOCK


def left(block, why, size=BLOCK):
    return dict(at=block * BLOCK, bytes=size, why=why, by="b1")


def linux(number, **other):
    """The first Linux of a server with 12800 MiB, or a later one, which has all of it but the first and the last block."""
    first = number == 0
    return dict(
        boot=f"b{number}",
        line="ro quiet" if first else f"elfcorehdr=0x1000 quiet raise.boot=b{number - 1}",
        memory=[[0, END]] if first else [[BLOCK, 50 * BLOCK], [58 * BLOCK, END - BLOCK]],
        # The place of the next one lies inside the first Linux' memory, and beside that of a later one.
        place=[[20 * BLOCK, 28 * BLOCK]] if first else [[50 * BLOCK, 58 * BLOCK]],
        block=BLOCK,
        total_kb=12_000_000,
        processors=4 if first else 3,
        grown=None if first else dict(reasons=[], left=[left(0, "this Linux woke in it"), left(99, "Reserved is in it")]),
        loaded=[0, "loaded\n"],
        worker=dict(cpus=4 if first else 3, memory=12_000_000 * 1024),
    ) | other


def judge(folder, *linuxes, crashes=None):
    for number, one in enumerate(linuxes):
        # The order of the files says nothing.
        (folder / f"{9 - number}.json").write_text(json.dumps(one))
    done = subprocess.run([sys.executable, "-I", JUDGE, "judge", folder, str(crashes or len(linuxes) - 1)], capture_output=True, text=True)
    assert not done.stderr, done.stderr
    return done.returncode, done.stdout


def test_three_crashes_in_a_row(tmp_path):
    code, said = judge(tmp_path, *map(linux, range(4)))
    assert code == 0, said
    assert "crash 3: whole again; 256 MiB less than at the start, 3 processors; 128 MiB: this Linux woke in it; 128 MiB: Reserved is in it" in said
    assert "whole again after 3 of 3 crashes in a row" in said


@pytest.mark.parametrize("other, why", [
    (dict(grown=None), "it did not take the dead Linux' memory"),
    (dict(grown=dict(reasons=["no place"], left=[left(0, "woke"), left(99, "Reserved")])), "no place"),
    (dict(grown=dict(reasons=[], left=[left(99, "Reserved")])), "128 MiB stay away without a name"),
    # A name for another block is no name for this one.
    (dict(grown=dict(reasons=[], left=[left(7, "woke"), left(99, "Reserved")])), "128 MiB stay away without a name"),
    (dict(loaded=[1, "NOT PROTECTED: no room\n"]), "no second Linux waits: NOT PROTECTED: no room"),
    (dict(place=[]), "no second Linux waits"),
    (dict(processors=2, worker=dict(cpus=2, memory=12_000_000 * 1024)), "it has 2 of 4 processors"),
    (dict(worker=None), "the worker tells of another server"),
    (dict(worker=dict(cpus=1, memory=12_000_000 * 1024)), "the worker tells of another server"),
    (dict(worker=dict(cpus=3, memory=2_000_000 * 1024)), "the worker tells of another server"),
    (dict(memory=[[BLOCK, 50 * BLOCK], [58 * BLOCK, END - BLOCK], [END, END + 4096]]), "4096 bytes are its memory that were none"),
])
def test_what_is_not_whole(tmp_path, other, why):
    code, said = judge(tmp_path, linux(0), linux(1), linux(2, **other), linux(3))
    assert code == 1 and "whole again after 2 of 3" in said, said
    assert why in next(line for line in said.splitlines() if line.startswith("crash 2: WRONG")), said


def test_less_than_the_part_that_has_to_come_back(tmp_path):
    names = dict(reasons=[], left=[left(block, "its own reason") for block in (0, 1, 2, 3, 4, 99)])
    code, said = judge(tmp_path, linux(0), linux(1, grown=names, memory=[[5 * BLOCK, 50 * BLOCK], [58 * BLOCK, END - BLOCK]]))
    assert code == 1 and "it has 94.0 % of the memory" in said and "without a name" not in said, said


@pytest.mark.parametrize("row, crashes, why", [
    ([linux(0), linux(1)], 2, "1 crashes in a row, and there were 2"),
    # One in the middle is missing, so nobody knows whether the server was started again there.
    ([linux(0), linux(1), linux(3)], 3, "1 answers are of no Linux in the row"),
    ([linux(0), linux(0, boot="b9")], 1, "2 starts of the server"),
    ([linux(1), linux(2)], 1, "0 starts of the server"),
])
def test_a_row_that_shows_nothing(tmp_path, row, crashes, why):
    code, said = judge(tmp_path, *row, crashes=crashes)
    assert code == 1 and "NOTHING SHOWN" in said and why in said, said


def test_an_empty_folder(tmp_path):
    code, said = judge(tmp_path, crashes=1)
    assert code == 1 and "NOTHING SHOWN" in said, said
