"""Does the judge of `still.sh steps` see what is wrong? It gets a run that is right, and the same one with one thing changed."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent / "still"
LIST = [line.split() for line in (HERE / "steps.txt").read_text().splitlines() if line and line[0] != "#"]
ENDS = {step: ends for step, _, _, ends in LIST}
WAKE = dict(boot="b1", went_on=True, reasons=[], processors=3)


def run():
    """Each step as it has to end: before the last of them the server is not protected yet."""
    return {step: [1, "yes" if step == "end" else "no", ends, [WAKE] if ends == "back" else []] for step, ends in ENDS.items()}


def judged(folder, steps, *names):
    lines = ""
    for step, (planted, said, after, wakes) in steps.items():
        lines += f"{step}: planted {planted}, said before: {said}, then: {after}, has to be: {ENDS[step]}\n"
        (folder / f"{step}.wake.jsonl").write_text("".join(json.dumps(wake) + "\n" for wake in wakes))
    (folder / "steps.txt").write_text(lines)
    done = subprocess.run([sys.executable, "-I", HERE / "steps.py", folder, *names], capture_output=True, text=True)
    assert done.returncode in (0, 1) and not done.stderr, done.stderr
    return done.returncode, done.stdout


def test_a_run_that_is_right(tmp_path):
    code, said = judged(tmp_path, run())
    assert code == 0 and f"{len(LIST)} as it has to be, 0 wrong" in said, said


def test_a_server_that_always_says_that_it_is_not_protected(tmp_path):
    steps = {step: [planted, "no", after, wakes] for step, (planted, _, after, wakes) in run().items()}
    code, said = judged(tmp_path, steps)
    assert code == 1 and "end: WRONG, it did not say that it was protected" in said, said


@pytest.mark.parametrize("step, at, what, why", [
    ("list", 0, 0, "not one planted crash"),
    ("list", 1, "", "nobody knows what it said before"),
    ("list", 1, "yes", "it said that it was protected, and it was not"),
    ("loaded", 1, "yes", "it said that it was protected before all was done"),
    ("unlisted", 1, "yes", "it said that it was protected before all was done"),
    ("loaded", 2, "restarted", "it ended in another way"),
    ("list", 2, "back", "it ended in another way"),
    ("loaded", 3, [], "0 records of the Linux that woke"),
    ("loaded", 3, [WAKE, WAKE], "2 records of the Linux that woke"),
    ("loaded", 3, [WAKE | dict(went_on=False, reasons=["a processor did not answer"])], "the Linux that woke did not go on"),
    ("loaded", 3, [WAKE | dict(reasons=["a processor did not answer"])], "the Linux that woke did not go on"),
    ("list", 3, [WAKE | dict(went_on=False)], "a second Linux woke where none was loaded"),
])
def test_what_is_wrong_is_seen(tmp_path, step, at, what, why):
    steps = run()
    steps[step][at] = what
    code, said = judged(tmp_path, steps)
    assert code == 1 and f"{step}: WRONG, {why}" in said, said


def test_a_step_that_is_missing(tmp_path):
    steps = run()
    del steps["memory"]
    code, said = judged(tmp_path, steps)
    assert code == 1 and "memory: WRONG, it was not run" in said, said
    assert judged(tmp_path, {"end": run()["end"]}, "end")[0] == 0


def test_an_empty_folder_shows_nothing(tmp_path):
    (tmp_path / "steps.txt").write_text("")
    done = subprocess.run([sys.executable, "-I", HERE / "steps.py", tmp_path], capture_output=True, text=True)
    assert done.returncode == 1


def test_half_a_line(tmp_path):
    judged(tmp_path, run())
    (tmp_path / "steps.txt").write_text((tmp_path / "steps.txt").read_text()[:-10])
    done = subprocess.run([sys.executable, "-I", HERE / "steps.py", tmp_path], capture_output=True, text=True)
    assert done.returncode == 1 and "cannot be read" in done.stdout
