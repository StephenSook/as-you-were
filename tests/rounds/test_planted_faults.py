# SPDX-License-Identifier: Apache-2.0
"""The runs of results/planted-faults, counted again from their packed files, and what the page there says of them."""
import json
from pathlib import Path
import re

import pytest

import cluster_sum
import died
import died_sum

RECORDED = Path(__file__).resolve().parents[2] / "results/planted-faults"
SERIES = {"ours": True, "plain": False}  # Is a second Linux of ours there?
WAYS = ("interrupt", "receive", "memory", "stack", "program", "triple", "hardware")


@pytest.fixture(scope="module")
def summaries():
    return {series: died_sum.summary(RECORDED / series) for series in SERIES}


@pytest.fixture(scope="module")
def facts(summaries):
    rows = [json.loads(line.removeprefix("FACT ")) for text in summaries.values() for line in text.splitlines()
            if line.startswith("FACT ")]
    return {row["id"].removeprefix("planted-faults-"): row for row in rows}


@pytest.fixture(scope="module")
def page():
    return (RECORDED / "README.md").read_text()


def row_of(way, facts):
    """A line of the page's table."""
    line = f"| `{way}` |"
    for series in SERIES:
        on, silent = (facts[f"{series}-{way}-{what}"] for what in ("went-on", "silent-s"))
        names = ", ".join(f"planted-faults-{series}-{way}-{what}" for what in ("went-on", "silent-s"))
        line += f" {on['value']} of {on['n']} | {silent['worst']} s <!-- fact: {names} --> |"
    return line


@pytest.mark.parametrize("series", SERIES)
def test_the_summary_is_what_the_files_say(summaries, series):
    assert summaries[series] == (RECORDED / series / "summary.txt").read_text()
    assert {path.name for path in (RECORDED / series).iterdir()} == {
        "summary.txt", *(f"{way}-{n}.tar.xz" for way in WAYS for n in (1, 2))}


def test_each_run_ended_as_expected_before_it(facts):
    for series, ours in SERIES.items():
        for way in WAYS:
            on, kept, beside, promised = (facts[f"{series}-{way}-{what}"] for what in (
                "went-on", "marker-kept", "beside-went-on", "as-promised"))
            assert promised["value"] == promised["n"] == 2 and on["n"] == kept["n"] == beside["n"] == 8
            assert on["value"] == (0 if died.expected(way, ours) == "again" else 8)
            assert kept["value"] == beside["value"] == 8 and f"{series}-{way}-reset-by-hand-s" not in facts


def test_the_table_has_the_counted_numbers(facts, page):
    assert [line for line in page.splitlines() if re.match(r"\| `[^|]*\| \d+ of ", line)] == [row_of(way, facts) for way in WAYS]


def test_all_runs_had_the_same_tests_and_the_list_says_what_ran_beside_them(summaries):
    tests = {found for text in summaries.values() for found in re.findall(r"tests of commit (\w+)", text)}
    listed = (RECORDED / "orders.txt").read_text()
    assert len(tests) == 1 and tests.pop() in listed
    assert len(re.findall(r"^  [\d:]{8} \S+ ended with 0$", listed, re.M)) == len(SERIES) * len(WAYS) * 2


def test_what_the_page_says_of_a_dying_linux_stands_on_its_console(tmp_path):
    """With virtax alone a wrong write in a program's call ends that program, and Linux goes on without another start."""
    for series in SERIES:
        for way in WAYS:
            run = cluster_sum.unpack(RECORDED / series / f"{way}-1.tar.xz", tmp_path / f"{series}-{way}", died_sum.MARK)
            told = json.loads((run / "way.json").read_text())
            assert told["planted"] and told["named"] == (died.SAYS[way] is not None)
            assert told["lived"] == (way == "program" and series == "plain")
            assert told["switches"]["kernel.panic_on_oops"] == int(series == "ours")
            if way == "hardware":
                assert "Machine check: Processor Context Corrupt" in (run / "last-words.txt").read_text()


def test_the_page_of_the_tests_counts_the_rows_of_the_table_of_planted_faults():
    root = RECORDED.parents[1]
    table = (root / "docs/PLANTED.md").read_text(encoding="utf-8").split("\n| What I spoilt |")[1].split("\n\n")[0].splitlines()[2:]
    # The rows that begin with a bold word are those in which a check missed the fault at least once, and they come first.
    bold = [row.startswith("| **") for row in table]
    assert bold == sorted(bold, reverse=True) and 0 < sum(bold) < len(bold)
    said = f"I planted {len(bold)} kinds of faults. In {sum(bold)} of them a check missed one at least once, and [the table](PLANTED.md) begins with those."
    assert said in (root / "docs/MORE-TESTS.md").read_text(encoding="utf-8")


def test_the_short_table_has_the_words_of_the_files_that_it_names():
    """Each row: the words in backquotes stand in the file that the row names last, and the test that said them is there, with its kind."""
    root = RECORDED.parents[1]
    page = (root / "docs/PLANTED.md").read_text(encoding="utf-8")
    rows = page.split("\n| Without this step |")[1].split("\n\n")[0].splitlines()[2:]
    assert len(rows) == 9 and page.count("**Nine of them in short.**") == 1
    for row in rows:
        step, words, where = (cell.strip() for cell in row.strip("|").split(" | "))
        said, = re.findall(r"`([^`]+)`", words)
        *tests, file = [root / "docs" / to for to in re.findall(r"\]\(([^)]+)\)", where)]
        # A console can end in the middle of a letter.
        assert said in file.read_text(encoding="utf-8", errors="replace"), step
        assert tests and all(test.is_file() for test in tests), step
        for kind in re.findall(r"its kind `([^`]+)`", where):
            assert re.search(rf"(?<![\w-]){re.escape(kind)}(?![\w-])", tests[0].read_text(encoding="utf-8")), step
