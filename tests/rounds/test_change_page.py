# SPDX-License-Identifier: Apache-2.0
"""results/change shows rounds of a side build that is not in this tree. The judges here do not know a round of its kind, so none
is asked: the page of the rounds has to say what the judges of that build wrote into the archives, and each page that names the
side build has to say that it is not the one that is handed in. How both judges are asked again stands on the page of the rounds."""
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


def rows(part):
    """The rows of each archive of a part, by its name, and the first word of what the server said after it."""
    found = {}
    for packed in sorted((RECORDED / part).glob("*.tar.xz")):
        name = packed.name.removesuffix(".tar.xz")
        with tarfile.open(packed) as tar:
            said = tar.extractfile(f"{name}/rounds.jsonl").read().decode()
            after = tar.extractfile(f"{name}/after.txt").read().decode()
        found[name] = [json.loads(line) for line in said.splitlines()], re.match(r"Linux (\S+),", after)[1]
    return found


@pytest.fixture(scope="module", params=PARTS)
def part(request):
    return request.param, rows(request.param)


def went_on(found):
    """The silence of each change after which both judges said that the machine was the same."""
    return {name: row["silence_ms"] for name, (several, _) in found.items() for row in several
            if row["case"] == "change" and (row["verdict"], row["observed"]) == ("PASS", "change_survived")}


def page():
    return (RECORDED / "README.md").read_text(encoding="utf-8")


def test_the_table_says_what_the_judges_wrote(part):
    name, found = part
    archives, changes = PARTS[name]
    assert len(found) == archives and all(row["key_scan"] == "checked" for several, _ in found.values() for row in several)
    silent, odd = went_on(found), (RECORDED / name / "odd-1").is_dir()
    assert len(silent) == changes
    if odd:
        assert "\nodd-1, 7.0.0-44-generic after it: as the plan says\n  all of it went on: yes\n" in (RECORDED / name / "summary.txt").read_text()
    good = changes + odd
    line, = [line for line in page().splitlines() if line.startswith(f"| [`{name}`]({name}/summary.txt)")]
    middle, longest = statistics.median(silent.values()), max(silent.values())
    times = f"| {middle:,} ms | {longest:,} ms |" if odd else "| {:,} and {:,} ms | |".format(*sorted(silent.values()))
    assert line.endswith(f"| {good} of {good} {times}")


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
        name: (found[name][1], silence) for name, silence in silent.items()}


def test_the_control_that_has_to_fail_did():
    (row,), linux = rows("again")["again-lying-1"]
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
