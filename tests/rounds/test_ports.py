# SPDX-License-Identifier: Apache-2.0
"""Who may reach the machines of the programs that ask virtax for a port themselves. A port that is made without --from is open to
every address, whatever the server's firewall says. So on a real server virtax itself has to let in the one who asks and no other,
and a program that does not know who asks is for virtual servers alone, whose addresses are private ones. stock.py and run.py have
tests of their own for this. Nothing here is a server: what a program would ask of virtax is written down."""
from pathlib import Path
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.append(str(HERE.parent / "hundred"))  # Last: both folders have a page.py, and here the one beside this file is meant.
import away  # noqa: E402
import away_crash  # noqa: E402
import elsewhere  # noqa: E402
import loop  # noqa: E402
import move_crash  # noqa: E402

PAIR = ["--from", "61", "--to", "62"]
PROGRAMS = {  # and its words for two virtual servers
    "elsewhere.py": (elsewhere, PAIR),
    "away.py": (away, [*PAIR, "--seed", "1", "--settle", "0"]),
    "away_crash.py": (away_crash, [*PAIR, "--seed", "1"]),
    "move_crash.py": (move_crash, [*PAIR, "--seed", "1", "--step", "paused"]),
    "loop.py": (loop, ["--servers", "61", "62"]),
}
EACH = pytest.mark.parametrize("name", PROGRAMS)


def begun(name, monkeypatch, folder, *more, rig=None):
    """The words with which the program would begin its round."""
    program, words = PROGRAMS[name]
    asked = []
    monkeypatch.setenv("AYW_RIG", rig) if rig else monkeypatch.delenv("AYW_RIG", raising=False)
    monkeypatch.setattr(program, "run", lambda _, args: asked.append(args) or 0)
    monkeypatch.setattr(sys, "argv", [name, "run", str(folder), *words, *more])
    program.main()
    return asked.pop()


@EACH
@pytest.mark.parametrize("more, desk", [([], "63"), (["--desk", "64"], "64")])
def test_a_round_begins_on_virtual_servers(name, more, desk, monkeypatch, tmp_path):
    assert begun(name, monkeypatch, tmp_path, *more).desk == desk


@EACH
@pytest.mark.parametrize("rig, more", [
    (None, ["--desk", "192.0.2.4"]), (None, ["--desk", "one.example"]), (None, ["--desk", ""]), ("metal", [])])
def test_no_round_where_vx_would_ask_a_real_server(name, rig, more, monkeypatch, tmp_path):
    """The port is made where vx is, so that server counts as much as the two that the round is about."""
    with pytest.raises(SystemExit) as refused:
        begun(name, monkeypatch, tmp_path, *more, rig=rig)
    assert refused.value.code == 2
