"""What a run says and keeps when something of ours goes wrong. A text that may hold an address stays inside."""
import json
import threading

import pytest

import run
from virtax import Rig, Told


def broken_off(monkeypatch, tmp_path, capsys, error, rig="qemu"):
    def fail(rig):
        raise error
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(run, "locked_server", fail)
    monkeypatch.setattr("sys.argv", ["run.py", "--rig", rig, "--suite", "A", "--rounds", "1", "--server", "7", "--run", "none"])
    assert run.main() == 2
    return capsys.readouterr().out, json.loads((tmp_path / "results/none/interrupted.json").read_text())


def test_a_text_of_ours_is_shown_and_kept(monkeypatch, tmp_path, capsys):
    shown, kept = broken_off(monkeypatch, tmp_path, capsys, Told("start it first"))
    assert "start it first" in shown and kept == dict(status="INCOMPLETE", reason="Told", why="start it first")


def test_a_text_of_somebody_else_is_not(monkeypatch, tmp_path, capsys):
    shown, kept = broken_off(monkeypatch, tmp_path, capsys, OSError("no way to 192.0.2.7"))
    assert "192.0.2.7" not in shown + json.dumps(kept) and "OSError" in shown
    assert kept == dict(status="INCOMPLETE", reason="OSError")


@pytest.mark.parametrize("rig,journal", [("qemu", True), ("metal", False)])
def test_only_a_virtual_server_has_a_session_journal(monkeypatch, tmp_path, capsys, rig, journal):
    shown, _ = broken_off(monkeypatch, tmp_path, capsys, OSError("x"), rig)
    assert ("session journal" in shown) == journal


@pytest.mark.parametrize("found,says", [([], "no process"), (["12", "13"], "another machine"), (["12"], None)])
def test_one_machine_or_none_is_stopped(monkeypatch, found, says):
    rig, asked = Rig(7), []
    monkeypatch.setattr(rig, "guests", lambda: found)
    monkeypatch.setattr(rig, "call", lambda *args, **kind: asked.append(args))
    if says:
        with pytest.raises(Told, match=says):
            rig.stop_guest()
        assert not asked
    else:
        assert rig.stop_guest() == "12" and len(asked) == 1


def test_another_machine_is_found_before_the_first_round(monkeypatch, tmp_path, stand):
    """The suite with a guest that stands still stops its process. With two of them the first round was already played."""
    rig, bound = stand(), object()
    monkeypatch.setattr(rig, "guests", lambda: ["12", "13"])
    with pytest.raises(Told, match="another machine"):
        run.rounds(rig, bound, [dict(case="stopped", round=1)], tmp_path)
    assert not list(tmp_path.glob("rounds.jsonl"))


def test_a_thread_that_died_is_written_down(tmp_path):
    """It broke nothing off, and only the screen showed it."""
    def fail():
        raise ConnectionError("no way to 192.0.2.7")
    before = threading.excepthook
    threading.excepthook = lambda args: None
    try:
        with run.noted(tmp_path / "threads.jsonl", "3-panic"):
            thread = threading.Thread(target=fail, name="ear")
            thread.start()
            thread.join()
    finally:
        threading.excepthook = before
    said, = map(json.loads, (tmp_path / "threads.jsonl").read_text().splitlines())
    assert (said["in"], said["thread"], said["error"]) == ("3-panic", "ear", "ConnectionError")
    assert said["where"][-1].startswith("test_told.py:") and "192.0.2.7" not in json.dumps(said)
