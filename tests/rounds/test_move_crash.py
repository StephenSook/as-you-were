# SPDX-License-Identifier: Apache-2.0
"""How move_crash.py finds the step in which a crash came, and how it tells one copy of a machine from two."""
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import move_crash  # noqa: E402
import move_crash_aim as aim  # noqa: E402

SLOT = 8192
RECORDED = Path(__file__).resolve().parents[2] / "results/move-crash"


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


def test_the_phases_are_those_of_the_monitor():
    said = (Path(__file__).resolve().parents[2] / "virtax/worker/vmm/proto/virtax/vmm/kept.proto").read_text()
    enum = said[said.index("enum Phase {"):]
    enum = enum[:enum.index("}")]
    names = [line.split("=") for line in enum.splitlines() if "=" in line]
    assert [(name.strip(), int(number.strip(" ;"))) for name, number in names] == [(name, at) for at, name in enumerate(aim.PHASES)]


META = dict(a=dict(worker="worker-1"), b=dict(worker="worker-2"))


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


def watched(boot, begin, used):
    """A server's rows, twice a second, with the processor time that the monitor of the machine had used at each."""
    return [dict(ns=int((begin + at / 2) * 1e9), boot=boot, monitors=[] if one is None else [dict(pid=7, used=one)]) for at, one in enumerate(used)]


def test_two_that_work_at_once_are_seen():
    a, b = watched("a", 10, [1, 1.1, 1.2, 1.3, 1.4, 1.5]), watched("b", 10.2, [3, 3.1, 3.2, 3.3, 3.4, 3.5])
    assert move_crash.both(move_crash.works(a, 0), move_crash.works(b, 0)) == pytest.approx(2.3)


def test_one_that_is_held_still_is_no_second_copy():
    a, b = watched("a", 10, [1, 1, 1, 1, 1, 1]), watched("b", 10.2, [3, 3.1, 3.2, 3.3, 3.4, 3.5])
    assert move_crash.both(move_crash.works(a, 0), move_crash.works(b, 0)) == 0


def test_one_after_the_other_are_not_two():
    a, b = watched("a", 10, [1, 1.1, 1.2, None, None, None]), watched("b", 10.2, [None, None, None, 0.1, 0.2, 0.3])
    assert move_crash.both(move_crash.works(a, 0), move_crash.works(b, 0)) == 0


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


def test_an_answer_from_where_it_moved_to_is_not_too_early():
    has = dict(still((102, "one", 7, 1)), record=record((99, MOVES), (103, MOVED)))
    assert move_crash.judge(has)[0] == []


def held(*new, phase="paused", **more):
    has, s = still(*new), 10 ** 9
    has["meta"] = dict(has["meta"], held=True)
    has["stages"].insert(1, dict(stage="held", ns=170 * s, look={}, get=dict(on="worker-1", phase=phase, **more)))
    return dict(has, record=record((101, MOVES), (105, STAYS)), new=[dict(one, asked=one["ns"] - s // 100) for one in has["new"]],
                operator=[dict(words=["pause"], asked=95 * s, answered=96 * s, code=0, answer=""), dict(words=["resume"], asked=175 * s, answered=176 * s, code=0, answer="")])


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
