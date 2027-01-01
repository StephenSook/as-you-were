# SPDX-License-Identifier: Apache-2.0
"""results/change shows rounds of a side build that is not in this tree. The judges here do not know a round of its kind, so none
is asked: the page of the rounds has to say what the judges of that build wrote into the archives, and each page that names the
side build has to say that it is not the one that is handed in. How both judges are asked again stands on the page of the rounds."""
from collections import namedtuple
from functools import cache
import hashlib
import json
from pathlib import Path
import re
import statistics
import tarfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
RECORDED = ROOT / "results/change"
# Of each part: its archives, and the changes that PLAN.txt wants a machine to go on in, without the one under odd registers.
PARTS = {"one": (15, 13), "again": (16, 13), "eight": (2, 2)}
PACKED = [RECORDED / part for part in PARTS]
LINUX = {"44": "7.0.0-44-generic", "56": "7.0.0-56-generic"}
Round = namedtuple("Round", "rows before after kept")


def kept(text):
    """The reserved region in MiB is the memmap with a dollar sign."""
    return [int(size) for size in re.findall(r"\bmemmap=(\d+)M\$0x[0-9a-f]+\b", text)]


@cache
def rows(part):
    """Each archive's rows, Linux before and after, and kept region wherever recorded."""
    found = {}
    for packed in sorted((RECORDED / part).glob("*.tar.xz")):
        name = packed.name.removesuffix(".tar.xz")
        with tarfile.open(packed) as tar:
            said = tar.extractfile(f"{name}/rounds.jsonl").read().decode()
            before = tar.extractfile(f"{name}/before.txt").read().decode()
            after = tar.extractfile(f"{name}/after.txt").read().decode()
            sizes = [size for path in (f"{name}/change.txt", f"{name}/steps.txt") if path in tar.getnames()
                     for size in kept(tar.extractfile(path).read().decode())]
        found[name] = Round([json.loads(line) for line in said.splitlines()], re.match(r"Linux (\S+),", before)[1],
                            re.match(r"Linux (\S+),", after)[1], sizes)
    return found


@pytest.fixture(scope="module", params=PARTS)
def part(request):
    return request.param, rows(request.param)


def went_on(found):
    """The silence of each change after which both judges said that the machine was the same."""
    return {name: row["silence_ms"] for name, run in found.items() for row in run.rows
            if row["case"] == "change" and (row["verdict"], row["observed"]) == ("PASS", "change_survived")}


def page():
    return (RECORDED / "README.md").read_text(encoding="utf-8")


def table_line(name):
    line, = [line for line in page().splitlines() if line.startswith(f"| [`{name}`]({name}/summary.txt)")]
    return line


def test_the_table_says_what_the_judges_wrote(part):
    name, found = part
    archives, changes = PARTS[name]
    assert len(found) == archives and all(row["key_scan"] == "checked" for run in found.values() for row in run.rows)
    silent, odd = went_on(found), (RECORDED / name / "odd-1").is_dir()
    assert len(silent) == changes
    if odd:
        assert "\nodd-1, 7.0.0-44-generic after it: as the plan says\n  all of it went on: yes\n" in (RECORDED / name / "summary.txt").read_text()
    good = changes + odd
    line = table_line(name)
    middle, longest = statistics.median(silent.values()), max(silent.values())
    times = f"| {middle:,} ms | {longest:,} ms |" if odd else "| {:,} and {:,} ms | |".format(*sorted(silent.values()))
    assert line.endswith(f"| {good} of {good} {times}")


def test_the_kept_region_is_the_one_in_the_rounds(part):
    name, found = part
    shown = re.fullmatch(r"(\d+) GiB", table_line(name).split("|")[2].strip())
    assert shown
    size = int(shown[1]) * 1024
    silent = went_on(found)
    for run, record in found.items():
        if run in silent:
            assert record.kept, run
        assert all(value == size for value in record.kept), run
    if name in ("one", "again"):
        assert kept((RECORDED / name / "odd-1/steps.txt").read_text()) == [size]


@pytest.mark.parametrize("name", ("one", "again"))
def test_the_odd_registers_and_the_machine_went_on(name):
    odd = RECORDED / name / "odd-1"
    machine = json.loads((odd / "round.json").read_text())
    wake = json.loads((odd / "wake.jsonl").read_text())
    assert machine["faults"] == 0 and not wake["differences"]
    assert wake["boot"] == machine["boot"] and wake["went_on"] is True
    assert f"machine {machine['machine']} goes on\n" in (odd / "steps.txt").read_text()

    before = (odd / "before.txt").read_text()
    registers = re.findall(r"^odd: holds (\S+)", before, re.M)
    assert len(set(registers)) == len(registers) == 80
    # Each report repeats the register list and ends with the comparison that spanned the change.
    held = before.split("odd: turn=", 1)[0].replace("odd: ", "odd: again: ").splitlines()
    after = (odd / "after.txt").read_text()
    start, *reports = after.split("odd: turn=")
    assert not start and reports
    compared, = {int(n) for n in re.findall(r" held=(\d+)$", after, re.M)}
    assert len(registers) - compared == (0 if name == "one" else 4)
    previous = int(re.findall(r"^odd: turn=(\d+)", before, re.M)[-1])
    for report in reports:
        counts, *lines, result = report.splitlines()
        turn, right, wrong = map(int, re.fullmatch(r"(\d+) right=(\d+) wrong=(\d+)", counts).groups())
        assert previous < turn == right and wrong == 0
        previous = turn
        assert re.fullmatch(rf"odd: again: STOOD turn=\d+ cycles=\d+ held={compared}", result)
        assert lines == held

    text = page()
    assert (f"`odd-1`: a machine that holds an odd value in {len(registers)} registers went on, "
            "and each one that it compared was the same afterwards.") in text
    if name == "one":
        assert f"In `one` it compared all {compared}." in text
    else:
        assert (f"In `again` it compared {compared}: it leaves out the four in which the processor notes its last branches, "
                "while that goes on.") in text


def test_the_pages_count_the_changes_to_the_other_linux():
    # PLAN.txt puts the refusal between odd-2 and second-1. It leaves Linux as it was.
    order = [f"change-{n}" for n in range(1, 11)] + ["fresh-1", "odd-1", "odd-2", "refused-1", "second-1"]
    for name, prefix in (("one", ""), ("again", "again-")):
        found = rows(name)
        assert set(went_on(found)) == {prefix + run for run in order if run not in ("odd-1", "refused-1")}
        linux, other, same = LINUX["56"], 0, []
        for run in order:
            if run == "odd-1":
                odd = RECORDED / name / run
                before = (odd / "where.txt").read_text().splitlines()[0]
                after, = re.findall(r"Linux version (\S+)", (odd / "console.txt").read_text())
                if name == "again":
                    shown, = re.findall(r"^\| `odd-1` \| (\d+) \| no caller \|", page(), re.M)
                    assert LINUX[shown] == after
            else:
                record = found[prefix + run]
                before, after = record.before, record.after
            assert before == linux and after in LINUX.values(), (name, run)
            if run == "refused-1":
                assert before == after
            elif before == after:
                same.append((run, after))
            else:
                other += 1
            linux = after

        assert same == [("fresh-1", LINUX["56"])]
        total = other + len(same)
        fresh, version = same[0]
        assert (f"In each series of {total} changes, {other} went to the other version, "
                f"and one (`{fresh}`) was a fresh start of `{version}`.") in page()
        claim = (f"went on in {total} of {total} changes: {other} to the other Ubuntu kernel version, "
                 "and one a fresh start of the same one.")
        for path in ("README.md", "docs/TESTS.md"):
            line, = [line for line in (ROOT / path).read_text(encoding="utf-8").splitlines() if "results/change/README.md" in line]
            assert claim in line, path


def test_the_facts_are_those_of_the_rows(part):
    name, found = part
    silent = went_on(found)
    lines = (RECORDED / name / "summary.txt").read_text().splitlines()
    count, silence = [json.loads(line[5:]) for line in lines if line.startswith("FACT ")]
    good = len(silent) + (RECORDED / name / "odd-1").is_dir()
    assert (count["id"], count["value"], count["n"]) == (f"change-{name}-went-on", good, good)
    assert (silence["id"], silence["value"], silence["n"], silence["worst"]) == (
        f"change-{name}-silence-ms", statistics.median(silent.values()), len(silent), max(silent.values()))


def test_each_round_of_the_long_part_is_on_the_page():
    found = rows("again")
    silent = went_on(found)
    shown = {name: (linux, silence) for name, linux, silence in re.findall(r"^\| `(again-[a-z0-9-]+)` \| (44|56)[^|]* \| ([\d,]+) \|", page(), re.M)}
    assert shown.keys() == silent.keys()
    assert {name: (LINUX[linux], int(silence.replace(",", ""))) for name, (linux, silence) in shown.items()} == {
        name: (found[name].after, silence) for name, silence in silent.items()}


def test_the_control_that_has_to_fail_did():
    row, = rows("again")["again-lying-1"].rows
    assert (row["verdict"], row["observed"], row["silence_ms"], row["confirmed"]) == ("FAIL", "guest_restarted", 6871, 206)
    text = page()
    assert "FAIL `guest_restarted`. The caller waited 6,871 ms" in text and "The 206 numbers that it had confirmed" in text


def test_the_plan_is_the_one_from_before():
    digest = hashlib.sha256((RECORDED / "PLAN.txt").read_bytes()).hexdigest()
    assert f"`{digest}`" in page()
    for name in PARTS:
        assert re.search(rf"^{digest}  \S*results/change/PLAN\.md$", (RECORDED / name / "log.txt").read_text(), re.M), name


def test_every_page_says_that_it_is_not_the_build_that_is_handed_in():
    text = page()
    commit = re.search(r"^\*\*This is not in the build that I hand in\.\*\* .*\[one commit, `([0-9a-f]{12})`\]\(https://github\.com/StephenSook/as-you-were/commit/\1[0-9a-f]{28}\)",
                       text.split("\n## ")[0], re.M)[1]
    assert "**Virtual servers only,**" in text.split("\n## ")[0]
    for name in ("README.md", "docs/TESTS.md", "docs/COMMITS.md", "results/README.md"):
        lines = [line for line in (ROOT / name).read_text(encoding="utf-8").splitlines() if commit in line]
        assert len(lines) == 1, name
        assert re.search(r"side build[^|]{0,20}not the one (that )?I hand in", lines[0], re.I), name
