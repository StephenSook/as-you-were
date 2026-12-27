# SPDX-License-Identifier: Apache-2.0
"""How move_crash.py finds the step in which a crash came, and how it tells one copy of a machine from two."""
import contextlib
import hashlib
import itertools
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import tarfile
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import away  # noqa: E402
import away_crash  # noqa: E402
import elsewhere  # noqa: E402
import move_crash  # noqa: E402
import move_crash_aim as aim  # noqa: E402

SLOT = 8192
RECORDED = Path(__file__).resolve().parents[2] / "results/move-crash"
HELD = Path(__file__).resolve().parents[2] / "results/move-held"


def order(phase, prepared=b"\x08\x01" * 700):
    """An `Order` as protobuf has it: field 1 the machine, field 2 the phase, which is left out when it is 0, field 6 a number."""
    size = len(prepared)
    return (b"\x0a" + bytes([size & 127 | 128, size >> 7]) + prepared + (bytes([0x10, phase]) if phase else b"") + b"\x30\x95\x06"
            + b"\x42\x02hi")


def kept(*slots):
    """The file of a record: a page, and two slots with these numbers and bodies (virtax/worker/vmm/src/keep/record.rs)."""
    data = bytearray(aim.PAGE + 2 * SLOT)
    for at, (number, body) in zip((aim.PAGE, aim.PAGE + SLOT), slots):
        data[at:at + 16] = number.to_bytes(8, "little") + len(body).to_bytes(8, "little")
        data[at + aim.BODY:at + aim.BODY + len(body)] = body
    return bytes(data)


@pytest.mark.parametrize("phase", range(4))
def test_the_phase_is_read_from_the_newest_record(phase):
    data = kept((6, order(phase)), (5, order((phase + 1) % 4)))
    assert aim.newest(data) == (6, aim.PAGE)
    assert aim.phase(data, aim.PAGE) == aim.PHASES[phase]


def test_a_record_that_is_being_written_does_not_count():
    data = kept((0, order(3)), (5, order(1)))
    assert aim.newest(data) == (5, aim.PAGE + SLOT)
    assert aim.phase(data, aim.PAGE + SLOT) == "RUNNING"


def journal(*objects):
    """A file as journald writes it: a header of 272 bytes with the place of the last object at 136, then the objects."""
    data, last = bytearray(272), 0
    for body in objects:
        data += bytes(-len(data) % 8)
        last = len(data)
        data += b"\1" + bytes(7) + (64 + len(body)).to_bytes(8, "little") + bytes(48) + body
    data[136:144] = last.to_bytes(8, "little")
    return bytes(data)


def test_a_round_is_heard_from_the_file_of_the_journal():
    def line(machine, number):
        return (f"MESSAGE=\x1b[2m2026-12-26T22:00:00Z\x1b[0m INFO a round of the move begins \x1b[3mid\x1b[0m\x1b[2m=\x1b[0m{machine} "
                f"\x1b[3mround\x1b[0m\x1b[2m=\x1b[0m{number} units=3").encode()
    before = [b"MESSAGE=something else", b"an entry"]
    _, end = aim.written(journal(*before), 0)
    now = [*before, line("mch_1", 0), b"an entry", line("mch_2", 7), b"an entry"]
    text, then = aim.written(journal(*now), end)
    assert aim.begun("mch_1", text) == [0] and aim.begun("mch_2", text) == [7]
    text, then = aim.written(journal(*now, line("mch_1", 1)), then)
    assert aim.begun("mch_1", text) == []  # The last object can be half written.
    text, then = aim.written(journal(*now, line("mch_1", 1), b"an entry"), then)
    assert aim.begun("mch_1", text) == [1]
    assert aim.written(journal(*now, line("mch_1", 1), b"an entry"), then) == (b"", then)


def test_the_words_of_a_round_are_those_of_the_worker():
    said = (Path(__file__).resolve().parents[2] / "virtax/worker/bin/src/work.rs").read_text()
    assert said.count('"a round of the move begins"') == 1 and re.search(r'%id, %to, round, [^;]*"a round of the move begins"', said)


def test_the_phases_are_those_of_the_monitor():
    said = (Path(__file__).resolve().parents[2] / "virtax/worker/vmm/proto/virtax/vmm/kept.proto").read_text()
    enum = said[said.index("enum Phase {"):]
    enum = enum[:enum.index("}")]
    names = [line.split("=") for line in enum.splitlines() if "=" in line]
    assert [(name.strip(), int(number.strip(" ;"))) for name, number in names] == [(name, at) for at, name in enumerate(aim.PHASES)]


META = dict(a=dict(worker="worker-1", boot="one"), b=dict(worker="worker-2", boot="other"))


def rows(*said):
    return [dict(server=server, up_ns=int(ms * 1e6), **more) for server, ms, more in said]


@pytest.mark.parametrize("step, on, said", [
    ("copying", "worker-1", [("a", 1, dict(saw="RUNNING")), ("a", 2, dict(saw="round 0"))]),
    ("rounds", "worker-1", [("a", 1, dict(saw="RUNNING")), ("a", 2, dict(saw="round 0")), ("b", 2, dict(saw="STARTING")), ("a", 3, dict(saw="round 1"))]),
    ("paused", "worker-1", [("a", 1, dict(saw="RUNNING")), ("a", 2, dict(saw="round 0")), ("a", 3, dict(saw="PAUSED"))]),
    ("taken", "worker-1", [("a", 1, dict(saw="PAUSED")), ("a", 2, dict(saw="HANDED_OUT"))]),
    ("taken", "worker-1", [("a", 2, dict(saw="HANDED_OUT")), ("b", 2, dict(saw="STARTING"))]),
    ("agreed", "worker-2", [("a", 1, dict(saw="PAUSED")), ("a", 2, dict(saw="HANDED_OUT")), ("b", 2, dict(saw="STARTING"))]),
    ("ran", "worker-2", [("a", 1, dict(saw="HANDED_OUT")), ("b", 2, dict(saw="STARTING")), ("b", 3, dict(saw="RUNNING"))])])
def test_the_step_is_what_the_files_show_and_not_what_was_wanted(step, on, said):
    last = said[-1][1]
    fires = [("a", last + 1, dict(panics="as wanted")), ("b", last + 1, dict(panics="the other one does"))]
    assert move_crash.met(META, rows(*said, *fires), dict(on=on)) == (step, 1.0)


def test_some_ms_after_the_state_was_taken_the_disk_is_let_go():
    said = rows(("a", 1, dict(saw="HANDED_OUT")), ("a", 4.5, dict(panics="as wanted")))
    assert move_crash.met(META, said, dict(on="worker-1")) == ("let_go", 3.5)


def test_a_machine_that_ran_there_for_longer_had_its_disk():
    said = rows(("a", 1, dict(saw="HANDED_OUT")), ("b", 2, dict(saw="RUNNING")), ("b", 302, dict(panics="as wanted")))
    assert move_crash.met(META, said, dict(on="worker-2")) == ("resumed", 300.0)


def test_without_a_crash_there_is_no_step():
    with pytest.raises(move_crash.Incomplete):
        move_crash.met(META, rows(("a", 1, dict(saw="RUNNING"))), dict(on="worker-1"))


def watched(boot, begin, used, guest=None, pid=7):
    """A server's rows, twice a second, with the processor time that the monitor of the machine had used at each. `guest` is how much of
    it was the machine's own, with KVM's folder and count of it. The rows of the first rounds have neither."""
    more = itertools.repeat({}) if guest is None else (dict(guest=one, exits=round(one * 1000), kvm=f"{pid}-9") for one in guest)
    return [dict(ns=int((begin + at / 2) * 1e9), boot=boot, monitors=[] if one is None else [dict(pid=pid, used=one, **has)])
            for (at, one), has in zip(enumerate(used), more)]


def test_two_that_work_at_once_are_seen():
    a, b = watched("a", 10, [1, 1.1, 1.2, 1.3, 1.4, 1.5]), watched("b", 10.2, [3, 3.1, 3.2, 3.3, 3.4, 3.5])
    assert move_crash.both(move_crash.works(a, 0), move_crash.works(b, 0)) == pytest.approx(2.3)


def test_one_that_is_held_still_is_no_second_copy():
    a, b = watched("a", 10, [1, 1, 1, 1, 1, 1]), watched("b", 10.2, [3, 3.1, 3.2, 3.3, 3.4, 3.5])
    assert move_crash.both(move_crash.works(a, 0), move_crash.works(b, 0)) == 0


def test_one_after_the_other_are_not_two():
    a, b = watched("a", 10, [1, 1.1, 1.2, None, None, None]), watched("b", 10.2, [None, None, None, 0.1, 0.2, 0.3])
    assert move_crash.both(move_crash.works(a, 0), move_crash.works(b, 0)) == 0


def test_what_a_monitor_does_for_itself_is_no_second_copy():
    a, b = watched("a", 10, [1, 1.1, 1.2, 1.3, 1.4, 1.5], [0] * 6), watched("b", 10.2, [3, 3.1, 3.2, 3.3, 3.4, 3.5], [2, 2.1, 2.2, 2.3, 2.4, 2.5])
    assert move_crash.both(move_crash.works(a, 0), move_crash.works(b, 0)) == 0


def test_the_time_of_a_word_of_the_servers_is_taken_when_it_comes(monkeypatch, tmp_path):
    """It was taken when the word before it had come, and the crash seemed up to 0.2 s earlier than it was."""
    monkeypatch.setattr(move_crash, "DOOR", 0)
    monkeypatch.setattr(move_crash, "now", time.monotonic_ns)
    heard = move_crash.Heard(tmp_path / "aim.jsonl")
    heard.start()
    at = heard.door.getsockname()[1]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
        for n in range(2):
            time.sleep(0.2)
            told = time.monotonic_ns()
            out.sendto(json.dumps(dict(server="a", n=n)).encode(), ("127.0.0.1", at))
            for _ in range(100):
                if heard.has("a", n=n):
                    break
                time.sleep(0.01)
            assert heard.rows[n]["ns"] >= told


def test_the_words_of_the_second_linux_are_found():
    console = "[    1.3] raise-first: 1568 ms machine mch_1 goes on\r\n[ 2.0] raise-first: machine mch_2 does NOT go on: the machine's state was handed out\r\n"
    assert move_crash.second("mch_1", console) == ["goes on"]
    assert move_crash.second("mch_2", console) == ["does NOT go on: the machine's state was handed out"]
    assert move_crash.second("mch_3", console) == []
    console = "raise-next: 9 ms machine mch_1 runs, and waits for its disks: boot\nraise-next: 12 ms machine mch_1 goes on\nmachine mch_1 is torn\n" * 2
    assert move_crash.second("mch_1", console) == ["runs, and waits for its disks: boot", "goes on"]


def test_the_words_are_those_that_the_second_linux_says():
    said = (Path(__file__).resolve().parents[2] / "raise/next/src/main.rs").read_text()
    assert all(f"machine {{machine}} {words}" in said for words in ("goes on", "does NOT go on: "))


def files(*new, second="does NOT go on: the machine's state was handed out"):
    """What a round leaves whose crash came while the state was given away. The machine answered before it, and `new` after it."""
    def one(boot, count, line):
        return dict(boot=boot, run=boot, count=count, line=line, mark="m")
    meta = dict(META, machine="mch_1", step="taken", alone=False)
    look = dict(one("one", 5, 1), look=dict(still=move_crash.STILL, still_bad=0, busy=move_crash.BUSY, busy_bad=0))
    s = 10 ** 9
    return dict(meta=meta, aim=[dict(row, ns=100 * s) for row in rows(("a", 1, dict(saw="HANDED_OUT")), ("a", 2, dict(panics="as wanted")))],
                old=[dict(ns=99 * s + s // 2, asked=99 * s, answer=one("one", 6, 1)), dict(ns=199 * s, asked=199 * s, answer=one("one", 98, 9))], new=[dict(ns=at * s, answer=one(*said)) for at, *said in new],
                stages=[dict(stage="before", ns=90 * s, look=look),
                        dict(stage="after", ns=200 * s, look=dict(look, **one(*new[-1][1:])) | dict(count=99), get=dict(on="worker-1", phase="running"), a={}, b={})],
                crash=dict(panic_seen_ns=dict(a=100 * s)), record=[dict(asked=101 * s, said=dict(on="worker-1"))], moves=[],
                # As in the first rounds, whose looks had no counts.
                **{"watch-a": watched("one", 97, WORK)},
                **{"console-a": f"raise-next: machine mch_1 {second}\n"})


def test_a_machine_that_is_started_from_its_disk_did_not_go_on():
    faults, _, numbers = move_crash.judge(files((120, "two", 1, 7)))
    assert [name for name, _ in faults] == ["goes_on_nowhere"] and "20.0 s after the crash" in faults[0][1]
    assert numbers["step"] == "taken"


@pytest.mark.parametrize("words", ["goes on", "runs, and waits for its disks: boot", "does NOT go on: it ran again, and was ended: it is on its way"])
def test_one_that_is_let_run_where_its_state_was_given_away_is_a_second_copy(words):
    faults, _, _ = move_crash.judge(files((101, "one", 7, 1), second=words))
    assert "two_copies" in [name for name, _ in faults]


def still(*new):
    """A round after which the machine stood still first, and then answered on the one connection to the end."""
    has = files(*new, second="is back, and stands still as it did")
    last = has["old"][-1]
    has["old"].append(dict(last, ns=201 * 10 ** 9, asked=201 * 10 ** 9, answer=dict(last["answer"], count=100)))
    return has


def record(*said):
    """What the cluster said of the machine, asked each second: when it was first so, when it was asked before that, and when it had answered."""
    return [dict(asked=at * 10 ** 9, before=(at - 1) * 10 ** 9, ns=at * 10 ** 9 + 2 * 10 ** 8, said=more) for at, more in said]


MOVES, STAYS, MOVED = dict(on="worker-1", moving="worker-2"), dict(on="worker-1"), dict(on="worker-2")


def test_one_that_stands_still_until_the_cluster_says_that_it_stays_goes_on():
    has = dict(still((110, "one", 7, 1)), record=record((99, MOVES), (101, dict(error="no leader")), (104, MOVES), (109, STAYS)))
    faults, notes, numbers = move_crash.judge(has)
    assert faults == [] and numbers["step"] == "taken" and "its second Linux says: is back, and stands still as it did" in " ".join(notes)


@pytest.mark.parametrize("came, wrong", [(107, True), (108, False), (110, False)])
def test_one_that_answers_while_the_cluster_has_it_on_its_way_was_let_run_too_early(came, wrong):
    has = dict(still((came, "one", 7, 1)), record=record((99, MOVES), (104, MOVES), (109, STAYS)))
    assert [name for name, _ in move_crash.judge(has)[0]] == ["ran_before_the_word"] * wrong


@pytest.mark.parametrize("came, wrong", [(107, True), (110, False)])
def test_a_later_move_of_it_is_not_the_one_that_the_crash_cut_short(came, wrong):
    later = (170, MOVES), (171, MOVED)
    has = dict(still((came, "one", 7, 1)), record=record((99, MOVES), (104, MOVES), (109, STAYS), *later))
    assert [name for name, _ in move_crash.judge(has)[0]] == ["ran_before_the_word"] * wrong


@pytest.mark.parametrize("said, what, when", [
    (((97, STAYS), (98, MOVES), (104, MOVES), (109, STAYS), (170, MOVES), (171, MOVED)), "called the move off", [8.0, 9.2]),
    (((97, STAYS), (98, MOVES), (101, dict(error="no leader")), (109, STAYS)), "called the move off", [0.0, 9.2]),
    (((97, STAYS), (98, MOVES), (100, MOVED), (109, STAYS)), "agreed to the move", [-1.0, 0.2]),
    (((97, STAYS), (98, MOVES)), None, None)])
def test_how_the_cluster_decided_and_when_is_read_from_what_it_said(said, what, when):
    has = dict(still((110, "one", 7, 1)), record=record(*said))
    _, notes, numbers = move_crash.judge(has)
    assert (numbers.get("decided"), numbers.get("decided_s")) == (what, when)
    assert any(f"the cluster {what}" in note for note in notes) == bool(what)


def event(at, time, what, **more):
    """As `vx cluster events --json` says it."""
    return dict(at=at, time=f"1970-01-01T00:{time}Z", what=what, machine="mch_1", **more)


MOVE = {"what": "machine-moved", "from": "worker-1", "to": "worker-2"}
EVENTS = [event(7, "16:36", "machine-created"), event(9, "18:25.500000001", "machine-called-off", doing="move", why="cut short"),
          event(12, "18:40.25", **MOVE)]


@pytest.mark.parametrize("events, first, said", [
    (EVENTS, ("called the move off", 9, 8.5), "called the move off at place 9 of its history, 8.50 s after the crash, and agreed to the move at place 12"),
    ([event(8, "18:16.9", **MOVE)], ("agreed to the move", 8, -0.1), "agreed to the move at place 8 of its history, 0.10 s before the crash"),
    ([event(9, "18:25.5", "machine-called-off", doing="hibernation")], (None, None, None), "has no word of a move")])
def test_the_order_and_the_time_of_the_decision_are_those_of_the_clusters_own_history(events, first, said):
    # The clock of the round is 1000 s late, and the one of the server that was asked is 3 s behind that.
    has, s = still((110, "one", 7, 1)), 10 ** 9
    has["events"] = dict(clock=dict(server="60", asked=150 * s, answered=150 * s, unix_ns=1147 * s), events=events)
    _, notes, numbers = move_crash.judge(has)
    assert tuple(numbers.get(name) for name in ("history", "history_at", "history_s")) == first
    assert any("the cluster's own history " in note and said in note for note in notes)


def test_a_history_whose_clock_was_read_on_another_server_gives_the_order_and_no_time():
    has, s = still((110, "one", 7, 1)), 10 ** 9
    has["events"] = dict(clock=dict(asked=150 * s, answered=150 * s, unix_ns=1147 * s), events=EVENTS)
    _, notes, numbers = move_crash.judge(has)
    assert (numbers["history"], numbers["history_at"], numbers.get("history_s")) == ("called the move off", 9, None)
    assert any("it called the move off at place 9 of its history, and agreed to the move at place 12, and it is not known when" in note for note in notes)


@pytest.mark.parametrize("behind, fits", [(3, True), (4, False)])
def test_a_time_of_the_history_that_the_answers_contradict_is_pointed_out(behind, fits):
    has, s = still((110, "one", 7, 1)), 10 ** 9
    has["record"] = record((97, STAYS), (98, MOVES), (107, MOVES), (109, STAYS))
    has["events"] = dict(clock=dict(server="60", asked=150 * s, answered=150 * s, unix_ns=(1150 - behind) * s), events=EVENTS[:2])
    _, notes, _ = move_crash.judge(has)
    assert any("do not fit" in note for note in notes) != fits


@pytest.mark.skipif(not hasattr(time, "clock_gettime_ns"), reason="Linux has this clock")
def test_the_clock_of_a_server_is_read_in_one_connection(monkeypatch):
    monkeypatch.setattr(move_crash, "reach", lambda server, command: ["bash", "-c", command])
    clock = move_crash.clock("60")
    assert clock["server"] == "60" and clock["asked"] < clock["answered"] and abs(clock["unix_ns"] - time.time_ns()) < 5 * 10 ** 9


WORK = [n / 10 for n in range(1, 7)]
CALLED_OFF, AGREED = ((106, MOVES), (109, STAYS)), ((100, MOVED),)


def counted(*said, a=0, b=0, then=0, came=110, second="is back, and stands still as it did"):
    """A round whose servers tell what the machine itself ran, up to its last stage at 200 s. The monitor on server a has work of its own
    from 105 s on, when that server is looked at again after its crash, and the one on server b all the time. The machine had run for
    `a` seconds in the one from there on, for `then` more in each half second after 110 s, and for `b` seconds in the other."""
    has = dict(still((came, "one", 7, 1)), record=record((97, STAYS), (98, MOVES), *said))
    has["console-a"] = f"raise-next: machine mch_1 {second}\n"
    own = [n / 10 for n in range(1, 206)]
    has["watch-a"] = watched("one", 97, WORK, WORK) + watched("two", 105, own[:191], [a + max(0, n - 10) * then for n in range(191)])
    has["watch-b"] = watched("other", 99, own[:203], [b] * 203)
    return has


def without(rows, begin, end, **more):
    """The looks as they are, but the machine's monitor is not there from `begin` to `end`."""
    return [dict(row, monitors=[], **more) if begin * 10 ** 9 <= row["ns"] < end * 10 ** 9 else row for row in rows]


NOT_CHOSEN = "which the cluster did not choose, had run for 0.00 s, and KVM counted"


@pytest.mark.parametrize("has, wrong, note", [
    (counted(*AGREED, b=9), [], f"on server a, {NOT_CHOSEN} 0 exits of it"),
    (counted(*AGREED, a=0.001, b=9), ["two_copies"], f"on server a, {NOT_CHOSEN} 1 exits of it"),
    (counted(*CALLED_OFF, then=0.1), [], f"on server b, {NOT_CHOSEN} 0 exits of it"),
    (counted(*CALLED_OFF, then=0.1, b=0.001), ["two_copies"], f"on server b, {NOT_CHOSEN} 1 exits of it"),
    (counted(*CALLED_OFF, then=0.1), [], "on server a, while the cluster still had it on its way, had run for 0.00 s"),
    (counted(*CALLED_OFF, a=0.001), ["ran_before_the_word"], "on server a, while the cluster still had it on its way, had run for 0.00 s, and KVM counted 1 exits of it")])
def test_a_copy_that_ran_where_the_cluster_did_not_want_it_is_seen_however_short_it_was(has, wrong, note):
    faults, notes, _ = move_crash.judge(has)
    assert [name for name, _ in faults] == wrong
    assert any(note in one for one in (*notes, *(why for _, why in faults)))


def test_what_a_monitor_had_counted_last_before_it_ended_is_looked_at_too():
    has = counted(*AGREED)
    has["watch-a"] = without(has["watch-a"], 108, 300)
    has["watch-a"][12].update(gone=[dict(pid=7, up=1, guest=0.0, exits=3, kvm="7-9")])
    assert [name for name, _ in move_crash.judge(has)[0]] == ["two_copies"]


@pytest.mark.parametrize("ran, wrong", [(0, []), (0.07, ["two_copies"])])
def test_a_copy_that_had_no_machine_at_any_look_is_not_said_to_have_a_count(ran, wrong):
    """In the control of 26 December the old copy had run and lost its disk before one could log in to its server. The monitor was still
    there, without a machine, and it was said that KVM had counted 0 exits."""
    has = counted(*AGREED, a=ran, b=9)
    for row in has["watch-a"][6:]:
        row["monitors"][0].update(exits=0, kvm=None)
    if not wrong:
        with pytest.raises(move_crash.Incomplete, match="had no machine at any look at server a"):
            move_crash.judge(has)
        for row in has["watch-a"][9:]:  # It had not made it yet at the first looks.
            row["monitors"][0].update(kvm="7-9")
        assert move_crash.judge(has)[0] == []
        return
    faults, _, _ = move_crash.judge(has)
    assert [name for name, _ in faults] == wrong and "had run for 0.07 s, and KVM's count of it is not known" in faults[0][1]


def test_the_count_of_one_monitor_is_told_beside_another_that_had_no_machine():
    has = counted(*AGREED, b=9)
    for row in has["watch-a"][6:]:
        row["monitors"][0].update(exits=40)
        row["monitors"].append(dict(pid=8, used=0, guest=0, exits=0, kvm=None))
    faults, _, _ = move_crash.judge(has)
    assert [name for name, _ in faults] == ["two_copies"]
    assert "KVM counted 40 exits of it, and another monitor of it had no machine at any look" in faults[0][1]


def test_a_copy_whose_last_counts_nothing_told_is_not_said_to_have_stood_still():
    has = counted(*AGREED)
    has["watch-a"] = without(has["watch-a"], 108, 300)
    with pytest.raises(move_crash.Incomplete, match="at its end on server a"):
        move_crash.judge(has)


def test_a_machine_that_was_not_given_away_may_run_until_virtax_moves_it():
    def moved(then, ends=300):
        has = counted((120, MOVED), a=3, second="goes on")
        has["aim"][:1] = [dict(has["aim"][0], saw=saw) for saw in ("RUNNING", "round 1")]
        for n, row in enumerate(has["watch-a"][6:]):  # From 105 s on, twice a second.
            row["monitors"][0]["exits"] += min(n, then)
        last = next((row for row in has["watch-a"] if row["ns"] >= ends * 10 ** 9), None)
        if last:  # Its monitor ends there, and that look tells what it had counted at its end.
            last["gone"] = [dict(last["monitors"][0], up=1)]
            has["watch-a"] = without(has["watch-a"], ends, 300)
        return [name for name, _ in move_crash.judge(has)[0]]
    assert moved(30) == [] and moved(40) == ["two_copies"]
    assert [moved(30, 120 + n / 2) for n in range(-1, 3)] == [[]] * 4


@pytest.mark.parametrize("a, b, ends, wrong", [(113, 300, 300, []), (105, 300, 300, ["two_copies"]), (113, 115, 300, ["two_copies"]), (113, 101, 110, ["two_copies"])])
def test_a_machine_that_the_cluster_brought_back_may_run_there_from_then_on(a, b, ends, wrong):
    """The other server could not run it, and virtax asked for it back at the first one. Had it run there, what goes on is an old copy."""
    has, s = counted((99.5, MOVED), (112, STAYS)), 10 ** 9
    for server, begins, last in ("a", a, 300), ("b", b, ends):
        for row in has[f"watch-{server}"]:
            for one in row["monitors"] if row["ns"] > 100 * s else ():
                one["exits"] = max(0, min(row["ns"], last * s) - begins * s) // 10 ** 6
    assert list({name for name, _ in move_crash.judge(has)[0]}) == wrong


@pytest.mark.parametrize("kept, words, wrong", [
    ("STARTING", "does NOT go on: the machine was still being started", False), ("RUNNING", "does NOT go on: its memory is not whole", True),
    ("STARTING", "goes on", True), ("STARTING", "does NOT go on: it ran again, and was ended: it is on its way", True)])
def test_what_ran_on_the_other_server_is_not_brought_back_from_there(kept, words, wrong):
    """Both servers crash. Whether it ran on the other one in between, only that one's own words tell."""
    has, s = counted((99.5, MOVED), (112, STAYS)), 10 ** 9
    has["aim"].insert(1, dict(has["aim"][0], server="b", saw=kept))
    has["crash"]["panic_seen_ns"]["b"] = 100 * s
    has["console-b"] = f"raise-next: machine mch_1 {words}\n"
    has["watch-b"] = [row for row in has["watch-b"] if row["ns"] < 100 * s] + [
        dict(row, boot="its second", monitors=[]) for row in has["watch-b"] if row["ns"] > 104 * s]
    for row in has["watch-a"]:
        row["monitors"][0]["exits"] = max(0, row["ns"] - 113 * s) // 10 ** 6 if row["ns"] > 100 * s else row["monitors"][0]["exits"]
    assert [name for name, _ in move_crash.judge(has)[0]] == ["two_copies"] * wrong


@pytest.mark.parametrize("a, b, wrong", [(119.6, 119.8, []), (300, 119.8, ["two_copies"]), (119.6, 115, ["two_copies"])])
def test_a_machine_that_stayed_may_be_moved_by_virtax_later(a, b, wrong):
    has, s = counted((108, MOVES), (109, STAYS), (117, MOVES), (120, MOVED)), 10 ** 9
    for row in has["watch-a"]:
        if row["ns"] > 100 * s:
            row["monitors"][0]["exits"] = max(0, min(row["ns"], 119.6 * s if a < 300 else 300 * s) - 111 * s) // 10 ** 6
        if row["ns"] > a * s:
            row["gone"] = [dict(row["monitors"][0], up=1)] if row["ns"] <= (a + 0.5) * s else []
            row["monitors"] = []
    for row in has["watch-b"]:
        for one in row["monitors"] if row["ns"] > 100 * s else ():
            one["exits"] = max(0, row["ns"] - b * s) // 10 ** 6
    assert list({name for name, _ in move_crash.judge(has)[0]}) == wrong


def test_a_copy_that_was_looked_at_late_after_the_word_is_not_said_to_have_stopped_then():
    """It had run rightly until the word. What it did from there to the next look is in the count from which it is judged."""
    has = counted((120, MOVED), a=3, second="goes on")
    has["aim"][:1] = [dict(has["aim"][0], saw=saw) for saw in ("RUNNING", "round 1")]
    assert move_crash.judge(has)[0] == []
    has["watch-a"] = [row for row in has["watch-a"] if not 120 * 10 ** 9 <= row["ns"] < 122 * 10 ** 9]
    with pytest.raises(move_crash.Incomplete, match="server a was not looked at in the 1.8 s after the cluster's word"):
        move_crash.judge(has)


def test_a_word_of_the_cluster_that_came_after_the_round_leaves_it_open():
    has = counted((150, MOVED))
    has["stages"][-1]["ns"] = 140 * 10 ** 9
    with pytest.raises(move_crash.Incomplete, match="only when the round was over"):
        move_crash.judge(has)


@pytest.mark.parametrize("told", [99.5, 100.4])
def test_the_old_server_lets_nothing_run_that_had_moved_before_the_crash(told):
    """The last word of its monitor before the crash was not heard, so only what the second Linux says shows it. The cluster's answer that
    shows the move can come after the crash, but no second Linux lets a machine run in the first second."""
    has = counted((told, MOVED), second="goes on")
    has["aim"][0].update(saw="PAUSED")
    assert "the machine was let run where its state had been given away" in " ".join(why for _, why in move_crash.judge(has)[0])


@pytest.mark.parametrize("told", [True, False])
def test_a_copy_that_had_run_when_it_was_first_looked_at_is_not_said_to_have_waited(told):
    has, s = counted(*CALLED_OFF), 10 ** 9
    has["watch-a"] = [row for row in has["watch-a"] if row["ns"] < 100 * s or row["ns"] >= 110 * s]
    for row in has["watch-a"][6:]:
        row.update(up=row["ns"] / s - 90)
        row["monitors"][0].update(exits=5000, ran=20, still=None)
    if told:
        has["events"] = dict(clock=dict(server="60", asked=150 * s, answered=150 * s, unix_ns=1147 * s), events=[EVENTS[1]])
    with pytest.raises(move_crash.Incomplete, match="had run already when it was first looked at"):
        move_crash.judge(has)


def test_a_new_login_in_the_middle_forgets_what_came_and_went():
    has = counted(*AGREED)
    for n, row in enumerate(has["watch-a"]):
        row["login"] = 1 if n < 40 else 2
    with pytest.raises(move_crash.Incomplete, match="server a was not looked at all the time"):
        move_crash.judge(has)


def test_a_server_that_says_nothing_of_a_machine_that_it_kept_shows_nothing():
    has = counted(*AGREED)
    has["watch-a"] = without(has["watch-a"], 105, 300)
    has["console-a"] = "raise-next: no machine goes on\n"
    with pytest.raises(move_crash.Incomplete, match="no monitor of it was seen on server a"):
        move_crash.judge(has)
    has["aim"].insert(1, dict(has["aim"][0], saw="nothing kept"))  # It had been told to forget it.
    assert move_crash.judge(has)[0] == []


def test_a_copy_of_which_nothing_was_seen_is_not_said_to_have_stood_still():
    has = counted(*AGREED)
    has["watch-a"] = without(has["watch-a"], 105, 300)
    with pytest.raises(move_crash.Incomplete, match="no monitor of it was seen on server a"):
        move_crash.judge(has)
    has = counted(*CALLED_OFF)
    has["watch-b"] = without(has["watch-b"], 100, 300)
    faults, notes, _ = move_crash.judge(has)
    assert faults == [] and "no monitor of it was seen on server b after the crash" in " ".join(notes)


@pytest.mark.parametrize("server, said, begin, end", [
    ("a", AGREED, 105, 300), ("b", CALLED_OFF, 100, 300), ("b", CALLED_OFF, 120, 127), ("a", AGREED, 190, 300)])
def test_a_server_that_was_not_looked_at_shows_nothing(server, said, begin, end):
    has, s = counted(*said), 10 ** 9
    has[f"watch-{server}"] = [row for row in has[f"watch-{server}"] if not begin * s <= row["ns"] < end * s]
    with pytest.raises(move_crash.Incomplete, match=f"server {server} was not looked at"):
        move_crash.judge(has)


def test_the_last_looks_of_the_linux_that_crashed_are_not_taken_for_the_copy_after_it():
    has = counted(*AGREED, b=9)
    has["watch-a"][5]["ns"] = 100 * 10 ** 9 + 5
    faults, notes, _ = move_crash.judge(has)
    assert faults == [] and any(NOT_CHOSEN in note for note in notes)


@pytest.mark.parametrize("words", ["goes on", "does NOT go on: it ran again, and was ended"])
def test_the_second_linux_of_the_other_server_lets_nothing_run_that_the_cluster_did_not_choose(words):
    has = counted(*CALLED_OFF)
    has["crash"]["panic_seen_ns"]["b"] = 100 * 10 ** 9
    has["console-b"] = f"raise-next: machine mch_1 {words}\n"
    has["watch-b"] = [dict(row, boot="new") if row["ns"] > 100 * 10 ** 9 else row for row in has["watch-b"]]
    assert [name for name, _ in move_crash.judge(has)[0]] == ["two_copies"]


def test_a_state_that_was_given_away_after_the_last_word_before_the_crash_is_seen_by_what_came_back():
    has = counted(*CALLED_OFF, a=0.001)
    has["aim"][0].update(saw="PAUSED")
    assert [name for name, _ in move_crash.judge(has)[0]] == ["ran_before_the_word"]


def test_two_that_run_on_one_server_are_two_copies():
    has = counted(*CALLED_OFF, then=0.1)
    for row in has["watch-a"][30:]:
        row["monitors"].append(dict(row["monitors"][0], pid=8))
    assert [name for name, _ in move_crash.judge(has)[0]] == ["two_copies"]
    has = counted(*CALLED_OFF, then=0.1)  # One ends and the next one begins within the same half second.
    has["watch-a"][30]["monitors"].append(dict(pid=8, used=0, guest=0, exits=0, kvm=None))
    has["watch-a"][31]["monitors"].append(dict(has["watch-a"][31]["monitors"][0], pid=8))
    for row in has["watch-a"][32:]:
        row["monitors"][0]["pid"] = 8
    has["watch-a"][32].update(gone=[dict(has["watch-a"][31]["monitors"][0])])
    assert move_crash.judge(has)[0] == []


@pytest.mark.parametrize("ran, wrong", [(107.8, ["ran_before_the_word"]), (107.95, ["ran_before_the_word"]), (108.2, ["ran_before_the_word"]), (108.45, []), (109, [])])
def test_when_the_copy_ran_first_is_held_against_the_time_of_the_clusters_word(ran, wrong):
    has, s = counted(*CALLED_OFF), 10 ** 9
    has["events"] = dict(clock=dict(server="60", asked=150 * s, answered=150 * s, unix_ns=1147 * s), events=[EVENTS[1]])  # At 108.5 s.
    for row in has["watch-a"][6:]:
        row.update(up=row["ns"] / s - 90)
        if row["ns"] / s > ran:
            row["monitors"][0].update(exits=5, ran=ran - 90, still=ran - 90.02)
    faults, notes, _ = move_crash.judge(has)
    assert [name for name, _ in faults] == wrong
    assert any(f"{ran - 100:.2f} s after the crash" in one for one in (*notes, *(why for _, why in faults)))


@pytest.mark.parametrize("ran, wrong", [(17.95, []), (17.85, ["ran_before_the_word"])])
def test_the_clocks_are_not_better_than_a_tenth_of_a_second(ran, wrong):
    has, s = counted(*CALLED_OFF), 10 ** 9  # The cluster was last heard to have it on its way at 108 s.
    for row in has["watch-a"][6:]:
        row.update(up=row["ns"] / s - 90)
        if row["ns"] / s >= 108:
            row["monitors"][0].update(exits=5, ran=ran, still=ran - 0.02)
    assert [name for name, _ in move_crash.judge(has)[0]] == wrong


def test_a_copy_that_ran_in_a_time_in_which_the_cluster_said_nothing_is_not_said_to_have_waited():
    """The cluster did not answer from the crash until 109 s. Its history tells when it called the move off. Without that nothing does."""
    has, s = counted((101, dict(error="no leader")), (109, STAYS), then=0.1), 10 ** 9
    for row in has["watch-a"][6:]:
        row.update(up=row["ns"] / s - 90)
        if row["ns"] / s > 108:
            row["monitors"][0].update(exits=5, ran=18.2, still=18.1)
    with pytest.raises(move_crash.Incomplete, match="when the cluster called the move off in the 9.2 s around that is not known"):
        move_crash.judge(has)
    has["events"] = dict(clock=dict(server="60", asked=150 * s, answered=150 * s, unix_ns=1147 * s), events=[event(9, "18:25.1", "machine-called-off", doing="move")])
    faults, notes, _ = move_crash.judge(has)
    assert faults == [] and "8.20 s after the crash, and it had not 100 ms before that; by its history the cluster called the move off 8.10 s" in " ".join(notes)
    assert "server a was not looked at before the cluster's word that the machine stays" in " ".join(notes)


def test_a_machine_that_nobody_could_look_at_in_time_is_told():
    has = counted(*CALLED_OFF, then=0.1)
    has["watch-a"][20].update(strays=[dict(kvm="9-8", exits=4)])
    assert move_crash.judge(has)[0] == []  # The copy on server a is the one that the cluster chose.
    has = counted(*AGREED)
    has["watch-a"][20].update(strays=[dict(kvm="9-8", exits=4)])
    with pytest.raises(move_crash.Incomplete, match="came and went"):
        move_crash.judge(has)


@pytest.mark.parametrize("server, at, count", [("a", 0, None), ("a", 8, None), ("b", 4, None), ("a", 5, 100)])
def test_where_the_counts_are_missing_or_stand_still_before_the_crash_the_round_shows_nothing(server, at, count):
    has = counted(*(CALLED_OFF if server == "b" else AGREED))
    has[f"watch-{server}"][at]["monitors"][0].update(exits=count)
    with pytest.raises(move_crash.Incomplete):
        move_crash.judge(has)


def test_looks_that_could_not_tell_whose_a_monitor_is_are_none():
    has = counted(*AGREED, b=9)
    for row in has["watch-a"][30:50]:
        row["unsure"] = [7]
    with pytest.raises(move_crash.Incomplete, match="server a was not looked at all the time"):
        move_crash.judge(has)


@pytest.mark.parametrize("which", [["a"], ["a", "b"]])
def test_looks_that_never_have_the_machine_are_no_recording_from_before_the_counts(which):
    has = counted(*AGREED, b=9)
    assert move_crash.judge(has)[0] == []
    for server in which:
        has[f"watch-{server}"] = without(has[f"watch-{server}"], 0, 300)
    with pytest.raises(move_crash.Incomplete, match="no look at the first server shows a monitor"):
        move_crash.judge(has)
    # What is wrong for another reason stays wrong.
    has["new"].append(dict(has["new"][0], ns=has["new"][0]["ns"] + 1))
    assert "two_copies" in [name for name, _ in move_crash.judge(has)[0]]


def test_a_fault_is_said_also_where_the_counts_are_missing():
    has = counted(*CALLED_OFF, came=103)
    has["watch-a"][8]["monitors"][0].update(exits=None)
    assert [name for name, _ in move_crash.judge(has)[0]] == ["ran_before_the_word"]


def test_an_answer_from_where_it_moved_to_is_not_too_early():
    has = dict(still((102, "one", 7, 1)), record=record((99, MOVES), (103, MOVED)))
    assert move_crash.judge(has)[0] == []


def held(*new, phase="paused", **more):
    has, s = still(*new), 10 ** 9
    has["meta"] = dict(has["meta"], held=True)
    has["stages"].insert(1, dict(stage="held", ns=170 * s, look={}, get=dict(on="worker-1", phase=phase, **more)))
    has["aim"].insert(0, dict(server="a", ns=round(96.5 * s), up_ns=0, saw="PAUSED"))
    return dict(has, record=record((101, MOVES), (105, STAYS)), new=[dict(one, asked=one["ns"] - s // 100) for one in has["new"]],
                operator=[dict(words=["pause"], asked=95 * s, answered=96 * s, code=0, answer=""), dict(words=["resume"], asked=175 * s, answered=176 * s, code=0, answer="")])


@pytest.mark.parametrize("server", "ab")
@pytest.mark.parametrize("ran, wrong", [(0, []), (0.001, ["ran_while_paused"])])
def test_what_its_owner_paused_did_not_run_for_a_moment(ran, wrong, server):
    """Neither where it was, nor where it went when the cluster agreed to the move."""
    has, s = held((177, "one", 7, 1)), 10 ** 9
    has["old"][0].update(ns=94 * s, asked=93 * s)
    paused, runs = watched("two", 101, [1] * 149, [0] * 20 + [ran] * 129), watched("two", 175.5, WORK, WORK)
    before = watched("one", 90, WORK, WORK) + watched("one", 97, [0.7] * 6, WORK[-1:] * 6)
    has["watch-a"] = before + (paused + runs if server == "a" else watched("two", 101, [1] * 198, [0] * 198))
    has["watch-b"] = watched("other", 97, [1] * 206, [0] * 206) if server == "a" else [dict(row, boot="other") for row in paused + runs]
    if server == "b":
        has["record"] = record((99, STAYS), (99.5, MOVES), (101, MOVED))
        for name in ("held", "after"):
            next(row for row in has["stages"] if row["stage"] == name)["get"]["on"] = "worker-2"
    faults, notes, _ = move_crash.judge(has)
    assert [name for name, _ in faults] == wrong
    assert any(f"on server {server}, while its owner had it paused, had run for 0.00 s" in one for one in (*notes, *(why for _, why in faults)))


@pytest.mark.parametrize("asked, wrong", [(96.4, []), (96.6, ["ran_while_paused"])])
def test_a_machine_is_paused_from_the_word_of_its_monitor_on(asked, wrong):
    """virtax's word for the order comes when the cluster has taken it, and that is some ms before the machine stands still."""
    has, s = held((177, "one", 7, 1)), 10 ** 9
    has["old"][0].update(ns=round((asked + 0.01) * s), asked=round(asked * s))
    assert [name for name, _ in move_crash.judge(has)[0]] == wrong


@pytest.mark.parametrize("came, wrong", [(96.55, []), (98, ["ran_while_paused"])])
def test_an_answer_that_was_asked_for_before_the_pause_does_not_come_long_after_it(came, wrong):
    """One is always asked for at that moment, because the next one is asked for 20 ms after the last came."""
    has, s = held((177, "one", 7, 1)), 10 ** 9
    has["old"][0].update(ns=round(came * s), asked=round(96.499 * s))
    faults, notes, _ = move_crash.judge(has)
    assert [name for name, _ in faults] == wrong and "its monitor held it 1.500 s after the order to pause" in notes


@pytest.mark.parametrize("more, wrong", [([0, 0, 0], []), ([0, 0, 0.001], ["ran_while_paused"])])
def test_what_kvm_counts_between_the_pause_and_the_crash_is_looked_at(more, wrong):
    has, s = held((177, "one", 7, 1)), 10 ** 9
    has["old"][0].update(ns=94 * s, asked=93 * s)
    runs = watched("two", 101, [1] * 149, [0] * 149) + watched("two", 175.5, WORK, WORK)
    has["watch-a"] = watched("one", 94, WORK[:5], WORK[:5]) + watched("one", 97, [0.7] * 3, [0.7 + one for one in more]) + runs
    has["watch-b"] = watched("other", 97, [1] * 206, [0] * 206)
    faults, _, _ = move_crash.judge(has)
    assert [name for name, _ in faults] == wrong and (not wrong or "KVM counted 1 exits of it between the pause and the crash" in faults[0][1])
    has["watch-a"] = [row for row in has["watch-a"] if not 97.2 * s < row["ns"] < 100 * s]
    with pytest.raises(move_crash.Incomplete, match="not looked at twice between the pause and the crash"):
        move_crash.judge(has)


def test_what_its_owner_paused_stays_paused():
    has = held((177, "one", 7, 1))
    has["old"][0].update(ns=94 * 10 ** 9, asked=93 * 10 ** 9)
    assert move_crash.judge(has)[0] == []
    early = held((120, "one", 7, 1))
    early["old"][0].update(ns=94 * 10 ** 9, asked=93 * 10 ** 9)
    assert [name for name, _ in move_crash.judge(early)[0]] == ["ran_while_paused"]
    for wrong in (dict(phase="running"), dict(moving="worker-2")):
        has = held((177, "one", 7, 1), **wrong)
        has["old"][0].update(ns=94 * 10 ** 9, asked=93 * 10 ** 9)
        assert [name for name, _ in move_crash.judge(has)[0]] == ["pause_lost"]


@pytest.mark.parametrize("used, wrong", [(0.4, []), (6, ["ran_before_the_word"])])
def test_one_that_worked_while_its_server_heard_nothing_is_seen(used, wrong):
    has = dict(still((150, "one", 7, 1)), record=record((101, MOVES), (149, STAYS)))
    has["meta"] = dict(has["meta"], cut=True)
    has["watch-a"] = watched("one", 90, [n * 0.1 for n in range(20)]) + watched("two", 146, [used] * 3)
    assert [name for name, _ in move_crash.judge(has)[0]] == wrong


def returned(*new, used=(0.4, 0.4, 0.4), there=True, before=True):
    """A round in which the machine ran on the other server, was stopped there at 112 s, and is to start where it was from 114 s on.
    That server has no network from 101 s to 116 s. `used` is what the monitor of the old copy had used from 117 s on. What the
    cluster says of the machine is written down when the answer is there, and that can be after 116 s."""
    has, s = files(*new, second="is back, and stands still as it did" if there else "does NOT go on: the machine's state was handed out"), 10 ** 9
    has["old"] = [dict(has["old"][0]), dict(ns=102 * s, asked=101 * s, answer=dict(has["old"][0]["answer"], count=7, line=2))]
    has["new"] = [dict(one, asked=one["ns"] - s // 100) for one in has["new"]]
    has["meta"] = dict(has["meta"], step="agreed", alone=True, cut=True, returned=True)
    says = [(99, dict(MOVES, phase="running", wanted="running")), (101, dict(MOVED, phase="running", wanted="running")),
            (111, dict(phase="stopped", wanted="stopped")), (115.9 if before else 118, dict(STAYS, phase="stopped", wanted="running"))]
    has["record"] = record(*says)
    has["operator"] = [dict(words=[word], asked=at * s, answered=at * s, code=0, answer="") for word, at in (("stop", 104), ("start", 112))]
    has["steps"] = [dict(ns=101 * s, what=move_crash.NO_NETWORK), dict(ns=(115.99 if before else 118) * s, what=move_crash.TO_START),
                    dict(ns=116 * s, what=move_crash.NETWORK)]
    has["watch-a"] = watched("one", 90, [n * 0.1 for n in range(20)]) + watched("two", 117, used)
    return has


def test_what_was_left_of_a_machine_that_ran_elsewhere_is_not_let_run():
    faults, notes, _ = move_crash.judge(returned((119, "two", 1, 7)))
    assert faults == [] and "7.8 s after the machine was stopped where it went" in " ".join(notes)
    assert "it did NOT go on: it was started again from its disk" in " ".join(notes)


@pytest.mark.parametrize("wrong, has", [
    (["old_copy_ran"], returned((119, "one", 200, 7), (121, "two", 1, 7))),
    (["old_copy_ran"], returned((119, "two", 1, 7), used=(0.4, 0.6, 0.8, 1.0, 1.2, 1.7))),
    (["ran_before_the_word"], returned((119, "two", 1, 7), used=(4, 4))),
    (["old_copy_ran", "old_copy_ran", "two_copies"], returned((119, "one", 7, 7)))])
def test_an_old_copy_that_runs_is_seen(wrong, has):
    assert sorted(name for name, _ in move_crash.judge(has)[0]) == wrong


@pytest.mark.parametrize("ran, wrong", [(0, []), (0.001, ["old_copy_ran"])])
def test_the_old_copy_is_told_from_the_new_start_of_the_machine(ran, wrong):
    has = returned((119, "two", 1, 7))
    has["watch-a"] = watched("one", 90, WORK, WORK) + watched("two", 117, [0.4, 0.4], [ran] * 2) + watched("two", 118, range(1, 165), range(1, 165), pid=8)
    has["watch-a"][8].update(gone=[dict(pid=7, up=1, guest=ran, exits=round(ran * 1000), kvm="7-9")])
    assert [name for name, _ in move_crash.judge(has)[0]] == wrong


@pytest.mark.parametrize("more", [dict(there=False), dict(before=False)])
def test_without_an_old_copy_or_without_the_order_in_time_the_round_shows_nothing(more):
    with pytest.raises(move_crash.Incomplete):
        move_crash.judge(returned((119, "two", 1, 7), **more))


def test_an_answer_that_is_given_twice_is_a_second_copy():
    faults, _, _ = move_crash.judge(files((101, "one", 6, 1)))
    assert "two_copies" in [name for name, _ in faults]


def test_a_server_that_takes_no_new_machine_is_a_fault():
    has = files((120, "two", 1, 7))
    faults, _, _ = move_crash.judge(dict(has, made=dict(server="b", asked=0, ended=9, error="RuntimeError: no")))
    assert [name for name, _ in faults] == ["goes_on_nowhere", "no_new_machine"]
    faults, notes, numbers = move_crash.judge(dict(has, made=dict(server="b", asked=0, ended=3 * 10 ** 9, machine="mch_2")))
    assert [name for name, _ in faults] == ["goes_on_nowhere"] and numbers["new_machine_s"] == 3


@pytest.mark.skipif(sys.platform == "win32", reason="there are no process groups there")
@pytest.mark.parametrize("recorder", [elsewhere, away, away_crash, move_crash], ids=lambda one: one.__name__)
def test_no_line_comes_into_a_round_after_its_sums(monkeypatch, tmp_path, recorder):
    """Seen in a round that broke off: the machine is left as it is then, and what it sent came into a file after the file's sum."""
    monkeypatch.setattr(away, "FAR", 0)
    asked, folder = socket.create_server(("127.0.0.1", 0)), tmp_path / "1"

    class Broke:
        def __init__(self, folder, _):
            self.far, self.old = away.Far(folder / "far.jsonl"), away.Old(*asked.getsockname(), folder / "old.jsonl")

        def run(self):
            self.far.start()
            self.old.start()
            machine.append(socket.create_connection(("127.0.0.1", self.far.door.getsockname()[1]), 5))
            machine.append(asked.accept()[0])
            assert machine[1].recv(100)  # From its first question on our thread waits for an answer, and not before.
            machine.append(self.old)
            assert says("1") == "1\n"
            raise elsewhere.Incomplete("the machine does not move")

        def end(self):
            self.far.door.close()
            self.old.over.set()

    def says(word):
        with machine[0].makefile("rw") as f:
            f.write(word + "\n")
            f.flush()
            return f.readline()

    machine = []
    monkeypatch.setattr(elsewhere, "searched_after", lambda *_: contextlib.nullcontext())  # test_searched_runs.py is about that.
    monkeypatch.setattr(recorder, "Round", Broke)
    monkeypatch.setattr(recorder, "check", lambda folder: 2)
    assert recorder.run(folder, None) == 2
    # It goes on: it is answered as before, and it lets go of the connection that one of our threads still waits on.
    assert says("2") == "2\n"
    machine[1].close()
    machine[2].join(5)
    assert machine[2].ended
    taken = dict(reversed(line.split("  ")) for line in (folder / "SHA256SUMS").read_text().splitlines())
    assert set(taken) == {"far.jsonl", "old.jsonl", "broke_off.txt"}
    assert {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in taken} == taken


def test_a_login_ends_with_all_that_it_started():
    """server.sh runs ssh below it, and that one went on writing when only server.sh was ended."""
    child = subprocess.Popen(["bash", "-c", "sleep 60 & echo there; wait"], stdout=subprocess.PIPE, text=True, start_new_session=True)
    assert child.stdout.readline() == "there\n"
    move_crash.ended(child)
    assert child.communicate(timeout=5)[0] == ""  # It would wait for the sleep.
    move_crash.ended(child)


def test_the_page_says_of_each_recorded_round_what_its_files_show(tmp_path):
    with tarfile.open(RECORDED / "rounds.tar.xz") as packed:
        packed.extractall(tmp_path, filter="data")
    page = [[cell.strip() for cell in line.strip("|\n").split("|")] for line in (RECORDED / "README.md").read_text().splitlines()
            if re.match(r"\| `\d-", line)]
    rounds = sorted(path for path in (tmp_path / "rounds").iterdir() if path.is_dir())
    assert len(rounds) == 7 and sorted(row[0].strip("`") for row in page) == [path.name for path in rounds]
    for name, _, which, _, did, silent, lines in page:
        code, faults, words, numbers = move_crash.look(tmp_path / "rounds" / name.strip("`"))
        assert (code, faults) == {"went": (0, []), "did": (1, ["goes_on_nowhere"]), "no": (2, [])}[did.split()[0]], words
        if code == 2:
            continue
        assert ("both servers" in words) == (which == "both") and words.count(" went on, its caller had no answer for") == 2
        assert silent == (f"{numbers['silent_s']} s" if code == 0 else "")
        assert "after a start from the disk alone: " in words and f"{lines} that were confirmed outside" in words
        assert 4.6 <= numbers["new_machine_s"] <= 5.2


def test_the_page_on_a_state_that_was_given_out_says_what_its_files_show(tmp_path):
    with tarfile.open(HELD / "rounds.tar.xz") as packed:
        packed.extractall(tmp_path, filter="data")
    page = [[cell.strip() for cell in line.strip("|\n").split("|")] for line in (HELD / "README.md").read_text().splitlines()
            if re.match(r"\| `\d+-", line)]
    rounds = {path.name for path in (tmp_path / "rounds").iterdir() if path.is_dir()}
    assert rounds and sorted(row[0].strip("`") for row in page) == sorted(rounds)
    # The machine of this round went on calling after the round broke off. The line that this left is no part of what the sum is of.
    late = tmp_path / "rounds/9-way/far.jsonl"
    assert move_crash.look(late.parent)[2] == "INCOMPLETE 9-way: far.jsonl was changed"
    late.write_bytes(b"".join(late.read_bytes().splitlines(keepends=True)[:-1]))
    for name, verdict, crash, which, _, did, silent, lines, decided in page:
        code, faults, words, numbers = move_crash.look(tmp_path / "rounds" / name.strip("`"))
        if name == "`2-taken-held`":  # The page tells the verdict of that evening. What was wrong in the judge is mended since.
            assert verdict.startswith("FAIL ran_while_paused") and (code, faults) == (0, []), (name, words)
        else:
            assert ["PASS", "FAIL", "INCOMPLETE"][code] == verdict.split()[0] and all(fault in verdict for fault in faults), (name, words)
        assert crash.startswith(f"{numbers['after_ms']:g} ms"), (name, numbers)
        assert ("started again from its disk" in words) == did.startswith("started from its disk"), (name, words)
        assert did.startswith("went on nowhere") == (faults == ["goes_on_nowhere"]), (name, words)
        assert ("both servers" in words) == (which == "both"), name
        assert silent == (f"{numbers['silent_s']} s" if numbers.get("silent_s") is not None else ""), (name, numbers)
        if name == "`9-way`":
            assert lines.startswith("not read") and "after a start from the disk alone: " not in words
        else:
            assert "after a start from the disk alone: " in words and f"{lines} that were confirmed outside" in words, (name, words)
        what, first, last = re.fullmatch(r"(called the move off|agreed to the move), (-?[\d.]+) to (-?[\d.]+)", decided).groups()
        assert (what, [float(first), float(last)]) == (numbers["decided"], numbers["decided_s"]), (name, numbers)
        assert numbers["history"] == what, name
    text = (HELD / "README.md").read_text()
    [said] = re.findall(r"In (\w+) rounds of the table that went well KVM's count was not read: ([^.]+)\.", " ".join(text.split()))
    counts = {name: any("exits" in one for row in map(json.loads, (tmp_path / "rounds" / name / "watch-a.jsonl").read_text().splitlines())
                        for one in row["monitors"]) for name in rounds}
    without_counts = [row[0].strip("`") for row in page if row[1] == "PASS" and not counts[row[0].strip("`")]]
    assert (said[0], sorted(re.findall(r"`([\w-]+)`", said[1]))) == ("five", sorted(without_counts))
    more = [row for row in page if "-way" in row[0]]
    assert len(more) == 6 and all(row[5] == "went on there, the same connection" for row in more)
    assert sum(row[3] == "both" for row in more) == 3
    ends = [row[5] for row in page if row[0] != "`1-control-2`" and row not in more]
    assert len(ends) == 16 and sum("the same connection" in one for one in ends) == 12
    assert sum(one.startswith("started from its disk") for one in ends) == 1 and sum(one.startswith("went on nowhere") for one in ends) == 3
    assert not any(row[1].startswith("FAIL two_copies") for row in page if row[0] not in ("`1-control-2`", "`6-agreed-alone`"))
    code, faults, words, _ = move_crash.look(tmp_path / "no-crash/3-rounds-2")
    assert (code, faults) == (2, []) and "a server panics: not within 120 s" in words
    # The four rounds before those of the table, as the judge reads them today
    before = {"1-control": (0, []), "2-control-corner": (1, ["old_copy_ran", "stopped", "two_copies"]), "3-corner": (0, []), "4-taken-alone": (0, [])}
    assert {path.name for path in (tmp_path / "earlier").iterdir() if path.is_dir()} == set(before)
    for name, seen in before.items():
        code, faults, _, _ = move_crash.look(tmp_path / "earlier" / name)
        assert (code, sorted(faults)) == seen, name


def test_a_machine_that_its_owner_paused_is_not_let_in_once():
    """From this the rule has its 0: KVM's count of the exits of a paused machine, looked at for 65 s."""
    marks = {word: float(at) for at, word in (line.split() for line in (HELD / "paused/marks.txt").read_text().splitlines())}
    looks = [json.loads(line) for line in (HELD / "paused/watch.jsonl").read_text().splitlines()]
    paused = [one["exits"] for look in looks if marks["paused"] < look["up"] < marks["resume"] for one in look["monitors"]]
    assert len(paused) > 100 and set(paused) == {54664} and round(marks["resume"] - marks["paused"]) == 65
    beside = [int(line.split()[3]) for line in (HELD / "paused/folders.txt").read_text().splitlines() if line.startswith("paused 1314-13")]
    assert beside == [67166, 92812]
