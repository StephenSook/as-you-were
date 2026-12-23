"""A whole crash round on loopback. Only the server driver is played: the guest's program, both
connections, the clock and every file of the record are the real ones."""
import json
import os
import signal
import threading
import time
from uuid import uuid4

import pytest

import faults
import witness
from virtax import Rig
from witness import Witness, clock

LINE = "[   12.000000] Kernel panic - not syncing: sysrq triggered crash"


class Stand(Rig):
    def __init__(self, service, away=None, slow=0.5, new=False, kill=False):
        super().__init__(7)
        self.service, self.away, self.slow = service, away, slow
        self.new, self.kill = new, kill
        self.target = service()
        self.boot, self.text = str(uuid4()), "a line of an earlier boot\n"
        self.fresh = None

    def call(self, action, *args, timeout=120):
        if action == "ssh":
            return self.boot + "\nN\n"
        if action == "console":
            return str(len(self.text)) if args[0] == "--size" else self.text[int(args[1]):]
        if action == "wait":
            return ""
        assert action == "crash"
        before, start = self.boot, len(self.text)
        time.sleep(self.slow)
        asked = clock()
        time.sleep(0.1)
        pid = self.service.children[0].pid
        os.kill(pid, signal.SIGKILL if self.kill else signal.SIGSTOP)
        self.text += LINE + "\n"
        self.boot = str(uuid4())
        if self.away is not None:
            timer = threading.Timer(self.away, os.kill, (pid, signal.SIGCONT))
            timer.daemon = True
            timer.start()
        if self.new:
            self.target = self.service()
            self.fresh = str(uuid4())
        return (f"planted=sysrq\nasked_ns={asked}\nconsole_from={start}\n"
                f"boot_before={before}\npanic={LINE}\n")

    def console(self, line):
        return True

    def inspection(self, timeout=2):
        found = super().inspection(timeout)
        # One Linux runs both programs here, so the driver has to play the new start's ID.
        return dict(found, boot=self.fresh) if self.fresh else found

    def witness(self, path, first):
        return Witness.open(self.target, path, first=first, timeout=5, console=self.console)


def crash(rig, path, first="caller"):
    prior = rig.boot
    w = rig.witness(path, first)
    w.mark("boundary", dict(case="panic", event_id="1", seed=1))
    look = faults.random_panic(rig, w, prior, "1")
    result = w.check(diagnostic=look or rig.inspection, recovery=True)
    steps = {}
    for line in (path / "events.jsonl").read_text().splitlines():
        row = json.loads(line)
        steps[row["step"]] = row["data"]
    return result, steps


@pytest.mark.parametrize("first", ["caller", "guest"])
def test_slow_comeback(service, tmp_path, first):
    """The guest stands still for longer than one ordinary reply may take, then goes on."""
    result, steps = crash(Stand(service, away=6), tmp_path / "slow", first)
    assert steps["stream"]["result"] == "continuous"
    assert result == {"verdict": "INCOMPLETE", "reason": "recovery_checks_pending"}
    assert steps["traffic_stopped"]["reason"] == "answered"
    assert 5500 < steps["traffic_stopped"]["silence_ms"] < 30_000


def requests(path):
    return [r["t_ms"] for r in map(json.loads, (path / "caller.jsonl").read_text().splitlines())
            if r["sender"] == "caller"]


@pytest.mark.parametrize("first", ["caller", "guest"])
def test_numbers_run_until_the_crash_is_seen(service, tmp_path, first):
    """A server that takes long to crash must not be hit while the connection is silent."""
    path = tmp_path / "late"
    result, steps = crash(Stand(service, away=1, slow=5), path, first)
    asked = steps["panic"]["offset_ms"]
    assert asked > 4900
    assert any(asked < t < asked + 100 for t in requests(path))
    assert result["reason"] == "recovery_checks_pending"


def test_a_silent_crash_is_no_evidence(service, tmp_path):
    """Everything goes on, but no number was on its way when the server was told to die."""
    w = Witness.open(service(), tmp_path / "silent", timeout=5)
    w.mark("boundary", {"case": "panic"})
    w.mark("dispatch", {})
    time.sleep(0.05)
    w.mark("panic", {"offset_ms": w.elapsed()})
    assert w.check() == {"verdict": "INCOMPLETE", "reason": "no_request_in_crash"}


def test_last_questions_wait_as_long(service, tmp_path):
    """A caller of its own that ran no traffic: its closing questions meet the same silence."""
    rig = Stand(service)
    w = Witness.open(rig.target, tmp_path / "own", timeout=1)
    w.mark("boundary", {"case": "panic"})
    w.mark("dispatch", {})
    time.sleep(0.01)
    w.exchange("work")
    w.mark("panic", {})
    pid = service.children[0].pid
    os.kill(pid, signal.SIGSTOP)
    threading.Timer(2, os.kill, (pid, signal.SIGCONT)).start()
    assert w.check() == {"verdict": "INCOMPLETE", "reason": "recovery_checks_pending"}
    assert w.steps[-2]["data"] == {"result": "continuous", "count": 5}


def test_new_start_ends_the_wait(service, tmp_path):
    began = time.monotonic()
    result, steps = crash(Stand(service, new=True), tmp_path / "new")
    assert result == {"verdict": "FAIL", "reason": "guest_restarted"}
    assert steps["traffic_stopped"]["reason"] == "new_start"
    assert time.monotonic() - began < 30


def test_reset_ends_the_wait(service, tmp_path):
    result, steps = crash(Stand(service, kill=True), tmp_path / "reset")
    assert result == {"verdict": "FAIL", "reason": "original_connection_lost"}
    assert steps["traffic_stopped"]["reason"].startswith("Connection")


@pytest.mark.parametrize("away,reason", [(1, "answered"), (4, "TimeoutError")])
def test_both_sides_of_the_recovery_time(service, tmp_path, monkeypatch, away, reason):
    monkeypatch.setattr(witness, "RECOVERY", 2)
    result, steps = crash(Stand(service, away=away), tmp_path / "limit")
    assert steps["traffic_stopped"]["reason"] == reason
    assert (steps["traffic_stopped"]["silence_ms"] >= 2000) == (reason == "TimeoutError")


def test_a_round_is_longer_than_the_recovery_time():
    import session
    assert witness.RECOVERY == session.RECOVERY == 120
    # The crash, the last wait for a reply and the server's own return have to fit in.
    assert session.ROUND >= 2 * session.RECOVERY + session.SHUTDOWN
