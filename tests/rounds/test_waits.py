"""Does next/waits.py see how long a machine and its caller waited after the crash, and refuse a run that shows nothing?"""
import json
from pathlib import Path
import subprocess
import sys

import pytest

SUMS = Path(__file__).resolve().parent / "next/waits.py"


def crash(folder, kind, machine=30.0, caller=25.0, **last):
    """One crash of 2.4 s at 100 s, and one later wait of each."""
    one = folder / f"{kind}-1"
    one.mkdir()
    stood = {"0": [(40.0, 9.0), (100.0, 2400.0), (103.0, machine)], "1": [(100.1, 2300.0)]}
    (one / "stood-1.json").write_text(json.dumps(dict(now=130.0, stood=stood)))
    # The numbers that were sent in the crash waited too, each one less long: they belong to it.
    rows = [dict(sent=1000.0, took_ms=2500.0), dict(sent=1001.0, took_ms=1500.0), dict(sent=1003.0, took_ms=caller)]
    rows.append(dict(asked=6000, answered=6000, boots=["one"], wrong=[], broke=None) | last)
    (one / "asked-1.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    (one / "steps.txt").write_text("812 ms: checked\n" if kind == "grows" else "raise is not there\n")
    return one


def sums(folder):
    done = subprocess.run([sys.executable, "-I", SUMS, "sum", folder], capture_output=True, text=True)
    return done.returncode, done.stdout


def test_the_longest_wait_after_the_crash_of_each_kind(tmp_path):
    crash(tmp_path, "grows", machine=30.0, caller=25.0)
    crash(tmp_path, "CONTROL-stays", machine=6.5, caller=12.0)
    code, said = sums(tmp_path)
    assert code == 0, said
    assert "grows-1: machines: the crash 2400 ms, then at most 30.0 ms; callers: the crash 2500 ms, then at most 25.0 ms" in said
    assert "CONTROL-stays, longest wait of a machine after the crash: median 6.5 ms, longest 6.5 ms of 1 crashes" in said


@pytest.mark.parametrize("last", [dict(answered=5999), dict(boots=["one", "two"]), dict(broke="reset"), dict(wrong=[7])])
def test_a_connection_that_did_not_hold_is_no_number(tmp_path, last):
    crash(tmp_path, "grows", **last)
    code, said = sums(tmp_path)
    assert code == 1 and "grows-1: WRONG, the connection did not hold" in said


def test_a_crash_without_what_was_seen_in_it_is_no_number(tmp_path):
    (crash(tmp_path, "grows") / "stood-1.json").unlink()
    code, said = sums(tmp_path)
    assert code == 1 and "nobody saw anything" in said


def test_a_control_that_took_the_memory_is_none(tmp_path):
    one = crash(tmp_path, "CONTROL-stays")
    (one / "steps.txt").write_text("812 ms: checked\n")
    code, said = sums(tmp_path)
    assert code == 1 and "the memory was taken in the wrong kind" in said


def test_a_machine_that_saw_no_crash_is_no_number(tmp_path):
    one = crash(tmp_path, "grows")
    (one / "stood-1.json").write_text(json.dumps(dict(now=1.0, stood={"0": []})))
    code, said = sums(tmp_path)
    assert code == 1 and "processor 0 saw no crash" in said
