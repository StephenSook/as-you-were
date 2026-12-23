"""Edited console lines test detection, never a recorded recovery."""
import json
from pathlib import Path
import shutil

import pytest

from run import observed
from judge import judge

RAW = Path(__file__).resolve().parents[2] / "results/witness-checks"
START = "[    0.000000] Linux version 7.0.0-56-generic"
RECORD = "[    0.000000] Kernel command line: elfcorehdr=0x34000000"
OOPS = "[   12.002000] Oops: general protection fault, maybe for address"
BUG = "[   12.003000] BUG: unable to handle page fault"


def edited(tmp_path, lines):
    path = shutil.copytree(RAW / "1-panic", tmp_path / "edited")
    trace = path / "events.jsonl"
    events = [json.loads(s) for s in trace.read_text().splitlines()]
    panic = next(e["data"] for e in events if e["step"] == "panic")
    panic["line"] = lines[0]
    (path / panic["console"]).write_text("\n".join(lines) + "\n")
    trace.write_text("".join(json.dumps(e) + "\n" for e in events))
    return path, json.loads((path / "meta.json").read_text())["trial"]


@pytest.mark.parametrize("marker", [OOPS, BUG])
def test_direct_jump(tmp_path, marker):
    path, trial = edited(tmp_path, [marker, START, RECORD])
    assert observed(path, trial)
    assert judge(path) == "FAIL"  # The guest rebooted even though the crash was real.


@pytest.mark.parametrize("lines", [
    [OOPS], [BUG, START], [BUG, RECORD], [BUG, RECORD, START],
    [OOPS, START, START, RECORD], [BUG, START, RECORD.replace("0x34000000", "0")],
    ["worker[314] segfault at 0 error 4"], ["process: BUG: user error", START, RECORD],
])
def test_process_death_or_unrelated_boot(tmp_path, lines):
    assert not observed(*edited(tmp_path, lines))


def test_process_only_live_guest(tmp_path):
    path = shutil.copytree(RAW / "1-live", tmp_path / "live")
    meta = json.loads((path / "meta.json").read_text())
    (path / "console-7.log").write_text("worker[314]: segfault at 0 error 4\n")
    assert judge(path) == "PASS"
    assert not observed(path, dict(meta["trial"], case="panic"))
