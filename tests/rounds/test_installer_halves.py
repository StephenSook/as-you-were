# SPDX-License-Identifier: Apache-2.0
"""The page of the two runs of tests/qemu/install.sh with a crash between the two halves of a step, against its files."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "results/installer-halves"
PAGE = " ".join((HERE / "README.md").read_text(encoding="utf-8").split())
NEW = ("a further installation writes the copy again, from what it noted before it changed anything",
       "and names the dump tool again, which was on before us",
       "and the kernel answers its own errors as before us, before the next start too")
OLD = ("settings, mounts, units and drivers are those from before", "the dump tool has its own second Linux again")


def lines(name):
    return (HERE / name).read_text(encoding="utf-8").splitlines()


def end(name):
    """The test's own count at the end of a file: how many checks passed and how many failed."""
    found = [line for line in lines(name) if re.fullmatch(r"install: \d+ ok, \d+ failed", line)]
    assert len(found) == 1, name
    return tuple(int(n) for n in re.findall(r"\d+", found[0]))


def said(name, word):
    """The checks of a file that ended so ('ok' or 'FAIL'), by their names."""
    return [line[len(word):].strip() for line in lines(name) if line.startswith(word + " ")]


def test_the_counts_are_those_of_the_files():
    red, green = end("red.txt"), end("green.txt")
    assert (red, green) == ((354, 5), (359, 0))
    assert f"| {red[0]} ok, {red[1]} failed | `red.txt` |" in PAGE
    assert f"| {green[0]} ok, {green[1]} failed | `green.txt` |" in PAGE
    assert f"All {green[0]} checks passed" in PAGE


def test_the_five_that_failed_before_the_repairs():
    failed = said("red.txt", "FAIL")
    assert sorted(failed) == sorted(NEW + OLD)
    for name in NEW + OLD:
        assert f'"{name}"' in PAGE, name
    assert "Three of the five checks that failed are the new ones" in PAGE


def test_all_of_them_passed_with_the_repairs():
    passed = said("green.txt", "ok")
    assert not said("green.txt", "FAIL")
    for name in NEW + OLD:
        assert name in passed, name


def test_the_new_checks_are_those_of_the_test():
    script = (ROOT / "tests/qemu/install.sh").read_text(encoding="utf-8")
    for name in NEW:
        assert re.search(r"check '\s*" + re.escape(name) + "'", script), name
    assert "== a crash in the second after a step" in lines("red.txt")


def test_what_the_old_installer_left_after_its_removal():
    red = "\n".join(lines("red.txt"))
    # After the removal and a restart: the dump tool was still masked, and one answer of the kernel was another.
    assert "> kdump-tools.service                          masked          enabled" in red
    assert "> systemd/system/kdump-tools.service /dev/null" in red
    assert "< panic_on_oops:1\n---\n> panic_on_oops:0" in red
    assert "still masked by its link to `/dev/null`, and `panic_on_oops` was 0 where it had been 1" in PAGE
    # Before the next start the kernel kept our values.
    assert "  wanted: hardlockup_panic:0 panic:0 panic_on_oops:1\n  got:    hardlockup_panic:1 panic:10 panic_on_oops:1" in red
    assert "`panic` was 10 and `hardlockup_panic` 1, where both had been 0" in PAGE
    # The dump tool had no second Linux of its own: /sys/kernel/kexec_crash_loaded said 0.
    assert "  wanted: 1 1\n  got:    0 1" in red


def test_the_times_of_the_runs():
    runs = lines("runs.txt")
    assert "install: 354 ok, 5 failed" in runs and "install: 359 ok, 0 failed" in runs
    assert not [line for line in runs if re.search(r"\d+\.\d+\.\d+\.\d+", line)]
