"""The numbers of the recorded crashes of three servers come from the files of the runs, and from nowhere else."""
import json
from pathlib import Path
import shutil

import pytest

import cluster_judge
import cluster_sum
from conftest import change
# Played runs, each made once.
from test_cluster_judge import copy, grown, kept, lost, one_of_three, play_all, quick, spread  # noqa: F401

RESULTS = Path(__file__).resolve().parents[2] / "results"
RECORDED = sorted(p.parent for name in ("cluster-*", "one-of-three/*", "three-*/*") for p in RESULTS.glob(f"{name}/summary.txt"))


@pytest.mark.parametrize("folder", RECORDED, ids=cluster_sum.name_of)
def test_the_recorded_runs_say_what_their_summary_says(folder):
    assert cluster_sum.main(["--check", str(folder)]) == 0


@pytest.fixture(scope="session")
def lost_again(tmp_path_factory):
    return play_all(tmp_path_factory.mktemp("lost_again"), new=True)


@pytest.fixture
def series(lost, lost_again, tmp_path):  # noqa: F811
    folder = tmp_path / "cluster-played"
    for name, run in (("1", lost), ("2", lost_again)):
        shutil.copytree(run, folder / name)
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


def test_a_run_that_broke_off_is_shown_and_not_counted(series, kept, tmp_path):  # noqa: F811
    cluster_sum.main([str(series)])
    before = facts(series)
    shutil.copytree(kept, series / "3")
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
    change(series / "1", "3-panic/events.jsonl", lambda rows: [
        r["data"].update(disk="0" * 64) for r in rows if r["step"] == "inspection"])
    assert cluster_sum.main(["--check", str(series)]) == 1


def test_the_marker_is_what_the_machine_showed_and_not_what_the_test_wrote_of_it(series):
    """meta.json has a field for it, and whoever writes that file can write anything there."""
    marker = lambda: cluster_sum.judge(series / "1")["machines"]["3"]["disk_survived"]  # noqa: E731
    change(series / "1", "3-panic/meta.json", lambda rows: rows[0].update(disk_survived=False))
    assert marker() is True
    change(series / "1", "3-panic/meta.json", lambda rows: rows[0].update(disk_survived=True))
    change(series / "1", "3-panic/events.jsonl", lambda rows: [
        r["data"].update(disk="0" * 64) for r in rows if r["step"] == "inspection"])
    assert marker() is False


def test_a_run_under_another_name_is_not_a_second_one(series):
    """Every file of it says the same as before. It was counted twice."""
    shutil.copytree(series / "1", series / "3")
    with pytest.raises(ValueError, match="run 3 is run 1 once more"):
        cluster_sum.main([str(series)])
    # Nor when only one machine of it lies in another run.
    shutil.rmtree(series / "3")
    shutil.rmtree(series / "2/4-panic")
    shutil.copytree(series / "1/4-panic", series / "2/4-panic")
    with pytest.raises(ValueError, match="run 2 is run 1 once more, or a part of it"):
        cluster_sum.main([str(series)])


def test_a_run_that_failed_as_a_whole_adds_nothing_to_what_was_kept(kept, tmp_path):  # noqa: F811
    """Its eight machines went on. But the cluster did not come back, and that run is no proof of anything."""
    good = cluster_sum.judge(kept)
    bad = json.loads(json.dumps(good))
    bad.update(of_run=["control_plane_lost"], reasons=["control_plane_lost"], verdict="FAIL")
    one, two = ({row["id"][2:]: (row["value"], row["n"]) for row in (
        json.loads(line[5:]) for line in cluster_sum.numbers("x", runs, "1" * 40))} for runs in ([good], [good, bad]))
    for name in ("went-on", "marker-kept", "confirmed-on-disk", "confirmed-before-on-disk",
                 "confirmed-before-order-on-disk", "met-request", "met-guest-line"):
        assert two[name] == (one[name][0], 2 * one[name][1])
    assert two["silent-s"] == one["silent-s"] and one["went-on"] == (8, 8)
    assert not cluster_sum.whole(bad) and not cluster_sum.whole(dict(good, gaps=["not_one_crash"]))
    folder = tmp_path / "cluster-played"
    shutil.copytree(kept, folder / "1")
    change(folder / "1", "control.jsonl", lambda rows: [said.update(leader=None) for said in rows[1]["said"].values()])
    cluster_sum.main([str(folder)])
    assert "wrong with this run itself (control_plane_lost)" in (folder / "summary.txt").read_text()
    assert facts(folder)["went-on"] == (0, 8, 0)


def test_the_list_of_the_runs_is_held_against_what_their_files_say(series, monkeypatch):
    monkeypatch.setattr(cluster_sum.ordered, "match", lambda folder: {"1": ("all-1", 0), "2": ("all-2", 0)})
    assert cluster_sum.main([str(series)]) == 0
    text = (series / "summary.txt").read_text()
    assert "run 2, ordered as all-2, as planned" in text and "each of them is accounted for" in text
    monkeypatch.setattr(cluster_sum.ordered, "match", lambda folder: {"1": ("all-1", 0), "2": ("all-2", 1)})
    with pytest.raises(ValueError, match="all-2 ended with 1, and its files say something else"):
        cluster_sum.main([str(series)])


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


def test_machines_beside_the_crash_are_counted_by_themselves(one_of_three, quick, tmp_path):  # noqa: F811
    """Four went on through the crash of their own server. The other four were only asked, and are in no sum with them."""
    folder = tmp_path / "results/one-of-three/played"
    shutil.copytree(one_of_three, folder / "1")
    change(folder / "1", "times.json", lambda rows: rows[0]["servers"][0].update(unit_ns=rows[0]["asked_ns"] + 7 * 10**9))
    assert cluster_sum.main([str(folder)]) == 0
    rows = [json.loads(line[5:]) for line in (folder / "summary.txt").read_text().splitlines() if line.startswith("FACT ")]
    assert all(row["id"].startswith("one-of-three-played-") and row["run"] == "one-of-three-played" for row in rows)
    found = {row["id"].removeprefix("one-of-three-played-"): (row["value"], row["n"], row["worst"]) for row in rows}
    looks = [json.loads(line) for path in (folder / "1").glob("*-live.jsonl") for line in path.read_text().splitlines()]
    assert found["went-on"] == (4, 4, 4) and found["beside-went-on"] == (4, 4, None)
    assert found["beside-answered"] == (len(looks), len(looks), None) and len(looks) > 8
    assert found["beside-slowest-ms"][1:] == (4, max(row["took_ms"] for row in looks))
    assert found["silent-s"][1] == found["beside-pause-s"][1] == 4
    assert found["worker-s"] == (7.0, 1, 7.0) and found["called-dead"] == (0, 1, None)


def test_a_new_machine_and_crashes_one_after_the_other_have_numbers_of_their_own(grown, spread, tmp_path):  # noqa: F811
    folder = tmp_path / "new/cluster-played"
    assert cluster_sum.main(["--pack", str(shutil.copytree(grown, tmp_path / "made/1").parent), str(folder)]) == 0
    found = facts(folder)
    assert found["new-answered"] == (1, 1, None) and found["new-ready-s"] == (0, 1, 0) and found["went-on"] == (8, 8, 8)
    assert "called-dead" not in found and "pause-at-a-crash-s" not in found
    folder = tmp_path / "apart/cluster-played"
    shutil.copytree(spread, folder / "1")
    cluster_sum.main([str(folder)])
    found = facts(folder)
    # Four machines on each worker, and each of them had a pause at the crashes of servers 2 and 3.
    assert found["called-dead"] == (0, 3, None) and found["pause-at-a-crash-s"][1] == 16 and "new-answered" not in found


def test_the_longest_time_without_an_answer():
    looks = [dict(at_ns=n * 10**9, took_ms=took, boot=boot) for n, took, boot in
             ((0, 100, "a"), (1, 300, "a"), (2, 5000, None), (7, 50, "a"), (8, 50, "a"))]
    assert cluster_judge.longest_pause(looks) == 5750 and cluster_judge.longest_pause(looks[:1]) is None


def test_a_write_counts_as_kept_only_when_it_was_confirmed_and_is_on_the_disk(kept):  # noqa: F811
    """Every confirmed write stays in the count. On a disk that nobody could read none of them was kept, and it is named."""
    found = cluster_sum.judge(kept)
    machines = list(found["machines"].values())
    for machine, on_disk in zip(machines, (0, 7, 11, None, 10, 10, 10, 10), strict=True):
        machine.update(confirmed=10, confirmed_before=8, confirmed_before_order=6, on_disk=on_disk)
    said = [json.loads(line[5:]) for line in cluster_sum.numbers("x", [found], "1" * 40)]
    assert {row["id"]: (row["value"], row["n"]) for row in said if "disk" in row["id"]} == {
        "x-confirmed-on-disk": (57, 80), "x-confirmed-before-on-disk": (47, 64),
        "x-confirmed-before-order-on-disk": (36, 48), "x-disks-read": (7, 8)}
    fourth, fifth = list(found["machines"])[3:5]
    assert cluster_sum.unread("2", found) == [
        f"run 2, machine {fourth}: its disk could not be read, so its 10 confirmed writes count as not kept"]
    found["machines"][fifth].update(confirmed=None, on_disk=None)
    assert len(cluster_sum.unread("2", found)) == 2 and "nobody knows" in cluster_sum.unread("2", found)[1]


def test_a_disk_that_could_not_be_read_stands_in_the_summary(series):
    change(series / "1", "3-panic/events.jsonl", lambda rows: [
        r["data"]["devices"].pop("kept") for r in rows if r["step"] == "inspection"])
    cluster_sum.main([str(series)])
    text = (series / "summary.txt").read_text()
    assert facts(series)["disks-read"] == (8, 16, None) and "run 1, machine 3: its disk could not be read" in text
    # The judge asks for that disk too. So nothing of this run counts, and all that was confirmed in it is in the count.
    assert "wrong with this run itself (round_does_not_count)" in text
    on_disk, confirmed, _ = facts(series)["confirmed-on-disk"]
    assert on_disk == sum(m["confirmed"] for m in cluster_sum.judge(series / "2")["machines"].values()) < confirmed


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


@pytest.mark.parametrize("name,twice", [("1/crash.jsonl", 1), ("2/../1/crash.jsonl", 1), ("./2/crash.jsonl", 1),
                                        ("more.txt", 1), ("2/crash.jsonl", 1), ("2/new.txt", 2)])
def test_an_archive_with_a_file_of_another_run_is_refused(series, tmp_path, name, twice):
    """One that is called 2 and held files of run 1 wrote over them, and nothing said so."""
    packed = tmp_path / "packed/cluster-played"
    assert cluster_sum.main(["--pack", str(series), str(packed)]) == 0
    (packed / "2.tar.xz").rename(packed / "old")
    with (cluster_sum.tarfile.open(packed / "old") as old,
          cluster_sum.tarfile.open(packed / "2.tar.xz", "x:xz") as new):
        for member in old.getmembers():
            new.addfile(member, old.extractfile(member) if member.isfile() else None)
        for _ in range(twice):
            new.addfile(cluster_sum.tarfile.TarInfo(name))
    with pytest.raises(ValueError, match="2.tar.xz (holds|has a file twice)"):
        cluster_sum.main(["--check", str(packed)])


def test_an_archive_that_is_no_run_is_not_left_out_in_silence(series, tmp_path):
    packed = tmp_path / "packed/cluster-played"
    assert cluster_sum.main(["--pack", str(series), str(packed)]) == 0
    with cluster_sum.tarfile.open(packed / "3.tar.xz", "x:xz") as tar:
        tar.add(series / "1/crash.jsonl", "3/crash.jsonl")
    with pytest.raises(ValueError, match="3.tar.xz .* is no run"):
        cluster_sum.main(["--check", str(packed)])


def test_a_series_with_a_round_that_the_judges_do_not_agree_on_is_not_packed(series, tmp_path):
    (series / "2/1-live/guest.jsonl").unlink()
    with pytest.raises(ValueError, match="raw input"):
        cluster_sum.main(["--pack", str(series), str(tmp_path / "cluster-played-2")])


def test_what_a_run_says_never_reads_as_a_number(series):
    """What stands behind a line break in the name of a run got a line of its own, and tests/facts.py took it for a number."""
    (series / "2").rename(series / '2\nFACT {"id": "planted"}')
    with pytest.raises(ValueError, match="read as a number of ours"):
        cluster_sum.main([str(series)])


def test_a_folder_without_runs_says_nothing(tmp_path):
    with pytest.raises(ValueError, match="no runs"):
        cluster_sum.main([str(tmp_path)])
