"""A guest that lies, and a record that was changed. Every guard of the caller and of the two judges has
a case here or in test_accept.py that goes red without it."""
import json
import os
import shutil
import signal
import socket
import threading
import time

import pytest

from conftest import change, play
import record
import run
from witness import Witness
import work


class Liar:
    """Sits between the caller and a real guest, on both connections. `lie` gets each answer of the
    guest and returns the ones that the caller is to hear in its place."""

    def __init__(self, target, lie, pieces=False):
        self.guest, self.pieces = target.split(":"), pieces
        self.lie, self.sockets = lie, []
        self.front = socket.create_server(("localhost", 0))
        self.target = f"localhost:{self.front.getsockname()[1]}"
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            near, _ = self.front.accept()
            far = socket.create_connection(self.guest)
            with near.makefile("rb") as told, socket.create_server(("localhost", 0)) as back:
                hello = json.loads(told.readline())
                caller, hello["port"] = hello["port"], back.getsockname()[1]
                far.sendall(json.dumps(hello).encode() + b"\n")
                near2, (far2, _) = socket.create_connection(("localhost", caller)), back.accept()
                self.sockets += [near, far, near2, far2]
                for source, sink, name in ((far, near, "main"), (far2, near2, "reverse")):
                    threading.Thread(target=self.answers, args=(source, sink, name), daemon=True).start()
                threading.Thread(target=self.copy, args=(near2.makefile("rb"), far2, self.pieces),
                                 daemon=True).start()
                self.copy(told, far)
        except OSError:
            pass

    @staticmethod
    def copy(source, sink, pieces=False):
        try:
            sink.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            while data := source.read1(5 if pieces else 4096):
                sink.sendall(data)
                time.sleep(0.05 if pieces else 0)
            sink.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def answers(self, source, sink, name):
        try:
            with source.makefile("rb") as lines:
                for line in lines:
                    row = json.loads(line)
                    for said in self.lie(name, row) if "count" in row else [row]:
                        sink.sendall(json.dumps(said).encode() + b"\n")
            sink.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def close(self):
        for s in [self.front, *self.sockets]:
            s.close()


@pytest.fixture
def liar(service):
    made = []

    def make(lie, **kind):
        made.append(Liar(service(), lie, **kind))
        return made[-1].target
    yield make
    for one in made:
        one.close()


def about(connection, count, /, **changed):
    """A lie in one answer: that to number `count`, on one of the two connections."""
    def lie(name, row):
        return [dict(row, **changed) if (name, row["count"]) == (connection, count) else row]
    return lie


def early(name, row, seen={}):
    """The guest's clock stands still from one answer to the next."""
    if name == "main":
        seen[row["count"]] = row["clock"]
        if row["count"] == 3:
            row["clock"] = seen[2]
    return [row]


def one_more(name, row):
    return [row, {"count": 99}] if (name, row["count"]) == ("main", 6) else [row]


def silent(name, row):
    return [] if (name, row["count"]) == ("main", 5) else [row]


@pytest.mark.parametrize("lie,verdict,reason", [
    (about("main", 3), "PASS", "continuous"),
    (about("main", 3, boot="00000000-0000-4000-8000-000000000000"), "FAIL", "guest_restarted"),
    (about("main", 3, pid=1), "FAIL", "identity_changed"),
    (about("main", 3, disk="0" * 64), "FAIL", "identity_changed"),
    (about("main", 3, count=4), "FAIL", "out_of_order"),
    (about("main", 3, op="work"), "FAIL", "out_of_order"),
    (about("main", 3, error="broken"), "FAIL", "guest_error"),
    (about("main", 3, extra=1), "FAIL", "guest_fields"),
    (about("main", 3, chain="0" * 64), "FAIL", "chain_or_challenge"),
    (about("main", 3, proof="0" * 64), "FAIL", "chain_or_challenge"),
    (about("reverse", 3, chain="0" * 64), "FAIL", "reverse_sequence"),
    (about("reverse", 3, count=4), "FAIL", "reverse_sequence"),
    (early, "FAIL", "clock_not_advancing"),
    (one_more, "FAIL", "extra_reply"),
    (silent, "INCOMPLETE", "missing_reply"),
])
def test_a_guest_that_lies(liar, tmp_path, lie, verdict, reason):
    w = Witness.open(liar(lie), tmp_path / "round", timeout=2)
    w.mark("boundary", {"case": "live"})
    result = w.check()
    assert (result["verdict"], result["reason"]) == (verdict, reason)


def test_requests_that_come_in_pieces(liar, tmp_path):
    """TCP may cut everything into pieces, and after a crash it does."""
    w = Witness.open(liar(about("main", 3), pieces=True), tmp_path / "round", timeout=5)
    w.mark("boundary", {"case": "live"})
    assert w.check()["reason"] == "continuous"


def deaf(connection):
    """From number 3 on nothing comes through on one of the two."""
    return lambda name, row: [] if name == connection and row["count"] >= 3 else [row]


@pytest.mark.parametrize("lie,ours,guests", [
    (deaf("reverse"), True, False),
    (deaf("main"), False, True),
    (about("reverse", 3, chain="0" * 64), True, True),
    (about("main", 3, extra=1), True, True),
])
def test_what_was_heard_of_an_unfinished_answer(liar, tmp_path, lie, ours, guests):
    """Half an answer explains a failure, so it is kept. The guest's answer about the word is not:
    with it a short word could be guessed."""
    w = Witness.open(liar(lie), tmp_path / "round", timeout=1)
    w.mark("boundary", {"case": "live"})
    assert w.check()["verdict"] != "PASS"
    heard, = [e["data"] for e in record.rows(tmp_path / "round/events.jsonl") if e["step"] == "unfinished"]
    assert heard["count"] == 3
    for name, there in (("from_caller", ours), ("from_guest", guests)):
        assert json.loads(heard[name])["count"] == 3 if there else heard[name] is None
    assert '"word"' not in (heard["from_caller"] or "")


def test_only_the_lie_is_red(liar, tmp_path):
    """The sixth answer is the last one, so that an extra one after it is extra."""
    w = Witness.open(liar(about("main", 3)), tmp_path / "round", timeout=5)
    w.mark("boundary", {"case": "live"})
    assert w.check()["last_count"] == 6


@pytest.mark.parametrize("case", ["restart", "stopped", "cut"])
def test_an_event_that_did_not_happen(service, tmp_path, case):
    w = Witness.open(service(), tmp_path / "round")
    w.mark("boundary", {"case": case})
    assert w.check() == {"verdict": "INCOMPLETE", "reason": "event_not_observed"} | {
        k: v for k, v in w.steps[-1]["data"].items() if k not in ("verdict", "reason", "about")}


@pytest.mark.parametrize("found,verdict,reason", [
    ({}, "PASS", "continuous"),
    ({"boot": "another"}, "FAIL", "guest_restarted"),
    ({"ram_hash": "0" * 64}, "FAIL", "identity_changed"),
    (None, "INCOMPLETE", "missing_inspection")])
def test_what_a_new_connection_found(service, tmp_path, found, verdict, reason):
    w = Witness.open(service(), tmp_path / "round")
    w.mark("boundary", {"case": "live"})

    def look():
        if found is None:
            raise TimeoutError
        return dict(w.identity, **found)
    result = w.check(diagnostic=look)
    assert (result["verdict"], result["reason"]) == (verdict, reason)


# Changed records. Both judges have to see it, and to agree.

def signed(path):
    """Work all of it out again after a change to what was asked, as a liar with the secret would."""
    asked, steps = [record.rows(path / name) for name in ("caller.jsonl", "events.jsonl")]
    data = {e["step"]: e["data"] for e in steps}
    chain, chains = asked[0]["session"], []
    for m in asked:
        chain = work.advance(chain, m["count"], m["nonce"])
        chains.append(chain)
        m["expected_proof"] = work.sha((data["stream"]["verifier"] + chain).encode())
    answers = record.rows(path / "guest.jsonl")
    lines = []
    for n, (m, a) in enumerate(zip(asked, answers), 1):
        had = b"".join(map(work.record, chains[:n-1]))
        a.update(found=[len(had), work.sha(had)], chain=chains[n-1], reverse=chains[n-1], proof=m["expected_proof"])
        if "devices" in a:
            wrote = b"".join(map(work.record, chains[:n]))
            a["devices"].update(readback=work.sha(work.record(chains[n-1])),
                                kept=[len(wrote), work.sha(wrote)], console="witness-" + chains[n-1])
            lines.append(a["devices"]["console"])
    result, = record.rows(path / "verdict.json")
    result.update(chain=chains[-1], console=lines)
    data["close"].update(result)
    for name, rows in (("caller.jsonl", asked), ("guest.jsonl", answers), ("events.jsonl", steps),
                       ("verdict.json", [result])):
        (path / name).write_bytes(b"".join(map(record.line, rows)))
    (path / "guest-console.log").write_text("".join(line + "\n" for line in lines))


@pytest.fixture(params=["1-live", "2-live"], ids=["caller first", "guest first"])
def calm(request, played, tmp_path):
    return shutil.copytree(played / request.param, tmp_path / "round")


def test_signed_again_it_still_passes(calm, replay):
    def fresh(rows):
        rows[0]["nonce"] = "ab" * 32
    change(calm, "caller.jsonl", fresh)
    assert replay(calm)[0] == "FAIL"
    signed(calm)
    assert replay(calm) == ("PASS", "no_crash_continuous")


def test_a_number_used_twice(calm, replay):
    change(calm, "caller.jsonl", lambda rows: rows[-1].update(nonce=rows[0]["nonce"]))
    signed(calm)
    assert replay(calm, all=True)["reasons"] == ["chain_or_challenge"]


def test_a_word_of_the_guest_that_was_not_ordered(calm, replay):
    def other(rows):
        pulse = [m for m in rows if m["op"] == "pulse"][-1]
        pulse["nonce"] = "cd" * 32
    change(calm, "caller.jsonl", other)
    signed(calm)
    assert replay(calm, all=True)["reasons"] == ["wrong_pulse"]


@pytest.mark.parametrize("op,sender", [("pulse", "caller"), ("challenge", "guest")])
def test_who_spoke(calm, replay, op, sender):
    def swap(rows):
        next(m for m in rows if m["op"] == op)["sender"] = sender
    change(calm, "caller.jsonl", swap)
    assert replay(calm, all=True)["reasons"] == ["chain_or_challenge"]


@pytest.mark.parametrize("field,value,reason", [
    ("server_boot_after", "00000000-0000-4000-8000-000000000000", "server_restarted"),
    ("end_ticks", 2, "server_replaced")])
def test_another_server_in_a_calm_round(calm, replay, field, value, reason):
    change(calm, "meta.json", lambda rows: rows[0].update({field: value}))
    assert replay(calm, all=True)["reasons"] == [reason]


def test_the_boundary_lies_between_two_numbers(calm, replay):
    def late(rows):
        rows[1]["t_ms"] = rows[2]["t_ms"]
    change(calm, "events.jsonl", late)
    assert replay(calm, all=True)["reasons"] == ["times_disagree"]


# A restart that counts.

@pytest.mark.parametrize("field", ["boot", "ram_hash", "shell_hash", "disk", "printed", "word_ok"])
def test_a_restart_that_left_something_as_it_was(played, tmp_path, field):
    path = shutil.copytree(played / "1-restart", tmp_path / "round")
    trial = record.rows(path / "meta.json")[0]["trial"]
    assert run.observed(path, trial)

    def same(rows):
        steps = {e["step"]: e["data"] for e in rows}
        steps["inspection"][field] = {"disk": "0" * 64, "printed": None, "word_ok": True}.get(
            field, steps["open"].get(field))
    change(path, "events.jsonl", same)
    assert not run.observed(path, trial)


def test_a_guest_that_was_gone_before_its_line(tmp_path):
    """The caller waits for a line of the guest and has nothing on its way, and an end of the machine tells
    the old connections nothing. So the caller hears of it only when it looks at them itself."""
    def silent(rig):
        vx, stops = rig.vx, []

        def quiet(*args, timeout=60):
            if args[:2] == ("machine", "stop"):
                stops.append(1)
                if len(stops) == 2:  # The guest speaks first in the second round.
                    rig.children[-1].send_signal(signal.SIGSTOP)
                    rig.later(7, rig.children[-1].kill)
                    return ""
            return vx(*args, timeout=timeout)
        rig.vx = quiet
    root = play(tmp_path, 2, "restart", prepare=silent)
    lost, silence = record.rows(root / "rounds.jsonl")
    assert (lost["stream"], silence["stream"]) == ("original_connection_lost", "missing_reply")
    assert record.rows(root / "2-restart/caller.jsonl")[-1]["op"] == "pulse"
    assert silence["reasons"][0] == "guest_restarted" and {"connection_reset", "connection_closed"} & set(silence["reasons"])
    assert (lost["hits"], silence["hits"]) == (1, 1)


# The guest's own program.

def test_each_processor_is_asked_on_itself(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    work.started()
    slept, sleep, here = [], time.sleep, threading.get_ident()

    def noted(s):
        # a thread that an earlier test left behind sleeps too, and it is not the one that is asked here
        if threading.get_ident() == here:
            slept.append(os.sched_getaffinity(0))
        sleep(s)

    monkeypatch.setattr(time, "sleep", noted)
    before = os.sched_getaffinity(0)
    found = work.devices("0" * 64, {}, work.Console("console"), None)
    assert slept == [{cpu} for cpu in sorted(before)]
    assert found["cpus"] == {str(cpu): 1 for cpu in before}
    assert os.sched_getaffinity(0) == before


def test_confirmed_means_synced(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    synced, fsync = [], os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (synced.append((os.fstat(fd).st_ino, os.fstat(fd).st_size)),
                                                 fsync(fd)))
    work.store("numbers", b"", os.O_EXCL)
    assert [ino for ino, _ in synced] == [os.stat("numbers").st_ino, os.stat(".").st_ino]
    synced.clear()
    work.store("numbers", b"x" * 4096, os.O_APPEND)
    assert synced == [(os.stat("numbers").st_ino, 4096)]


def test_what_is_read_comes_from_the_disk(tmp_path, monkeypatch):
    """Without O_DIRECT Linux shows its own copy. test_a_real_disk_that_lost_a_confirmed_number has
    a real one that differs."""
    (tmp_path / "file").write_bytes(b"y" * 5000)
    flags, opened = [], os.open
    monkeypatch.setattr(os, "open", lambda p, f, *a, **k: (flags.append(f), opened(p, f, *a, **k))[1])
    assert work.stored(tmp_path / "file") == b"y" * 5000
    assert flags and all(f & os.O_DIRECT for f in flags)


def test_the_marker_is_read_from_the_disk_each_time(stand):
    """It was read once at the start and told from memory, on a new connection too."""
    rig = stand()
    before = rig.inspection()
    (rig.folder / "witness.disk").write_bytes(bytes(32))
    after = rig.inspection()
    assert after["boot"] == before["boot"] and after["disk"] == work.sha(bytes(32)) != before["disk"]
    (rig.folder / "witness.disk").unlink()
    with pytest.raises((OSError, ValueError)):
        rig.inspection()
    assert not (rig.folder / "witness.disk").exists()


# Two broken guests on loopback, as a test that the caller sees more than an answer.

def test_a_processor_that_was_taken_away(stand, tmp_path):
    rig = stand()
    w = rig.witness(tmp_path / "round", "caller")
    w.mark("boundary", {"case": "live"})
    (rig.folder / "processor-1-gone").touch()
    result = w.check()
    assert (result["verdict"], result["reason"]) == ("FAIL", "processor_stalled")


def test_a_disk_that_no_longer_answers(stand, tmp_path):
    """A write to a pipe without a reader waits for ever, like one to a dead disk."""
    rig = stand()
    w = rig.witness(tmp_path / "round", "caller")
    w.timeout = 2
    w.mark("boundary", {"case": "live"})
    file = rig.folder / "witness.write"
    file.unlink()
    os.mkfifo(file)
    result = w.check(diagnostic=rig.inspection)
    # No new connection gets through either: all of them ask the same disk.
    assert (result["verdict"], result["reason"]) == ("INCOMPLETE", "missing_inspection")
    assert record.rows(w.path / "caller.jsonl")[-1]["op"] == "challenge"
    assert {e["step"]: e["data"] for e in w.steps}["stream"]["result"] == "missing_reply"
