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
OWN, OPEN = "192.168.88.71", "8.8.8.8"  # The address of a virtual server, and one that everybody can reach.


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


def ported(name, monkeypatch, folder, address, let=(), callers=(), stays=False):
    """A round up to its port. virtax answers at once: this address, and who is let in. Gives the round, all that it asked of
    `vx port`, and how it ended. With `stays` virtax does not take the port back."""
    program, _ = PROGRAMS[name]
    one, port = getattr(program, "Loop" if program is loop else "Round")(folder, begun(name, monkeypatch, folder)), []
    one.callers = list(callers)

    def vx(*said, **_):
        if said[:2] == ("machine", "get"):  # The first that is asked when there is a port.
            raise Reached
        if said[0] == "port":
            port.append(said)
            if stays and said[1] == "release":
                raise RuntimeError("vx on a server: exit 1")
        return dict(id=f"{said[0]}-1", ready=True, address=address, port=10000, **{"from": list(let)})

    one.vx = vx
    monkeypatch.setattr(program, "on", lambda *_: "192.0.2.9 40000 192.0.2.1 22")
    for listens in ("Far", "Outside"):
        monkeypatch.setattr(program, listens, lambda *_: SimpleNamespace(start=lambda: None), raising=False)
    with pytest.raises((Reached, ValueError, RuntimeError)) as ended:
        one.neighbour("a", "worker-2") if program is move_crash else one.make("worker-2")
    return one, port, ended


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


@EACH
def test_a_port_at_a_private_address_is_used(name, monkeypatch, tmp_path):
    one, port, ended = ported(name, monkeypatch, tmp_path, OWN)
    assert ended.type is Reached and port == [("port", "allocate", "ports", "tcp", "--to", "machine-1:eth0:8080")]
    assert one.made[-1] == ("port", "release", "port-1")  # What ends a round gives back what is in this list.


@EACH
def test_virtax_is_told_who_the_callers_are(name, monkeypatch, tmp_path):
    let = ["192.0.2.7/32", "2001:db8::7/128"]
    _, (port,), ended = ported(name, monkeypatch, tmp_path, OPEN, let, let)
    assert ended.type is Reached and port[port.index("--to") + 2:] == ("--from", let[0], "--from", let[1])


@EACH
@pytest.mark.parametrize("address, let, callers", [
    (OPEN, [], []),
    (OWN, ["0.0.0.0/0"], []),
    (OPEN, [], ["192.0.2.7/32"]),
    (OPEN, ["192.0.2.7/32", "0.0.0.0/0"], ["192.0.2.7/32"]),
])
def test_a_port_that_is_open_to_others_is_given_back_at_once(name, address, let, callers, monkeypatch, tmp_path):
    """At once, because loop.py leaves all that it made where it is when a round is lost."""
    one, port, ended = ported(name, monkeypatch, tmp_path, address, let, callers)
    assert ended.type is ValueError and "open to others" in str(ended.value)
    assert port[1:] == [("port", "release", "port-1")] and port[1] not in one.made


@EACH
def test_a_port_that_virtax_does_not_take_back_stays_in_the_list(name, monkeypatch, tmp_path):
    one, port, ended = ported(name, monkeypatch, tmp_path, OPEN, stays=True)
    assert ended.type is RuntimeError and one.made[-1] == port[-1] == ("port", "release", "port-1")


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
