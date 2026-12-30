# SPDX-License-Identifier: Apache-2.0
"""The tables of results/again/guilty are what the raw files say, and the judge of tests/rounds/guilty.sh says yes to both rounds."""
import json
import lzma
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "results/again/guilty"
TEXT = (PAGE / "README.md").read_text(encoding="utf-8")
MACHINES = "asks", "other-1", "other-2"
KINDS = "machine", "interrupt"
UNHEARD = "machine-one-unheard"


def judged(kind, name, tmp_path):
    """What the judge says of this round, if it was one of this kind."""
    folder = tmp_path / name
    if not folder.exists():
        shutil.copytree(PAGE / name, folder)
        (folder / "console.txt").write_bytes(lzma.open(folder / "console.txt.xz").read())
    done = subprocess.run([sys.executable, "-I", ROOT / "tests/rounds/next/guilty/judge.py", kind, folder], capture_output=True, text=True)
    return done.returncode, done.stdout


def heard(kind, machine):
    return [json.loads(line) for line in (PAGE / kind / f"heard-{machine}.jsonl").read_text().splitlines()]


@pytest.mark.parametrize("kind", KINDS)
def test_the_judge_says_yes(kind, tmp_path):
    assert judged(kind, kind, tmp_path) == (0, "as it has to be\n")
    # And no to the other one: it does not say yes to everything.
    other, = set(KINDS) - {kind}
    assert judged(other, kind, tmp_path)[0] == 1


def test_the_judge_says_no_to_the_round_before_and_only_because_one_was_not_heard(tmp_path):
    assert judged("machine", UNHEARD, tmp_path) == (1, "".join(f"WRONG: other-2: {way}: nothing was heard of it\n" for way in ("tell", "ask")))
    assert f"| `{UNHEARD}` | `other-2` | not heard | not heard | not heard |" in TEXT and not heard(UNHEARD, "other-2")


@pytest.mark.parametrize("kind", [*KINDS, UNHEARD])
def test_the_table_of_silences(kind):
    for machine in MACHINES[:2] if kind == UNHEARD else MACHINES:
        cells = [", ".join(f"{row['seconds']:.2f}" for row in heard(kind, machine) if row["kind"] == way and "silent_from" in row) for way in ("ask", "tell")]
        down = kind != "interrupt" and machine == "asks"
        assert f"| `{kind}` | `{machine}` | {cells[0]} | {cells[1]} | {'down' if down else 'goes on'} |" in TEXT
        assert [len(cell.split(", ")) for cell in cells] == [2 if down else 3] * 2


def test_the_first_silence_and_the_later_ones():
    rows = [[row["seconds"] for row in heard(kind, machine) if row["kind"] == way and "silent_from" in row]
            for kind in (*KINDS, UNHEARD) for machine in MACHINES if heard(kind, machine) for way in ("ask", "tell")]
    later = [seconds for row in rows for seconds in row[1:]]
    assert {f"{row[0]:.0f}" for row in rows} == {"4"} and "The first crash took about 4 s in all three rounds" in TEXT
    assert f"the later ones {min(later):.1f} to {max(later):.1f} s" in TEXT


def test_what_the_server_said():
    waiting = json.loads((PAGE / "machine/asks.json").read_text())["waiting"]
    assert waiting in " ".join(line.removeprefix("> ") for line in TEXT.splitlines())
    for kind in (*KINDS, UNHEARD):
        status = (PAGE / kind / "status.txt").read_text()
        assert "protected against a crash of this server's Linux: yes" in status
        assert "3 of 4 processors run" in status and "254 MiB of its memory stay away" in status


def test_when_each_round_began_and_how_long_it_was_heard_afterwards():
    after = []
    for kind in (*KINDS, UNHEARD):
        begun, ended = (int((PAGE / kind / name).read_text()) for name in ("begun", "ended"))
        assert f"[`{kind}`]({kind}), {time.strftime('%H:%M', time.gmtime(begun))} UTC" in TEXT
        after.append(ended - max(json.loads(line)["utc"] for line in (PAGE / kind / "crashes.jsonl").read_text().splitlines()))
    assert f"{min(after)} to {max(after)} s more" in TEXT.replace("\n", " ")


def test_the_machine_that_is_down_is_still_called_running():
    assert json.loads((PAGE / "machine/asks.json").read_text())["phase"] == "running"


def test_the_second_linux_that_lay_directly_behind_the_kept_memory_went_on():
    text = lzma.open(PAGE / "machine/console.txt.xz", "rt", errors="replace").read()
    assert re.findall(r"Kernel command line: elfcorehdr=(0x[0-9a-f]+)", text)[1] == "0x1c0000000"
    assert re.findall(r"raise-first: it went on in a second Linux with (\d) of 3 machines", text) == ["3", "3", "2"]


def test_the_programs_are_those_of_the_joined_build():
    server = (PAGE.parent / "first-crash/joined/server.txt").read_text()
    for kind in (*KINDS, UNHEARD):
        lines = (PAGE / kind / "programs.txt").read_text().splitlines()
        assert len(lines) == 5 and all(re.sub(r"  (raise)", r"  /usr/lib/raise/\1", line, count=1) in server for line in lines)
