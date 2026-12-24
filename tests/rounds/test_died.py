"""What died.py says of a server that died of something else than a panic. The machines are written down here by hand."""
from contextlib import nullcontext
import json
from types import SimpleNamespace

import pytest

import died
from virtax import TODAY
from witness import save
import work

SEC = died.SEC


def found(way, takeover=True, **more):
    goes_on = takeover and died.WAYS[way]
    machines = [dict(machine=i, on=on, then_on=on, phase="running", went_on=on == "worker-2" or goes_on,
                     starts=1 if on == "worker-2" or goes_on else 2, old_connections="continuous", marker=True, silent_s=1)
                for i, on in enumerate(["worker-2", "worker-3"] * 4)]
    return dict(dict(way=way, takeover=takeover, second_linux=goes_on, load=1.0, login_s=9.0, worker_s=11.0,
                     leader=["ctl-1", "ctl-2"], guests=[{"worker-2": 4, "worker-3": 4}] * 2, machines=machines), **more)


@pytest.mark.parametrize("way", sorted(died.WAYS))
@pytest.mark.parametrize("takeover", [True, False])
def test_as_the_limits_say(way, takeover):
    said = found(way, takeover)
    assert died.as_promised(said) and died.words(said).endswith("\nas docs/LIMITS.md says")


def test_nobody_waits_for_the_connection_that_hangs_with_the_server(monkeypatch, tmp_path):
    """Two rounds broke off here: the server did hang, and the test gave up on its own order after twenty seconds."""
    script = tmp_path / "qemu/server.sh"
    script.parent.mkdir()
    script.write_text("#!/bin/sh\nexec sleep 30\n")
    script.chmod(0o755)
    monkeypatch.setattr(died, "HERE", tmp_path / "rounds")
    began = died.clock()
    order = died.hang()
    try:
        assert died.clock() - began < 5 * SEC and order.poll() is None
    finally:
        order.terminate()
        order.wait()


@pytest.mark.parametrize("answers,resets", [([5], 0), ([None, 7], 1), ([None, None], 1)])
def test_a_server_that_stays_away_gets_a_reset_by_hand(monkeypatch, answers, resets):
    pressed, left = [], iter(answers)
    monkeypatch.setattr(died, "reset", lambda: pressed.append(1))
    there, by_hand = died.came_back("a", lambda probe, end: (next(left), None))
    assert (there, len(pressed), by_hand is not None) == (answers[-1], resets, bool(resets))


def test_the_alarm_is_the_one_of_this_hang(monkeypatch, tmp_path):
    """An earlier Linux on the same console can have had one too."""
    console, looks = tmp_path / "console.txt", []
    earlier = b"[  124.8] watchdog: CPU1: Watchdog detected hard LOCKUP on cpu 1\r\n"
    console.write_bytes(earlier + b"login: ")
    monkeypatch.setattr(died, "folder_of_the_server", lambda: tmp_path)

    def wait(probe, end):
        looks.append(probe())
        console.write_bytes(console.read_bytes() + earlier)
        return (7, True) if probe() else (None, None)
    assert died.alarm(len(earlier), wait) == 7 and looks == [False]
    assert "came up after Linux' alarm at 29.6 s, login" in died.words(found("hang", alarm_s=29.6))
    assert "alarm" not in died.words(found("off", alarm_s=None))


def test_the_reset_by_hand_comes_before_a_machine_ends_its_connections():
    """One round showed machines beside the crash as lost. They had only waited too long for the next question."""
    assert died.PATIENCE + 45 < work.IDLE


def test_after_a_reset_by_hand_our_build_did_not_do_what_it_promises():
    assert died.as_promised(found("hang", False, reset_by_hand_s=180.0))
    assert "after a reset by hand at 180.0 s" in died.words(found("hang", False, reset_by_hand_s=180.0))
    assert not died.as_promised(found("reset", True, reset_by_hand_s=180.0))


def test_our_build_counts_only_with_our_release(monkeypatch):
    ours = "0123456789abcdef0123456789abcdef01234567"
    monkeypatch.setattr("virtax.our_build", lambda: ours)
    for takeover in (False, True):
        rigs = died.made_for(takeover)
        assert len(rigs) == 8
        for rig in rigs:
            rig.version = f"vx {TODAY}+ayw.{ours[:12]}, built from {ours}."
            with nullcontext() if takeover else pytest.raises(ValueError, match="unexpected virtax build"):
                rig.right_release()


def test_the_callers_hear_the_end_when_the_crash_itself_goes_wrong(monkeypatch):
    """Else they ask without end, and the program that waits for them never ends either."""
    now = [100 * SEC]
    monkeypatch.setattr(died, "clock", lambda: now[0])
    event = died.Event(8)
    with pytest.raises(RuntimeError, match="no module"), died.dying(event):
        assert not event.past()
        raise RuntimeError("no module")
    now[0] += 200 * SEC
    assert event.past()


@pytest.mark.parametrize("watched", ["1", "0"])
def test_a_hang_is_not_begun_on_a_server_that_would_not_see_it(watched):
    sent = []
    make = lambda: died.ready_to_hang(lambda kind, command, timeout: sent.append(command) or watched + "\n")  # noqa: E731
    with nullcontext() if watched == "1" else pytest.raises(RuntimeError, match="no watchdog"):
        make()
    # Neither this Linux nor the one after it may end on an NMI that nobody knows: Ubuntu does not either.
    assert "hang.ko" not in sent[0] and "unknown_nmi_panic=0 > /etc/sysctl.d" in sent[1]
    assert "echo 1 > nmi_watchdog" in sent[2]
    # Unless the round is about such an NMI.
    sent.clear()
    died.ready_to_hang(lambda kind, command, timeout: sent.append(command) or "1", stray_nmi=True)
    assert "unknown_nmi_panic=1 > /etc/sysctl.d" in sent[1]


def machine(i, **new):
    return lambda f: f["machines"][i].update(new)


@pytest.mark.parametrize("way,edit", [
    ("hang", machine(1, went_on=False)), ("reset", machine(1, went_on=True)), ("off", machine(3, phase="unknown")),
    ("hang", machine(0, went_on=False)), ("reset", machine(0, starts=2)),
    ("hang", lambda f: f.update(second_linux=False)), ("off", lambda f: f.update(second_linux=True)),
    ("off", lambda f: f.update(leader=["ctl-1", None])),
    ("off", lambda f: f.update(guests=[{"worker-2": 4, "worker-3": 4}, {"worker-2": 8, "worker-3": 4}])),
    ("off", lambda f: f.update(guests=[{"worker-2": 4, "worker-3": 4}, {"worker-2": 7, "worker-3": 0}]))])
def test_what_is_not_as_the_limits_say(way, edit):
    said = found(way)
    edit(said)
    assert not died.as_promised(said) and "NOT as docs/LIMITS.md says" in died.words(said)


@pytest.mark.parametrize("boots,result,went_on,starts,silent", [
    ("aaaaa", "PASS", True, 1, 1.0), ("aa--a", "PASS", True, 1, 3.0), ("aa--b", "FAIL", False, 2, 3.0),
    ("aa-ba", "PASS", False, 3, 2.0), ("aaaaa", "FAIL", False, 1, 1.0), ("-----", "FAIL", False, 1, None)])
def test_one_machine(tmp_path, boots, result, went_on, starts, silent):
    """One look each second, and the event is at the end of the first one."""
    for n, boot in enumerate(boots):
        save(tmp_path / "1.jsonl", dict(at_ns=n * SEC, took_ms=100, boot=None if boot == "-" else boot, disk="d"))
    w = SimpleNamespace(identity=dict(boot="a"), before=dict(disk="d"))
    rig = SimpleNamespace(worker="worker-3", state=lambda after: dict(on="worker-2", phase="running"))
    row = died.seen(tmp_path, rig, 1, w, SEC // 10, dict(verdict=result, reason="any"))
    assert (row["went_on"], row["starts"], row["silent_s"], row["marker"]) == (went_on, starts, silent, True)
    assert (row["on"], row["then_on"]) == ("worker-3", "worker-2") and json.dumps(row)
