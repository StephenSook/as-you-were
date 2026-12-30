"""Does next/whole.py see when a server is not whole again after a crash, and refuse a row that shows nothing?"""
import hashlib
import json
from pathlib import Path
import re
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


def judge(folder, *linuxes, crashes=None, program=()):
    for number, one in enumerate(linuxes):
        # The order of the files says nothing.
        (folder / f"{9 - number}.json").write_text(json.dumps(one))
    done = subprocess.run([sys.executable, "-I", JUDGE, "judge", folder, str(len(linuxes) - 1 if crashes is None else crashes), *program], capture_output=True, text=True)
    assert not done.stderr, done.stderr
    return done.returncode, done.stdout


def test_three_crashes_in_a_row(tmp_path):
    code, said = judge(tmp_path, *map(linux, range(4)))
    assert code == 0, said
    assert "crash 3: whole again; 256 MiB less than at the start, 98.0 % are there, 3 processors; 128 MiB: this Linux woke in it; 128 MiB: Reserved is in it" in said
    assert "whole again after 3 of 3 crashes in a row" in said


def test_a_drive_that_takes_less_at_a_time_is_named_and_no_fault(tmp_path):
    code, said = judge(tmp_path, linux(0, ways=dict(vda=[4, 256], eth0=[4])), linux(1, ways=dict(vda=[4, 64], eth0=[4])))
    assert code == 0, said
    assert "vda had [4, 256] and has [4, 64]" in said
    assert "eth0" not in said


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


# What the module said of two regions on a virtual server, in MiB: the region, and what machines can have of it.
@pytest.mark.parametrize("region, machines", [(2048, 1982), (8192, 8018)])
def test_a_worker_that_asks_for_the_region_tells_what_machines_have_of_it(tmp_path, region, machines):
    def one(number, told, **other):
        kept = linux(number, tells_region=True, **other)
        return kept | dict(line=f"memmap={region}M$0x100000000 memmap=1024M!0x180000000 {kept['line']}", worker=kept["worker"] | dict(memory=told))

    right = machines * MIB
    code, said = judge(tmp_path, one(0, right), one(1, right), one(2, right))
    assert code == 0 and "whole again after 2 of 2" in said, said
    # What Linux has is the wrong number then, and so is each other one, also when it is the same in all of them.
    for wrong in (12_000_000 * 1024, right - 4096, right + 4096, region * MIB):
        code, said = judge(tmp_path, one(0, wrong), one(1, wrong), one(2, right))
        assert code == 1 and "whole again after 1 of 2" in said, said
        assert f"the region has {right} bytes for machines" in said.splitlines()[1], said
    # And for a worker that does not ask for the region its number is the wrong one.
    code, said = judge(tmp_path, *[one(number, right) | dict(tells_region=False) for number in range(3)])
    assert code == 1 and "whole again after 0 of 2" in said and "Linux has 12000000 KiB" in said, said


def test_on_a_server_without_a_region_every_worker_tells_what_linux_has(tmp_path):
    code, said = judge(tmp_path, linux(0, tells_region=True), linux(1, tells_region=True))
    assert code == 0, said
    code, said = judge(tmp_path, linux(0, tells_region=True), linux(1, tells_region=True, worker=dict(cpus=3, memory=1982 * MIB)))
    assert code == 1, said


def test_the_program_that_ran_says_what_older_answers_do_not(tmp_path):
    asks, silent, looks = tmp_path / "asks", tmp_path / "silent", tmp_path / "looks"
    asks.write_bytes(b"\x7fELF..the host module is not asked for its kept region, so..")
    silent.write_bytes(b"\x7fELF....")
    looks.mkdir()

    def ran(program):
        (tmp_path / "meta.json").write_text(json.dumps(dict(server=dict(programs={"virtax-worker": hashlib.sha256(program.read_bytes()).hexdigest()}))))

    row = [linux(number, line=f"memmap=2048M$0x100000000 {linux(number)['line']}") for number in range(2)]
    region = [one | dict(worker=one["worker"] | dict(memory=1982 * MIB)) for one in row]
    ran(asks)
    assert judge(looks, *region, program=[asks])[0] == 0
    assert judge(looks, *row, program=[asks])[0] == 1
    # Without the program they are read as before, and another program than the one that ran says nothing.
    assert judge(looks, *region)[0] == 1
    assert "NOTHING SHOWN" in judge(looks, *region, program=[silent])[1]
    ran(silent)
    assert judge(looks, *region, program=[silent])[0] == 1
    assert judge(looks, *row, program=[silent])[0] == 0
    # An answer that says it itself is not told otherwise.
    assert "NOTHING SHOWN" in judge(looks, *[one | dict(tells_region=True) for one in row], program=[silent])[1]


def test_the_words_are_those_of_a_worker_that_asks():
    """In a tree whose worker asks the module for its region, that is. In an older one they are nowhere."""
    source = (Path(__file__).resolve().parents[2] / "virtax/worker/bin/src/measure.rs").read_text(encoding="utf-8")
    words = re.search(r'^ASKS = b"(.+)"$', JUDGE.read_text(encoding="utf-8"), re.M)[1]
    assert ("keep_status()" in source) == (words in source)


def test_what_stays_away_on_a_large_server_and_on_a_small_one(tmp_path):
    """Six blocks with a name each: 768 MiB are allowed, and 94 % are too little where that is not much."""
    names = dict(reasons=[], left=[left(block, "its own reason") for block in (0, 1, 2, 3, 4, 99)])
    code, said = judge(tmp_path, linux(0), linux(1, grown=names, memory=[[5 * BLOCK, 50 * BLOCK], [58 * BLOCK, END - BLOCK]]))
    assert code == 1 and "WRONG, it has less than 95 % of the memory; 768 MiB less" in said and "94.0 % are there" in said, said

    names["left"] += [left(block, "its own reason") for block in range(60, 99)]
    small = [[5 * BLOCK, 50 * BLOCK], [58 * BLOCK, 60 * BLOCK]]
    code, said = judge(tmp_path, linux(0, memory=[[0, 60 * BLOCK]]), linux(1, grown=names, memory=small))
    assert code == 0 and "640 MiB less than at the start, 91.7 % are there" in said, said


def test_more_than_may_stay_away(tmp_path):
    names = dict(reasons=[], left=[left(block, "its own reason") for block in (0, 1, 2, 3, 4, 5, 6)])
    first = linux(0, memory=[[0, 60 * BLOCK]])
    code, said = judge(tmp_path, first, linux(1, grown=names, memory=[[7 * BLOCK, 50 * BLOCK], [58 * BLOCK, 60 * BLOCK]]))
    assert code == 1 and "WRONG, more than 768 MiB stay away; 896 MiB less" in said and "without a name" not in said, said


def test_a_block_that_an_earlier_linux_left_has_the_size_that_it_had_there(tmp_path):
    """On a large server one Linux has blocks of 2 GiB and the next one of 128 MiB. The first name stands for all 16."""
    long_ago = left(0, "woke", 16 * BLOCK) | dict(by="b1")
    first = linux(1, block=16 * BLOCK, memory=[[16 * BLOCK, 50 * BLOCK], [58 * BLOCK, END]], grown=dict(reasons=[], left=[long_ago]))
    later = dict(memory=[[16 * BLOCK, 50 * BLOCK], [58 * BLOCK, END - BLOCK]])
    code, said = judge(tmp_path, linux(0), first, linux(2, grown=dict(reasons=[], left=[long_ago, left(99, "Reserved") | dict(by="b2")]), **later))
    assert "without a name" not in said and "2176 MiB less" in said.splitlines()[2], said

    # And a small one of the Linux that runs now is none of 2 GiB because an earlier Linux had such.
    code, said = judge(tmp_path, linux(0), first, linux(2, grown=dict(reasons=[], left=[left(0, "woke") | dict(by="b2"), left(99, "Reserved") | dict(by="b2")]), **later))
    assert code == 1 and "1920 MiB stay away without a name" in said.splitlines()[2], said


def test_the_other_judge_allows_as_much():
    """still/count.py is a script that cannot be loaded, so its line is read."""
    folder = Path(__file__).resolve().parent
    allowed = [re.findall(r"^LOST = ([\d +*]+)$", (folder / name).read_text(), re.M) for name in ("still/count.py", "next/whole.py")]
    assert [len(found) for found in allowed] == [1, 1]
    assert eval(allowed[0][0]) == eval(allowed[1][0])


@pytest.mark.parametrize("row, crashes, why", [
    ([linux(0), linux(1)], 2, "1 crashes in a row, and there were 2"),
    # One in the middle is missing, so nobody knows whether the server was started again there.
    ([linux(0), linux(1), linux(3)], 3, "1 answers are of no Linux in the row"),
    ([linux(0), linux(0, boot="b9")], 1, "2 starts of the server"),
    ([linux(1), linux(2)], 1, "0 starts of the server"),
    # A server that never crashed is whole, and that says nothing.
    ([linux(0)], 0, "0 crashes in a row"),
])
def test_a_row_that_shows_nothing(tmp_path, row, crashes, why):
    code, said = judge(tmp_path, *row, crashes=crashes)
    assert code == 1 and "NOTHING SHOWN" in said and why in said, said


def test_an_empty_folder(tmp_path):
    code, said = judge(tmp_path, crashes=1)
    assert code == 1 and "NOTHING SHOWN" in said, said
