"""The table of the two arms: it says what the raw files say, and nothing where there are none."""
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys

from test_judge import unanswered

ROOT = Path(__file__).resolve().parent.parent.parent


def arms(root, *words):
    return subprocess.run([sys.executable, "-I", root / "tests/rounds/arms.py", *words], capture_output=True, text=True)


def copy(folder, release="0.1.18"):
    for name in ("rounds", "qemu"):
        (folder / "tests" / name).mkdir(parents=True)
    (folder / "tests/qemu/virtax.txt").write_text(f"version {release}\n")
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
    assert re.search(r"\| Rounds counted +\| 1 ", said), "the calm round is none, and there is one more"
    assert arms(root, "readme", "--check").returncode == 0
    (root / "README.md").write_text(said.replace("| reset ", "| kept  "), encoding="utf-8")
    assert arms(root, "readme", "--check").returncode == 1


def test_rounds_with_an_earlier_release_of_virtax_are_not_in_the_table(tmp_path):
    root = copy(tmp_path, "0.1.19")
    assert arms(root, "readme").returncode == 0
    said = (root / "README.md").read_text(encoding="utf-8").split("made by")[1].split("end of what")[0]
    assert "with virtax v0.1.19 alone" in said and said.count("| not recorded yet ") == 6
    assert "With virtax v0.1.18, which came before and is not counted above: connection reset, " in said and "rounds counted: 1." in said


def test_one_table_is_for_one_release(tmp_path):
    root = copy(tmp_path)
    shutil.copytree(ROOT / "results/plain-2", root / "results/plain-2")
    meta = root / "results/plain-2/meta.json"
    meta.write_text(meta.read_text().replace("vx 0.1.18, ", "vx 0.1.19, "))
    sums = [f"{hashlib.sha256((meta.parent / line.split()[1].lstrip('*')).read_bytes()).hexdigest()}  {line.split()[1].lstrip('*')}\n"
            for line in (meta.parent / "SHA256SUMS").read_text().splitlines()]
    (meta.parent / "SHA256SUMS").write_text("".join(sums))
    run = arms(root, "show", root / "results/plain-1", root / "results/plain-2")
    assert run.returncode == 1 and "2 releases of virtax" in run.stderr and not run.stdout


def test_a_round_that_shows_nothing_makes_no_table(tmp_path):
    root = copy(tmp_path)
    with open(root / "results/plain-1/caller.jsonl", "a") as out:
        out.write("{}\n")
    run = arms(root, "show", root / "results/plain-1")
    assert run.returncode == 1 and "changed since the round" in run.stderr and not run.stdout


def test_our_arm_is_empty_until_there_is_a_round_of_it(tmp_path):
    root = copy(tmp_path)
    said = arms(root, "show", root / "results/plain-1").stdout.splitlines()
    assert len(said) == 8 and all(line.endswith("| not in this release yet |") for line in said[2:])


OURS = ROOT / "tests/rounds/recorded/ours-365fe78ab"


def test_both_arms_stand_side_by_side():
    said = arms(ROOT, "show", ROOT / "results/plain-0.1.19-1", OURS).stdout.splitlines()
    cells = [[cell.strip() for cell in line.split("|")[2:4]] for line in said[2:]]
    assert cells == [["reset", "kept"], ["starts anew", "goes on"], ["gone", "kept"], ["for good", "7.2"], ["13.5", "6.7"], ["1", "1"]], said


def test_our_arm_alone_stands_beside_the_recorded_rounds():
    said = arms(ROOT, "show", OURS).stdout
    rounds = len([x for x in (ROOT / "results").glob("plain-0.1.19-[0-9]*")])
    assert "| with virtax v0.1.19 alone, recorded |" in said and rounds > 1
    assert re.search(rf"(?m)^\| Rounds counted +\| {rounds} +\| 1 +\|$", said), said
    assert "Recorded: not a round of this computer." in said and "Recorded:" not in arms(ROOT, "show", ROOT / "results/plain-0.1.19-1", OURS).stdout


def test_what_was_not_run_is_not_said_to_be_missing_in_the_release(tmp_path):
    root = copy(tmp_path)
    (root / "tests/qemu/release.txt").touch()
    said = arms(root, "show", root / "results/plain-1").stdout
    assert said.count("| not run here ") == 6 and "release yet" not in said


def test_a_round_of_ours_without_any_answer_is_in_the_table_too(tmp_path):
    lost = unanswered(tmp_path)
    said = arms(ROOT, "show", ROOT / "results/plain-0.1.19-1", OURS, lost).stdout.splitlines()
    cells = [line.split("|")[3].strip() for line in said[2:]]
    assert cells == ["kept, silent", "does not answer, goes on", "gone, kept", "7.2, for good", "6.7, never", "2"], said
