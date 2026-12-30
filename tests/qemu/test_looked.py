"""The checks that raise asks say at their end that they came there. One that is empty or cut off ends with 0 as well."""

import os
import pathlib
import re
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
INSTALL = ROOT / "raise/install"
SERVER = (ROOT / "raise/arm/src/server.rs").read_text()
NAMES = dict(re.findall(r'^const (\w+): &str = "/usr/lib/raise/([\w-]+\.sh)";$', SERVER, re.M))
# Those that raise takes for a check, in whatever way it calls them.
CHECKS = sorted(NAMES[name] for name in set(re.findall(r"\bscript\(([A-Z]+)\)", SERVER)))
WORD = "to the end"


def test_raise_asks_six_of_them():
    assert CHECKS == ["apic.sh", "came-up.sh", "dumps.sh", "kept.sh", "processor.sh", "size.sh"]


@pytest.mark.parametrize("name", CHECKS)
def test_its_last_line_is_the_one_that_raise_reads(name):
    lines = (INSTALL / name).read_text().splitlines()
    assert lines[-1].endswith('[ -z "${RAISE_LOOKED:-}" ] || echo "$RAISE_LOOKED"')
    assert sum("RAISE_LOOKED" in line for line in lines) == 1


@pytest.fixture
def seen(tmp_path):
    """A server on which these two find nothing wrong."""
    (tmp_path / "proc").mkdir()
    (tmp_path / "proc/cpuinfo").write_text("model name\t: one\nflags\t\t: svm constant_tsc nonstop_tsc xsave\n")
    parameters = tmp_path / "sys/module/kvm_amd/parameters"
    parameters.mkdir(parents=True)
    (parameters / "avic").write_text("N\n")
    return tmp_path


def asked(script, seen, **more):
    env = {"PATH": os.environ["PATH"], "SEEN": str(seen), **more}
    done = subprocess.run(["bash", script, "check"], capture_output=True, text=True, env=env)
    return done.returncode, done.stdout


@pytest.mark.parametrize("name", ["processor.sh", "apic.sh"])
def test_only_a_whole_one_says_the_word(name, seen):
    whole = (INSTALL / name).read_text()
    assert asked(INSTALL / name, seen) == (0, "")
    assert asked(INSTALL / name, seen, RAISE_LOOKED=WORD) == (0, f"{WORD}\n")
    lines, silent = whole.splitlines(keepends=True), 0
    for count in range(len(lines)):
        cut = seen / "cut.sh"
        cut.write_text("".join(lines[:count]))
        code, said = asked(cut, seen, RAISE_LOOKED=WORD)
        assert WORD not in said, count
        silent += code == 0
    # That is what raise took for a server on which all is right.
    assert silent > 0


@pytest.mark.parametrize("broken", [None, "find", "grep", "sed", "sort"])
def test_units_that_were_not_looked_at_are_no_good_ones(tmp_path, broken):
    programs = {"systemctl": "echo masked"} | ({broken: "exit 2"} if broken else {})
    for name, does in programs.items():
        (tmp_path / name).write_text(f"#!/bin/sh\n{does}\n")
        (tmp_path / name).chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}"}
    done = subprocess.run(["bash", INSTALL / "dumps.sh", "others"], capture_output=True, text=True, env=env)
    assert (done.returncode, done.stdout.count("NOT PROTECTED: ")) == ((1, 1) if broken else (0, 0)), done.stdout


def test_one_with_a_reason_does_not_say_it(seen):
    (seen / "sys/module/kvm_amd/parameters/avic").write_text("Y\n")
    code, said = asked(INSTALL / "apic.sh", seen, RAISE_LOOKED=WORD)
    assert (code, said.count("NOT PROTECTED: "), WORD in said) == (1, 1, False)
