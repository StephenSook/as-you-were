"""Was it one connection all the time? The caller's own Linux counts what goes over each of the two,
and both judges read these numbers beside what was said on them."""
import json
import os
import shutil
import socket
import struct
import threading
import time

import pytest

from conftest import change
import judge
import record
from test_accept import drop, meta
from witness import REST, Witness


class Relay:
    """A guest behind one more hop. It can take a new connection in the place of the caller's own, and
    it can cut that. To the guest nothing happens at all."""

    def __init__(self, target):
        self.guest = target.split(":")
        self.front = socket.create_server(("localhost", 0))
        self.target = f"localhost:{self.front.getsockname()[1]}"
        self.near, self.turn = None, threading.Lock()
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        self.near, _ = self.front.accept()
        self.far = socket.create_connection(self.guest)
        for from_guest in (True, False):
            threading.Thread(target=self.carry, args=(from_guest,), daemon=True).start()

    def carry(self, from_guest):
        try:
            while True:
                source = self.far if from_guest else self.near
                data = source.recv(4096)
                if not data and source not in (self.far, self.near):
                    continue  # Swapped.
                sink = self.near if from_guest else self.far
                if not data:
                    return sink.shutdown(socket.SHUT_WR)
                sink.sendall(data)
        except OSError:
            pass

    def swap(self, caller):
        """The caller's descriptor is the same one afterwards, the connection under it is not."""
        with socket.create_connection(("localhost", self.front.getsockname()[1])) as new:
            old, (self.near, _) = self.near, self.front.accept()
            old.shutdown(socket.SHUT_RD)
            os.dup2(new.fileno(), caller.fileno())
            time.sleep(0.1)  # Whoever read from the old one turns to the new one.
            old.close()

    def reset(self):
        self.near.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        self.near.close()


@pytest.fixture
def through(service, tmp_path):
    relay = Relay(service())
    w = Witness.open(relay.target, tmp_path / "raw", timeout=5)
    (w.path / "console-scan.log").write_text("checked from 0\n")
    yield relay, w
    w.close()


def test_another_connection_in_the_same_place(through, replay):
    """Every number, every proof and every answer is right. Only the caller's Linux knows better."""
    relay, w = through
    w.mark("boundary", {"case": "live"})
    relay.swap(w.sock)
    assert w.check()["reason"] == "continuous"
    # The kernel is that of this computer and not of a virtax guest: there is none here.
    assert replay(w.path, all=True)["reasons"] == ["other_connection", "guest_kernel"]


def test_a_connection_that_was_reset(through, replay):
    relay, w = through
    w.mark("boundary", {"case": "live"})
    relay.reset()
    assert w.check()["reason"] == "original_connection_lost"
    assert "connection_reset" in replay(w.path, all=True)["reasons"]


def test_a_plain_server_resets_the_connection(played):
    """The control: this check alone, with nothing else to help it, does not take it for a comeback."""
    for name in ("1-panic", "2-panic", "1-restart", "2-restart"):
        found = judge.report(played / name, [judge.one_connection])
        assert found["verdict"] == "FAIL", name
        assert found["reasons"][0] in ("connection_reset", "connection_closed"), name
    for name in ("1-live", "2-live"):
        assert judge.report(played / name, [judge.one_connection])["verdict"] == "PASS"


def test_a_crash_without_a_reset_is_no_control(played, tmp_path):
    from run import observed
    raw = shutil.copytree(played / "1-panic", tmp_path / "raw")
    trial = record.rows(raw / "meta.json")[0]["trial"]
    assert observed(raw, trial)

    def well(rows):
        for row in rows:
            for name in ("from_caller", "from_guest"):
                row[name].update({k: rows[0][name][k] for k in ("state", "socket", "ends")})
    change(raw, "tcp.jsonl", well)
    assert not observed(raw, trial)


def later(name, **more):
    """From one row in the middle on: other values, or counters that are higher by so much."""
    def alter(rows):
        for row in rows[len(rows) // 2:]:
            row[name].update({k: row[name][k] + v if type(v) is int and k != "state" else v
                              for k, v in more.items()})
    return alter


def once(name, field, value):
    """In one row only."""
    return lambda rows: rows[len(rows) // 2][name].update({field: value})


def stands_still(name):
    """From one row in the middle on nothing more is read on it, though answers are written down."""
    def alter(rows):
        half = len(rows) // 2
        for row in rows[half:]:
            row[name].update({k: rows[half - 1][name][k] for k in ("read", "received")})
    return alter


def of_the_other(*fields):
    """The two connections are one and the same."""
    return lambda rows: [row["from_guest"].update({k: row["from_caller"][k] for k in fields}) for row in rows]


BOTH = ("from_caller", "from_guest")
LIES = ([(once(name, "state", 7), "FAIL", "connection_reset") for name in BOTH]
        + [(once(name, "state", 8), "FAIL", "connection_closed") for name in BOTH]
        + [(later(name, socket=1), "FAIL", "other_connection") for name in BOTH]
        + [(later(name, ends="0" * 64), "FAIL", "other_connection") for name in BOTH]
        + [(once(name, field, 0), "FAIL", "counters_went_back") for name in BOTH
           for field in ("sent", "read", "acked", "received", "segs_out", "segs_in")]
        + [(once("from_caller", "resent", 10**6), "FAIL", "counters_went_back"),
           # What the counters say and what was asked and answered are not the same bytes.
           (later("from_caller", acked=9), "FAIL", "bytes_unaccounted"),
           (later("from_guest", acked=9), "FAIL", "bytes_unaccounted"),
           (later("from_caller", sent=9, acked=9), "FAIL", "bytes_unaccounted"),
           (later("from_guest", sent=9, acked=9), "FAIL", "bytes_unaccounted"),
           (later("from_guest", read=9, received=9), "FAIL", "bytes_unaccounted"),
           (later("from_caller", read=10**6), "FAIL", "bytes_unaccounted"),
           (later("from_caller", read=9, received=9), "FAIL", "bytes_unaccounted"),
           *((later(name, received=-9), "FAIL", "bytes_unaccounted") for name in BOTH),  # More was read than came.
           (stands_still("from_caller"), "FAIL", "bytes_unaccounted"),
           (stands_still("from_guest"), "FAIL", "bytes_unaccounted"),
           (of_the_other("socket", "ends"), "INCOMPLETE", "missing_one_connection"),
           (of_the_other("socket"), "INCOMPLETE", "missing_one_connection"),
           (of_the_other("ends"), "INCOMPLETE", "missing_one_connection"),
           (lambda rows: rows[-1].update(t_ms=rows[-1]["t_ms"] + 10**6), "FAIL", "times_disagree"),
           (lambda rows: rows.pop(len(rows) // 2), "INCOMPLETE", "missing_one_connection"),
           (lambda rows: rows.pop(), "INCOMPLETE", "missing_one_connection"),
           (lambda rows: rows[3].pop("from_guest"), "INCOMPLETE", "missing_one_connection"),
           (once("from_guest", "acked", None), "INCOMPLETE", "missing_one_connection"),
           (once("from_guest", "socket", None), "INCOMPLETE", "missing_one_connection"),
           (once("from_guest", "ends", None), "INCOMPLETE", "missing_one_connection"),
           (once("from_guest", "state", True), "INCOMPLETE", "missing_one_connection")])


@pytest.mark.parametrize("lie,verdict,reason", LIES)
@pytest.mark.parametrize("name", ["1-panic", "2-panic"])
def test_a_lie_of_the_counters(recovered, tmp_path, replay, name, lie, verdict, reason):
    raw = shutil.copytree(recovered / name, tmp_path / "raw")
    change(raw, "tcp.jsonl", lie)
    assert replay(raw) == (verdict, reason)


def test_no_counters_at_all(recovered, tmp_path, replay):
    raw = shutil.copytree(recovered / "1-panic", tmp_path / "raw")
    (raw / "tcp.jsonl").unlink()
    assert replay(raw) == ("INCOMPLETE", "missing_tcp")


def test_what_was_sent_again_is_only_counted(recovered, tmp_path, replay):
    raw = shutil.copytree(recovered / "1-panic", tmp_path / "raw")
    before = replay(raw, all=True)
    assert before["resent"] == sum(record.rows(raw / "tcp.jsonl")[-1][name]["resent"] for name in BOTH)
    change(raw, "tcp.jsonl", later("from_caller", resent=5))

    def linux(rows):  # It has counted them too, or the two do not fit.
        for row in rows:
            if row["step"] == "stream":
                row["data"]["linux"]["after"]["RetransSegs"] += 5
    change(raw, "events.jsonl", linux)
    after = replay(raw, all=True)
    assert after == dict(before, resent=before["resent"] + 5) and after["verdict"] == "PASS"


@pytest.mark.parametrize("name", ["1-panic", "2-panic"])
def test_when_the_answer_came_in(recovered, tmp_path, replay, name):
    """The wait that met the crash ends when the last of the two answers came in, not when it was read."""
    raw = shutil.copytree(recovered / name, tmp_path / "raw")
    r = judge.Round(raw)
    sent, row = r.asked[r.met]["t_ms"], r.tcp[r.met + 1]
    longest = min(row["t_ms"] - r.steps["panic"]["seen_ms"] - 1, row["t_ms"] - sent - REST - 1)

    def lay(*ms):
        def alter(rows):
            for which, unread in zip(BOTH, ms):
                rows[r.met + 1][which]["unread_ms"] = unread
        change(raw, "tcp.jsonl", alter)
        return replay(raw)
    assert lay(longest, longest) == ("PASS", "crash_survived")
    assert lay(longest + 1, longest + 1) == ("INCOMPLETE", "answer_read_late")
    for unread in ((longest + 1, 0), (0, longest + 1)):  # One of them came late, and that is enough.
        assert lay(*unread) == ("PASS", "crash_survived")
    assert lay(0, None)[0] == lay(0, "0")[0] == "INCOMPLETE"


def test_a_round_in_an_older_form_says_so(recovered, played, tmp_path, replay):
    """It is no fault of the round. The judges of its time can still be asked."""
    old = shutil.copytree(recovered / "1-panic", tmp_path / "old")
    (old / "tcp.jsonl").unlink()
    meta(lambda m: m.update(schema=4))(old)
    assert replay(old) == ("INCOMPLETE", "recorded_before_form_5")
    drop("panic")(old)
    assert replay(old) == ("INCOMPLETE", "recorded_before_form_5")
    # What it shows against the guest it still shows.
    wrong = shutil.copytree(played / "1-panic", tmp_path / "wrong")
    (wrong / "tcp.jsonl").unlink()
    meta(lambda m: m.update(schema=4))(wrong)
    assert replay(wrong) == ("FAIL", "guest_restarted")


def test_the_address_of_the_server_is_in_no_file(played):
    """The two ends of a connection are kept as a hash, with a random number in it that is thrown away."""
    a, b = (record.rows(played / name / "tcp.jsonl")[0]["from_caller"]["ends"] for name in ("1-live", "2-live"))
    assert judge.DIGEST.fullmatch(a) and a != b
    assert "127.0.0.1" not in (played / "1-live/tcp.jsonl").read_text()
    assert json.loads((played / "1-live/tcp.jsonl").read_text().splitlines()[0])["count"] == 0
