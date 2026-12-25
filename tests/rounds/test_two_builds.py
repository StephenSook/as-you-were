# SPDX-License-Identifier: Apache-2.0
"""The four runs of results/two-builds, judged once more from their files. They count for no number of ours, but texts name
what came out: how many machines went on, the middle of the silences, the load and the leader. It is counted again here."""
import json
import math
from pathlib import Path
import shutil
import statistics
import uuid

import pytest

import cluster_judge
import cluster_sum
from conftest import change

ROOT = Path(__file__).resolve().parents[2]
RECORDED = ROOT / "results/two-builds"
BUILDS = {"old": "00354d0e3820", "new": "59704e324c85"}


@pytest.fixture(scope="module")
def roots():
    with cluster_sum.runs(RECORDED) as found:
        yield {root.name: root for root in found}


@pytest.fixture(scope="module")
def said(roots):
    return {name: cluster_judge.judge(root) for name, root in roots.items()}


def silences(found):
    return sorted(m["silence_ms"] for m in found["machines"].values())


def ms(value):
    return f"{math.floor(value + .5):,}"


def test_both_judges_say_that_every_machine_went_on(roots, said, capsys):
    assert sorted(roots) == ["new-1", "new-2", "old-1", "old-2"]
    cluster_sum.once(roots.values())
    assert cluster_judge.main(roots.values()) == 0, capsys.readouterr().out
    assert [(one["verdict"], one["kept"], one["of"]) for one in said.values()] == [("PASS", 8, 8)] * 4


def test_each_run_is_of_the_build_that_its_name_says(roots):
    for name, root in roots.items():
        builds = {json.loads(path.read_text())["provenance"]["build"][:12] for path in root.glob("*/meta.json")}
        assert builds == {BUILDS[name.split("-")[0]]}


def test_the_texts_say_what_the_files_say(said):
    readme, page = (RECORDED / "README.md").read_text(), (ROOT / "docs/CLUSTER-TEST.md").read_text()
    middle = {name: statistics.median(silences(one)) for name, one in said.items()}
    times, load = {}, {name: f"{one['load']:.1f}" for name, one in said.items()}
    for pair in "12":
        old, new = f"old-{pair}", f"new-{pair}"
        shown = {name: f"{ms(middle[name])} ms ({ms(silences(one)[0])} to {ms(silences(one)[-1])})" for name, one in said.items()}
        assert f"| Pair {pair}: middle of the eight silences | {shown[old]} | {shown[new]} <!--" in readme
        assert f"| Pair {pair}: load of the computer in the minute before the order | {load[old]} | {load[new]} |" in readme
        row, = (line for line in page.splitlines() if line.startswith(f"| Pair {pair}, "))
        assert f" | {middle[new] / 1000:.1f} s | {middle[old] / 1000:.1f} s <!--" in row
        assert f" Load {load[new]} " + (f"and {load[old]} |" if load[new] != load[old] else "in both |") in row
        times[pair] = max(middle[old], middle[new]) / min(middle[old], middle[new])
    assert max(times.values()) <= 1.2 and middle["old-2"] > middle["new-2"]
    assert f"It is {times['1']:.2f} times in pair 1 and {times['2']:.2f} times in pair 2, and there the older build is" in readme
    leader = {name: f"{one['times']['leader']:.1f}" for name, one in said.items()}
    assert (f"after {leader['old-1']} and {leader['old-2']} s with the older build, and after {leader['new-1']} and "
            f"{leader['new-2']} s with the release") in readme


def test_a_machine_that_did_not_go_on_is_noticed(roots, tmp_path):
    """The new connection after the crash finds another start of the machine."""
    root = shutil.copytree(roots["new-2"], tmp_path / "new-2")
    another = lambda row: row["step"] == "new_connection" and row["data"].update(boot=str(uuid.uuid4()))  # noqa: E731
    change(root / "3-panic", "events.jsonl", lambda rows: [another(row) for row in rows])
    found = cluster_judge.judge(root)
    assert (found["verdict"], found["kept"], found["of"]) == ("FAIL", 7, 8)
