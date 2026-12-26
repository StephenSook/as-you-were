# SPDX-License-Identifier: Apache-2.0
"""The recorded rounds of elsewhere.py, and the same with one thing in their files or in their list changed."""
import json
from pathlib import Path
import shutil

import pytest

import cluster_sum
import elsewhere_sum

RECORDED = Path(__file__).resolve().parents[2] / "results/elsewhere"
SERIES = sorted(path.parent.name for path in RECORDED.glob("*/summary.txt"))


def facts(text):
    rows = [json.loads(line.removeprefix("FACT ")) for line in text.splitlines() if line.startswith("FACT ")]
    return {row["id"]: (row["value"], row["n"]) for row in rows}


@pytest.fixture
def place(tmp_path):
    """The folders with their list."""
    return Path(shutil.copytree(RECORDED, tmp_path / "results/elsewhere"))


@pytest.mark.parametrize("series", SERIES)
def test_the_recorded_rounds_say_what_their_summary_says(series):
    assert elsewhere_sum.summary(RECORDED / series) == (RECORDED / series / "summary.txt").read_text()


def test_what_the_first_named_build_did():
    ours = facts((RECORDED / "ours-00354d0e3/summary.txt").read_text())
    name = "elsewhere-ours-00354d0e3"
    for kind in ("alive", "cut"):
        assert ours[f"{name}-{kind}-passed"] == (0, 1) and ours[f"{name}-{kind}-stayed"] == ours[f"{name}-{kind}-no-start"] == (1, 1)
    assert ours[f"{name}-straight-refused"] == (1, 1) and f"{name}-straight-passed" not in ours


def change(path, old, new):
    text = path.read_text()
    assert text.count(old) == 1
    path.write_text(text.replace(old, new))


@pytest.mark.parametrize("old, new, words", [
    ("  08:51:43 alive-1 begins\n", "  08:55:43 alive-1 begins\n", "is no round that"),
    ("  alive-1 elsewhere NEW release --alive\n  cut-2", "  alive-1 elsewhere NEW release --alive\n  cut-9 elsewhere NEW release\n  cut-2",
     "does not say where cut-9 is"),
    ("  09:02:56 straight-1 begins\n", "  09:02:56 straight-1 begins\n  cut-2 broke off: for no reason\n", "its files do not"),
])
def test_a_list_that_says_something_else_is_refused(place, old, new, words):
    change(place / "orders.txt", old, new)
    with pytest.raises(ValueError, match=words):
        elsewhere_sum.summary(place / "ours-00354d0e3")


def test_a_round_that_is_not_shown_or_shown_twice_is_noticed(place):
    ours, other = place / "ours-00354d0e3", place / "other"
    other.mkdir()
    shutil.copy(ours / "cut-2.tar.xz", other)
    for series in (ours, other):
        with pytest.raises(ValueError, match="as one of its own"):
            elsewhere_sum.summary(series)
    for folder in (ours, other):
        (folder / "cut-2.tar.xz").unlink()
    with pytest.raises(ValueError, match="does not say where cut-2 is"):
        elsewhere_sum.summary(ours)


def test_a_file_that_was_changed_shows_nothing_any_more(place, tmp_path):
    packed = place / "ours-00354d0e3/cut-2.tar.xz"
    run = cluster_sum.unpack(packed, tmp_path / "unpacked", elsewhere_sum.MARK)
    packed.unlink()
    shutil.move(run, place / "ours-00354d0e3/cut-2")
    before = elsewhere_sum.summary(place / "ours-00354d0e3")
    assert before == (RECORDED / "ours-00354d0e3/summary.txt").read_text()
    with (place / "ours-00354d0e3/cut-2/to.jsonl").open("a") as file:
        file.write("\n")
    now = elsewhere_sum.summary(place / "ours-00354d0e3")
    assert "to.jsonl was changed" in now and "ours-00354d0e3-cut-passed" not in now


def test_a_later_build_can_have_a_list_of_its_own_with_the_same_names(place):
    before = elsewhere_sum.summary(place / "ours-00354d0e3")
    later = place / "ours-later"
    later.mkdir()
    shutil.copy(place / "ours-00354d0e3/cut-2.tar.xz", later)
    (later / "orders.txt").write_text("""24 December 2026
written at 08:57:00.0, tests of commit 1234567
  cut-2 elsewhere NEW release --cut
  08:57:31 cut-2 begins
  09:02:45 cut-2 ended with 1
""")
    assert facts(elsewhere_sum.summary(later))["elsewhere-ours-later-cut-stayed"] == (1, 1)
    assert elsewhere_sum.summary(place / "ours-00354d0e3") == before
