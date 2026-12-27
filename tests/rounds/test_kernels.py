# SPDX-License-Identifier: Apache-2.0
"""The trial before the three crashes on Ubuntu's 7.0.0-44 (results/kernels), which lies in an archive and is in no number.
Both judges are asked about it again, and what the page says of it is what its files say. The three themselves lie there
unpacked, and test_record and again.py ask about them."""
import json
from pathlib import Path
import re
import tarfile

import pytest

import record

ROOT = Path(__file__).resolve().parents[2]
RECORDED = ROOT / "results/kernels"
PAGE = RECORDED / "README.md"
TRIAL, NOT_PLAYED = "installed-44-trial-2", "installed-44-trial"
SAID = {"1-live": "PASS", "1-panic": "PASS", "1-restart": "FAIL"}


@pytest.fixture(scope="module")
def trial(tmp_path_factory):
    to = tmp_path_factory.mktemp("kernels")
    with tarfile.open(RECORDED / "trial-installed.tar.xz") as packed:
        packed.extractall(to, filter="data")
    assert sorted(path.name for path in to.iterdir()) == [NOT_PLAYED, TRIAL]
    return to


def programs(folder):
    """The kernel of the server, its build, and the SHA-256 of each of our programs on it."""
    meta, = record.rows(folder / "meta.json")
    said = meta["provenance"]
    return said["kernel"], said["build"], said["commit"], json.dumps(said["release"], sort_keys=True)


@pytest.mark.parametrize("case", SAID)
def test_both_judges_say_the_same_of_the_trial_again(trial, tmp_path, checker, case):
    # pack asks both, and one that says something else than the other is an error.
    assert record.pack(trial / TRIAL / case, tmp_path / f"run-{case}", checker) == SAID[case]
    row, = [row for row in record.rows(trial / TRIAL / "rounds.jsonl") if row["case"] == case.partition("-")[2]]
    assert row["verdict"] == SAID[case]


def test_the_trial_had_what_the_three_had(trial):
    those = {path.parent.parent.name: programs(path) for path in RECORDED.glob("installed-44-*/judged/*-panic")}
    assert sorted(those) == ["installed-44-1", "installed-44-2", "installed-44-3"]
    assert {programs(trial / TRIAL / "1-panic")} == set(those.values())
    assert programs(trial / TRIAL / "1-panic")[0] == "7.0.0-44-generic"


def test_the_page_says_of_the_trial_what_its_files_say(trial):
    panic, = [row for row in record.rows(trial / TRIAL / "rounds.jsonl") if row["case"] == "panic"]
    assert f"A trial came before them, as the plan says: also {panic['verdict']}, silent for {panic['silence_ms']:,} ms, " \
           "and in no number." in PAGE.read_text(encoding="utf-8")
    assert not re.search(r"trial", (RECORDED / "again.txt").read_text(encoding="utf-8"))


def test_the_try_before_it_never_came_to_a_crash(trial):
    assert sorted(path.name for path in (trial / NOT_PLAYED).iterdir()) == ["cases.json", "interrupted.json", "totals.json"]
    assert json.loads((trial / NOT_PLAYED / "interrupted.json").read_text())["status"] == "INCOMPLETE"
    assert "An earlier try of the trial never came to its crash" in PAGE.read_text(encoding="utf-8")
