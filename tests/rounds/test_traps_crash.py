# SPDX-License-Identifier: Apache-2.0
"""What traps-crash.sh does with a machine once it has an answer, and without one."""
import json
import os
from pathlib import Path
import subprocess

import pytest

from test_traps import raw

SCRIPT = Path(__file__).parent / "traps-crash.sh"
AWAY = ["machine stop mch_1 --wait", "machine remove mch_1", "disk remove dsk_1", "network remove net_1"]
VX = """#!/bin/bash
echo "$*" >> "$AT/calls"
[ "$1 $2" != 'machine exec' ] || cat "$AT/in-the-machine/${@: -1}"
"""


def played(at, lost=(), ended=True, went_on=True, order="end", script=SCRIPT):
    """The machine `mch_1` after a crash at 1001 that came in its turn 40."""
    inside, folder, programs = at / "in-the-machine", at / "out", at / "bin"
    for one in (inside, folder, programs):
        one.mkdir()
    text = raw(lost, turns=1000, ended=ended)
    text += "".join("stood " + json.dumps({"processor": number, "turn": 40, "from": 1000.2, "to": 1002.4}) + "\n" for number in range(2))
    (inside / ("traps.txt" if ended else "traps.new")).write_text(text)
    (folder / "made.txt").write_text("mch_1\ndsk_1\nnet_1\n")
    (folder / "where.txt").write_text("6.18\na processor\na hypervisor below this server: 0\ndead\n")
    (at / "wakes.jsonl").write_text(json.dumps({"boot": "dead", "utc": 1001, "went_on": went_on}) + "\n")
    (programs / "vx").write_text(VX)
    (programs / "vx").chmod(0o755)
    env = dict(os.environ, PATH=f"{programs}:{os.environ['PATH']}", AT=str(at), WAKES=str(at / "wakes.jsonl"), WAIT="2")
    done = subprocess.run(["bash", script, order, folder], env=env, capture_output=True, text=True, timeout=60)
    calls = (at / "calls").read_text().splitlines() if (at / "calls").exists() else []
    return done, [call for call in calls if not call.startswith("machine exec")], folder


@pytest.mark.parametrize("lost, code, says", [([], 0, "RIGHT"), ([(1, "busy", 900, 1, 91)], 1, "WRONG processor 1")])
def test_with_an_answer_the_machine_is_taken_away(tmp_path, lost, code, says):
    done, calls, _ = played(tmp_path, lost)
    assert (done.returncode, calls) == (code, AWAY), done.stdout + done.stderr
    assert f"\n{says}" in done.stdout


def test_a_machine_that_never_ends_is_left_with_all_that_it_has(tmp_path):
    done, calls, folder = played(tmp_path, ended=False)
    assert (done.returncode, calls) == (2, []), done.stdout + done.stderr
    assert "INCOMPLETE" in done.stdout and f"traps-crash.sh away {folder}" in done.stdout
    # What it has written until then is here already.
    assert (folder / "traps.new").read_text().startswith("begin ")


def test_a_crash_that_nothing_survived_leaves_the_machine_too(tmp_path):
    done, calls, folder = played(tmp_path, went_on=False)
    assert (done.returncode, calls) == (2, []), done.stdout + done.stderr
    assert "INCOMPLETE" in done.stdout and f"traps-crash.sh away {folder}" in done.stdout


def test_a_judge_that_breaks_is_no_answer(tmp_path):
    # Python ends with 1 then, as the judge does after a missed trap.
    here = tmp_path / "here"
    here.mkdir()
    (here / "traps-crash.sh").write_text(SCRIPT.read_text())
    (here / "traps.py").write_text("raise RuntimeError\n")
    done, calls, _ = played(tmp_path, script=here / "traps-crash.sh")
    assert (done.returncode, calls) == (2, []), done.stdout + done.stderr


def test_away_takes_it_away(tmp_path):
    done, calls, _ = played(tmp_path, order="away")
    assert (done.returncode, calls) == (0, AWAY), done.stdout + done.stderr
