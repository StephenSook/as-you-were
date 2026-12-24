"""Edited console lines test detection, never a recorded recovery."""
import json
import shutil

import pytest

from faults import crash_lines, lives
from run import observed
from judge import judge

START = "[    0.000000] Linux version 7.0.0-56-generic"
RECORD = "[    0.000000] Kernel command line: elfcorehdr=0x34000000"
OOPS = "[   12.002000] Oops"
BUG = "[   12.003000] BUG:"
MARK = "[   11.000000] as-you-were round " + "0" * 32


def edited(played, tmp_path, lines):
    path = shutil.copytree(played / "1-panic", tmp_path / "edited")
    trace = path / "events.jsonl"
    events = [json.loads(s) for s in trace.read_text().splitlines()]
    panic = next(e["data"] for e in events if e["step"] == "panic")
    panic["line"] = lines[0]
    mark = MARK.replace("0" * 32, panic["event_id"])
    (path / panic["console"]).write_text("\n".join([mark, *lines]) + "\n")
    trace.write_text("".join(json.dumps(e) + "\n" for e in events))
    return path, json.loads((path / "meta.json").read_text())["trial"]


def test_the_excerpt_holds_the_marks_only():
    told = ["a line of the old Linux", MARK, OOPS + ": general protection fault, maybe for address 0xdead", "Call Trace:",
            START + " (user@host) #1 SMP", "[    0.000000] Kernel command line: root=/dev/private "
            "elfcorehdr=0x34000000 console=ttyS0", "login:"]
    assert crash_lines("\r\n".join(told)) == [MARK, OOPS, START, RECORD]


def test_a_real_serial_port():
    """The firmware of a real server draws its screens on the same port, and the next Linux begins behind
    them, on no line of its own. That is one more Linux, and here one without a record of the crash."""
    panic = "[  863.469993] Kernel panic - not syncing: sysrq triggered crash"
    screen = "\x1b[2J\x1b[1;1HPress F2\x1b[0;37;40m"
    told = f"{MARK}\r\n{panic}\r\n[  863.70] ---[ end {panic[15:]} ]---\r\n{screen}{START} (user@host)\r\n" \
        "[    0.000000] Kernel command line: root=/dev/private\r\n"
    assert crash_lines(told) == [MARK, panic, START, "[    0.000000] Kernel command line: "]
    first, second = lives(told)
    assert first.crashes == [panic] and not second.record
    # A lone carriage return, as a progress bar has it, begins a line too.
    assert [life.release for life in lives("37%\r" + START)] == [None, "7.0.0-56-generic"]


@pytest.mark.parametrize("marker", [OOPS, BUG])
def test_direct_jump(played, tmp_path, marker):
    path, trial = edited(played, tmp_path, [marker, START, RECORD])
    assert observed(path, trial)
    assert judge(path) == "FAIL"  # The guest rebooted even though the crash was real.


@pytest.mark.parametrize("lines", [
    [OOPS], [BUG, START], [BUG, RECORD], [BUG, RECORD, START],
    [OOPS, START, START, RECORD], [BUG, START, RECORD.replace("0x34000000", "0")],
    ["worker[314] segfault at 0 error 4"], ["process: BUG: user error", START, RECORD],
])
def test_process_death_or_unrelated_boot(played, tmp_path, lines):
    assert not observed(*edited(played, tmp_path, lines))


def test_process_only_live_guest(played, tmp_path):
    path = shutil.copytree(played / "1-live", tmp_path / "live")
    meta = json.loads((path / "meta.json").read_text())
    (path / "console-7.log").write_text("worker[314]: segfault at 0 error 4\n")
    assert judge(path) == "PASS"
    assert not observed(path, dict(meta["trial"], case="panic"))
