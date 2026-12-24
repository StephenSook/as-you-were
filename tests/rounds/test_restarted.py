# SPDX-License-Identifier: Apache-2.0
import copy
import json
from pathlib import Path
import subprocess
import sys

import pytest

JUDGE = Path(__file__).parent / "next" / "restarted.py"
MACHINES = ["mch_1", "mch_2", "mch_3"]


def judged(tmp_path, change=lambda time, before, after: None, times=2):
    (tmp_path / "wanted").write_text(f"{times} 3\n")
    (tmp_path / "machines").write_text("\n".join(MACHINES) + "\n")
    for time in range(1, times + 1):
        starts = {machine: f"start-{time}-{machine}" for machine in MACHINES}
        before = dict(boot=f"first-{time}", died="", starts=starts, waits=[], loaded="0",
                      held={machine: [f"region-{number}"] for number, machine in enumerate(MACHINES, 1)})
        after = dict(copy.deepcopy(before), boot=f"second-{time}", died=f"first-{time}", loaded="1")
        change(time, before, after)
        for name, what in ("before", before), ("after", after):
            if what:
                (tmp_path / f"{name}-{time}.json").write_text(json.dumps(what))
    run = subprocess.run([sys.executable, "-I", JUDGE, tmp_path], capture_output=True, text=True)
    return run.returncode, run.stdout


def test_all_went_on(tmp_path):
    code, said = judged(tmp_path)
    assert (code, said.splitlines()[-1]) == (0, "2 of 2 as it has to be"), said


def in_second(change):
    """Only the second of the two is wrong."""
    return lambda time, before, after: change(before, after) if time == 2 else None


@pytest.mark.parametrize("change, why", [
    # As it was seen: the old piece of one machine has the name that another one got after the restart.
    (lambda before, after: before["held"].update(mch_2=["region-3", "region-2"]), "the record gives region-3 to 2 machines"),
    (lambda before, after: after.update(waits=["mch_2.json", "mch_3.json"]), "the worker did not take mch_2 back; the worker did not take mch_3"),
    (lambda before, after: before["held"].pop("mch_1"), "the record has no memory for mch_1"),
    (lambda before, after: after["starts"].update(mch_3=""), "mch_3 does not answer after the crash"),
    (lambda before, after: after["starts"].update(mch_3="new"), "mch_3 is another start after the crash"),
    (lambda before, after: before["starts"].update(mch_1=""), "mch_1 did not start again after the restart"),
    (lambda before, after: before["starts"].pop("mch_1"), "not all machines were asked"),
    (lambda before, after: after.update(died=""), "names none"),
    (lambda before, after: after.update(died="first-1"), "the crash was that of first-2, and the Linux after it names first-1"),
    (lambda before, after: before.update(died="first-1"), "the restart was not a usual one"),
    (lambda before, after: before.update(loaded="1"), "no second Linux waited before the crash"),
    (lambda before, after: [one["starts"].update(mch_1="start-1-mch_1") for one in (before, after)], "1 machines were not started anew"),
    (lambda before, after: after.pop("waits"), "KeyError: 'waits'"),
    (lambda before, after: after.clear(), "after-2.json"),
])
def test_one_that_is_wrong_is_named(tmp_path, change, why):
    code, said = judged(tmp_path, in_second(change))
    assert code == 1 and said.splitlines()[-1] == "1 of 2 as it has to be", said
    assert said.startswith("1: 3 machines went on") and why in said, said


def test_nothing_is_not_enough(tmp_path):
    assert judged(tmp_path, times=0)[0] == 1
