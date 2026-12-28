"""results/cluster-spread keeps the tests that judged its runs, in its folder tools. They are those of the commit that judged
the runs, byte for byte, except where tools/BLOBS.txt says why not. Its list begins with the plan as it was published, and its
summaries say what its runs wrote of themselves as they ended."""
from hashlib import sha1, sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

import pytest

PAGE = Path(__file__).resolve().parents[2] / "results" / "cluster-spread"
TOOLS = PAGE / "tools"
# The folders of archives of the page. tests/rounds/test_record.py asks that each one is judged again, and here it is.
RECORDED = [PAGE / "ours-0c6fcfa0f832", PAGE / "plain-0.1.19"]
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
    assert differs(TOOLS) == (31, [])


@pytest.fixture
def copy(tmp_path):
    shutil.copytree(TOOLS, tmp_path / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path / "tools"


def test_one_byte_more_is_seen(copy):
    path = copy / "tests/rounds/judge.py"
    path.write_bytes(path.read_bytes() + b"\n")
    assert differs(copy) == (31, ["tests/rounds/judge.py has another blob id"])


def test_a_file_that_the_list_does_not_name_is_seen(copy):
    (copy / "tests/rounds/judge_2.py").write_text("")
    assert differs(copy) == (31, ["tests/rounds/judge_2.py is not in the list"])


def test_a_file_that_is_not_there_is_seen(copy):
    (copy / "tests/rounds/ordered.py").unlink()
    assert differs(copy) == (31, ["tests/rounds/ordered.py is not here"])


def test_a_change_needs_its_reason(copy):
    text = (copy / "BLOBS.txt").read_text(encoding="utf-8")
    then = re.search(r"^tests/rounds/work.py +([0-9a-f]{40})", text, re.MULTILINE)[1]
    (copy / "BLOBS.txt").write_text(text.replace(f"{then} {then}", f"{'0' * 40} {then}"), encoding="utf-8")
    assert differs(copy) == (31, ["tests/rounds/work.py is not as at the commit, and nothing says why"])
    (copy / "BLOBS.txt").write_text(text + "tests/rounds/work.py was changed after the runs: it was not\n", encoding="utf-8")
    assert differs(copy) == (31, ["tests/rounds/work.py is said to have changed, and has not"])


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


def check(*folders):
    """What the kept tests say of these folders, as the README of the page asks it."""
    return subprocess.run([sys.executable, "-B", TOOLS / "tests/rounds/cluster_sum.py", "--check", *folders], capture_output=True,
                          text=True, timeout=900, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))


def test_the_page_is_what_its_runs_say():
    done = check(*RECORDED)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.count("as the files of its runs say") == 2


@pytest.fixture
def page_copy(tmp_path):
    # The names of the numbers come from the place below results/, and the list has to find all the runs that it ordered.
    copy = tmp_path / "results/cluster-spread"
    copy.mkdir(parents=True)
    shutil.copy(PAGE / "orders.txt", copy)
    for name in ("ours-0c6fcfa0f832", "plain-0.1.19"):
        shutil.copytree(PAGE / name, copy / name)
    assert check(copy / "plain-0.1.19").returncode == 0
    return copy


def test_a_summary_that_says_another_number_is_refused(page_copy):
    summary = page_copy / "plain-0.1.19/summary.txt"
    text = summary.read_text()
    went_on = '"id": "cluster-spread-plain-0.1.19-went-on", "value": '
    summary.write_text(text.replace(f"{went_on}0,", f"{went_on}1,"))
    assert summary.read_text() != text and check(page_copy / "plain-0.1.19").returncode == 1


def test_a_round_with_a_line_less_is_seen(page_copy):
    # The judge judges a round's files, not its verdict.json, the caller's own word: a changed word there alone changes nothing.
    archive, cut = page_copy / "plain-0.1.19/plain-3.tar.xz", "plain-3/7-panic/caller.jsonl"
    with tarfile.open(archive) as tar:
        members = [(m, tar.extractfile(m).read() if m.isfile() else None) for m in tar.getmembers()]
    with tarfile.open(archive, "w:xz") as tar:
        for m, data in members:
            if m.name == cut:
                data = b"".join(data.splitlines(keepends=True)[:-1])
                m.size = len(data)
            tar.addfile(m, io.BytesIO(data) if data is not None else None)
    assert cut in {m.name for m, _ in members} and check(page_copy / "plain-0.1.19").returncode == 1


page = importlib.util.module_from_spec(spec := importlib.util.spec_from_file_location("spread_verdicts", PAGE / "verdicts.py"))
spec.loader.exec_module(page)


def facts(folder):
    rows = [json.loads(line[5:]) for line in (PAGE / folder / "summary.txt").read_text().splitlines() if line.startswith("FACT ")]
    return {row["id"].removeprefix(f"cluster-spread-{folder}-"): row for row in rows}


@pytest.mark.parametrize("folder", ["ours-0c6fcfa0f832", "plain-0.1.19"])
def test_the_summary_gives_what_the_runs_wrote_as_they_ended(folder):
    """The summaries were written after the runs, with the reader changed. What each run wrote of itself when it ended
    says the same."""
    runs, said = page.verdicts(PAGE / folder), facts(folder)
    assert len(runs) >= 3 and said["went-on"]["value"] == sum(run["kept"] for run in runs.values())
    assert said["new-answered"]["value"] == sum(run["new"]["answered"] for run in runs.values())


def test_verdicts_txt_is_what_the_files_say():
    assert (PAGE / "verdicts.txt").read_text() == page.report()
