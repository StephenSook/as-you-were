# SPDX-License-Identifier: Apache-2.0
"""The tables of results/again/guilty are what the raw files say, and the judge of tests/rounds/guilty.sh says yes to both rounds."""
import json
import lzma
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "results/again/guilty"
TEXT = (PAGE / "README.md").read_text(encoding="utf-8")
MACHINES = "asks", "other-1", "other-2"
KINDS = "machine", "interrupt"


def heard(kind, machine):
    return [json.loads(line) for line in (PAGE / kind / f"heard-{machine}.jsonl").read_text().splitlines()]


@pytest.mark.parametrize("kind", KINDS)
def test_the_judge_says_yes(kind, tmp_path):
    folder = tmp_path / kind
    shutil.copytree(PAGE / kind, folder)
    (folder / "console.txt").write_bytes(lzma.open(folder / "console.txt.xz").read())
    judge = [sys.executable, "-I", ROOT / "tests/rounds/next/guilty/judge.py"]
    done = subprocess.run([*judge, kind, folder], capture_output=True, text=True)
    assert (done.returncode, done.stdout) == (0, "as it has to be\n"), done.stdout
    # And no to the other one: it does not say yes to everything.
    other, = set(KINDS) - {kind}
    assert subprocess.run([*judge, other, folder], capture_output=True, text=True).returncode == 1


@pytest.mark.parametrize("kind", KINDS)
def test_the_table_of_silences(kind):
    for machine in MACHINES:
        cells = [", ".join(f"{row['seconds']:.2f}" for row in heard(kind, machine) if row["kind"] == way and "silent_from" in row) for way in ("ask", "tell")]
        down = kind == "machine" and machine == "asks"
        assert f"| `{kind}` | `{machine}` | {cells[0]} | {cells[1]} | {'down' if down else 'goes on'} |" in TEXT
        assert [len(cell.split(", ")) for cell in cells] == [2 if down else 3] * 2


def test_the_first_silence_and_the_later_ones():
    rows = [[row["seconds"] for row in heard(kind, machine) if row["kind"] == way and "silent_from" in row]
            for kind in KINDS for machine in MACHINES for way in ("ask", "tell")]
    later = [seconds for row in rows for seconds in row[1:]]
    assert {f"{row[0]:.0f}" for row in rows} == {"4"} and "The first crash took about 4 s in both rounds" in TEXT
    assert f"the later ones {min(later):.1f} to {max(later):.1f} s" in TEXT


def test_what_the_server_said():
    waiting = json.loads((PAGE / "machine/asks.json").read_text())["waiting"]
    assert waiting in " ".join(line.removeprefix("> ") for line in TEXT.splitlines())
    for kind in KINDS:
        status = (PAGE / kind / "status.txt").read_text()
        assert "protected against a crash of this server's Linux: yes" in status
        assert "3 of 4 processors run" in status and "254 MiB of its memory stay away" in status


def test_the_programs_are_those_of_the_joined_build():
    server = (PAGE.parent / "first-crash/joined/server.txt").read_text()
    for kind in KINDS:
        lines = (PAGE / kind / "programs.txt").read_text().splitlines()
        assert len(lines) == 5 and all(re.sub(r"  (raise)", r"  /usr/lib/raise/\1", line, count=1) in server for line in lines)
