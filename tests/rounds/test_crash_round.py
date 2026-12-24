"""A whole crash round on loopback, with the server played by stand.py."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest

from conftest import change, form_5, play
import faults
import judge
import run
import virtax
import witness
from stand import LINE
from virtax import halt
from witness import Witness


def crash(rig, path, first="caller"):
    prior = rig.boot
    w = rig.witness(path, first)
    w.mark("boundary", dict(case="panic", event_id="1" * 32, seed=1))
    look = faults.random_panic(rig, w, prior, "1" * 32, {})
    result = w.check(diagnostic=look or rig.inspection, recovery=True)
    return result, {e["step"]: e["data"] for e in rows(path / "events.jsonl")}


def said(result):
    return result["verdict"], result["reason"]


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def silence(path):
    asked, answered = rows(path / "caller.jsonl"), rows(path / "guest.jsonl")
    steps = {e["step"]: e for e in rows(path / "events.jsonl")}
    return witness.meeting(asked, [a["t_ms"] for a in answered], steps["panic"]["data"]["asked_ms"],
                           steps["panic"]["data"]["seen_ms"], steps["kernel_changed"]["t_ms"],
                           steps["traffic_stopped"]["t_ms"])[1]


@pytest.fixture
def short(monkeypatch):
    """The tests cannot wait for two minutes each time. One below holds the real figure."""
    for module in (witness, judge, run):
        monkeypatch.setattr(module, "RECOVERY", 2)


@pytest.mark.parametrize("first", ["caller", "guest"])
def test_slow_comeback(stand, tmp_path, first):
    """The guest stands still for longer than one ordinary reply may take, then goes on."""
    result, steps = crash(stand(away=6), tmp_path / "slow", first)
    assert steps["stream"]["result"] == "continuous"
    assert said(result) == ("INCOMPLETE", "recovery_checks_pending")
    assert steps["traffic_stopped"]["reason"] == "answered"
    assert 5500 < silence(tmp_path / "slow") < 30_000


@pytest.mark.parametrize("first", ["caller", "guest"])
def test_numbers_run_until_the_server_crashes(stand, tmp_path, first):
    """A server that takes long to crash must not be hit while the connection is silent."""
    path = tmp_path / "late"
    result, steps = crash(stand(away=1, slow=5), path, first)
    assert steps["panic"]["asked_ms"] > 4900
    assert 900 < silence(path) < 30_000
    assert result["reason"] == "recovery_checks_pending"


def test_a_slow_disk_is_no_pause(stand, tmp_path, monkeypatch):
    """The caller's own disk can take long while the test servers write. The caller asks on all the same."""
    sync = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (time.sleep(0.6), sync(fd)))
    result, steps = crash(stand(away=3), tmp_path / "disk")
    assert said(result) == ("INCOMPLETE", "recovery_checks_pending")
    assert steps["traffic_stopped"]["reason"] == "answered"


def test_an_answer_that_the_caller_read_late(tmp_path, replay):
    """The server was away for a moment only, and the answer came. It was the caller that slept, and for it
    that looks like a server that is away for long. Its Linux knows when the bytes came in."""
    def asleep(rig):
        ask, slept = witness.packet, []

        def late(sock, end, over=None, buf=None):
            if rig.after_crash and over and not slept:  # Not the new connection, which asks beside the old ones.
                slept.append(1)
                time.sleep(3)
            return ask(sock, end, over, buf)
        monkeypatch.setattr(witness, "packet", late)
    with pytest.MonkeyPatch.context() as monkeypatch:
        root = play(tmp_path, 1, "panic", away=0.1, takeover=True, boots=4, prepare=asleep)
    said = replay(root / "1-panic", all=True)
    assert said["waited_ms"] > 2500
    assert (said["verdict"], said["reasons"]) == ("INCOMPLETE", ["answer_read_late"])


@pytest.mark.parametrize("line", ["[   12.000000] BUG: kernel NULL pointer", LINE])
def test_a_crash_that_the_driver_did_not_see(stand, tmp_path, monkeypatch, line):
    """A direct jump into the second Linux has no panic line, and of a line that is just being printed the
    driver can have read a part only. The caller finds the crash itself. Then its time is a latest one,
    and the event says so."""
    rig = stand(away=1, takeover=True)
    call = rig.call

    def older(action, *args, timeout=120):
        answer = call(action, *args, timeout=timeout)
        if action == "crash":
            rig.text = rig.text.replace(LINE, "[   12.000000] sysrq: Trigger a crash\n"
                                        + line) + rig.after_crash
            rig.after_crash = ""
            time.sleep(0.5)
            raise RuntimeError("no panic banner")
        return answer

    monkeypatch.setattr(rig, "call", older)
    _, steps = crash(rig, tmp_path / "older")
    panic = steps["panic"]
    assert (panic["seen_by"], panic["clock_source"]) == ("search", "dispatch")
    assert panic["line"] == line.replace(" kernel NULL pointer", "")
    assert panic["seen_ms"] - panic["asked_ms"] >= 500


@pytest.fixture
def busy(tmp_path):
    """A process that cannot stop at once: its Linux holds it until the child of its vfork ends."""
    source, program, started = tmp_path / "busy.c", tmp_path / "busy", []
    source.write_text("#include <stdlib.h>\n#include <unistd.h>\nint main(int n, char **a) {\n"
                      "  if (!vfork()) { write(1, \"x\", 1); sleep(atoi(a[1])); _exit(0); }\n"
                      "  pause();\n}\n")
    subprocess.run(["cc", "-o", program, source], check=True, timeout=30)

    def start(seconds):
        started.append(subprocess.Popen([program, str(seconds)], stdout=subprocess.PIPE,
                                        start_new_session=True))
        assert started[-1].stdout.read(1) == b"x"
        return started[-1].pid
    yield start
    for child in started:
        os.killpg(child.pid, signal.SIGKILL)
        child.wait(timeout=5)


def states(pid):
    return {re.search(r"^State:\s(\S)", p.read_text(), re.M)[1] for p in Path(f"/proc/{pid}/task").glob("*/status")}


def test_a_process_that_takes_a_moment_to_stop(busy):
    pid = busy(1)
    subprocess.run(["sh", "-c", halt(pid)], check=True, timeout=10)
    assert states(pid) == {"T"}


def test_a_process_that_does_not_stop_is_let_go(busy):
    """Else it would stand still later, when no one waits for it any more."""
    pid = busy(3)
    assert subprocess.run(["sh", "-c", halt(pid, 1)], timeout=10).returncode == 1
    time.sleep(3)
    assert states(pid) == {"S"}


def test_a_silent_crash_is_no_evidence(stand, tmp_path):
    """Everything goes on, but no number was on its way when the server was told to die."""
    w = Witness.open(stand().target, tmp_path / "silent", timeout=5)
    w.mark("boundary", {"case": "panic"})
    w.mark("dispatch", {})
    time.sleep(0.05)
    w.mark("panic", {})
    w.mark("kernel_changed", {})
    assert said(w.check()) == ("INCOMPLETE", "no_request_met_the_crash")


def test_a_caller_of_its_own_waits_as_long(stand, tmp_path):
    """Without the traffic of run.py, the closing questions meet the same silence."""
    rig = stand()
    w = Witness.open(rig.target, tmp_path / "own", timeout=1)
    w.mark("boundary", {"case": "panic"})
    w.mark("dispatch", {})
    time.sleep(0.01)
    guest = rig.children[0]
    guest.send_signal(signal.SIGSTOP)
    threading.Timer(2, guest.send_signal, [signal.SIGCONT]).start()
    w.exchange("work")
    w.mark("panic", {})
    w.mark("kernel_changed", {})
    assert said(w.check()) == ("INCOMPLETE", "recovery_checks_pending")
    end = w.steps[-2]["data"]
    assert (end["result"], end["count"]) == ("continuous", 7)


def test_new_start_ends_the_wait(stand, tmp_path):
    began = time.monotonic()
    result, steps = crash(stand(new=True), tmp_path / "new")
    assert result == {"verdict": "FAIL", "reason": "guest_restarted"}
    assert steps["traffic_stopped"]["reason"] == "new_start"
    assert time.monotonic() - began < 30


def test_reset_ends_the_wait(stand, tmp_path):
    result, steps = crash(stand(reset=True), tmp_path / "reset")
    assert result == {"verdict": "FAIL", "reason": "original_connection_lost"}
    assert steps["traffic_stopped"]["reason"].startswith("Connection")


@pytest.mark.parametrize("away,reason,answer", [
    (1, "answered", ("INCOMPLETE", "recovery_checks_pending")),
    (7, "TimeoutError", ("FAIL", "connection_silent"))])
def test_both_sides_of_the_recovery_time(stand, tmp_path, short, away, reason, answer):
    rig = stand(away=away)
    rig.looks = 30  # The guest is back after the caller gave up. On a busy computer that can be long after.
    result, steps = crash(rig, tmp_path / "limit")
    assert steps["traffic_stopped"]["reason"] == reason
    assert (silence(tmp_path / "limit") >= 2000) == (reason == "TimeoutError")
    assert said(result) == answer


def test_a_silence_is_waited_for_to_its_end(stand, tmp_path, monkeypatch, short):
    """The ordinary clock can run faster than the one that the judges read, and here it does. By it a real wait of
    120 s was 2 ms too short for them, and the control that had to be FAIL was INCOMPLETE."""
    monkeypatch.setattr(time, "monotonic", lambda: time.clock_gettime(time.CLOCK_MONOTONIC_RAW) * 1.02)
    w = stand().witness(tmp_path / "silent", "caller")
    w.mark("boundary", {"case": "cut"})
    w.cut()
    w.mark("silenced", {})
    w.check()
    assert next(e["data"] for e in w.steps if e["step"] == "stream")["waited_ms"] >= 2000


@pytest.mark.parametrize("program", ["raise SystemExit(3)", "import time; time.sleep(60)"])
def test_a_played_guest_that_does_not_begin_is_told(stand, monkeypatch, program):
    """One that ended is told at once, and not only when its time is over."""
    monkeypatch.setattr("stand.GUEST", program)
    monkeypatch.setattr("stand.BEGINS", 2 if "sleep" in program else 60)
    begin = time.monotonic()
    with pytest.raises(RuntimeError, match="did not begin"):
        stand()
    assert time.monotonic() - begin < 30


def test_no_round_with_another_kernel_in_the_guest(stand, tmp_path, monkeypatch):
    """Both judges would say it too, but only when the crash is over."""
    monkeypatch.setattr("stand.KERNEL", "6.8.0-other")
    with pytest.raises(ValueError, match="unexpected guest kernel"):
        stand().witness(tmp_path / "other", "caller")


def test_no_answer_after_the_server_came_back(stand, tmp_path, short):
    result, steps = crash(stand(), tmp_path / "gone")
    assert result == {"verdict": "FAIL", "reason": "guest_silent"}
    assert steps["stream"]["result"] == "missing_reply" and steps["stream"]["waited_ms"] >= 2000
    assert steps["no_inspection"] == {"reason": "TimeoutError"}


def test_no_answer_while_the_server_is_away(stand, tmp_path, short):
    """Without proof that the server came back the guest is not to blame."""
    rig = stand()
    w = rig.witness(tmp_path / "away", "caller")
    w.mark("boundary", {"case": "panic"})
    w.mark("dispatch", {})
    rig.children[0].send_signal(signal.SIGSTOP)
    result = w.check(diagnostic=rig.inspection)
    assert result == {"verdict": "INCOMPLETE", "reason": "missing_inspection"}


def test_silence_is_counted_and_the_run_goes_on(tmp_path):
    root = play(tmp_path, 2, "panic", "live", recovery=2, lost=True)
    found = [(r["case"], r["verdict"], r["observed"], r["hits"]) for r in rows(root / "rounds.jsonl")]
    dead, alive = ("panic", "FAIL", "guest_silent", 1), ("live", "PASS", "no_crash_continuous", 1)
    assert sorted(found) == [alive, alive, dead, dead]
    assert found[-1] == alive  # The guest was brought back for the rounds after a loss.


@pytest.mark.parametrize("case,answer", [("stopped", "guest_silent"), ("cut", "connection_silent")])
def test_silence_without_a_crash(hushed, case, answer):
    row, = [r for r in rows(hushed / "rounds.jsonl") if r["case"] == case]
    assert (row["verdict"], row["reasons"], row["hits"]) == ("FAIL", [answer], 1)


def test_a_cut_holds_when_memory_is_short(tmp_path, monkeypatch):
    """Linux then gives a reader what is below the low-water mark, for a second or longer. Here it always
    does: the mark can be read back, and that is all."""
    marks, change, read = {}, socket.socket.setsockopt, socket.socket.getsockopt

    def told(self, level, option, *value):
        if (level, option) != (socket.SOL_SOCKET, socket.SO_RCVLOWAT):
            return change(self, level, option, *value)
        marks[self.fileno()] = min(value[0], 1 << 24)

    def asked(self, level, option, *size):
        if (level, option) == (socket.SOL_SOCKET, socket.SO_RCVLOWAT):
            return marks.get(self.fileno(), 1)
        return read(self, level, option, *size)

    monkeypatch.setattr(socket.socket, "setsockopt", told)
    monkeypatch.setattr(socket.socket, "getsockopt", asked)
    row, = rows(play(tmp_path, 1, "cut", recovery=2, suite="S") / "rounds.jsonl")
    assert (row["verdict"], row["reasons"], row["hits"]) == ("FAIL", ["connection_silent"], 1)


@pytest.mark.parametrize("waited,same,answer", [
    (120_000, True, ("FAIL", "guest_silent")), (119_999, True, ("INCOMPLETE", "missing_reply")),
    (120_000, False, ("FAIL", "server_restarted"))])
def test_silence_needs_its_time_and_the_server(played, tmp_path, replay, waited, same, answer):
    raw = shutil.copytree(played / "1-live", tmp_path / "raw")
    asked = rows(raw / "caller.jsonl")[-1]["t_ms"]
    change(raw, "guest.jsonl", lambda lines: lines.pop())
    def silent(lines):
        for e in lines[2:]:
            e["t_ms"] = asked + waited
        lines[2]["data"].update(result="missing_reply", waited_ms=waited)
    change(raw, "events.jsonl", silent)
    if not same:
        change(raw, "meta.json", lambda m: m[0].update(server_boot_after=str(uuid4())))
    assert replay(raw) == answer


@pytest.mark.parametrize("wrong", [RuntimeError("ssh failed (255)"), subprocess.TimeoutExpired("ssh", 10)],
                         ids=["refused", "slow"])
def test_one_lost_answer_of_the_server_is_no_end(tmp_path, wrong):
    """After the crash everything that the server is asked goes wrong once. The machine went on, and that counts."""
    lost = []

    def busy(rig):
        call, crashed = rig.call, []

        def once(action, *args, timeout=120):
            what = action if action != "ssh" else "vx" if args[0] == "vx" else args[0][:40]
            if crashed and action != "wait" and what not in lost:
                lost.append(what)
                raise wrong
            if action == "crash":
                crashed.append(True)
            return "" if args[:1] == ("vx",) else call(action, *args, timeout=timeout)

        vx = rig.vx
        rig.call = once
        rig.vx = lambda *args, **kind: (once("ssh", "vx"), vx(*args, **kind))[1]

    root = play(tmp_path, 1, "panic", away=1, takeover=True, lingers=0.1, boots=2, prepare=busy)
    row, = rows(root / "rounds.jsonl")
    assert (row["verdict"], row["observed"], row["hits"]) == ("PASS", "crash_survived", 1)
    assert "console" in lost and "vx" in lost and len(lost) >= 4


def test_no_order_to_crash_without_a_second_linux(tmp_path):
    """A server on which machines came back is not ready for the next crash. A plain restart there says nothing."""
    with pytest.raises(ValueError, match="no second Linux"):
        play(tmp_path, 2, "panic", away=1, takeover=True, lingers=0.1, boots=2, one_server=True)
    good, bad = rows(tmp_path / "rounds/rounds.jsonl")
    assert (good["verdict"], good["hits"]) == ("PASS", 1)
    assert (bad["verdict"], bad["observed"], bad["hits"]) == ("INCOMPLETE", "ValueError", 0)
    said = [e["step"] for e in rows(tmp_path / "rounds/2-panic/events.jsonl")]
    assert "boundary" in said and "dispatch" not in said


def test_each_order_to_crash_is_in_the_list(recovered):
    """Beside the folders, so that one without its folder is missed."""
    lines = rows(recovered.parent / "orders.jsonl")
    kept = [rows(recovered / f"{n}-panic/meta.json")[0] for n in (1, 2)]
    assert [line["event_id"] for line in lines] == [meta["event_id"] for meta in kept]
    for line, meta in zip(lines, kept):
        made = meta["provenance"]
        assert line.pop("at") > made["date_utc"]
        assert (line.pop("qemu_pid"), line.pop("caller_pid")) == (meta["qemu_pid"], os.getpid())
        assert line == dict(run="rounds", round=meta["trial"]["round"], case="panic", seed=meta["trial"]["seed"],
                            event_id=meta["event_id"], rig="qemu", virtax=meta["virtax"], build=made["build"],
                            commit=made["commit"])


@pytest.mark.parametrize("broken", [False, True], ids=["ends at the order", "no room for the list"])
def test_the_list_comes_before_the_order(tmp_path, broken):
    asked = []

    def ends(rig):
        call = rig.call

        def crash(action, *args, timeout=120):
            if action == "crash":
                assert not broken
                asked.append(rows(tmp_path / "orders.jsonl"))
                raise KeyboardInterrupt
            return call(action, *args, timeout=timeout)
        rig.call = crash
        if broken:
            (tmp_path / "orders.jsonl").mkdir()
    with pytest.raises(OSError if broken else KeyboardInterrupt):
        play(tmp_path, 1, "panic", away=1, takeover=True, prepare=ends)
    said = {e["step"]: e["data"] for e in rows(tmp_path / "rounds/1-panic/events.jsonl")}
    if not broken:
        (line,), = asked
        assert line["event_id"] == said["dispatch"]["event_id"]


def test_a_plain_server_needs_none(played):
    """There the crash has no second Linux to meet, and that is the control."""
    assert [row["hits"] for row in rows(played / "rounds.jsonl")] == [1] * 6


@pytest.mark.parametrize("says", ["starting", None], ids=["not running yet", "no answer"])
@pytest.mark.parametrize("late", [1, 60], ids=["a moment", "never"])
def test_virtax_that_needs_a_moment_after_the_crash(tmp_path, replay, says, late):
    """The machine is asked about until virtax says that it runs. What it never says is not said for it."""
    def slow(rig):
        call, vx, asked = rig.call, rig.vx, []

        def crash(action, *args, timeout=120):
            if action == "crash":
                asked.append(None)
            return call(action, *args, timeout=timeout)

        def answer(*args, **kind):
            if asked == [None]:
                asked.append(time.monotonic())
            if not asked or time.monotonic() - asked[1] > late:
                return vx(*args, **kind)
            if says is None:
                raise RuntimeError("vx machine get")
            return json.dumps(dict(json.loads(vx(*args, **kind)), phase=says))
        rig.call, rig.vx = crash, answer

    root = play(tmp_path, 1, "panic", away=1, takeover=True, lingers=0.1, boots=2, prepare=slow)
    row, = rows(root / "rounds.jsonl")
    right = ("PASS", ["crash_survived"]) if late == 1 else (
        ("INCOMPLETE", ["missing_machine"]) if says is None else ("FAIL", ["machine_changed"]))
    assert (row["verdict"], row["reasons"]) == right
    assert replay(root / "1-panic") == (right[0], right[1][0])
    if (late, says) == (60, None):  # Form 5 took it as it was, because the second Linux can be without virtax.
        form_5(root / "1-panic")
        assert replay(root / "1-panic") == ("PASS", "crash_survived")


def test_a_crash_stops_the_whole_played_guest_at_once(stand):
    """Linux hands the word to stop to one thread, and the others run on until that one gets a processor. A guest that ran
    on read a file of the played server that was only half written, and answered that it has an error."""
    rig, spins = stand(), "import threading\nthreading.Thread(target=lambda: print(1, flush=True) or any(iter(int, 1))).start()"
    with subprocess.Popen([sys.executable, "-c", f"{spins}\nwhile all([1]): pass"], stdout=subprocess.PIPE) as child:
        try:
            child.stdout.readline()
            for _ in range(300):
                rig.end(child)
                assert len(os.listdir(f"/proc/{child.pid}/task")) == 2  # One that ends is not told to stop, and still runs.
                tasks = Path(f"/proc/{child.pid}/task").glob("*/stat")
                assert {task.read_text().rsplit(") ", 1)[1][0] for task in tasks} == {"T"}
                child.send_signal(signal.SIGCONT)
        finally:
            child.kill()


def test_only_a_number_puts_a_lost_one_back(stand):
    """The guest's console writes ten times a second and took part in the count. Two of its lines could put the lost
    number back before anybody looked, and in the middle of one the guest could read a count that was not there."""
    rig = stand()
    assert rig.inspection()["devices"]["console"]
    (rig.folder / "written-again").write_text("9")
    time.sleep(0.5)
    assert (rig.folder / "written-again").read_text() == "9"


@pytest.mark.parametrize("kind", ["qemu", "metal"])
def test_a_round_is_longer_than_all_its_waits(kind):
    """A driver gives the server its own time to come back. The caller must not give up before that, and a round has
    to have room for it, for the crash, the last wait for a reply and what is asked once more."""
    import session
    assert witness.RECOVERY == session.RECOVERY == 120
    driver = virtax.DRIVERS[kind].read_text()
    found = re.findall(r"SECONDS \+ (180|120)\)", driver) if kind == "qemu" else re.findall(
        r"WATCHDOG:-(\d+)\} \+ (\d+)\)", driver)[-1]
    longest = sum(map(int, found))
    assert longest == dict(qemu=300, metal=900)[kind] < virtax.WAIT[kind]
    assert run.ROUND[kind] >= virtax.WAIT[kind] + 2 * session.RECOVERY + virtax.ASK
    assert virtax.ASK == 60 == virtax.Rig.patience


@pytest.mark.parametrize("silence", [20, 90, 200])
def test_the_goodbye_is_longer_than_the_longest_pause_of_linux(monkeypatch, silence):
    """The caller's Linux sends its last bytes again after a pause as long as all pauses before it, and at most after 120 s.
    Only then the new guest can say that it does not know this connection. A real server starts anew in 90 s."""
    clock = [silence]
    ended = silence + min(silence, 120)
    counted = []
    caller = object.__new__(witness.Witness)
    caller.sock = caller.reverse = SimpleNamespace(setsockopt=lambda *option: None)
    monkeypatch.setattr(witness, "now", lambda: clock[0])
    monkeypatch.setattr(witness.time, "sleep", lambda seconds: clock.__setitem__(0, clock[0] + seconds))
    monkeypatch.setattr(witness, "counters", lambda sock, salt: dict(
        state=witness.CLOSED if clock[0] >= ended else witness.OPEN))
    monkeypatch.setattr(caller, "count_tcp", lambda: counted.append(witness.counters(None, b"")["state"]))
    caller.farewell()
    assert counted == [witness.CLOSED]
