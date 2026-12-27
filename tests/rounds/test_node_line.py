# SPDX-License-Identifier: Apache-2.0
"""results/node-line: the judges say of each recorded round what the page there says, and the page has their numbers."""
from pathlib import Path
import re

import pytest

import cluster_sum
import protected
import protected_cases

RECORDED = Path(__file__).resolve().parents[2] / "results" / "node-line"
PAGE = (RECORDED / "README.md").read_text(encoding="utf-8")
ROUNDS = {
    "cases-1": (protected_cases, "cases.jsonl", 2, "INCOMPLETE cases-1: the case switched_off did not come about"),
    "cases-2": (protected_cases, "cases.jsonl", 0, "PASS cases-2"),
    "round-1": (protected, "answers.jsonl", 2, "INCOMPLETE round-1: yes for 2 machines, by each control node: not within 90 s"),
    "round-2": (protected, "answers.jsonl", 0, "PASS round-2"),
}


def look(name, tmp_path):
    judge, mark, *_ = ROUNDS[name]
    return judge.look(cluster_sum.unpack(RECORDED / f"{name}.tar.xz", tmp_path / name, mark))


def test_the_folder_has_these_rounds_and_no_other():
    assert {path.name for path in RECORDED.iterdir()} == {"README.md", *(f"{name}.tar.xz" for name in ROUNDS)}


@pytest.mark.parametrize("name", ROUNDS)
def test_the_judge_says_what_the_page_says(name, tmp_path):
    code, _, words, _ = look(name, tmp_path)
    wanted, begins = ROUNDS[name][2:]
    assert (code, words.startswith(begins)) == (wanted, True), words
    row = next(line for line in PAGE.splitlines() if line.startswith(f"| `{name}` |"))
    assert row.endswith(f"| {begins.split()[0]} |")


def test_the_page_has_the_numbers_of_the_round_with_a_crash(tmp_path):
    numbers = look("round-2", tmp_path)[3]
    assert numbers["wrong_yes"] == 0 and numbers["calm"] == numbers["calm_yes"] and numbers["ready_before_the_restart"]
    for words in (f"{numbers['answers']:,} answers: {numbers['yes']:,} said yes, {numbers['no']} no and {numbers['not_known']} not known",
                  f"all {numbers['calm']} said yes"):
        assert words in PAGE
    assert sum(one["calls"] for one in numbers["calls_without_an_answer"].values()) == 1 and "One call got no answer." in PAGE


def test_the_page_has_each_sentence_of_the_plan_and_the_number_of_calls_without_a_yes(tmp_path):
    numbers, plan = look("cases-2", tmp_path)[3], protected_cases.json.loads(protected_cases.PLAN.read_text())["cases"]
    shown = dict(re.findall(r"^\| `(\w+)` \| [^|]+ \| ([^|]+) \|$", PAGE.split("## The ten cases")[1], re.MULTILINE))
    assert shown == {one["name"]: (one["says"] or "no such line").replace("{s}", "N") for one in plan}
    never = [numbers[one["name"]] for one in plan if one["yes"] == protected_cases.NEVER]
    assert len(never) == 6 and not any(one["yes"] for one in never)
    assert f"there were {sum(one['answers'] for one in never)} calls" in PAGE
