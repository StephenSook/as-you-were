"""What a round writes down, and where its limits lie."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time

import pytest

from conftest import change
from test_lies import Liar, deaf
import judge
import record
import virtax
import witness
from witness import Witness, tell
import work

WORD = "a word with spaces and $()"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.fixture
def hasty(monkeypatch):
    monkeypatch.setattr(virtax, "ATTACH", 1)


def finish(w, **event):
    w.mark("boundary", event or {"case": "live"})
    result = w.check()
    return result["verdict"], result["reason"]


# The serial port, heard at the host's end.

def test_the_port_shows_nothing(stand, tmp_path, hasty):
    """The guest still says that it printed the line."""
    rig = stand()
    w = rig.witness(tmp_path / "deaf", "caller")
    port = rig.folder / "witness.console"
    port.unlink()
    port.symlink_to("/dev/null")
    assert finish(w) == ("FAIL", "console_stalled")
    assert rows(w.path / "guest.jsonl")[-1]["devices"]["console"]


def test_a_second_look(stand, tmp_path, hasty):
    """Heard after the time was up, and before the second that is left for the blame."""
    rig = stand()
    late = ["sh", "-c", f"sleep 1.5; exec tail -s 0.1 -n 0 -F {rig.folder}/witness.console"]
    w = rig.witness(tmp_path / "late", "caller")
    rig.listener = late
    assert finish(w) == ("PASS", "continuous")


def test_no_one_could_listen(stand, tmp_path, hasty):
    rig = stand()
    w = rig.witness(tmp_path / "none", "caller")
    rig.listener = ["false"]
    assert finish(w) == ("INCOMPLETE", "missing_console")


def test_the_listener_is_gone_afterwards(stand, tmp_path):
    rig = stand()
    mark = str(rig.folder / "witness.console")
    assert finish(rig.witness(tmp_path / "gone", "caller")) == ("PASS", "continuous")
    assert subprocess.run(["pgrep", "-f", mark], capture_output=True).returncode == 1


@pytest.mark.parametrize("damage", ["none", "first", "last", "file"])
def test_the_lines_are_kept(played, tmp_path, replay, damage):
    raw = shutil.copytree(played / "1-live", tmp_path / "raw")
    log = raw / "guest-console.log"
    lines = log.read_text().splitlines(keepends=True)
    assert [s.strip() for s in lines] == [
        r["devices"]["console"] for r in rows(raw / "guest.jsonl") if "devices" in r]
    if damage == "file":
        log.unlink()
    else:
        log.write_text("".join(lines[damage == "first":len(lines) - (damage == "last")]))
    assert replay(raw) == (("PASS", "no_crash_continuous") if damage == "none" else ("INCOMPLETE", "missing_console"))


# The word.

def test_only_the_guest_that_was_told_knows_the_word(stand, tmp_path):
    rig = stand()
    rig.word = WORD
    w = rig.witness(tmp_path / "right", "caller")
    assert finish(w) == ("PASS", "continuous")
    assert all(r["word_ok"] is True for r in rows(w.path / "guest.jsonl"))
    assert rig.inspection()["word_ok"] is True
    with pytest.raises(ValueError, match="wrong_word"):
        Witness.open(rig.target, tmp_path / "wrong", word=WORD + " ")
    with pytest.raises(ValueError, match="wrong_word"):
        tell(rig.target, "another")  # It keeps the one it has.
    assert rig.inspection()["word_ok"] is True
    rig.stop()
    rig.start()
    for _ in range(2):  # Asking does not tell it either.
        assert rig.inspection()["word_ok"] is False
    tell(rig.target, "another")


def test_the_word_is_in_no_file(stand, tmp_path):
    rig = stand()
    rig.word = WORD
    w = rig.witness(tmp_path / "quiet", "caller")
    finish(w)
    secret = sha256(WORD.encode()).hexdigest()
    files = [p for folder in (w.path, rig.folder) for p in folder.iterdir() if p.is_file()]
    assert len(files) > 8
    for p in files:
        assert WORD.encode() not in p.read_bytes() and secret.encode() not in p.read_bytes()
    for child in rig.children:
        environment = Path(f"/proc/{child.pid}/environ").read_bytes()
        assert secret.encode() not in environment and WORD.encode() not in environment


def test_an_exported_word_is_not_taken():
    """The shell starts without one, whatever its environment says."""
    ask = "0" * 64 + " - " + "1" * 64 + "\n"
    answers = [subprocess.run(["sh", HERE / "guest.sh"], input=ask, capture_output=True, text=True,
                              env={"PATH": "/usr/bin:/bin", **extra}, check=True).stdout.split()[4]
               for extra in ({}, {"kept": "2" * 64})]
    assert answers[0] == answers[1] == sha256(b"1" * 64).hexdigest()


@pytest.mark.parametrize("value,answer", [
    (False, ("FAIL", "wrong_word")), (None, ("INCOMPLETE", "missing_word"))])
def test_every_answer_needs_the_word(played, tmp_path, replay, value, answer):
    raw = shutil.copytree(played / "1-live", tmp_path / "raw")
    change(raw, "guest.jsonl", lambda lines: lines[-1].update(word_ok=value))
    assert replay(raw) == answer


# The limits, just below and just above.

@pytest.mark.parametrize("cpus", [1, 3])
def test_other_numbers_of_processors(tmp_path, replay, cpus):
    from conftest import play
    root = play(tmp_path, 1, "live", cpus=cpus)
    raw = root / "1-live"
    assert len(rows(raw / "guest.jsonl")[0]["devices"]["cpus"]) == cpus
    assert replay(raw) == ("PASS", "no_crash_continuous")


@pytest.mark.parametrize("cpus", [1, 3])
def test_not_the_processors_it_was_made_with(stand, tmp_path, cpus):
    rig = stand(cpus=cpus)
    rig.cpus = 2
    with pytest.raises(ValueError, match="processors_changed"):
        rig.witness(tmp_path / "other", "caller")


def test_the_callers_word_says_that_it_is_not_the_verdict(played):
    """After a crash it is INCOMPLETE, also where the judges say PASS. Whoever opens only this file has to
    learn where their verdict is."""
    for case in ("live", "panic"):
        word, = rows(played / f"1-{case}/verdict.json")
        assert "not the verdict" in word["about"] and "rounds.jsonl" in word["about"]
    assert (played / "rounds.jsonl").exists()


def test_the_played_guest_keeps_its_processors(stand, tmp_path):
    """A computer can take processors away from its programs at any time. A machine on it does not see that in
    the ones it has, so the played one must not either."""
    rig = stand()
    w = rig.witness(tmp_path / "moved", "caller")
    for thread in Path(f"/proc/{rig.children[-1].pid}/task").iterdir():
        os.sched_setaffinity(int(thread.name), {max(os.sched_getaffinity(0))})
    assert finish(w) == ("PASS", "continuous")
    assert finish(rig.witness(tmp_path / "next", "caller")) == ("PASS", "continuous")


def answered(size):
    """One reply of so many bytes, the end of the line not counted."""
    near, far = socket.socketpair()
    with near, far:
        body = b'{"a":"' + b"x" * (size - 8) + b'"}'
        assert len(body) == size
        far.sendall(body + b"\n")
        return witness.packet(near, witness.now() + 20)


def test_the_longest_reply():
    assert len(answered(witness.REPLY - 1)["a"]) == witness.REPLY - 9
    with pytest.raises(ValueError, match="oversized_reply"):
        answered(witness.REPLY)


def test_the_longest_reply_is_long_enough():
    """1024 processors, each number as long as it can get."""
    n = 2**63
    devices = dict(cpus={str(i): n for i in range(1024)}, timers={str(i): [n, n] for i in range(1024)})
    assert 2 * len(json.dumps(devices)) > witness.REPLY > len(json.dumps(devices)) + 4096


@pytest.mark.parametrize("pause,answer", [
    (1.0, ("PASS", "continuous")), (2.0, ("FAIL", "guest_error"))])
def test_how_long_the_guest_waits_for_us(stand, tmp_path, pause, answer):
    w = stand(idle=1.5).witness(tmp_path / "idle", "caller")
    time.sleep(pause)
    assert finish(w) == answer
    # The real figure has to be longer than the longest wait of the caller.
    assert work.IDLE == 150 > witness.RECOVERY


@pytest.mark.parametrize("first", ["caller", "guest"])
def test_a_slow_caller_still_hears_a_new_word(stand, tmp_path, first):
    """The guest's first word can be over before a slow computer listens for it. Then that word shows
    nothing, and the caller asks for one that has to be made afterwards."""
    w = stand().witness(tmp_path / "slow", first)
    time.sleep(0.5)
    assert finish(w) == ("PASS", "continuous")
    asked = rows(tmp_path / "slow/caller.jsonl")
    r = judge.Round(tmp_path / "slow")
    judge.spoke(r)
    assert [m["op"] for m in asked][2:] == ["pulse"] * (first == "guest") + ["arm", "pulse", "challenge", "finish"]


# When the crash was.

def test_the_times_of_the_crash(played, recovered):
    for raw in (played / "1-panic", played / "2-panic", recovered / "1-panic", recovered / "2-panic"):
        events = {e["step"]: e for e in rows(raw / "events.jsonl")}
        panic, answers = events["panic"]["data"], rows(raw / "guest.jsonl")
        assert "offset_ms" not in panic
        assert events["dispatch"]["t_ms"] <= panic["asked_ms"]
        # The played server dies 0.3 s after it was asked to.
        assert panic["asked_ms"] + 300 <= panic["seen_ms"] <= events["panic"]["t_ms"]
        # Between the two it still answered. A time taken too late would hide that.
        assert any(panic["asked_ms"] < a["t_ms"] < panic["seen_ms"] for a in answers)
        assert panic["seen_by"] == "driver"


def shown_at_the_right_time(run):
    """The crash that is shown stands where it was seen, and the order to crash stands beside it."""
    crash, = [e for e in rows(run / "events.jsonl") if e["step"] == "panic"]
    first = rows(run / "caller.jsonl")[0]["t_ms"]
    raw, = [e["data"] for e in rows(run / "witness.jsonl") if e["step"] == "panic"]
    assert crash["t_ms"] == crash["seen_ms"] == raw["seen_ms"] - first
    assert crash["asked_ms"] == raw["asked_ms"] - first < crash["seen_ms"]
    assert crash["seen_by"] == raw["seen_by"] in ("driver", "search")
    return any(crash["asked_ms"] < a["t_ms"] - first < crash["seen_ms"] for a in rows(run / "guest.jsonl"))


def test_the_shown_crash_has_both_times(recovered, tmp_path, checker):
    record.pack(recovered / "1-panic", tmp_path / "run-times", checker)
    assert shown_at_the_right_time(tmp_path / "run-times")


def test_a_recorded_server_answered_after_the_order_to_crash(tmp_path, checker):
    """The same with the real rounds: a panic takes a moment, and until then the guest counts on."""
    answered = 0
    for raw in sorted((ROOT / "results/witness-checks").glob("*-panic")):
        run = tmp_path / ("run-" + raw.name)
        record.pack(raw, run, checker)
        answered += shown_at_the_right_time(run)
    assert answered


def test_the_picture_shows_the_crash_in_its_silence(recovered, tmp_path, checker):
    run = tmp_path / "run-seen"
    record.pack(recovered / "1-panic", run, checker)
    crash = next(e for e in rows(run / "events.jsonl") if e["step"] == "panic")["t_ms"]
    counts = [line.split(",") for line in (run / "count.csv").read_text().splitlines()[1:]]
    empty = [int(t) for t, n in counts if not n]
    # A server answers for a moment after its last line.
    assert min(empty) - 500 <= crash <= max(empty)


# Can somebody else work the proofs out again?

def test_the_same_wrong_proof_in_both_files(played, tmp_path, replay):
    raw = shutil.copytree(played / "1-live", tmp_path / "raw")
    change(raw, "guest.jsonl", lambda lines: lines[-1].update(proof="a" * 64))
    change(raw, "caller.jsonl", lambda lines: lines[-1].update(expected_proof="a" * 64))
    assert replay(raw) == ("FAIL", "chain_or_challenge")


def test_nothing_to_work_them_out_with(played, tmp_path, replay):
    raw = shutil.copytree(played / "1-live", tmp_path / "raw")
    def lose(lines):
        for row in lines:
            row["data"].pop("verifier", None)
    change(raw, "events.jsonl", lose)
    assert replay(raw) == ("INCOMPLETE", "missing_verifier")


def test_the_verifier_opens_nothing_afterwards(stand, tmp_path):
    """It is written down only after both connections are closed, and holds for one session only."""
    rig = stand()
    a = rig.witness(tmp_path / "a", "caller")
    assert finish(a) == ("PASS", "continuous")
    b = rig.witness(tmp_path / "b", "caller")
    assert finish(b) == ("PASS", "continuous")
    said = [next(e["data"]["verifier"] for e in rows(w.path / "events.jsonl") if e["step"] == "stream")
            for w in (a, b)]
    assert said[0] != said[1]
    assert not any(said[0].encode() in p.read_bytes() for p in b.path.iterdir())


# The server.

def test_a_server_with_shadow_stacks(stand):
    from run import provenance
    rig = stand()
    assert provenance(rig)["nousershstk"] is True
    rig.arguments = "console=ttyS0"
    with pytest.raises(ValueError, match="shadow stacks"):
        provenance(rig)


# The page that names every field.

def names(value, prefix=""):
    for key, inner in value.items():
        yield prefix + key
        if isinstance(inner, dict) and key not in ("source_sha256", "programs", "running", "release"):
            # One name for all processors.
            if not (inner.keys() and all(k.isdecimal() for k in inner)):
                yield from names(inner, prefix + key + ".")


def test_the_page_names_every_field(played, recovered, metal, restarted, ordered, hushed, silence, seen, service, tmp_path):
    found = {}
    half = Liar(service(), deaf("reverse"))
    w = witness.Witness.open(half.target, tmp_path / "half", timeout=1)
    assert finish(w) == ("INCOMPLETE", "missing_reply")
    half.close()
    cut, = [e["data"] for e in w.steps if e["step"] == "unfinished"]
    found["events.jsonl"] = set(names({"unfinished": cut}))
    for raw in [p for root in (played, recovered, metal, restarted, ordered, hushed) for p in root.iterdir() if p.is_dir()] + [silence, *seen.values()]:
        for name in judge.FILES:
            for row in rows(raw / name):
                if name == "events.jsonl":
                    row.update({row["step"]: row["data"]}, data=None)
                found.setdefault(name, set()).update(names(row))
        found.setdefault("rounds.jsonl", set()).update(
            *(names(row) for row in rows(raw.parent / "rounds.jsonl")))
        for p in raw.glob("*.log"):
            found.setdefault("files", set()).add(re.sub(r"-\d+\.log", "-N.log", p.name))
    page = (HERE / "README.md").read_text()
    for name, fields in found.items():
        part = re.search(rf"^## {re.escape(name)}\n(.*?)(?=^## |\Z)", page, re.M | re.S)[1]
        told = re.findall(r"`([\w.-]+)`", " ".join(re.findall(r"^\| (`.*?) \|", part, re.M)))
        assert len(told) == len(set(told))
        assert set(told) == fields, name


def test_the_page_names_every_reason():
    """Each name that a judge can give, and the check that gives it."""
    page = (HERE / "README.md").read_text()
    given = set(re.findall(r"(?:Violation|Missing)\(\"([a-z_]+)\"\)",
                           (HERE / "judge.py").read_text() + (HERE / "witness.py").read_text()))
    assert len(given) > 40
    assert not {name for name in given if f"`{name}`" not in page}
    for check in judge.CHECKS:
        assert f"`{check.__name__}`" in page
