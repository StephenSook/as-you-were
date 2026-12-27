"""Take whole rounds and change one fact at a time."""
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

from conftest import change, form_5, recount
from test_accept import devices
from test_lies import signed
from judge import judge
from virtax import Rig
from faults import catalog, new_seeds, schedule, verify_barriers

RESULTS = Path(__file__).resolve().parents[2] / "results"


@pytest.fixture
def good(played, tmp_path):
    return shutil.copytree(played / "2-live", tmp_path / "good")


def test_verdict(good, played, tmp_path):
    assert judge(good) == "PASS"
    assert judge(played / "1-live") == "PASS"
    assert judge(played / "1-restart") == "FAIL"
    assert judge(tmp_path / "empty") == "INCOMPLETE"
    (good / "guest.jsonl").unlink()
    assert judge(good) == "INCOMPLETE"


@pytest.mark.parametrize("fault", ["duplicate", "last", "clock", "shell_hash", "ram_hash",
                                   "boot", "start_ticks", "count", "proof", "proof_ok"])
def test_changed_reply(good, fault):
    def alter(rows):
        if fault == "duplicate":
            rows.append(rows[-1])
        elif fault == "last":
            rows[-1]["chain"] = "0" * 64
        elif fault == "clock":
            rows[-1]["clock"] = rows[0]["clock"]
        elif fault == "proof_ok":
            rows[-1][fault] = False
        else:
            rows[-1][fault] = 1 if type(rows[-1][fault]) is int else "0" * 64
    change(good, "guest.jsonl", alter)
    assert judge(good) == "FAIL"
    (good / "meta.json").unlink()
    assert judge(good) == "FAIL"


@pytest.mark.parametrize("file", ["events.jsonl", "guest.jsonl", "caller.jsonl", "tcp.jsonl",
                                  "meta.json", "verdict.json"])
def test_truncated(good, file):
    change(good, file, lambda rows: rows.pop())
    assert judge(good) == "INCOMPLETE"


def test_missed_fault(good):
    change(good, "meta.json", lambda rows: rows[0].update(case="panic"))
    assert judge(good) == "INCOMPLETE"


def test_missing_caller_and_duplicate(good):
    (good / "caller.jsonl").unlink()
    change(good, "guest.jsonl", lambda rows: rows.append(rows[-1]))
    assert judge(good) == "FAIL"


def test_barriers_and_order():
    cases = catalog()
    a = list(schedule(cases, [7, 8]))
    assert len(a) == 6 and a == list(schedule(cases, [7, 8]))
    # A later call can go on where the last one ended.
    assert a[3:] == list(schedule(cases, [8], start=2))
    assert [t["round"] for t in a] == [1, 1, 1, 2, 2, 2]
    assert {r["case"] for r in a} == {"live", "restart", "panic"}
    verify_barriers(cases)
    verify_barriers(cases, {"A6", "A7", "A8"})
    # A crash point that is shown does not hold its owner back. One that is open does.
    verify_barriers(cases, {"B6"})
    first = next(row for row in cases["barriers"] if row["state"] == "open")
    with pytest.raises(ValueError, match="open barrier " + first["name"] + "$"):
        verify_barriers(cases, {first["owner"]})
    cases["barriers"][0]["state"] = "built"
    with pytest.raises(ValueError, match="missing"):
        verify_barriers(cases)
    for state, field, said in ("shown", "by", "no proof"), ("shown", "how", "no proof"), ("open", "left", "nothing said"):
        cases = catalog()
        next(row for row in cases["barriers"] if row["state"] == state).pop(field)
        with pytest.raises(ValueError, match=said):
            verify_barriers(cases)


def lines(file, wanted):
    """How many lines of a file in results/ are as `wanted` says."""
    assert file.startswith("results/") and ".." not in file
    text = (RESULTS.parent / file).read_text(encoding="utf-8")
    return sum(bool(re.search(wanted, line)) for line in text.splitlines())


def test_each_crash_point_that_counts_as_shown_is_in_its_file():
    """cases.json says where each point was played. The lines have to be there, as many as it says and not one more."""
    proofs = 0
    for row in catalog()["barriers"]:
        for by in row.get("by", ()):
            proofs += 1
            assert by["count"] > 0 and lines(by["file"], by["lines"]) == by["count"], (row["name"], by["file"])
            # Where some did not come out as they must, `all` says how many were played.
            assert by.keys() in ({"file", "lines", "count"}, {"file", "lines", "count", "of", "all"}), row["name"]
            assert "of" not in by or lines(by["file"], by["of"]) == by["all"] > by["count"], row["name"]
    assert proofs > 20


def test_who_speaks_first_does_not_depend_on_the_number():
    """Five calls with one round each are five times round 1."""
    first = [[t["first"] for t in schedule(catalog(), [seed], start=n)] for seed in (7, 8) for n in (1, 2)]
    assert first == [["caller"] * 3] * 2 + [["guest"] * 3] * 2
    alone = {new_seeds(1)[0] % 2 for _ in range(200)}
    assert alone == {0, 1}
    for _ in range(20):
        seeds = new_seeds(5)
        assert all(a % 2 != b % 2 for a, b in zip(seeds, seeds[1:])) and min(seeds) > 0


def test_form_5_took_it_from_the_number(played, replay, tmp_path):
    raw = shutil.copytree(played / "1-live", tmp_path / "raw")
    change(raw, "meta.json", lambda rows: rows[0]["trial"].update(round=2))
    assert replay(raw) == ("PASS", "no_crash_continuous")
    form_5(raw)
    assert replay(raw) == ("INCOMPLETE", "missing_trial")
    change(raw, "meta.json", lambda rows: rows[0]["trial"].update(round=1))
    assert replay(raw) == ("PASS", "no_crash_continuous")


@pytest.fixture
def seeded(played, tmp_path):
    return shutil.copytree(played, tmp_path / "seeded")


def test_stale_console(seeded):
    from run import observed
    path = seeded / "1-panic"
    trial = json.loads((path / "meta.json").read_text())["trial"]
    assert observed(path, trial)
    def stale(rows):
        panic = next(e for e in rows if e["step"] == "panic")
        panic["data"]["console_from"] = 0
    change(path, "events.jsonl", stale)
    assert not observed(path, trial)
    assert judge(path) == "FAIL"


@pytest.mark.parametrize("field", ["start_ticks", "server_boot_after", "event_id",
                                   "post_notifiers", "start_ns", "server"])
def test_missing_server_evidence(seeded, field):
    path = seeded / "1-live"
    assert judge(path) == "PASS"
    change(path, "meta.json", lambda rows: rows[0].pop(field))
    assert judge(path) == "INCOMPLETE"


def test_old_single_connection_is_insufficient():
    assert judge(RESULTS / "superseded/witness-seeded/1-live") == "INCOMPLETE"


def test_mismatched_challenge(seeded):
    path = seeded / "1-live"
    change(path, "guest.jsonl", lambda rows: rows[-1].update(proof="a" * 64))
    assert judge(path) == "FAIL"


def test_continuity_without_fault_evidence(seeded):
    path = seeded / "1-live"
    change(path, "events.jsonl", lambda rows: rows[1]["data"].update(case="panic"))
    change(path, "meta.json", lambda rows: rows[0].update(case="panic"))
    assert judge(path) == "INCOMPLETE"


def test_no_final_proof(good):
    change(good, "events.jsonl", lambda rows: rows[1].pop("count"))
    assert judge(good) == "INCOMPLETE"


def test_new_build(good):
    change(good, "meta.json", lambda rows: rows[0].update(virtax="old build"))
    assert judge(good) != "PASS"


def test_panic_hit_is_independent_of_stream_timeout(seeded):
    from run import observed
    path = seeded / "2-panic"
    trial = json.loads((path / "meta.json").read_text())["trial"]
    assert judge(path) == "FAIL"
    assert observed(path, trial)
    change(path, "events.jsonl", lambda rows: rows[2]["data"].update(event_id="different"))
    assert not observed(path, trial)


def test_unsupported_dispatch(tmp_path, monkeypatch):
    import run
    import sys
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [
        "run.py", "--run", "invalid", "--rounds", "1", "--rig", "metal", "--suite", "A"])
    assert run.main() != 0
    assert not (tmp_path / "results").exists()


def test_failure_needs_evidence(tmp_path):
    (tmp_path / "verdict.json").write_text('{"verdict":"FAIL"}\n')
    assert judge(tmp_path) == "INCOMPLETE"


@pytest.mark.parametrize("field", ["processor", "timer", "readback", "console", "reverse"])
def test_one_stalled_device(good, field):
    assert judge(good) == "PASS"
    def stall(rows):
        before = rows[0]["devices"]
        row = rows[-2]
        after = row["devices"]
        if field == "processor":
            after["cpus"]["1"] = before["cpus"]["1"]
        elif field == "timer":
            after["timers"]["1"][1] = after["timers"]["1"][0]
        elif field == "reverse":
            row["reverse"] = rows[0]["reverse"]
        else:
            after[field] = before[field]
    change(good, "guest.jsonl", stall)
    (good / "meta.json").unlink()
    assert judge(good) == "FAIL"


def test_the_files_of_a_failed_run_are_kept(tmp_path):
    """They were deleted with all others, and nothing showed any more why a test had failed."""
    from conftest import put_away
    for failed in (False, True):
        played = tmp_path / "played"
        played.mkdir()
        (played / "events.jsonl").write_text("what was seen")
        kept = put_away(str(played), failed, kept=tmp_path)
        assert not played.exists() and (kept is None) == (not failed)
    assert (Path(kept) / "events.jsonl").read_text() == "what was seen"


def test_an_empty_disk_does_not_fill_the_real_one(tmp_path):
    """Some tests make a disk of 192 GB with nothing in it. In memory it takes no room. Moved to the disk with all its
    zeros it filled the computer, and the words of the failed test were lost with it."""
    from conftest import put_away
    played = tmp_path / "played"
    played.mkdir()
    with open(played / "pool.img", "wb") as disk:
        disk.truncate(64 << 20)
    kept = put_away(str(played), True)
    try:
        there = (Path(kept) / "pool.img").stat()
        assert there.st_size == 64 << 20 and there.st_blocks * 512 < 1 << 20 and not played.exists()
    finally:
        shutil.rmtree(Path(kept).parent)


@pytest.mark.parametrize("field", ["cpus", "timers", "readback", "console", "kernel"])
def test_missing_device(good, field):
    devices(lambda d: d.pop(field))(good)
    assert judge(good) == "INCOMPLETE"


def test_missing_reverse_and_proof(good):
    change(good, "guest.jsonl", lambda rows: rows[-1].pop("reverse"))
    assert judge(good) == "INCOMPLETE"
    change(good, "caller.jsonl", lambda rows: rows[-1].pop("expected_proof"))
    assert judge(good) == "INCOMPLETE"


@pytest.mark.parametrize("bad", ["empty", "missing", "duplicate"])
def test_schedule_must_cover_the_controls(bad):
    cases = catalog()
    items = cases["cases"]
    cases["cases"] = {"empty": [], "missing": items[1:], "duplicate": items + items}[bad]
    with pytest.raises(ValueError, match="coverage"):
        list(schedule(cases, [7]))


@pytest.mark.parametrize("words,seeds,start", [
    ([], None, 1), (["--from", "3"], None, 3), (["--seed", "5", "6"], [5, 6], 1)])
def test_each_round_has_a_new_seed(tmp_path, monkeypatch, words, seeds, start):
    """A fixed one only where it is given. The plan of the run is written down before it begins."""
    import run
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(run, "locked_server", lambda rig: (_ for _ in ()).throw(RuntimeError))
    said = []
    for name in ("a", "b"):
        monkeypatch.setattr("sys.argv", ["run.py", "--run", name, "--rig", "qemu", "--suite", "A",
                                         "--rounds", "2", "--server", "7", *words])
        (tmp_path / "results").mkdir(exist_ok=True)
        assert run.main() == 2
        plan = json.loads((tmp_path / "results" / name / "cases.json").read_text())
        said.append([t["seed"] for t in plan[::3]])
        assert [t["round"] for t in plan[::3]] == [start, start + 1]
        assert plan == list(schedule(catalog(), said[-1], start=start))
    assert said == [seeds, seeds] if seeds else len(set(said[0] + said[1])) == 4


@pytest.mark.parametrize("words", [["--seed", "5"], ["--seed", "5", "5"], ["--seed", "0", "1"], ["--from", "0"]])
def test_seeds_that_make_no_plan(tmp_path, monkeypatch, words):
    import run
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["run.py", "--run", "a", "--rig", "qemu", "--suite", "A",
                                     "--rounds", "2", "--server", "7", *words])
    with pytest.raises(SystemExit):
        run.main()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("field,value", [("delay_ms", 9), ("first", "guest"), ("seed", 0), ("round", 0)])
def test_a_trial_that_its_seed_does_not_give(seeded, replay, field, value):
    path = seeded / "1-live"
    assert replay(path)[0] == "PASS"
    change(path, "meta.json", lambda rows: rows[0]["trial"].update({field: value}))
    assert judge(path) == "INCOMPLETE"


def test_missing_verifier(good):
    change(good, "caller.jsonl", lambda rows: rows[-1].pop("expected_proof"))
    assert judge(good) == "INCOMPLETE"


def test_duplicate_field(good):
    path = good / "guest.jsonl"
    text = path.read_text()
    path.write_text(text.replace('{"boot"', '{"count":0,"boot"', 1))
    assert judge(good) != "PASS"


def test_stale_boundary(good):
    change(good, "events.jsonl", lambda rows: rows[1].update(t_ms=rows[2]["t_ms"]))
    assert judge(good) == "FAIL"


@pytest.mark.parametrize("field", ["verdict.json", "guest.jsonl", "caller.jsonl", "meta.json"])
def test_partial_negative_cannot_count(seeded, field):
    from run import observed
    path = seeded / "1-panic"
    trial = json.loads((path / "meta.json").read_text())["trial"]
    (path / field).unlink()
    assert judge(path) == "FAIL"
    assert not observed(path, trial)


@pytest.mark.parametrize("lost", ["verdict.json", "guest.jsonl", "caller.jsonl", "events.jsonl", "meta.json"])
@pytest.mark.parametrize("name,wrong,reason", [
    ("meta.json", lambda rows: rows[0]["after"].update(machine="another"), "machine_changed"),
    ("guest.jsonl", lambda rows: rows[2].update(clock=1), "clock_not_advancing"),
    ("caller.jsonl", lambda rows: rows[2].update(count=1), "out_of_order"),
    ("events.jsonl", lambda rows: rows.append(rows[-1]), "step_twice")])
def test_a_lost_file_hides_no_contradiction(good, replay, lost, name, wrong, reason):
    change(good, name, wrong)
    assert reason in replay(good, all=True)["reasons"]
    if lost != name:
        (good / lost).unlink()
        said = replay(good, all=True)
        assert said["verdict"] == "FAIL" and reason in said["reasons"]


def test_missing_panic_setting():
    from faults import boot

    class Unchecked(Rig):
        def call(self, action, command, timeout):
            return "00000001-0000-0000-0000-000000000000\n"

    with pytest.raises(ValueError, match="notifiers"):
        boot(Unchecked(1))


@pytest.mark.parametrize("field", ["qemu_pid", "virtax", "start_ns", "server", "post_notifiers"])
def test_unverified_panic(seeded, field):
    from run import observed
    path = seeded / "1-panic"
    trial = json.loads((path / "meta.json").read_text())["trial"]
    assert observed(path, trial)
    change(path, "meta.json", lambda rows: rows[0].pop(field))
    assert not observed(path, trial)
    assert judge(path) == "FAIL"


@pytest.mark.parametrize("name", ["witness-checks", "witness-packets", "witness-packets-no-right"])
def test_replay_all_controls(name):
    from run import observed
    root = RESULTS / name
    trials = json.loads((root / "cases.json").read_text())
    reports = [json.loads(line) for line in (root / "rounds.jsonl").read_text().splitlines()]
    assert trials == list(schedule(catalog(), [t["seed"] for t in trials[::3]], by_seed=False))
    assert len(trials) == len(reports)
    for trial, report in zip(trials, reports):
        path = root / f"{trial['round']}-{trial['case']}"
        assert judge(path) == report["verdict"] == trial["expected"]
        assert report["observed"] == trial["reason"]
        assert report["hits"] == 1 and observed(path, trial)


def test_missing_console_file(seeded):
    from run import observed
    path = seeded / "1-panic"
    meta = json.loads((path / "meta.json").read_text())
    (path / f"console-{meta['server']}.log").unlink()
    assert not observed(path, meta["trial"])
    assert judge(path) == "FAIL"


@pytest.fixture
def one_word(good):
    """The same round of a caller that asks for no other word of the guest after the event."""
    def drop(rows):
        assert [row["op"] for row in rows[2:5]] == ["pulse", "arm", "pulse"]
        del rows[3:5]
        for n, row in enumerate(rows, 1):
            row["count"] = n
    for name in ("caller.jsonl", "guest.jsonl"):
        change(good, name, drop)
    change(good, "verdict.json", lambda rows: rows[0].update(last_count=5))
    signed(good)
    recount(good)
    return good


def test_pulse_predates_boundary(one_word, replay):
    assert replay(one_word)[0] == "PASS"
    def earlier(rows):
        rows[2]["clock"] = rows[1]["clock"] + 1
    change(one_word, "guest.jsonl", earlier)
    assert replay(one_word) == ("INCOMPLETE", "unproven_pulse")


@pytest.mark.parametrize("words", [1, 2])
def test_pulse_waited_in_the_buffer(request, replay, words):
    """The caller began to listen for it long after the guest had sent it. Only one that was ordered
    afterwards helps."""
    good = request.getfixturevalue("good" if words == 2 else "one_word")
    def late(rows):
        for row in rows[2:]:
            row["t_ms"] += 3000
    assert replay(good)[0] == "PASS"
    change(good, "caller.jsonl", late)
    change(good, "guest.jsonl", late)
    change(good, "events.jsonl", late)
    recount(good)
    assert replay(good) == (("PASS", "no_crash_continuous") if words == 2 else ("INCOMPLETE", "unproven_pulse"))


@pytest.mark.parametrize("reason,silence,counts", [
    ("TimeoutError", 5000, False), ("TimeoutError", 119_999, False),
    ("TimeoutError", 120_000, True), ("new_start", 5000, True)])
def test_silence_given_up_too_early(untold, tmp_path, reason, silence, counts):
    from run import observed
    path = shutil.copytree(untold, tmp_path / "round")
    trial = json.loads((path / "meta.json").read_text())["trial"]
    stopped, = [json.loads(line)["data"] for line in (path / "events.jsonl").read_text().splitlines() if '"traffic_stopped"' in line]
    assert stopped == {"reason": "new_start"} and observed(path, trial)
    last = json.loads((path / "guest.jsonl").read_text().splitlines()[-1])["t_ms"]
    def wait(rows):
        n = next(n for n, e in enumerate(rows) if e["step"] == "traffic_stopped")
        rows[n]["data"].update(reason=reason)
        for e in rows[n:]:
            e["t_ms"] = last + silence
    change(path, "events.jsonl", wait)
    assert observed(path, trial) == counts


@pytest.mark.parametrize("case,counts", [("restart", False), ("panic", True)])
def test_a_start_that_is_not_on_the_disk(seeded, case, counts):
    """virtax confirms a write before it is safe from a crash of the server, so a crash can take the
    count of starts back. An orderly restart cannot."""
    from run import observed
    path = seeded / f"1-{case}"
    trial = json.loads((path / "meta.json").read_text())["trial"]
    assert observed(path, trial)
    def back(rows):
        first = next(e["data"] for e in rows if e["step"] == "open")
        next(e["data"] for e in rows if e["step"] == "inspection")["starts"] = first["starts"]
    change(path, "events.jsonl", back)
    assert observed(path, trial) == counts


@pytest.mark.parametrize("case,lost,counts", [
    ("restart", True, False), ("panic", True, True), ("panic", False, False)])
def test_a_marker_that_is_not_on_the_disk(seeded, case, lost, counts):
    """A crash soon after the first start takes the marker of the disk back too, and the guest writes
    a new one. With the later numbers still there it would be another disk."""
    from run import observed
    path = seeded / f"1-{case}"
    trial = json.loads((path / "meta.json").read_text())["trial"]
    def another(rows):
        new = next(e["data"] for e in rows if e["step"] == "inspection")
        new["disk"] = "9" * 64
        if lost:
            new["devices"]["kept"] = [0, sha256(b"").hexdigest()]
    change(path, "events.jsonl", another)
    meta = json.loads((path / "meta.json").read_text())
    (path / "meta.json").write_text(json.dumps(dict(meta, disk_survived=False)) + "\n")
    assert observed(path, trial) == counts


def test_crash_on_a_silent_connection(seeded):
    from run import observed
    path = seeded / "1-panic"
    trial = json.loads((path / "meta.json").read_text())["trial"]
    assert observed(path, trial)
    end = next(e for e in map(json.loads, (path / "events.jsonl").read_text().splitlines())
               if e["step"] == "traffic_stopped")["t_ms"]
    change(path, "caller.jsonl", lambda rows: rows[-1].update(t_ms=end - 10))
    assert not observed(path, trial)


def test_programs_are_no_tests():
    """still/count_test.py and cpu/cpu_count_test.py are programs. pytest would import them, whoever names their folder
    too, so it leaves them out, and a job has to run each of them."""
    here = Path(__file__).parent
    programs = list(here.glob("*/*_test.py"))
    assert len(programs) > 1
    jobs = (here.parents[1] / ".github/workflows/ci.yml").read_text().splitlines()
    for program in programs:
        assert f"      - run: python3 -B {program.relative_to(here.parents[1]).as_posix()}" in jobs
    for folders in ([here], [p for p in here.iterdir() if p.is_dir()]):
        said = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
                               *folders], capture_output=True, text=True, timeout=60)
        found = {line.split("::")[0] for line in said.stdout.splitlines() if "::" in line}
        assert all(Path(name).name.startswith("test_") for name in found)
        assert (said.returncode, bool(found)) == ((0, True) if folders == [here] else (5, False))
