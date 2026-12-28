"""results/cluster-spread keeps the tests that judged its runs, in its folder tools. They are those of the commit that judged
the runs, byte for byte, except where tools/BLOBS.txt says why not."""
from hashlib import sha1, sha256
import importlib.util
import json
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


def kept(name):
    """A module of tools, under a name of its own: the tests beside this file have one of the same name."""
    spec = importlib.util.spec_from_file_location(f"kept_{name}", TOOLS / "tests/rounds" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ordered = kept("ordered")
LIST = """How these runs were ordered. 28 December 2026, times in UTC.
{line}
  run-1 ours NEW release --moved --point --spread 1@0,3@2,2@4.8 --new worker-3
What the program that works through the list writes down:
  10:00:02 run-1 begins, load 1.48 1.80 1.84
  10:05:00 run-1 ended with 0
"""


def a_list(folder, line):
    (folder / "orders.txt").write_text(LIST.format(line=line))
    return folder / "orders.txt"


@pytest.mark.parametrize("line,written", [
    ("The list was written at 09:59:58.250, with the tests of commit abcdef1.", "2026-12-28T09:59:58.250"),
    ("The list was written on 27 December 2026 at 18:16:31 UTC. Tests of commit abcdef1.", "2026-12-27T18:16:31")],
    ids=["at a time with its fraction, on the day at the head", "on a day and at a second of its own"])
def test_when_a_list_was_written(tmp_path, line, written):
    """The second way is that of the plan of results/cluster-spread: the day of its runs at its head, and the day and the
    second of its writing in a line of its own."""
    assert ordered.read(a_list(tmp_path, line)) == {"run-1": dict(
        written=written, tests="abcdef1", began="2026-12-28T10:00:02", ended="2026-12-28T10:05:00", code=0)}


@pytest.mark.parametrize("line,words", [
    ("The list was written on 27 December 2026. Tests of commit abcdef1.", "nobody knows when"),
    ("The list was written at 18:16:31 UTC. Tests of commit abcdef1.", "nobody knows when"),
    ("The list was written on 27 Decembre 2026 at 18:16:31 UTC. Tests of commit abcdef1.", "does not match format")],
    ids=["a day without a time", "a second without its day", "a month that does not exist"])
def test_a_list_without_a_time_that_can_be_read_is_refused(tmp_path, line, words):
    with pytest.raises(ValueError, match=words):
        ordered.read(a_list(tmp_path, line))


def show(folder, called, made):
    """A run whose eight machines virtax made at this time."""
    machines = [dict(name=f"{called}-{i}", phase="running", made=f"2026-12-28T{made}.{i}Z") for i in range(1, 9)]
    (folder / called).mkdir()
    (folder / called / "control.jsonl").write_text(json.dumps(dict(when="before", said={"ctl-1": dict(machine=machines)})) + "\n")


@pytest.mark.parametrize("written", ["10:00:01", "10:00:03"], ids=["before the run began", "after it began"])
def test_a_run_that_began_before_its_list_was_written_is_refused(tmp_path, written):
    a_list(tmp_path, f"The list was written on 28 December 2026 at {written} UTC. Tests of commit abcdef1.")
    show(tmp_path, "run-1", "10:01:00")
    if written < "10:00:02":
        assert ordered.match(tmp_path) == {"run-1": ("run-1", 0)}
    else:
        with pytest.raises(ValueError, match="is no run that"):
            ordered.match(tmp_path)


def test_the_list_of_the_page_can_be_read():
    runs = ordered.read(PAGE / "orders.txt")
    assert len(runs) == 33 and {(run["written"], run["tests"]) for run in runs.values()} == {
        ("2026-12-27T18:16:31", "0c6fcfa0f832384c4eae844b706a80969fa05be1")}


# The plan as it was published in commit 423bc4c36, before the first run began: its SHA-256, and its length in bytes.
PLAN = ("c69c83db64f16e2ee0e36442aedcff125982c71242c8bb2f248561d8d7e21907", 8890)


def test_the_list_begins_with_the_plan_as_it_was_published():
    text = (PAGE / "orders.txt").read_bytes()
    assert len(text) > PLAN[1] and sha256(text[:PLAN[1]]).hexdigest() == PLAN[0]


def test_the_list_says_how_each_run_ended():
    runs = ordered.read(PAGE / "orders.txt")
    assert all(run["written"][:19] <= run["began"] <= run["ended"] for run in runs.values())
    assert sorted(name for name, run in runs.items() if run["code"]) == ["plain-3", "run-27"]
