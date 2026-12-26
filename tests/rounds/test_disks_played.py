# SPDX-License-Identifier: Apache-2.0
"""What results/three-disks/README.md says, against the raw files of its rounds: judged and counted again here."""
import json
from pathlib import Path
import re

import pytest

import disks_judge
import disks_page

PLAYED = Path(__file__).resolve().parents[2] / "results/three-disks"
RUNS = sorted(PLAYED.glob("three-disks-*"))


def test_all_rounds_of_the_plan_are_there():
    number = int(re.search(r"^  (\d+) rounds, one crash in each", (PLAYED / "orders.txt").read_text(), re.M)[1])
    assert [root.name for root in RUNS] == [f"three-disks-{n}" for n in range(1, number + 1)]


@pytest.mark.parametrize("root", RUNS, ids=lambda root: root.name)
def test_the_judge_says_the_same_again(root):
    said = disks_judge.report(root)
    assert said == json.loads((root / "verdict.json").read_text()) and disks_judge.expected(root, said)


@pytest.mark.parametrize("root", RUNS, ids=lambda root: root.name)
def test_a_round_was_played_with_the_build_of_the_plan(root):
    build = re.search(r"^THE BUILD\n  ([0-9a-f]{40}),", (PLAYED / "orders.txt").read_text(), re.M)[1]
    run = disks_judge.Run(root)
    metas = [json.loads((run.path(trial) / "meta.json").read_text()) for trial in run.last]
    assert {meta["provenance"]["build"] for meta in metas} == {build} and all(meta["provenance"]["clean"] for meta in metas)


def test_with_virtax_alone_everything_was_lost():
    said = disks_judge.report(PLAYED / "control")
    assert disks_judge.expected(PLAYED / "control", said) and said == json.loads((PLAYED / "control/verdict.json").read_text())
    assert not disks_judge.Run(PLAYED / "control").takeover
    assert {"writer_of_boot_ended", "writer_of_data_ended", "writer_of_more_ended"} <= set(said["reasons"])


def test_the_facts_are_those_of_the_rounds():
    assert (PLAYED / "facts.txt").read_text() == disks_page.facts(RUNS)


def test_a_round_that_did_not_pass_gives_no_facts():
    with pytest.raises(SystemExit):
        disks_page.facts([PLAYED / "control"])


def test_the_page_has_the_tables_of_its_rounds():
    page = (PLAYED / "README.md").read_text()
    assert all(table in page for table in disks_page.page(RUNS).split("\n\n"))
