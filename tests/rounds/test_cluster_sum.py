"""The numbers of the recorded crashes of three servers come from the files of the runs, and from nowhere else."""
import json
from pathlib import Path
import shutil

import pytest

import cluster_sum
from conftest import change
from test_cluster_judge import kept, lost  # noqa: F401: two played runs, made once

RESULTS = Path(__file__).resolve().parents[2] / "results"
RECORDED = sorted(p.parent for p in RESULTS.glob("cluster-*/summary.txt"))


@pytest.mark.parametrize("folder", RECORDED, ids=lambda p: p.name)
def test_the_recorded_runs_say_what_their_summary_says(folder):
    assert cluster_sum.main(["--check", str(folder)]) == 0


@pytest.fixture
def series(lost, tmp_path):  # noqa: F811
    folder = tmp_path / "cluster-played"
    for name in "12":
        shutil.copytree(lost, folder / name)
    return folder


def facts(folder):
    rows = [json.loads(line[5:]) for line in (folder / "summary.txt").read_text().splitlines() if line.startswith("FACT ")]
    assert all(sorted(row) == ["commit", "id", "n", "run", "unit", "value", "worst"] for row in rows)
    return {row["id"].removeprefix("cluster-played-"): (row["value"], row["n"], row["worst"]) for row in rows}


def test_two_plain_crashes_are_counted(series):
    assert cluster_sum.main([str(series)]) == 0 == cluster_sum.main(["--check", str(series)])
    found = facts(series)
    assert found["runs"][0] == 2 and found["went-on"] == (0, 16, 0)
    assert found["met-request"][0] + found["met-guest-line"][0] <= 16 and "silent-s" not in found
    assert found["server-up-s"] == (12.0, 6, 12.0)


def test_a_run_that_broke_off_is_shown_and_not_counted(series, tmp_path):
    cluster_sum.main([str(series)])
    before = facts(series)
    shutil.copytree(series / "2", series / "3")
    for path in [*(series / "3").glob("*-panic"), series / "3/2-live"]:
        shutil.rmtree(path)
    for name in ("crash.jsonl", "times.json"):
        (series / "3" / name).unlink(missing_ok=True)
    (series / "3/rounds.jsonl").write_text(json.dumps(
        dict(round=2, case="live", verdict="INCOMPLETE", observed="TimeoutError")) + "\n")
    packed = tmp_path / "packed/cluster-played"
    assert cluster_sum.main(["--pack", str(series), str(packed)]) == 0 and (packed / "3.tar.xz").is_file()
    text = (packed / "summary.txt").read_text()
    assert "3 runs" in text and "2 FAIL, 1 INCOMPLETE" in text
    assert "run 3, NOT as planned\nIt broke off at 2-live TimeoutError. It is in no number below." in text
    after = facts(packed)
    assert (before.pop("runs"), after.pop("runs")) == ((2, 2, None), (2, 3, None)) and after == before


def test_a_summary_that_was_typed_is_found(series):
    cluster_sum.main([str(series)])
    text = (series / "summary.txt").read_text()
    (series / "summary.txt").write_text(text.replace('"value": 0', '"value": 16'))
    assert cluster_sum.main(["--check", str(series)]) == 1
    (series / "summary.txt").write_text(text)
    change(series / "1", "3-panic/meta.json", lambda rows: rows[0].update(disk_survived=not rows[0]["disk_survived"]))
    assert cluster_sum.main(["--check", str(series)]) == 1


def test_runs_of_two_programs_are_no_series(series):
    change(series / "1", "3-panic/meta.json", lambda rows: rows[0]["provenance"].update(commit="1" * 40))
    with pytest.raises(ValueError, match="2 different programs"):
        cluster_sum.main([str(series)])


def test_machines_that_went_on_have_a_silence(kept, tmp_path):  # noqa: F811
    folder = tmp_path / "cluster-played"
    shutil.copytree(kept, folder / "1")
    assert cluster_sum.main([str(folder)]) == 0
    assert facts(folder)["went-on"] == (8, 8, 8) and facts(folder)["silent-s"][1] == 8
    on_disk, confirmed, _ = facts(folder)["confirmed-on-disk"]
    assert on_disk == confirmed > 0
    # The callers went on after the crash, and what was confirmed then says nothing about the crash.
    on_disk, before, _ = facts(folder)["confirmed-before-on-disk"]
    assert confirmed > on_disk == before > 0


def test_a_write_counts_as_kept_only_when_it_was_confirmed_and_is_on_the_disk(kept):  # noqa: F811
    found = cluster_sum.judge(kept)
    machines = list(found["machines"].values())
    for machine, on_disk in zip(machines, (0, 7, 11, None, 10, 10, 10, 10), strict=True):
        machine.update(confirmed=10, confirmed_before=8, on_disk=on_disk)
    said = [json.loads(line[5:]) for line in cluster_sum.numbers("x", [found], "1" * 40)]
    assert {row["id"]: (row["value"], row["n"]) for row in said if "confirmed" in row["id"]} == {
        "x-confirmed-on-disk": (57, 70), "x-confirmed-before-on-disk": (47, 56)}


def test_a_packed_series_says_the_same(series, tmp_path, capsys):
    cluster_sum.main([str(series)])
    packed = tmp_path / "packed/cluster-played"
    assert cluster_sum.main(["--pack", str(series), str(packed)]) == 0
    assert sorted(p.name for p in packed.iterdir()) == ["1.tar.xz", "2.tar.xz", "summary.txt"]
    assert (packed / "summary.txt").read_text() == (series / "summary.txt").read_text()
    assert cluster_sum.main(["--check", str(packed)]) == 0


def test_a_run_that_lies_unpacked_beside_its_archive_is_the_same_run(series, tmp_path):
    packed = tmp_path / "packed/cluster-played"
    assert cluster_sum.main(["--pack", str(series), str(packed)]) == 0
    with cluster_sum.tarfile.open(packed / "1.tar.xz") as tar:
        tar.extractall(packed, filter="data")
    assert cluster_sum.main(["--check", str(packed)]) == 0
    crash = packed / "1/crash.jsonl"
    whole = crash.read_text()
    for spoil in (lambda: crash.write_text(whole + "\n"), crash.unlink, lambda: (packed / "1/more.txt").write_text("")):
        crash.write_text(whole)
        spoil()
        with pytest.raises(ValueError, match="is not what 1.tar.xz holds"):
            cluster_sum.main(["--check", str(packed)])


def test_a_series_with_a_round_that_the_judges_do_not_agree_on_is_not_packed(series, tmp_path):
    (series / "2/1-live/guest.jsonl").unlink()
    with pytest.raises(ValueError, match="raw input"):
        cluster_sum.main(["--pack", str(series), str(tmp_path / "cluster-played-2")])


def test_a_folder_without_runs_says_nothing(tmp_path):
    with pytest.raises(ValueError, match="no runs"):
        cluster_sum.main([str(tmp_path)])
