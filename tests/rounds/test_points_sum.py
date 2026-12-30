# SPDX-License-Identifier: Apache-2.0
"""What points_sum.py counts, over made-up rounds with a list, and over the recorded ones when there are any."""
import json
from pathlib import Path
import re
import tarfile

import pytest

import points_sum
from test_points import good, ours, saved, summed

RECORDED = sorted(path.parent for path in (Path(__file__).resolve().parents[2] / "results/points").glob("*/summary.txt"))
LIST = """How these rounds were ordered. 24 December 2026, times in UTC.
The list was written at 08:00:00.100. Tests of commit 0123abcd.
  a-1 points NEW --from 61 --to 62 --every 10 --part 0.5
  a-2 points NEW --from 62 --to 61 --every 10 --part 0.8
  a-3 points NEW --from 61 --to 62 --every 60 --part 0.5
  08:01:00 a-1 begins
  08:06:00 a-1 ended with 0
  08:07:00 a-2 begins
  08:12:00 a-2 ended with 1
  08:13:00 a-3 begins
  08:20:00 a-3 ended with 0
"""


@pytest.fixture
def series(tmp_path):
    folder = tmp_path / "results/points/a"
    folder.mkdir(parents=True)
    (folder / "orders.txt").write_text(LIST)
    for name, utc, every, part in (("a-1", "08:01:20", 10, 0.5), ("a-2", "08:07:20", 10, 0.8), ("a-3", "08:13:20", 60, 0.5)):
        files = good()
        files["meta"].update(utc=f"2026-12-24T{utc}Z", every=every, part=part, virtax="vx 0.1.21")
        if name == "a-2":
            files["stopped"] = "no machine was started from a point\n"
            files["new"] = [row for row in files["new"] if row["ns"] < 125e9]
        searched_and_saved(folder / name, files)
    return folder


def searched_and_saved(folder, files):
    """A new round is counted only with the word that its files were searched for the keys of its servers."""
    folder.mkdir()
    (folder / "key-scan.json").write_text('{"key_scan": "checked"}\n')
    saved(folder, files)


def test_a_round_that_was_not_searched_for_keys_is_refused(series):
    (series / "a-2/key-scan.json").unlink()
    with pytest.raises(ValueError, match="a-2: the search for keys of its servers says nothing"):
        points_sum.summary(series)


def facts(text):
    rows = [json.loads(line.removeprefix("FACT ")) for line in text.splitlines() if line.startswith("FACT ")]
    return {row["id"].removeprefix("points-a-"): (row["value"], row["n"], row["worst"]) for row in rows}


def test_rounds_with_the_same_time_between_points_are_counted_together(series):
    text = points_sum.summary(series)
    had = facts(text)
    assert had["10s-went-on"] == (1, 2, None) and had["60s-went-on"] == (1, 1, None)
    assert had["10s-answers-gone"] == (124, 1, 124) and had["60s-writes-gone"] == (49, 1, 49)
    assert had["10s-still-ms"] == (30, 6, 30) and had["60s-still-ms"] == (30, 3, 30)
    assert had["10s-connection-went-on"] == (0, 2, None) and had["10s-after-notice-s"] == (1.2, 1, 1.2)
    assert had["60s-answered-on-ms"][1:] == (1, had["60s-answered-on-ms"][0])
    assert "NOT BACK a-2: not_back" in text and "COUNTED a-3" in text


def test_rounds_with_our_build_are_counted_by_themselves_and_with_their_own_commit(series):
    files = ours()
    files["meta"].update(utc="2026-12-24T08:21:20Z", every=10, part=0.5, virtax="vx 0.1.19")
    searched_and_saved(series / "b-1", files)
    (series / "orders.txt").write_text(LIST + """The list of the other half was written at 08:00:01.200. Tests of commit 89abcdef.
  b-1 points NEW release --from 61 --to 62 --every 10 --part 0.5
  08:21:00 b-1 begins
  08:26:00 b-1 ended with 0
""")
    text = points_sum.summary(series)
    had = facts(text)
    assert had["ours-connection-went-on"] == (1, 1, None) and had["ours-writes-gone"] == (0, 1, 0)
    assert had["10s-connection-went-on"] == (0, 2, None) and had["10s-went-on"] == (1, 2, None)
    assert "our build and no points" in text and not {"ours-point-age-s", "ours-still-ms"} & had.keys()
    rows = [json.loads(line[5:]) for line in text.splitlines() if line.startswith("FACT ")]
    assert {row["commit"] for row in rows if "-ours-" in row["id"]} == {"89abcdef"}
    assert {row["commit"] for row in rows if "-ours-" not in row["id"]} == {"0123abcd"}


def test_rounds_whose_program_also_looked_at_the_list_are_counted_by_themselves(series):
    files = good()
    files["meta"].update(utc="2026-12-24T08:21:20Z", every=10, part=0.5, virtax="vx 0.1.21", list=True)
    searched_and_saved(series / "c-1", files)
    (series / "orders.txt").write_text(LIST + """A second list was written at 08:20:30.200. Tests of commit 89abcdef.
  c-1 points NEW --from 61 --to 62 --every 10 --part 0.5 --list
  08:21:00 c-1 begins
  08:26:00 c-1 ended with 0
""")
    text = points_sum.summary(series)
    had = facts(text)
    assert had["10s-list-went-on"] == (1, 1, None) and had["10s-went-on"] == (1, 2, None)
    assert "a point every 10 s, and a look at the list of machines" in text


def test_a_round_is_left_out_only_with_a_reason_in_the_list(series):
    (series / "a-1/broke_off.txt").write_text("a server was not there\n")
    summed(series / "a-1")
    with pytest.raises(ValueError, match="the list says why it broke off"):
        points_sum.summary(series)
    (series / "orders.txt").write_text(LIST + "  a-1 broke off: a server was not there\n")
    assert facts(points_sum.summary(series))["10s-went-on"] == (0, 1, None)


def test_a_round_that_is_missing_is_noticed(series):
    (series / "orders.txt").write_text(LIST + "  a-4 points NEW --from 61 --to 62 --every 10 --part 0.2\n")
    with pytest.raises(ValueError, match="does not say where a-4 is"):
        points_sum.summary(series)


def test_the_packed_rounds_have_every_file_as_it_was_but_the_journals_of_the_servers(series, tmp_path):
    for name in ("a-1", "a-2", "a-3"):
        (series / name / "journal-a-end.txt").write_text(f"what a server of {name} wrote\n")
        summed(series / name)
    target = tmp_path / "packed/results/points/a"
    target.mkdir(parents=True)
    (target / "orders.txt").write_text(LIST)
    points_sum.pack(series, target)
    for name in ("a-1", "a-2", "a-3"):
        with tarfile.open(target / f"{name}.tar.xz") as tar:
            has = {Path(member.name).name: tar.extractfile(member).read() for member in tar if member.isfile()}
        assert has == {path.name: path.read_bytes() for path in (series / name).iterdir() if path.name != "journal-a-end.txt"}
    lines, apart = points_sum.summary(target).splitlines(), f"  {points_sum.points.APART} journal-a-end.txt"
    assert lines.count(apart) == 3 and [line for line in lines if line != apart] == points_sum.summary(series).splitlines()


@pytest.mark.parametrize("folder", RECORDED, ids=lambda path: path.name)
def test_the_recorded_rounds_say_what_their_summary_says(folder):
    assert points_sum.summary(folder) == (folder / "summary.txt").read_text()


def test_each_row_of_the_second_series_on_the_page_is_what_the_files_of_its_round_say():
    folder = Path(__file__).resolve().parents[2] / "results/points/again"
    page, lines_a_second, answers_a_second, wanted = (folder.parent / "README.md").read_text(), [], [], {}
    with points_sum.runs(folder, points_sum.MARK) as roots:
        for root in roots:
            code, _, _, had = points_sum.points.look(root)
            assert code == 0
            row = [f"{had['silent_s']:.2f} s", f"{had['answers_gone']:,}", f"{had['writes_gone']:,}"]
            if root.name.startswith("list-"):
                assert had["old_ended"].startswith("ConnectionResetError") and had["writes_on_old_disk"] == had["writes_gone"]
                lines_a_second.append(had["writes_gone"] / had["point_age_s"])
                answers_a_second.append((had["answers_gone"] / had["point_age_s"], root.name))
                more = [f"{had['point_age_s']:.2f} s", "reset", f"{had['after_notice_s']:.2f} s"]
            else:
                more = ["no point", f"went on, after {had['old_silent_s']:.2f} s without an answer", "no such wait"]
            meta = json.loads((root / points_sum.MARK).read_text())
            load = f"{meta['load_before'][0]:.0f} and {meta['load_after'][0]:.0f}"
            wanted[root.name] = [load, more[0], row[1], row[2], more[1], row[0], more[2]]
    rows = re.findall(r"^\| `((?:list|again)-[^`]+)`[^|]* \| (.*) \|$", re.sub(r" <!-- .*? -->", "", page), re.M)
    assert len(rows) == 7 and {name: cells.split(" | ") for name, cells in rows} == wanted
    assert f": {min(lines_a_second):.1f} to {max(lines_a_second):.1f} lines for each second" in page
    (least, where), *others = sorted(answers_a_second)
    assert f"{others[0][0]:.1f} to {others[-1][0]:.1f} were lost for each second in five rounds, and {least:.1f} in `{where}`" in page
