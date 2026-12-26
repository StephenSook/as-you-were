# SPDX-License-Identifier: Apache-2.0
"""How move_crash.py finds the step in which a crash came, and how it tells one copy of a machine from two."""
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import move_crash  # noqa: E402
import move_crash_aim as aim  # noqa: E402

SLOT = 8192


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
    ("agreed", "worker-2", [("a", 1, dict(saw="PAUSED")), ("a", 2, dict(saw="HANDED_OUT")), ("b", 2, dict(saw="STARTING"))]),
    ("ran", "worker-2", [("a", 1, dict(saw="HANDED_OUT")), ("b", 2, dict(saw="STARTING")), ("b", 3, dict(saw="RUNNING"))])])
def test_the_step_is_what_the_files_show_and_not_what_was_wanted(step, on, said):
    last = said[-1][1]
    fires = [("a", last + 1, dict(panics="as wanted")), ("b", last + 1, dict(panics="the other one does"))]
    assert move_crash.met(META, rows(*said, *fires), dict(on=on)) == (step, 1.0)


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
    assert move_crash.second("mch_1", console) == "goes on"
    assert move_crash.second("mch_2", console) == "does NOT go on: the machine's state was handed out"
    assert move_crash.second("mch_3", console) is None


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


def test_one_that_goes_on_where_its_state_was_given_away_is_a_second_copy():
    faults, _, _ = move_crash.judge(files((101, "one", 7, 1), second="goes on"))
    assert "two_copies" in [name for name, _ in faults]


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
