# SPDX-License-Identifier: Apache-2.0
"""What traps-crash.sh does with a machine once it has an answer, and without one."""
import json
import os
from pathlib import Path
import re
import subprocess

import pytest

from test_traps import raw

SCRIPT = Path(__file__).parent / "traps-crash.sh"
AWAY = ["machine stop mch_1 --wait", "machine remove mch_1", "disk remove dsk_1", "network remove net_1"]
VX = """#!/bin/bash
echo "$*" >> "$AT/calls"
[ "$1 $2" != 'machine exec' ] || cat "$AT/in-the-machine/${@: -1}"
"""
# Three of them, each with what it wrote itself.
VX_OF_THREE = VX.replace("/in-the-machine/", "/in-the-machine/$3/")
# Makes what it is asked for, with the next number, and has KVM and our module know of each machine.
MAKES = """#!/bin/bash
echo "$*" >> "$AT/calls"
case "$1 $2" in
  'network create' | 'disk copy' | 'machine create')
    at=$(($(cat "$AT/made-$1" 2> /dev/null || echo 0) + 1))
    echo "$at" > "$AT/made-$1"
    echo "{\\"id\\": \\"$1-$at\\"}"
    [ "$1" != machine ] || echo "0x$at 2" >> "$AT/module/parameters/crash_kept" ;;
esac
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


def of_three(at, lost=((), (), ()), ended=(True, True, True), order="end"):
    """Three machines after a crash at 1001 that came in their turn 40."""
    folder, programs = at / "out", at / "bin"
    folder.mkdir()
    programs.mkdir()
    for number, (missed, whole) in enumerate(zip(lost, ended), 1):
        inside, own = at / "in-the-machine" / f"mch_{number}", folder / str(number)
        inside.mkdir(parents=True)
        own.mkdir()
        text = raw(missed, turns=1000, ended=whole)
        text += "".join("stood " + json.dumps({"processor": one, "turn": 40, "from": 1000.2, "to": 1002.4}) + "\n" for one in range(2))
        (inside / ("traps.txt" if whole else "traps.new")).write_text(text)
        (own / "made.txt").write_text(f"mch_{number}\ndsk_{number}\nnet_{number}\n")
    (folder / "where.txt").write_text("6.18\na processor\na hypervisor below this server: 0\ndead\n")
    (at / "wakes.jsonl").write_text(json.dumps({"boot": "dead", "utc": 1001, "went_on": True}) + "\n")
    (programs / "vx").write_text(VX_OF_THREE)
    (programs / "vx").chmod(0o755)
    env = dict(os.environ, PATH=f"{programs}:{os.environ['PATH']}", AT=str(at), WAKES=str(at / "wakes.jsonl"), WAIT="2")

    def ordered(what):
        (at / "calls").write_text("")
        done = subprocess.run(["bash", SCRIPT, what, folder], env=env, capture_output=True, text=True, timeout=60)
        return done, [call for call in (at / "calls").read_text().splitlines() if not call.startswith("machine exec")]

    return ordered


def away(*numbers):
    return [call.replace("_1", f"_{number}") for number in numbers for call in AWAY]


@pytest.mark.parametrize("lost, code, last", [
    (((), (), ()), 0, "RIGHT none of 3 machines missed anything"),
    (((), (), ((0, "busy", 900, 1, 91), (1, "quiet", 900, 1, 22))), 1,
     "WRONG 1 of 3 machines missed something; machine 3, mch_3, in turn 900"),
    ((((1, "busy", 60, 1, 91),), (), ((0, "busy", 900, 1, 91),)), 1,
     "WRONG 2 of 3 machines missed something; machine 1, mch_1, in turn 60; machine 3, mch_3, in turn 900"),
])
def test_each_of_more_machines_is_judged_by_itself(tmp_path, lost, code, last):
    done, calls = of_three(tmp_path, lost)("end")
    assert (done.returncode, calls) == (code, away(1, 2, 3)), done.stdout + done.stderr
    assert done.stdout.splitlines()[-1] == last


def test_one_of_more_machines_without_an_answer_is_no_answer(tmp_path):
    ordered = of_three(tmp_path, lost=((), (), ((0, "busy", 900, 1, 91),)), ended=(True, False, True))
    done, calls = ordered("end")
    assert (done.returncode, calls) == (2, away(1, 3)), done.stdout + done.stderr
    assert done.stdout.splitlines()[-1] == ("INCOMPLETE 1 of 3 machines gave no answer; machine 2, mch_2. "
                                            "1 of 3 machines missed something; machine 3, mch_3, in turn 900")
    # What is gone already is not asked for again.
    done, calls = ordered("away")
    assert (done.returncode, calls) == (0, away(2)), done.stdout + done.stderr


def started(at, *words, left=8192, **env):
    programs, module = at / "bin", at / "module"
    (module / "parameters").mkdir(parents=True)
    programs.mkdir()
    (module / "parameters/crash_kept").write_text("")
    (module / "srcversion").write_text("0123\n")
    (at / "loaded").write_text("1\n")
    said = {"region": left and {"left": left << 20, "may_take": 0}}
    for name, text in (("vx", MAKES), ("raise", f"#!/bin/bash\necho '{json.dumps(said)}'\n"), ("virtax-worker", "#!/bin/bash\n"),
                       ("virtax-vmm", "#!/bin/bash\n")):
        (programs / name).write_text(text)
        (programs / name).chmod(0o755)
    env = dict(os.environ, PATH=f"{programs}:{os.environ['PATH']}", AT=str(at), MODULE=str(module), LOADED=str(at / "loaded"), **env)
    done = subprocess.run(["bash", SCRIPT, "start", "dsk_0", at / "out", *words], env=env, capture_output=True, text=True, timeout=60)
    calls = (at / "calls").read_text() if (at / "calls").exists() else ""
    # Behind the program come the turns, and the one with a write left out.
    return done, re.findall(r"^\s*(?:.* )?(\d+) (\d+)$", calls, re.M)


def test_one_machine_has_the_folder_for_itself(tmp_path):
    done, made = started(tmp_path, PLANTED="2500")
    assert (done.returncode, made) == (0, [("3000", "2500")]), done.stdout + done.stderr
    assert done.stdout == "machine-1 is protected: 0x1 2\n"
    assert (tmp_path / "out/made.txt").read_text() == "machine-1\ndisk-1\nnetwork-1\n"


def test_only_the_last_of_more_machines_gets_the_planted_loss(tmp_path):
    done, made = started(tmp_path, "4000", "3", left=2560, PLANTED="2500")
    assert (done.returncode, made) == (0, [("4000", "0"), ("4000", "0"), ("4000", "2500")]), done.stdout + done.stderr
    assert done.stdout == "3 machines are protected: machine-1 machine-2 machine-3\n"
    assert (tmp_path / "out/3/made.txt").read_text() == "machine-3\ndisk-3\nnetwork-3\n"


@pytest.mark.parametrize("left, says", [
    (2559, "3 machines take 1536 MiB of the kept region and have to leave 1024 MiB free, and 2559 MiB are free"),
    (None, "not how much of the kept region is free"),
])
def test_machines_that_do_not_fit_are_not_made(tmp_path, left, says):
    done, made = started(tmp_path, "4000", "3", left=left)
    assert (done.returncode, made) == (2, []) and says in done.stderr, done.stdout + done.stderr
    assert not (tmp_path / "out").exists()
