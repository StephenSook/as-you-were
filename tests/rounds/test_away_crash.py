# SPDX-License-Identifier: Apache-2.0
"""The judge of away_crash.py against output that is made up here: a good round, and the same with one thing wrong."""
import copy
import functools
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import away_crash  # noqa: E402
from away_crash import KIB, PORT, RST, SYN, Incomplete, stream  # noqa: E402

S, DAY = 1_000_000_000, 1_700_000_000
# In seconds: the machine opens its connection, is moved, its first server crashes, and that one's worker runs again.
OPENED, MOVED, CRASH, BACK, END = 900, 930, 950, 954, 990
FIRST, OUTSIDE = bytes([10, 0, 0, 1]), bytes([10, 0, 0, 9])
HEARD = "the outside said that this was all"


@functools.cache
def digest(got):
    return hashlib.sha256(stream(0, got)).hexdigest()


def said(got, count, ended=None):
    return dict(count=count, boot="guest-1", run="a", got=got, sum=digest(got), ended=ended)


def packet(second, flags=16, ttl=63, src=FIRST, sport=4000):
    return dict(what="tcp", src=src, dst=OUTSIDE, sport=sport, dport=PORT, flags=flags, ttl=ttl, at=DAY + second)


def good(plain=False):
    """Ten KiB a second. Nothing reaches the machine from the crash until three seconds later, and then all of it at once."""
    old, far = [dict(ns=OPENED * S, local=7)], [dict(ns=OPENED * S, opened=["10.0.0.1", 4000])]
    for n in range((END - OPENED) * 10 + 1):
        second, sent = OPENED + n / 10, (n + 1) * KIB
        far.append(dict(ns=int(second * S), sent=sent))
        got = (CRASH - OPENED) * 10 * KIB if CRASH <= second < CRASH + 3 else sent
        old.append(dict(ns=int((second + 0.01) * S), answer=said(got, n + 1, HEARD if second == END else None)))
    far += [dict(ns=END * S, all=sent), dict(ns=END * S + 1, ended="closed by the machine")]

    def server(boot, monitors, second):
        return dict(boot=boot, second=second, monitors=[dict(pid=n) for n in range(monitors)])

    def stage(name, second, on, a, b, ended=None):
        n = (second - OPENED) * 10
        return dict(stage=name, look=said((n + 1) * KIB, 5000 + n, ended), get=dict(on=on, phase="running"), a=a, b=b)

    again = server("linux-2", 0, 0 if plain else 1)
    files = dict(
        meta=dict(plain=plain, address="10.0.0.1", day_ns=DAY * S, a=dict(worker="worker-2"), b=dict(worker="worker-3")),
        crash=dict(asked_ns=str(CRASH * S), panic_after_ns=str(int((CRASH + 0.2) * S)), panic="sysrq triggered crash"),
        steps=[dict(what="moved away", there=MOVED * S), dict(what="its worker runs again", ns=BACK * S)],
        stages=[stage("opened", 920, "worker-2", server("linux-1", 1, 0), server("other", 0, 0)),
                stage("away", 940, "worker-3", server("linux-1", 0, 0), server("other", 1, 0)),
                stage("back", 985, "worker-3", again, server("other", 1, 0)),
                stage("end", END, "worker-3", again, server("other", 1, 0), HEARD)],
        old=old, far=far)
    got = [packet(OPENED, SYN), *(packet(s) for s in range(OPENED + 1, CRASH)), *(packet(s) for s in range(CRASH + 3, END))]
    return files, got


def reset():
    """virtax alone, as issue 2172 has it for a restart: the server that left comes back and resets what it does not know."""
    files, got = good(plain=True)
    has = (CRASH - OPENED) * 10 * KIB
    files["far"] = [row for row in files["far"] if row["ns"] < (CRASH + 20) * S] + [
        dict(ns=(CRASH + 20) * S, ended="ConnectionResetError: [Errno 104] Connection reset by peer")]
    for row in files["old"][1:] + files["stages"][2:]:
        answer = row.get("answer") or row["look"]
        if answer["got"] > has:
            answer.update(said(has, answer["count"]))
    return files, [p for p in got if p["at"] < DAY + CRASH] + [packet(CRASH + 20, RST | 16, 64)]


def names(files, got):
    return {name for name, _ in away_crash.judge(files, got)[0]}


def test_the_stream_is_the_same_from_wherever_it_is_cut():
    whole = stream(0, 5000)
    assert whole[:32] == b"000000000000000\n000000000000001\n" and len(whole) == 5000
    assert all(stream(a, b) == whole[a:b] for a, b in ((0, 1), (15, 17), (16, 32), (1000, 4999), (7, 7)))


@pytest.mark.parametrize("plain", (False, True))
def test_a_connection_that_went_on_passes_with_either_build(plain):
    faults, notes, numbers = away_crash.judge(*good(plain))
    assert faults == [] and "has all" in notes[0]
    assert numbers == dict(sent=901 * KIB, missing=0, back_s=3.8, silent_s=3.1, caller_silent_s=0.1)


def test_a_reset_is_told_with_its_time_and_what_is_missing():
    faults, _, numbers = away_crash.judge(*reset())
    why = dict(faults)
    assert set(why) == {"connection_ended", "reset", "bytes_missing"}
    assert "ConnectionResetError" in why["connection_ended"]
    assert "19.80 s after the panic" in why["reset"] and "of that server itself (TTL 64)" in why["reset"]
    assert "still waits for more" in why["bytes_missing"]
    assert numbers["reset_s"] == 19.8 and numbers["missing"] == numbers["sent"] - 500 * KIB > 0
    assert "silent_s" not in numbers  # It did not go on, so there is no such time.


def test_a_reset_of_the_machine_itself_is_not_called_the_servers():
    files, got = reset()
    got[-1]["ttl"] = 63
    assert "of the machine (TTL 63)" in dict(away_crash.judge(files, got)[0])["reset"]


def test_a_reset_from_before_the_crash_or_of_another_connection_is_not_this_one():
    files, got = good()
    assert names(files, got + [packet(CRASH - 1, RST), packet(CRASH + 5, RST, 64, sport=4001)]) == set()
    assert names(files, got + [packet(CRASH + 5, RST, 64)]) == {"reset"}


def test_the_silence_is_the_one_of_the_crash_and_only_of_a_connection_that_went_on():
    files, got = good()
    files["old"] = [row for row in files["old"] if not MOVED < row["ns"] / S < MOVED + 5]
    assert away_crash.judge(files, got)[2]["silent_s"] == 3.1
    assert "silent_s" not in away_crash.judge(files, got + [packet(CRASH + 30, RST, 64)])[2]


def last(files, **more):
    """What the machine said last, in all the places where it said it."""
    files["stages"][-1]["look"].update(more)


def test_each_byte_has_to_come_and_be_the_right_one():
    files, got = good()
    last(files, **said(900 * KIB, 9999))
    faults, _, numbers = away_crash.judge(files, got)
    assert [name for name, _ in faults] == ["bytes_missing"] and numbers["missing"] == KIB
    files, got = good()
    last(files, sum=hashlib.sha256(b"x" + stream(1, 901 * KIB)).hexdigest())
    assert names(files, got) == {"wrong_bytes"}
    files, got = good()
    last(files, ended=None)
    assert names(files, got) == {"connection_ended"}


def test_an_end_that_the_outside_did_not_have_is_a_fault():
    for change in (lambda far: far.pop(), lambda far: far[-1].update(ended="TimeoutError: timed out")):
        files, got = good()
        change(files["far"])
        assert names(files, got) == {"connection_ended"}


def broken(what):
    files, got = good(plain=what == "plain, yet a second Linux")
    end, away = files["stages"][-1], files["stages"][1]
    if what == "another start of the machine":
        files["old"][700]["answer"]["boot"] = "guest-2"
    elif what == "another start of its program":
        files["old"][700]["answer"]["run"] = "b"
    elif what == "home again":
        end["get"]["on"] = "worker-2"
    elif what == "stopped":
        end["get"]["phase"] = "stopped"
    elif what == "two of it":
        end["a"]["monitors"] = [dict(pid=1)]
    elif what == "the same Linux":
        end["a"]["boot"] = away["a"]["boot"]
    elif what == "no second Linux":
        end["a"]["second"] = 0
    elif what == "plain, yet a second Linux":
        end["a"]["second"] = 1
    elif what == "the other server died too":
        end["b"]["boot"] = "linux-9"
    return names(files, got)


@pytest.mark.parametrize("what, name", (
    ("another start of the machine", "started_anew"), ("another start of its program", "started_anew"), ("home again", "wrong_place"),
    ("stopped", "wrong_place"), ("two of it", "wrong_place"), ("the same Linux", "wrong_linux"), ("no second Linux", "wrong_linux"),
    ("plain, yet a second Linux", "wrong_linux"), ("the other server died too", "wrong_linux")))
def test_one_thing_wrong_is_one_fault(what, name):
    assert broken(what) == {name}


def test_a_round_that_stopped_after_the_crash_counts():
    files, got = good()
    files["stopped"], files["stages"] = "another Linux on the first server: not within 400 s\n", files["stages"][:2]
    files["far"].pop()
    assert {"stopped", "connection_ended"} <= names(files, got)


def without(what):
    files, got = good()
    opened, away = files["stages"][:2]
    if what == "no crash":
        del files["crash"]["panic"]
    elif what == "silent before":
        files["old"] = [row for row in files["old"] if not CRASH - 2 < row["ns"] / S <= CRASH]
    elif what == "two connections":
        files["far"].insert(1, dict(ns=1, opened=["10.0.0.1", 4001]))
    elif what == "opened elsewhere":
        got[0]["src"] = bytes([10, 0, 0, 2])
    elif what == "no beginning":
        del got[0]
    elif what == "not moved":
        away["get"]["on"] = "worker-2"
    elif what == "still there":
        away["a"]["monitors"] = [dict(pid=1)]
    elif what == "ended before":
        away["look"]["ended"] = "ConnectionResetError"
    elif what == "nothing came after the move":
        away["look"]["got"] = opened["look"]["got"]
    elif what == "by another way after the move":
        got = [p for p in got if not MOVED < p["at"] - DAY < CRASH]
    return files, got


@pytest.mark.parametrize("what", ("no crash", "silent before", "two connections", "opened elsewhere", "no beginning", "not moved", "still there",
                                  "ended before", "nothing came after the move", "by another way after the move"))
def test_without_such_a_connection_at_the_crash_it_shows_nothing(what):
    with pytest.raises(Incomplete):
        away_crash.judge(*without(what))


def written(root, files, **more):
    """The files of a round as `run` leaves them, with their sums. The packets are asked for apart: see `folder`."""
    texts = {f"{name}.json": json.dumps(files[name]) for name in ("meta", "crash")}
    texts |= {f"{name}.jsonl": "".join(json.dumps(row) + "\n" for row in files[name]) for name in ("steps", "stages", "old", "far")}
    for name, text in (texts | {"faults.txt": "\n", "capture.pcap": "", "key-scan.json": '{"key_scan": "checked"}'} | more).items():
        (root / name).write_text(text)
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(root.iterdir()))
    (root / "SHA256SUMS").write_text(sums)
    return root


def folder(tmp_path, monkeypatch, files, got, **more):
    monkeypatch.setattr(away_crash, "packets", lambda path: got if path.name == "capture.pcap" else 1 / 0)
    return written(tmp_path, files, **more)


@pytest.mark.parametrize("which, more, code", (
    (good, {}, 0), (reset, {}, 1), (good, {"broke_off.txt": "why"}, 2), (good, {"faults.txt": "KVM: entry failed"}, 3),
    (good, {"meta.json": "{}"}, 2)))
def test_the_code_of_a_folder(tmp_path, monkeypatch, which, more, code):
    root = folder(tmp_path, monkeypatch, *copy.deepcopy(which()), **more)
    said = away_crash.look(root)
    assert said[0] == code and said[2].startswith(("PASS", "FAIL", "INCOMPLETE", "INVALID")[code])
    if code < 2:
        (root / "faults.txt").write_text("\n\n")  # It says the same, and is not the file that the round wrote.
        assert away_crash.look(root)[0] == 2
