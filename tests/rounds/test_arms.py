"""The table of the two arms: it says what the raw files say, and nothing where there are none."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent.parent


def arms(root, *words):
    return subprocess.run([sys.executable, "-I", root / "tests/rounds/arms.py", *words], capture_output=True, text=True)


def copy(folder):
    (folder / "tests/rounds").mkdir(parents=True)
    for name in ("arms.py", "plain.py"):
        shutil.copy(ROOT / "tests/rounds" / name, folder / "tests/rounds")
    for name in ("plain-1", "plain-calm"):
        shutil.copytree(ROOT / "results" / name, folder / "results" / name)
    shutil.copy(ROOT / "README.md", folder)
    return folder


def test_the_readme_says_what_the_rounds_show():
    run = arms(ROOT, "readme", "--check")
    assert run.returncode == 0, run.stderr


def test_another_set_of_rounds_makes_another_table(tmp_path):
    root = copy(tmp_path)
    assert "something else than the raw files" in arms(root, "readme", "--check").stderr
    assert arms(root, "readme").returncode == 0
    said = (root / "README.md").read_text(encoding="utf-8")
    assert "| Rounds counted                            | 1 " in said, "the calm round is none, and there is one more"
    assert arms(root, "readme", "--check").returncode == 0
    (root / "README.md").write_text(said.replace("| reset ", "| kept  "), encoding="utf-8")
    assert arms(root, "readme", "--check").returncode == 1


def test_a_round_that_shows_nothing_makes_no_table(tmp_path):
    root = copy(tmp_path)
    with open(root / "results/plain-1/caller.jsonl", "a") as out:
        out.write("{}\n")
    run = arms(root, "show", root / "results/plain-1")
    assert run.returncode == 1 and "changed since the round" in run.stderr and not run.stdout


def test_our_arm_is_empty_until_there_is_a_round_of_it():
    said = arms(ROOT, "show", ROOT / "results/plain-1").stdout.splitlines()
    assert len(said) == 7 and all(line.endswith("| not in this release yet |") for line in said[2:])
