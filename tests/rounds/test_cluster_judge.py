"""Eight machines on two workers and one crash of three servers. The servers are played (stand.py), the rounds are real."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import json
import shutil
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
from witness import clock, save

SEC = 10**9
WORKERS = ("worker-2", "worker-3")


class Together(cluster.Crash):
    """All servers die at once here too. Four machines on one worker have the same crash."""

    def __init__(self, root, rigs):
        super().__init__(root, len(rigs))
        self.rigs = rigs

    def strike(self):
        with ThreadPoolExecutor(8) as pool:
            said = list(pool.map(lambda rig: Stand.call(rig, "crash"), self.rigs))
        # A new guest needs its time to start. That is the comeback and not the crash.
        seen = max(rig.died for rig in self.rigs) + 20_000_000
        time.sleep(.02)
        for n in (60, 61, 62):
            fields = [dict(s.split("=", 1) for s in text.splitlines()) for rig, text in zip(self.rigs, said)
                      if rig.number == str(n) or n == 60]
            # Each server died at its own moment.
            self.rows.append(dict(fields[0], asked_ns=min(f["asked_ns"] for f in fields), server=n - 59,
                                  panic_seen_ns=seen - (n == 61) * 5_000_000, back_ns=seen + n,
                                  back="second_linux" if self.rigs[0].takeover else "reset"))
        for row in [*self.rows, dict(panic_window_ns=1)]:
            save(self.root / "crash.jsonl", row)


class Member(Stand):
    crash = None

    def call(self, action, *args, timeout=120):
        return self.crash.of(self.number) if action == "crash" else super().call(action, *args, timeout=timeout)


class Missed(Exception):
    """On a slow computer a caller can pause just when the servers die, or they do not die together. Such a crash shows
    nothing and does not count."""


def play_all(folder, **kind):
    for i in range(6):
        (folder / f"play-{i}").mkdir()
        try:
            return play_once(folder / f"play-{i}", **kind)
        except Missed as exc:
            missed = exc
    raise missed


def play_once(folder, **kind):
    root, boots, rigs = folder / "run", (str(uuid4()), str(uuid4())), []
    root.mkdir()
    try:
        for i in range(8):
            (folder / str(i)).mkdir()
            rig = Member(folder / str(i), **kind)
            rigs.append(rig)
            worker = i // 2 % 2
            rig.number, rig.on, rig.machine, rig.boot = str(61 + worker), WORKERS[worker], f"m-{i}", boots[worker]
        Member.crash = Together(root, rigs)
        plan = list(run.schedule(run.catalog(), new_seeds(8), rigs[0].takeover))
        plan = [t for case in ("live", "panic") for t in plan if t["case"] == case]
        save(root / "cases.json", plan, "x")
        with pytest.MonkeyPatch.context() as patch, ThreadPoolExecutor(8) as pool:
            patch.setattr(run, "target", lambda rig: (folder, 1, 1))
            patch.setenv("AYW_COMMIT", "0" * 40)
            for half in (plan[:8], plan[8:]):
                for row, error in pool.map(lambda rig, trial: run.counted(
                        rig, (folder, 1, 1), trial, root / f"{trial['round']}-{trial['case']}", nullcontext), rigs, half):
                    assert error is None, row
                    if row["hits"] != 1:
                        raise Missed(row)
        try:
            bound(Member.crash.rows)
        except ValueError as exc:
            raise Missed("the three played crashes took more than a second") from exc
    finally:
        for rig in rigs:
            rig.stop()
    state = dict(leader="ctl-1", node=[dict(name=n, health="alive", membership="serving")
                                       for n in ("ingress-1", *WORKERS)],
                 machine=[dict(id=rig.machine, on=rig.on, phase="running") for rig in rigs],
                 disk=[dict(id=f"d-{i}") for i in range(8)], network=[], port=[])
    seen = max(row["panic_seen_ns"] for row in Member.crash.rows)
    for when, at in (("before", seen - 9 * SEC), ("after", seen + 40 * SEC)):
        save(root / "control.jsonl", dict(when=when, at_ns=at, said={f"ctl-{i}": state for i in (1, 2, 3)},
             guests=dict.fromkeys(WORKERS, 4)))
    for rig in rigs:
        save(root / "machines.jsonl", dict(id=rig.machine, on=rig.on, ready_ns=seen - 60 * SEC))
    for n in (1, 2, 3):
        save(root / "servers.jsonl", dict(server=n, second_linux=rigs[0].takeover))
    save(root / "faults.json", dict.fromkeys("1234", 0))
    return root


@pytest.fixture(scope="session")
def lost(tmp_path_factory):
    return play_all(tmp_path_factory.mktemp("lost"), new=True)


@pytest.fixture(scope="session")
def kept(tmp_path_factory):
    return play_all(tmp_path_factory.mktemp("kept"), away=1, takeover=True)


@pytest.fixture
def copy(kept, tmp_path):
    return shutil.copytree(kept, tmp_path / "copy")


def test_all_eight_went_on(kept):
    found = judge(kept)
    assert (found["verdict"], found["reasons"], found["gaps"]) == ("PASS", [], [])
    assert (found["kept"], found["of"], expected(found)) == (8, 8, True)
    assert "8 of 8 machines went on" in words(found)
    assert all(55 < m["age_s"] <= 60 for m in found["machines"].values()) and set(found["up_s"].values()) == {12.0}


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
    ("one_crash", "crash.jsonl", lambda rows: rows[0].update(asked_ns=str(int(rows[0]["asked_ns"]) - 2 * SEC)),
     "INCOMPLETE", "not_one_crash"),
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
    others = judge(copy, [c for c in CHECKS if c.__name__ != check])
    assert reason not in others["reasons"] + others["gaps"]
    if name.count("/") == 0:
        assert others["verdict"] == "PASS"


@pytest.mark.parametrize("name", ["crash.jsonl", "servers.jsonl", "control.jsonl", "faults.json", "7-panic/guest.jsonl"])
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
    found.update(verdict="FAIL", reasons=["server_started_again", "guest_restarted"])
    found["second_linux"][str(server)] = False
    assert expected(found) is planned
