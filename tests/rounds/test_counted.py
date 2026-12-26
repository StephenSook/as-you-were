# SPDX-License-Identifier: Apache-2.0
"""The rounds that tests/facts.py counts by itself. No other judge reads them, so it has to refuse one in which something was
lost, and one in which nothing was asked or seen."""
import json
from pathlib import Path
import re
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from facts import COUNTS, objects_again, went_on  # noqa: E402

NET = ROOT / "results/net"


@pytest.mark.parametrize("path", sorted(ROOT.glob("results/*/again.txt")), ids=lambda path: path.parent.name)
def test_facts_asks_the_judge_that_wrote_it(path):
    script, = re.findall(r"python3 tests/rounds/(\w+\.py) ", path.read_text().splitlines()[0])
    assert COUNTS.get(path.parent.name, "again.py") == script


@pytest.mark.parametrize("name", ["callers-1", "callers-2", "callers-3"])
def test_the_counted_rounds_went_on(name):
    assert went_on(NET / name)


@pytest.mark.parametrize("name", [
    "callers-nothing",  # none of the tables was read
    "callers-no-entered",  # the one for callers from outside was not
    "callers-full",  # all but two held connections went on, and those two only ran out of time
])
def test_a_round_that_lost_connections_did_not_go_on(name):
    assert not went_on(NET / name)


def planted(tmp_path, change):
    """callers-1 with one thing changed in what its two ends saw."""
    text = (NET / "callers-1/ends.txt").read_text()
    ends, end = json.JSONDecoder().raw_decode(text, text.index("{"))
    change(ends)
    (tmp_path / "ends.txt").write_text(text[:text.index("{")] + json.dumps(ends) + text[end:])
    return tmp_path


def nobody_asked(ends):
    ends["held"] = {}
    ends["stream"] = {"numbers": [0, 0], "longest_silence_s": [0, 0], "wrong": []}
    for key in ("opened_last", "udp"):
        ends[key].update({name: 0 for name in ("asked", "went_on", "answered") if name in ends[key]})


@pytest.mark.parametrize("change", [
    nobody_asked,
    lambda ends: ends.update(held={}),
    lambda ends: ends["held"].update({"machine-first": "TimeoutError timed out"}),
    lambda ends: ends["opened_last"].update(asked=0, went_on=0),
    lambda ends: ends["udp"].update(asked=0, answered=0),
    lambda ends: ends["stream"].update(numbers=[6830, 0]),
    lambda ends: ends["stream"].update(numbers=[]),
    lambda ends: ends["opened_last"].update(went_on=399),
    lambda ends: ends["stream"].update(wrong=["after 7 came 9"]),
], ids=["nobody asked", "none held", "one held ran out of time", "none opened", "no answer asked for", "a stream one way",
        "no stream", "one lost", "a number left out"])
def test_what_was_not_asked_did_not_go_on(tmp_path, change):
    assert went_on(planted(tmp_path, lambda ends: None))
    assert not went_on(planted(tmp_path, change))


@pytest.mark.parametrize("name", ["network-1", "network-2", "network-3"])
def test_the_counted_objects_are_there_again(name):
    assert objects_again(NET / name)


@pytest.mark.parametrize("name", ["network-nothing", "network-one-missing"])
def test_objects_that_are_gone(name):
    assert not objects_again(NET / name)


@pytest.mark.parametrize("said", ["0 objects before, 0 after, 0 gone, 0 new", "2696 objects before, 2696 after, 1 gone, 1 new", ""])
def test_no_object_seen_is_none_that_is_there_again(tmp_path, said):
    shutil.copy(NET / "network-1/counted.txt", tmp_path)
    assert objects_again(tmp_path)
    (tmp_path / "counted.txt").write_text(said + "\n")
    assert not objects_again(tmp_path)
