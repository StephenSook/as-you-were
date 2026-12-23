"""Linux loopback runs the same shell and wire code as the virtax controls."""
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys

import pytest

from witness import Witness, replay


@pytest.fixture
def service(tmp_path):
    children = []

    def start():
        child = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("work.py")), "0"],
            cwd=tmp_path, stdout=subprocess.PIPE,
            env={"PATH": os.environ["PATH"]},
        )
        children.append(child)
        with selectors.DefaultSelector() as ready:
            ready.register(child.stdout, selectors.EVENT_READ)
            assert ready.select(5)
        return f"localhost:{int(child.stdout.readline())}"

    try:
        yield start
    finally:
        for child in children:
            child.terminate()
            child.wait(timeout=5)


@pytest.mark.parametrize("first", ["guest", "caller"])
def test_identity(service, tmp_path, first, monkeypatch):
    word = "a value with spaces and $()"
    monkeypatch.setenv("TRY_WORD", word)
    out = tmp_path / "live"
    w = Witness.open(service(), out, first=first)
    original = w.sock
    before = w.before
    w.mark("boundary", {})
    continued = w.check()
    assert continued["verdict"] == "PASS"
    assert original is w.sock
    for field in ("boot", "shell_hash", "ram_hash", "start_ticks", "disk"):
        assert continued[field] == before[field]
    assert continued["first_count"] == before["last_count"] + 1
    messages = [json.loads(line) for line in (out / "caller.jsonl").read_text().splitlines()]
    assert continued["chain"] == replay(messages)
    assert all(word not in p.read_text() for p in out.iterdir())
    assert messages[2]["sender"] == first


def test_replacement(service, tmp_path):
    w = Witness.open(service(), tmp_path / "lost")
    w.mark("boundary", {})
    w.sock.close()
    assert w.check()["verdict"] == "FAIL"


def test_no_boundary(service, tmp_path):
    w = Witness.open(service(), tmp_path / "absent")
    assert w.check()["verdict"] == "INCOMPLETE"


def test_missing_caller(service, tmp_path):
    w = Witness.open(service(), tmp_path / "partial")
    w.mark("boundary", {})
    (w.path / "caller.jsonl").unlink()
    assert w.check()["verdict"] == "INCOMPLETE"


def test_wrong_challenge(service, tmp_path):
    w = Witness.open(service(), tmp_path / "wrong")
    w.mark("boundary", {})
    w.verifier = "0" * 64
    assert w.check()["reason"] == "chain_or_challenge"


def test_lost_work_is_not_sent_again(service, tmp_path):
    w = Witness.open(service(), tmp_path / "broken")
    w.mark("boundary", {})
    w.sock.shutdown(2)
    with pytest.raises(ConnectionError):
        w.exchange("work")
    requests = (w.path / "caller.jsonl").read_bytes()
    assert w.check()["verdict"] == "FAIL"
    assert (w.path / "caller.jsonl").read_bytes() == requests


def test_panic_cannot_use_the_live_control(service, tmp_path):
    w = Witness.open(service(), tmp_path / "no_fault")
    w.mark("boundary", {"case": "panic"})
    assert w.check()["verdict"] == "INCOMPLETE"


def test_imports_from_repository_root():
    subprocess.run([sys.executable, "-c",
                    "from tests.rounds.witness import Witness; "
                    "from tests.rounds.judge import judge; "
                    "from tests.qemu.owned import Owned; "
                    "from tests.metal.targets import require_target"],
                   cwd=Path(__file__).resolve().parents[2], check=True, timeout=5)


@pytest.mark.parametrize("first", ["guest", "caller"])
def test_guest_connection_and_devices(service, tmp_path, first):
    w = Witness.open(service(), tmp_path / first, first=first)
    assert w.reverse.getpeername() != w.sock.getpeername()
    w.mark("boundary", {"case": "live"})
    assert w.check()["verdict"] == "PASS"
    before, after = [row[1]["devices"] for row in w.records if "devices" in row[1]]
    assert set(before["cpus"]) == {str(n) for n in os.sched_getaffinity(0)}
    assert all(after["cpus"][k] > n for k, n in before["cpus"].items())
    assert before["readback"] != after["readback"]
    assert after["timer_ns"] > before["timer_ns"]
    assert before["console"] != after["console"]
    assert len({r[1]["reverse"] for r in w.records}) == len(w.records)


def test_lost_guest_connection(service, tmp_path):
    w = Witness.open(service(), tmp_path / "reverse")
    w.mark("boundary", {})
    w.reverse.shutdown(2)
    assert w.check()["verdict"] == "FAIL"


def test_no_console_print(service, tmp_path):
    w = Witness.open(service(), tmp_path / "silent", console=lambda line: False)
    w.mark("boundary", {})
    assert w.check() == {"verdict": "FAIL", "reason": "console_stalled"}


def test_truncated_last_reply(service, tmp_path):
    w = Witness.open(service(), tmp_path / "last")
    w.mark("boundary", {})
    file = w.path / "guest.jsonl"
    file.write_bytes(file.read_bytes().rstrip())
    assert w.check()["verdict"] == "INCOMPLETE"


def test_buffered_pulse(service, tmp_path):
    w = Witness.open(service(), tmp_path / "buffered", first="guest")
    with selectors.DefaultSelector() as ready:
        ready.register(w.sock, selectors.EVENT_READ)
        assert ready.select(2)  # The whole pulse can already be waiting.
    w.mark("boundary", {"case": "live"})
    assert w.check()["verdict"] == "INCOMPLETE"


def test_event_after_the_mark(service, tmp_path):
    """Without run.py the mark can come first and the event later. The mark proves no order."""
    w = Witness.open(service(), tmp_path / "early-mark", first="guest")
    w.mark("boundary", {"case": "live"})
    with selectors.DefaultSelector() as ready:
        ready.register(w.sock, selectors.EVENT_READ)
        assert ready.select(2)  # The guest spoke. What the caller does now comes after it.
    assert w.check() == {"verdict": "INCOMPLETE", "reason": "unproven_pulse"}
