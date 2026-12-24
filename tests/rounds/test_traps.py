# SPDX-License-Identifier: Apache-2.0
"""What traps.py makes of the numbers. That it counts at all is shown by a planted loss in a machine (traps.sh)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

import traps

HERE = Path(__file__).resolve().parent


def raw(lost=(), processors=2, turns=100, ended=True):
    """What a machine says. `lost` has (processor, kind, turn, traps lost, of so many)."""
    lines = ["begin " + json.dumps({"processors": processors, "turns": turns})]
    for processor, kind, turn, away, of in lost:
        lines.append("lost " + json.dumps({"processor": processor, "kind": kind, "turn": turn, "lost": away, "of": of}))
    for processor in range(processors if ended else processors - 1):
        for kind in traps.KINDS:
            own = [away for at, which, _, away, _ in lost if (at, which) == (processor, kind)]
            lines.append("end " + json.dumps({"processor": processor, "kind": kind, "turns": turns, "with_loss": len(own),
                                              "lost": sum(own), "odd": 0}))
    return "\n".join(lines) + "\n"


def test_turns_are_counted_by_kind():
    said = traps.read(raw([(0, "busy", 3, 1, 91), (1, "busy", 7, 10, 91), (1, "quiet", 9, 2, 22)]))
    assert said == {"busy": {"turns": 200, "with_loss": 2, "bursts": 1}, "quiet": {"turns": 200, "with_loss": 1, "bursts": 0}}


@pytest.mark.parametrize("away, bursts", [(9, 0), (10, 1)])
def test_a_burst_is_more_than_a_tenth_of_the_turn(away, bursts):
    assert traps.read(raw([(0, "busy", 3, away, 91)]))["busy"]["bursts"] == bursts


@pytest.mark.parametrize("text, why", [
    ("", "nothing"),
    (raw(ended=False), "processor 1"),
    (raw([(0, "busy", 3, 1, 91)]).replace('"with_loss": 1', '"with_loss": 2'), "2 turns with a loss and names 1"),
    (raw(turns=100).replace('"kind": "quiet", "turns": 100', '"kind": "quiet", "turns": 99'), "99 of 100"),
])
def test_what_is_not_whole_is_refused(text, why):
    with pytest.raises(ValueError, match=why):
        traps.read(text)


def test_the_chance_of_a_difference():
    # Four of four against none of four: 1 of the 70 ways to draw them.
    assert traps.chance(4, 4, 0, 4) == pytest.approx(1 / 70)
    assert traps.chance(0, 4, 4, 4) == pytest.approx(1)


@pytest.mark.parametrize("ours, code, says", [
    ([], 0, "not more often"),
    ([(0, "busy", turn, 1, 91) for turn in range(9)], 1, "busy turns with a loss: MORE OFTEN"),
    ([(0, "quiet", turn, 9, 22) for turn in range(9)], 1, "quiet turns that lost more than a tenth: MORE OFTEN"),
])
def test_the_first_is_held_against_the_others(tmp_path, ours, code, says):
    files = [tmp_path / name for name in ("ours.txt", "plain-1.txt", "plain-2.txt")]
    for file, text in zip(files, (raw(ours), raw(), raw())):
        file.write_text(text)
    done = subprocess.run([sys.executable, "-I", HERE / "traps.py", "sum", *files], capture_output=True, text=True)
    assert (done.returncode, says in done.stdout) == (code, True), done.stdout + done.stderr


def test_a_file_that_is_not_whole_gives_no_answer(tmp_path):
    (tmp_path / "a.txt").write_text(raw())
    (tmp_path / "b.txt").write_text(raw(ended=False))
    done = subprocess.run([sys.executable, "-I", HERE / "traps.py", "sum", tmp_path / "a.txt", tmp_path / "b.txt"],
                          capture_output=True, text=True)
    assert done.returncode == 2 and "INCOMPLETE" in done.stdout, done.stdout + done.stderr
