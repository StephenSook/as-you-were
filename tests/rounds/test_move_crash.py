# SPDX-License-Identifier: Apache-2.0
"""How move_crash.py finds the step in which a crash came, and how it tells one copy of a machine from two."""
from pathlib import Path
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
