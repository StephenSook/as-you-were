"""The check of layers.sh, fed with recorded rounds and with the same rounds spoiled in one place each."""
from pathlib import Path
import shutil
import subprocess

import pytest

ROUNDS = Path(__file__).parent
RECORDED = ROUNDS.parents[1] / "results/module/layers"
SAME = sorted(path.parent for path in RECORDED.glob("*/meta.json") if "changed" not in path.parent.name)
CHANGED = sorted(path.parent for path in RECORDED.glob("*changed*/meta.json"))


def said(*folders):
    ran = subprocess.run(["bash", ROUNDS / "layers.sh", "check", *folders], capture_output=True, text=True)
    return ran.returncode, ran.stdout


def spoiled(tmp_path, name, old, new, sealed=True):
    """A copy of a good round in which `old` is `new`, once."""
    out = shutil.copytree(SAME[0], tmp_path / "round")
    text = (out / name).read_text()
    assert old in text
    (out / name).write_text(text.replace(old, new, 1))
    if sealed:
        files = sorted(path.name for path in out.iterdir() if path.name != "SHA256SUMS")
        sums = subprocess.run(["sha256sum", "--", *files], cwd=out, capture_output=True, text=True, check=True)
        (out / "SHA256SUMS").write_text(sums.stdout)
    return out


def line(name, number):
    lines = [one for one in (SAME[0] / name).read_text().splitlines() if one.startswith("virtax-sum: ")]
    return lines[number]


def test_recorded():
    assert len(SAME) >= 2 and CHANGED
    code, text = said(*SAME)
    assert code == 0 and text.count("SAME ") == len(SAME)
    code, text = said(*CHANGED)
    assert code == 1 and text.count("DIFFERS ") == len(CHANGED)


def other(one):
    return one[:-1] + ("0" if one[-1] != "0" else "1")


@pytest.mark.parametrize("name, number, code, word", [
    ("console.txt", 0, 1, "region-1 differs"),
    ("console.txt", 9, 1, "differs"),
    ("before-1.txt", 4, 2, "the memory still changed before the crash"),
])
def test_one_digit(tmp_path, name, number, code, word):
    one = line(name, number)
    got, text = said(spoiled(tmp_path, name, one, other(one)))
    assert got == code and word in text


@pytest.mark.parametrize("name, old, new, code, word", [
    ("console.txt", line("console.txt", 3) if SAME else "", "", 1, "is not there"),
    ("console.txt", "found true", "found false", 1, "does not say that it found the machines"),
    ("console.txt", "virtax-sums: 10 regions, ", "virtax-sums: 11 regions, ", 1, "in place of"),
    ("console.txt", "layers: done", "layers: a failure: it stopped\nlayers: done", 1, "a failure"),
    ("console.txt", "layers: done", "", 2, "did not come to its end"),
    ("console.txt", "Kernel panic - not syncing: sysrq triggered crash", "Kernel panic - not syncing: Oops", 2, "0 of them planted"),
    ("machines.txt", "machine=", "# ", 2, "9 machines were made"),
    ("state.txt", "armed", "off", 2, "the region was not used"),
    ("before-2.txt", "found false", "found true", 2, "how much the module held"),
])
def test_one_place(tmp_path, name, old, new, code, word):
    got, text = said(spoiled(tmp_path, name, old, new))
    assert got == code and word in text


def test_a_file_changed_later(tmp_path):
    one = line("console.txt", 0)
    code, text = said(spoiled(tmp_path, "console.txt", one, other(one), sealed=False))
    assert code == 2 and "a file was changed" in text


def test_a_death_of_the_server_counts_for_nothing(tmp_path):
    out = spoiled(tmp_path, "state.txt", "armed", "armed")
    (out / "faults.txt").write_text("app: segfault at a12 ip ab error 46 in libc\n")
    (out / "SHA256SUMS").unlink()
    files = sorted(path.name for path in out.iterdir())
    sums = subprocess.run(["sha256sum", "--", *files], cwd=out, capture_output=True, text=True, check=True)
    (out / "SHA256SUMS").write_text(sums.stdout)
    code, text = said(out)
    assert code == 3 and "INVALID" in text
