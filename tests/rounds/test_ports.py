# SPDX-License-Identifier: Apache-2.0
"""Who may reach the machines of the programs that ask virtax for a port themselves. A port that is made without --from is open to
every address, whatever the server's firewall says. So on a real server virtax itself has to let in the one who asks and no other,
and a program that does not know who asks is for virtual servers alone, whose addresses are private ones. stock.py and run.py have
tests of their own for this. Nothing here is a server: what a program would ask of virtax is written down."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace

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


class Reached(Exception):
    """The program went on: past its look at who may reach the port."""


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


@pytest.mark.parametrize("blocks, open_to_all", [
    (["192.168.88.71/32"], False), (["198.18.160.70/32", "fd00::7/128"], False),
    (["8.8.8.8/32"], True), (["192.168.88.71/32", "8.8.8.0/24"], True), (["0.0.0.0/0"], True), (["2600::7/128"], True)])
def test_follow_opens_no_port_at_an_address_of_the_open_internet(blocks, open_to_all, monkeypatch):
    """It runs in the server and opens ports without --from. It ends before its first change there."""
    asked = []

    def run(command, **_):
        asked.append(command)
        if command[0] != "vx":
            raise Reached
        return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps(dict(
            machines=[dict(id="mch_1", phase="running", shape=dict(devices=[dict(kind="net", name="eth0", network="net_1")]))],
            ranges=[dict(name="ports", blocks=blocks)])))

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(sys, "argv", ["follow.py", "20", ""])
    with pytest.raises(SystemExit if open_to_all else Reached) as ended:
        runpy.run_path(str(HERE / "follow.py"))
    assert not open_to_all or "open internet" in str(ended.value.code)
    assert [command[1] for command in asked if command[0] == "vx"] == ["machine", "range"]
