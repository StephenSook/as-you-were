"""results/cluster-spread keeps the tests that judged its runs, in its folder tools. They are those of the commit that judged
the runs, byte for byte, except where tools/BLOBS.txt says why not."""
from hashlib import sha1
from pathlib import Path
import re
import shutil

import pytest

PAGE = Path(__file__).resolve().parents[2] / "results" / "cluster-spread"
TOOLS = PAGE / "tools"
ROW = re.compile(r"(tests/\S+) +([0-9a-f]{40}) ([0-9a-f]{40})")
WHY = re.compile(r"(tests/\S+) was changed after the runs: \S.*")


def blob(data):
    """The id that git gives a file with these bytes."""
    return sha1(b"blob %d\0" % len(data) + data).hexdigest()


def differs(tools):
    """How many files tools/BLOBS.txt names, and what does not agree between it and the files beside it."""
    lines = (tools / "BLOBS.txt").read_text(encoding="utf-8").splitlines()
    rows = {m[1]: (m[2], m[3]) for line in lines if (m := ROW.fullmatch(line))}
    why = {m[1] for line in lines if (m := WHY.fullmatch(line))}
    here = {p.relative_to(tools).as_posix(): blob(p.read_bytes()) for p in tools.rglob("*")
            if p.is_file() and p.name != "BLOBS.txt" and "__pycache__" not in p.parts}
    wrong = [f"{path} is not in the list" for path in sorted(set(here) - set(rows))]
    wrong += [f"{path} is not here" for path in sorted(set(rows) - set(here))]
    wrong += [f"{path} has another blob id" for path in sorted(set(rows) & set(here)) if here[path] != rows[path][1]]
    wrong += [f"{path} is not as at the commit, and nothing says why" for path, (then, now) in sorted(rows.items())
              if then != now and path not in why]
    wrong += [f"{path} is said to have changed, and has not" for path in sorted(why) if path in rows and len(set(rows[path])) == 1]
    return len(rows), wrong


def test_the_tools_are_those_that_judged_the_runs():
    assert differs(TOOLS) == (27, [])


@pytest.fixture
def copy(tmp_path):
    shutil.copytree(TOOLS, tmp_path / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path / "tools"


def test_one_byte_more_is_seen(copy):
    path = copy / "tests/rounds/judge.py"
    path.write_bytes(path.read_bytes() + b"\n")
    assert differs(copy) == (27, ["tests/rounds/judge.py has another blob id"])


def test_a_file_that_the_list_does_not_name_is_seen(copy):
    (copy / "tests/rounds/judge_2.py").write_text("")
    assert differs(copy) == (27, ["tests/rounds/judge_2.py is not in the list"])


def test_a_file_that_is_not_there_is_seen(copy):
    (copy / "tests/rounds/ordered.py").unlink()
    assert differs(copy) == (27, ["tests/rounds/ordered.py is not here"])


def test_a_change_needs_its_reason(copy):
    text = (copy / "BLOBS.txt").read_text(encoding="utf-8")
    then = re.search(r"^tests/rounds/work.py +([0-9a-f]{40})", text, re.MULTILINE)[1]
    (copy / "BLOBS.txt").write_text(text.replace(f"{then} {then}", f"{'0' * 40} {then}"), encoding="utf-8")
    assert differs(copy) == (27, ["tests/rounds/work.py is not as at the commit, and nothing says why"])
    (copy / "BLOBS.txt").write_text(text + "tests/rounds/work.py was changed after the runs: it was not\n", encoding="utf-8")
    assert differs(copy) == (27, ["tests/rounds/work.py is said to have changed, and has not"])
