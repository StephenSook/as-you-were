"""Eight machines on two workers and one crash of three servers. The servers are played (stand.py), the rounds are real."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import json
import shutil
import signal
import threading
import time
from uuid import uuid4

import pytest

import cluster
from cluster_crash import bound
import cluster_judge
from cluster_judge import CHECKS, expected, judge, main, words
from conftest import change
from faults import new_seeds
from judge import report
import run
from stand import Stand
from virtax import Rig
from witness import clock, save

SEC = 10**9
WORKERS = ("worker-2", "worker-3")


class Together(cluster.Crash):
    """All servers die at once here too. Four machines on one worker have the same crash."""

    def __init__(self, root, rigs, servers, beside):
        super().__init__(root, len(rigs), servers, beside)
        self.rigs, self.ready = rigs, threading.Barrier(len(rigs), self.die)

    def die(self):
        """One order for all. How long a machine writes to a slow disk before it is ready for that is no part of the crash."""
        self.asked = clock()
        for rig in self.rigs:
            rig.children[-1].send_signal(signal.SIGSTOP)
        # A new guest needs its time to start. That is the comeback and not the crash.
        self.seen = clock() + 20_000_000

    def past(self):
        """The fifty seconds that virtax has after a crash are played as one."""
        return self.over.is_set() and clock() > self.rows[-1]["panic_seen_ns"] + SEC

    def strike(self):
        self.beside.wait(timeout=60)
        with ThreadPoolExecutor(8) as pool:
            said = list(pool.map(lambda rig: Stand.call(rig, "crash"), self.rigs))
        for rig in self.rigs:  # All machines of one server see the same next Linux.
            same = next(one for one in self.rigs if one.number == rig.number)
            rig.boot, rig.second_boot = same.boot, same.second_boot
        time.sleep(max(0, self.seen - clock()) / SEC)
        for n in [n + 59 for n in self.servers]:
            fields = [dict(s.split("=", 1) for s in text.splitlines()) for rig, text in zip(self.rigs, said)
                      if rig.number == str(n) or n == 60]
            # Each server died at its own moment. Server 1 has no machine that could tell of its start.
            self.rows.append(dict(fields[0], **(dict(boot_before=str(uuid4())) if n == 60 else {}), server=n - 59,
                                  panic_seen_ns=self.seen - (n == 61) * 5_000_000, back_ns=self.seen + n,
                                  back="second_linux" if self.rigs[0].takeover else "reset"))
        for row in [*self.rows, dict(panic_window_ns=1)]:
            save(self.root / "crash.jsonl", row)
        self.over.set()


class Member(Stand):
    crash, beside = None, False

    def order(self):
        self.run_on(.3)
        self.crash.ready.wait(timeout=60)
        return self.crash.asked

    def inspection(self, timeout=15):
        """Eight guests answer at once here, and each of them is there. So they get the time of a real one."""
        return Rig.inspection(self, timeout)

    def witness(self, out, first):
        w = super().witness(out, first)
        return cluster.through(self, w, self.crash, out.with_suffix(".jsonl")) if self.crash and self.beside else w

    def call(self, action, *args, timeout=120):
        return self.crash.of(self.number) if action == "crash" else super().call(action, *args, timeout=timeout)


class Missed(Exception):
    """On a slow computer a caller can pause just when the servers die, or they do not die together. Such a crash shows
    nothing and does not count."""


def play_all(folder, servers=(1, 2, 3), **kind):
    for i in range(6):
        (folder / f"play-{i}").mkdir()
        try:
            return play_once(folder / f"play-{i}", servers, **kind)
        except Missed as exc:
            missed = exc
    raise missed


def play_once(folder, servers, **kind):
    root, boots, rigs = folder / "run", (str(uuid4()), str(uuid4())), []
    root.mkdir()
    try:
        for i in range(8):
            (folder / str(i)).mkdir()
            rig = Member(folder / str(i), **kind)
            rigs.append(rig)
            worker = i // 2 % 2
            rig.number, rig.on, rig.machine, rig.boot = str(61 + worker), WORKERS[worker], f"m-{i}", boots[worker]
            rig.beside = 2 + worker not in servers
        dying = [rig for rig in rigs if not rig.beside]
        crash = Together(root, dying, servers, 8 - len(dying))
        live, panics = cluster.plan(rigs, rigs[0].takeover)
        save(root / "cases.json", live + panics, "x")
        at = folder, dict(qemu_pid=1, start_ticks=1)
        with pytest.MonkeyPatch.context() as patch, rigs[0].keys(folder / "0") as keys, ThreadPoolExecutor(8) as pool:
            patch.setattr(run, "target", lambda rig: at)
            patch.setattr(run, "origin", lambda: ("0" * 40, True))
            for half in (live, panics):
                Member.crash = crash if half is panics else None
                for row, error in pool.map(lambda rig, trial: run.counted(
                        rig, at, trial, root / f"{trial['round']}-{trial['case']}", keys, nullcontext), rigs, half):
                    assert error is None, row
                    if row["hits"] != 1:
                        raise Missed(row)
        try:
            bound(crash.rows, servers)
        except ValueError as exc:
            raise Missed("the played crashes took more than a second") from exc
    finally:
        for rig in rigs:
            rig.stop()
    state = dict(leader="ctl-1", node=[dict(name=n, health="alive", membership="serving")
                                       for n in ("ingress-1", *WORKERS)],
                 machine=[dict(id=rig.machine, on=rig.on, phase="running", made="played", shape=dict(
                     devices=[dict(kind="block", disk=f"d-{i}")])) for i, rig in enumerate(rigs)],
                 disk=[dict(id=f"d-{i}") for i in range(8)], network=[], port=[])
    seen = max(row["panic_seen_ns"] for row in crash.rows)
    began = min(json.loads((root / f"{t['round']}-live/meta.json").read_text())["start_ns"] for t in live)
    for when, at in (("before", began - 1), ("after", seen + 40 * SEC)):
        save(root / "control.jsonl", dict(when=when, at_ns=at, said={f"ctl-{i}": state for i in (1, 2, 3)},
             guests=dict.fromkeys(WORKERS, 4)))
    for rig in rigs:
        save(root / "machines.jsonl", dict(id=rig.machine, on=rig.on, ready_ns=seen - 60 * SEC))
    for n in (1, 2, 3):
        save(root / "servers.jsonl", dict(
            server=n, crash=n in servers, second_linux=rigs[0].takeover, uptime_s=9.5))
    save(root / "faults.json", dict.fromkeys("1234", 0))
    save(root / "times.json", dict(asked_ns=int(crash.asked), leader_ns=seen + 4 * SEC, servers=[
        dict(server=n, login_ns=seen + 5 * SEC, unit_ns=seen + 6 * SEC) for n in servers], health=[]))
    save(root / "key-scan.json", dict(key_scan="checked"))
    return root


@pytest.fixture(scope="session")
def lost(tmp_path_factory):
    return play_all(tmp_path_factory.mktemp("lost"), new=True)


@pytest.fixture(scope="session")
def kept(tmp_path_factory):
    return play_all(tmp_path_factory.mktemp("kept"), away=1, takeover=True)


@pytest.fixture
def quick(monkeypatch):
    """virtax gives up a server after thirty seconds. Here it is half of one, so that nobody has to wait for it."""
    monkeypatch.setattr(cluster_judge, "QUIET", SEC // 2)


@pytest.fixture(scope="session")
def one_of_three(tmp_path_factory):
    return play_all(tmp_path_factory.mktemp("one"), [3], away=1, takeover=True)


@pytest.fixture
def copy(kept, tmp_path):
    return shutil.copytree(kept, tmp_path / "copy")


def test_all_eight_went_on(kept):
    found = judge(kept)
    assert (found["verdict"], found["reasons"], found["gaps"]) == ("PASS", [], [])
    assert (found["kept"], found["of"], expected(found)) == (8, 8, True)
    assert "8 of 8 machines went on" in words(found)
    assert all(55 < m["age_s"] <= 60 for m in found["machines"].values()) and set(found["up_s"].values()) == {12.0}


def test_a_moved_machine_and_one_from_a_point_are_named(copy):
    rows = [json.loads(line) for line in (copy / "machines.jsonl").read_text().splitlines()]
    rows[0]["made_on"], rows[5]["from_point"] = "worker-3", True
    (copy / "machines.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    said = [line for line in words(judge(copy)).splitlines() if "moved there" in line or "point" in line]
    assert len(said) == 2 and "on worker-2, moved there from worker-3," in said[0]
    assert said[1].startswith("machine 6 on ") and ", made from a point," in said[1]


def test_what_virtax_says_of_a_machine_that_did_not_go_on(lost, tmp_path):
    """The last look counts. For a machine that went on there is nothing to say."""
    copy = tmp_path / "copy"
    shutil.copytree(lost, copy)
    ids = [json.loads(line)["id"] for line in (copy / "machines.jsonl").read_text().splitlines()]
    now = dict(phase="running", waiting="it did not come back")
    looks = [dict(id=ids[0], after_s=10, json="error: x"), dict(id=ids[0], after_s=60, json=json.dumps(now)),
             dict(id=ids[1], after_s=60, json=None)]
    (copy / "looked-up.jsonl").write_text("".join(json.dumps(row) + "\n" for row in looks))
    found = judge(copy)
    said = [line for line in words(found).splitlines() if "vx machine get" in line]
    assert said == ["  after 60 s `vx machine get` says: running, waiting for: it did not come back",
                    "  after 60 s `vx machine get` says: no answer"]
    for m in found["machines"].values():
        m["verdict"] = "PASS"
    assert "vx machine get" not in words(found)


def test_a_request_and_a_line_of_the_guest_are_counted_apart(kept, monkeypatch):
    """Which of the two the crash met is for judge.py to say. Here nothing may be added up or left out."""
    met = iter(["request"] * 5 + ["guest_line"] * 2 + [None])
    monkeypatch.setattr(cluster_judge, "report", lambda path: dict(report(path), **(
        dict(met_by=next(met)) if path.name.endswith("-panic") else {})))
    found = judge(kept)
    assert found["met"] == dict(request=5, guest_line=2)
    assert "the crash met 5 requests and 2 lines of a guest" in words(found)


def test_plain_servers_lose_all_eight(lost):
    """The control: a FAIL with its name for each machine, and nothing that was not measured."""
    found = judge(lost)
    assert (found["verdict"], found["reasons"][0], found["gaps"]) == ("FAIL", "guest_restarted", [])
    assert (found["kept"], found["of"], expected(found)) == (0, 8, True)
    assert all(m["again_ms"] > 0 for m in found["machines"].values())


def test_both_judges_read_every_round(kept, lost, copy, capsys):
    assert main([kept, lost]) == 0
    change(copy, "5-live/caller.jsonl", lambda rows: rows[1].update(nonce="0" * 64))
    assert main([copy]) == 1
    assert "NOT as planned" in capsys.readouterr().out


@pytest.mark.usefixtures("quick")
def test_one_of_three_dies_and_the_machines_of_the_others_answer_all_the_time(one_of_three):
    found = judge(one_of_three)
    assert (found["verdict"], found["reasons"], found["gaps"], found["kept"]) == ("PASS", [], [], 8)
    assert expected(found) and list(found["back"]) == ["3"]
    assert {m["on"]: m["case"] for m in found["machines"].values()} == {"worker-2": "live", "worker-3": "panic"}
    beside = [m for m in found["machines"].values() if m["case"] == "live"]
    assert all(m["longest_wait_ms"] < 5000 for m in beside) and "whose server did not crash: PASS" in words(found)


@pytest.mark.usefixtures("quick")
@pytest.mark.parametrize("name,edit,reason", [
    ("crash.jsonl", lambda rows: rows[0].update(server=2), "not_one_crash"),
    ("servers.jsonl", lambda rows: rows[1].update(crash=True), "not_one_crash"),
    ("9-live/meta.json", lambda rows: rows[0]["before"].update(on="worker-3"), "other_machines"),
    ("9-live/caller.jsonl", lambda rows: rows[2].update(nonce="0" * 64), "chain_or_challenge"),
    ("9-live.jsonl", lambda rows: rows[3].update(boot=None), "the_others_noticed"),
    ("9-live.jsonl", lambda rows: rows[-1].update(at_ns=rows[-1]["at_ns"] - 99 * SEC), "not_asked_all_the_time"),
    ("9-live.jsonl", lambda rows: rows[0].update(at_ns=rows[0]["at_ns"] + 99 * SEC), "not_asked_all_the_time")])
def test_what_is_no_pass_with_one_of_three(one_of_three, tmp_path, name, edit, reason):
    root = shutil.copytree(one_of_three, tmp_path / "copy")
    change(root, name, edit)
    found = judge(root)
    assert found["verdict"] != "PASS" and reason in found["reasons"] + found["gaps"] and not expected(found)


@pytest.mark.parametrize("health,said", [("alive", "no server dead"), ("dead", "worker-3 dead after 31.0 s")])
def test_a_server_that_virtax_gave_up_is_named(one_of_three, tmp_path, health, said):
    root = shutil.copytree(one_of_three, tmp_path / "copy")
    change(root, "times.json", lambda rows: rows[0].update(health=[
        dict(at_ns=rows[0]["asked_ns"] + SEC, said={"worker-2": "alive", "worker-3": "alive"}),
        dict(at_ns=rows[0]["asked_ns"] + 31 * SEC, said={"worker-2": "alive", "worker-3": health})]))
    assert f"virtax called {said}" in words(judge(root))


@pytest.fixture
def spread(copy):
    """Server 1, which has no machine, crashed five seconds after the other two, or as much later as the callers here lasted. On a slow
    computer they were still asking after five, and then there is a pause at its crash too."""
    ended = max(r.meta["start_ns"] + r.answers[-1]["t_ms"] * 1_000_000 for r in cluster_judge.Run(copy).then)
    late = 5

    def later(rows):
        nonlocal late
        late = max(late, (ended - int(rows[0]["asked_ns"])) // SEC + 2)
        for key in ("asked_ns", "panic_seen_ns", "back_ns"):
            rows[0][key] = int(rows[0][key]) + late * SEC

    change(copy, "crash.jsonl", later)
    change(copy, "times.json", lambda rows: [one.update({k: one[k] + late * SEC for k in ("login_ns", "unit_ns")})
                                             for one in rows[0]["servers"]])
    save(copy / "spread.json", {"2": 0, "3": 0, "1": late})
    return copy


def test_three_crashes_one_after_the_other(spread):
    found, late = judge(spread), json.loads((spread / "spread.json").read_text())["1"]
    assert (found["verdict"], found["reasons"], found["gaps"], expected(found)) == ("PASS", [], [], True)
    assert found["spread"] == {2: 0, 3: 0, 1: late} and late >= 5
    assert f"planned, in seconds after the first crash: server 2 0, server 3 0, server 1 {late}" in words(found)
    for m in found["machines"].values():
        # Of the two crashes in the same moment it is one pause. When server 1 crashed the callers here had ended.
        assert m["pauses_ms"]["2"] == m["pauses_ms"]["3"] > 0 and m["pauses_ms"]["1"] is None
    assert "longest time without an answer at the crash of server 1: None ms, server 2: " in words(found)


@pytest.mark.parametrize("plan,reason", [
    ({"2": 0, "3": 0, "1": 3.9}, "not_the_planned_times"), ({"2": 0, "3": 0}, "not_the_planned_times"),
    ({}, "not_the_planned_times"), (None, "not_one_crash")])
def test_a_crash_at_another_time_than_the_plan_says(spread, plan, reason):
    (spread / "spread.json").unlink()
    if plan is not None:
        save(spread / "spread.json", plan)
    found = judge(spread)
    assert (found["verdict"], found["gaps"]) == ("INCOMPLETE", [reason]) and not expected(found)


@pytest.fixture(scope="session")
def grown(kept, tmp_path_factory):
    """After the crash a ninth machine is made on worker-3, and has a round of its own."""
    folder = tmp_path_factory.mktemp("grown")
    root, trial = shutil.copytree(kept, folder / "run"), cluster.after_all(True)
    save(root / "cases.json", [*json.loads((root / "cases.json").read_text()), trial], "w")
    save(root / "new.jsonl", dict(planned="worker-3"))
    rig, asked = Member(folder, away=1, takeover=True), clock()
    rig.number, rig.on, rig.machine, rig.boot = "62", "worker-3", "m-new", str(uuid4())
    save(root / "new.jsonl", dict(on=rig.on, asked_ns=asked, id=rig.machine, error=None, ready_ns=asked + 1))
    at = folder, dict(qemu_pid=1, start_ticks=1)
    with pytest.MonkeyPatch.context() as patch, rig.keys(folder) as keys:
        patch.setattr(run, "target", lambda rig: at)
        patch.setattr(run, "origin", lambda: ("0" * 40, True))
        try:
            row, error = run.counted(rig, at, trial, root / "17-live", keys, nullcontext)
        finally:
            rig.stop()
    assert error is None and row["hits"] == 1, row
    return root


@pytest.fixture
def one_more(grown, tmp_path):
    return shutil.copytree(grown, tmp_path / "copy")


def test_a_new_machine_after_the_crash(one_more, capsys):
    found = judge(one_more)
    assert (found["verdict"], found["gaps"], found["of"], expected(found)) == ("PASS", [], 8, True)
    assert "one more machine on worker-3: it ran 0.0 s after the order, and it answered" in words(found)
    assert main([one_more]) == 0
    (one_more / "17-live/guest.jsonl").unlink()
    assert main([one_more]) == 1
    assert "17-live: the two judges" in capsys.readouterr().out


def test_a_machine_that_was_never_made_has_no_round(one_more, capsys):
    shutil.rmtree(one_more / "17-live")
    change(one_more, "new.jsonl", lambda rows: rows[1].update(id=None, error="RuntimeError: no room"))
    assert main([one_more]) == 1
    said = capsys.readouterr().out
    assert "one more machine on worker-3: RuntimeError: no room, and nothing shows that it answered" in said
    assert "FAIL: 8 of 8 machines went on; no_new_machine" in said and "the two judges" not in said


@pytest.mark.parametrize("name,edit,verdict,reason", [
    ("new.jsonl", lambda rows: rows.pop(), "INCOMPLETE", "new_machine_not_asked_for"),
    ("new.jsonl", lambda rows: rows.clear(), "INCOMPLETE", "new_machine_not_asked_for"),
    ("cases.json", lambda rows: rows[0].pop(), "INCOMPLETE", "new_machine_not_asked_for"),
    ("new.jsonl", lambda rows: rows[1].update(id=None, error="RuntimeError: no room"), "FAIL", "no_new_machine"),
    ("new.jsonl", lambda rows: rows[1].update(id=None), "FAIL", "no_new_machine"),
    ("new.jsonl", lambda rows: rows[0].update(planned="worker-2"), "INCOMPLETE", "another_new_machine"),
    ("new.jsonl", lambda rows: rows[1].update(asked_ns=rows[1]["asked_ns"] - 600 * SEC), "INCOMPLETE", "another_new_machine"),
    ("new.jsonl", lambda rows: rows[1].update(ready_ns=rows[1]["ready_ns"] + 600 * SEC), "INCOMPLETE", "another_new_machine"),
    ("new.jsonl", lambda rows: rows[1].update(id="m-3"), "INCOMPLETE", "another_new_machine"),
    ("17-live/meta.json", lambda rows: rows[0]["before"].update(id="m-3"), "INCOMPLETE", "another_new_machine"),
    ("17-live/caller.jsonl", lambda rows: rows[2].update(nonce="0" * 64), "FAIL", "new_machine_failed"),
    ("17-live/guest.jsonl", lambda rows: rows.pop(), "INCOMPLETE", "new_machine_not_shown")])
def test_a_new_machine_that_is_no_pass(one_more, name, edit, verdict, reason):
    change(one_more, name, edit)
    found = judge(one_more)
    assert (found["verdict"], found["reasons"] + found["gaps"]) == (verdict, [reason]) and not expected(found)
    assert found["new"] is None or not found["new"]["answered"]


def control(when, **new):
    def edit(rows):
        said = next(row for row in rows if row["when"] == when)["said"]
        for one in said.values():
            one.update(new)
    return "control.jsonl", edit


def silent(rows):
    rows[1]["said"]["ctl-3"] = None


def dead(rows):
    for one in rows[1]["said"].values():
        one["node"][2]["health"] = "dead"


def elsewhere(rows):
    for one in rows[1]["said"].values():
        one["machine"][3]["on"] = WORKERS[0]


def two_silent(rows):
    for row in rows:
        row["said"] = {"ctl-1": row["said"]["ctl-1"]}


def less(rows):
    for one in rows[1]["said"].values():
        del one["port"]


def guests(when, **now):
    return "control.jsonl", lambda rows: rows[when]["guests"].update({k.replace("_", "-"): n for k, n in now.items()})


WRONG = [
    ("rounds", "3-live/console-scan.log", None, "INCOMPLETE", "not_well_before"),
    ("rounds", "cases.json", lambda rows: rows[0].__delitem__(slice(8)), "INCOMPLETE", "not_well_before"),
    ("rounds", "cases.json", lambda rows: rows[0][0].update(round=rows[0][1]["round"]), "INCOMPLETE", "not_well_before"),
    ("rounds", "3-panic/meta.json", lambda m: m[0]["before"].update(id="m-0"), "FAIL", "other_machines"),
    ("rounds", "crash.jsonl", lambda rows: rows[1].update(asked_ns=str(int(rows[1]["asked_ns"]) - 1)),
     "INCOMPLETE", "another_crash"),
    ("rounds", "crash.jsonl", lambda rows: rows[1].update(panic_seen_ns=rows[1]["panic_seen_ns"] + 5_000_000),
     "INCOMPLETE", "another_crash"),
    ("rounds", "3-panic/meta.json", lambda m: m[0].update(by_hand=["a hand"]), "INCOMPLETE", "round_does_not_count"),
    ("one_story", "machines.jsonl", lambda rows: rows[0].update(on="worker-3"), "INCOMPLETE", "files_of_two_runs"),
    ("one_story", "machines.jsonl", lambda rows: rows[0].update(id="m-9"), "INCOMPLETE", "files_of_two_runs"),
    ("one_story", "machines.jsonl", lambda rows: rows[0].update(ready_ns=2**62), "INCOMPLETE", "files_of_two_runs"),
    ("one_story", "times.json", lambda rows: rows[0].update(asked_ns=rows[0]["asked_ns"] - 1),
     "INCOMPLETE", "files_of_two_runs"),
    ("one_story", "crash.jsonl", lambda rows: rows[1].update(boot_before="b"), "INCOMPLETE", "files_of_two_runs"),
    ("one_story", "crash.jsonl", lambda rows: rows[0].update(boot_before=rows[1]["boot_before"]),
     "INCOMPLETE", "files_of_two_runs"),
    ("one_story", "servers.jsonl", lambda rows: rows[1].update(uptime_s=99), "INCOMPLETE", "files_of_two_runs"),
    ("one_story", "control.jsonl", lambda rows: rows[0].update(at_ns=2**62), "INCOMPLETE", "files_of_two_runs"),
    ("one_story", "control.jsonl", lambda rows: [
        said["machine"][0]["shape"].update(devices=[dict(kind="block", disk="d-1")])
        for row in rows for said in row["said"].values()], "INCOMPLETE", "files_of_two_runs"),
    *(("one_story", "control.jsonl", lambda rows, phase=phase: [
        said["machine"][0].update(phase=phase) for row in rows for said in row["said"].values()],
     "INCOMPLETE", "files_of_two_runs") for phase in ("stopped", "starting")),
    ("one_story", "3-live/meta.json", lambda rows: rows[0].update(server_boot_after="b"), "INCOMPLETE", "files_of_two_runs"),
    ("one_story", "1-panic/meta.json", lambda rows: rows[0].update(server_boot_after="b"), "INCOMPLETE", "files_of_two_runs"),
    ("one_story", "3-panic/meta.json", lambda rows: rows[0].update(after=dict(id="m-2", phase="unknown")),
     "INCOMPLETE", "last_place_unknown"),
    ("one_crash", "crash.jsonl", lambda rows: rows[0].update(asked_ns=str(int(rows[0]["asked_ns"]) - 2 * SEC)),
     "INCOMPLETE", "not_one_crash"),
    ("every_server", "crash.jsonl", lambda rows: rows[0].update(panic="no panic"), "INCOMPLETE", "no_panic"),
    ("every_server", "crash.jsonl", lambda rows: rows[0].update(planted="none"), "INCOMPLETE", "no_panic"),
    ("every_server", "times.json", lambda rows: rows[0]["servers"][0].update(login_ns=None), "FAIL", "server_not_back"),
    ("every_server", "times.json", lambda rows: rows[0]["servers"][2].update(unit_ns=None), "FAIL", "server_not_back"),
    ("every_server", "times.json", lambda rows: rows[0]["servers"][0].update(login_ns=rows[0]["asked_ns"]),
     "INCOMPLETE", "not_seen_to_come_back"),
    ("every_server", "times.json", lambda rows: rows[0]["servers"].pop(0), "INCOMPLETE", "missing_every_server"),
    ("comeback", "crash.jsonl", lambda rows: rows[0].update(back="reset"), "FAIL", "server_started_again"),
    ("comeback", "servers.jsonl", lambda rows: rows[0].update(second_linux=False), "INCOMPLETE", "unknown_second_linux"),
    ("control_plane", *control("before", leader=None), "INCOMPLETE", "control_plane_before"),
    ("control_plane", *control("after", leader=None), "FAIL", "control_plane_lost"),
    ("control_plane", "control.jsonl", silent, "FAIL", "control_plane_lost"),
    ("control_plane", "control.jsonl", two_silent, "INCOMPLETE", "not_all_controls_asked"),
    ("control_plane", "control.jsonl", less, "INCOMPLETE", "not_all_asked"),
    ("control_plane", "control.jsonl", dead, "FAIL", "control_plane_lost"),
    ("control_plane", *control("after", disk=[]), "FAIL", "control_plane_changed"),
    ("control_plane", "control.jsonl", elsewhere, "FAIL", "control_plane_changed"),
    ("control_plane", "control.jsonl", lambda rows: rows[1].update(at_ns=rows[1]["at_ns"] - 11 * SEC),
     "INCOMPLETE", "asked_too_early"),
    ("once", *guests(0, worker_2=5), "INCOMPLETE", "other_guests"),
    ("once", *guests(1, worker_2=5), "FAIL", "started_twice"),
    ("once", "control.jsonl", lambda rows: rows.insert(1, dict(rows[1], guests={"worker-2": 5, "worker-3": 4})),
     "FAIL", "started_twice"),
    ("once", "control.jsonl", lambda rows: rows[1]["guests"].clear(), "INCOMPLETE", "not_all_workers_asked"),
    ("once", *guests(1, worker_3=3), "FAIL", "guest_gone"),
    ("platform", "faults.json", lambda rows: rows[0].update({"4": 2}), "INCOMPLETE", "unchecked_server"),
    ("platform", "faults.json", lambda rows: rows[0].clear(), "INCOMPLETE", "unchecked_server"),
]


@pytest.mark.parametrize("check,name,edit,verdict,reason", WRONG, ids=[f"{w[4]}-{n}" for n, w in enumerate(WRONG)])
def test_what_is_no_pass(copy, check, name, edit, verdict, reason):
    """Each way in which a run must not pass, and without its check it would."""
    if edit:
        change(copy, name, edit)
    else:
        (copy / name).unlink()
    found = judge(copy)
    assert found["verdict"] == verdict and reason in found["reasons"] + found["gaps"]
    assert not expected(found)
    # That all files agree is held up by many of these too.
    others = without(copy, check, "one_story")
    assert reason not in others["reasons"] + others["gaps"]
    if name.count("/") == 0:
        assert others["verdict"] == "PASS"


def without(root, *names):
    return judge(root, [c for c in CHECKS if c.__name__ not in names])


def test_one_machine_is_not_two(copy):
    """All that machine 1 answered is shown once more as what machine 5 did."""
    one, five = (json.loads((copy / f"{n}-panic/meta.json").read_text()) for n in (1, 5))
    shutil.rmtree(copy / "5-panic")
    shutil.copytree(copy / "1-panic", copy / "5-panic")
    trial = dict(one["trial"], round=5)
    change(copy, "5-panic/meta.json", lambda rows: rows[0].update(before=five["before"], after=five["after"], trial=trial))
    change(copy, "cases.json", lambda rows: rows[0].__setitem__(
        [(t["round"], t["case"]) for t in rows[0]].index((5, "panic")), trial))
    found = judge(copy)
    assert (found["verdict"], found["reasons"]) == ("FAIL", ["counted_twice"]) and not expected(found)
    assert without(copy, "one_of_each")["verdict"] == "PASS"


@pytest.mark.parametrize("name", ["boot", "ram_hash", "disk", "session", "event_id"])
def test_each_name_that_only_one_machine_has(kept, name):
    c = cluster_judge.Run(kept)
    cluster_judge.one_of_each(c)
    for rounds in (c.live, c.then):
        of = (lambda r: r.meta) if name == "event_id" else (lambda r: r.open)
        of(rounds[4])[name] = of(rounds[0])[name]
    with pytest.raises(cluster_judge.Violation, match="counted_twice"):
        cluster_judge.one_of_each(c)


def test_a_machine_that_began_anew_before_the_crash_is_not_the_one_that_was_well(copy):
    change(copy, "3-live/events.jsonl", lambda rows: next(r for r in rows if r["step"] == "open")["data"].update(boot="b"))
    c = cluster_judge.Run(copy)
    with pytest.raises(cluster_judge.Missing, match="another_start"):
        cluster_judge.one_of_each(c)


def test_two_servers_are_not_a_cluster(copy):
    """Server 1 has no machines, so no round tells of it. A run in which it stayed up is not the crash of all three."""
    change(copy, "servers.jsonl", lambda rows: rows[0].update(crash=False))
    change(copy, "crash.jsonl", lambda rows: rows.pop(0))
    found = judge(copy)
    assert (found["verdict"], found["gaps"]) == ("INCOMPLETE", ["not_the_planned_servers"]) and not expected(found)
    assert without(copy, "every_server")["verdict"] == "PASS"


@pytest.mark.parametrize("name", ["times.json", "crash.jsonl", "servers.jsonl", "control.jsonl", "faults.json", "7-panic/guest.jsonl"])
def test_a_missing_file_is_no_pass(copy, name):
    (copy / name).unlink()
    found = judge(copy)
    assert found["verdict"] == "INCOMPLETE" and all(found["gaps"]) and not expected(found)


def test_another_leader_is_no_change(copy):
    change(copy, *control("after", leader="ctl-3"))
    assert judge(copy)["verdict"] == "PASS"


def test_a_server_that_died_of_the_computer_under_it(copy):
    change(copy, "faults.json", lambda rows: rows[0].update({"1": 3}))
    assert judge(copy)["verdict"] == "INVALID"


def test_one_lost_machine_does_not_hide_behind_seven(copy):
    change(copy, "6-panic/meta.json", lambda m: m[0]["after"].update(made="again"))
    found = judge(copy)
    assert (found["verdict"], found["reasons"], found["kept"]) == ("FAIL", ["machine_changed"], 7)
    assert not expected(found)


@pytest.mark.parametrize("server,planned", [(3, True), (2, False), (1, False)])
def test_one_server_comes_back_in_the_normal_way(lost, kept, server, planned):
    """Its machines are lost and the others go on. It is no PASS, and as planned only if it was that server."""
    found, plain = judge(kept), judge(lost)
    found["machines"].update({i: m for i, m in plain["machines"].items() if m["on"] == "worker-3"})
    found.update(verdict="FAIL", reasons=["server_started_again", "guest_restarted"], of_run=["server_started_again"])
    found["second_linux"][str(server)] = False
    assert expected(found) is planned
