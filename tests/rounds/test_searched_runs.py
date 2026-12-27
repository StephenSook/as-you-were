# SPDX-License-Identifier: Apache-2.0
"""died.py, died_alone.py and page.py search all files of a run for the keys of its servers, whatever ended it. The run itself is a
made-up one here. The keys, the search and the end of the program are the real ones."""
import json
from pathlib import Path
import secrets
import subprocess

import pytest

import died
import died_alone
import page
from stock import KEY

SERVERS = (60, 61, 62, 63)
API = "/root/cluster/.virtax-state/api-key"
ONLY_THERE = (API, *(f"/root/cluster/.virtax-state/{name}" for name in ("kek", "node-key", "ca-key.pem")), "/root/.ssh/id_ed25519")
PROGRAMS = {"died": (died, "died.py", "reset"), "page": (page, "page.py", "read"), "died_alone": (died_alone, "died_alone.py")}
NAMES = pytest.mark.parametrize("name", PROGRAMS)


@pytest.fixture
def keys(tmp_path, monkeypatch):
    """The state folder of four servers, as cluster.sh leaves it, and what the fourth one says of virtax' own key."""
    state, made = tmp_path / "state", {name: secrets.token_hex(34) for name in (*ONLY_THERE, *(f"rsa of {n}" for n in SERVERS))}
    for place in ("key", *(f"ayw160-{n}/ssh_host_ed25519_key" for n in SERVERS)):
        path = state / place
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "made here", "-f", path], check=True, stdin=subprocess.DEVNULL)
        made[place] = path.read_text().splitlines()[3]
    monkeypatch.setenv("AYW_STATE", str(state))
    monkeypatch.setenv("AYW_NET", "160")

    def call(rig, action, command, timeout=0):
        name = f"rsa of {rig.number}" if command == "cat /etc/ssh/ssh_host_*_key" else command.removeprefix("cat ")
        assert action == "ssh" and (name not in ONLY_THERE or rig.number == "63")
        return made[name] + "\n"
    monkeypatch.setattr(died.Rig, "call", call)
    return made


@pytest.fixture
def ends(tmp_path, monkeypatch):
    """Runs this program with a run that leaves `text` behind, in the last moment, and ends with `error`. Its exit code and folder."""
    def ended(name, text, error=None):
        program, *words = PROGRAMS[name]
        folder = tmp_path / "run"

        def left(root):
            (root / "console.txt").write_text(f"a line\nsomebody said {text} there\n")
            if error:
                raise error

        def run(args, stack):
            stack.callback(left, args.folder)  # A machine's caller writes until all is taken down.
            return {}

        def one(root, way):
            left(root)
            return dict(login_s=1)
        if name == "died_alone":
            monkeypatch.setenv("ALONE", str(folder))
            monkeypatch.setattr(died, "HIT", died.HIT)  # The program sets it for good.
            monkeypatch.setattr(died_alone, "one", one)
            monkeypatch.setattr(died_alone, "as_expected", lambda found: True)
        else:
            monkeypatch.setattr("sys.argv", [*words, str(folder)])
            monkeypatch.setattr(program, "run", run)
            monkeypatch.setattr(program, "words", lambda found: "as it should be")
            monkeypatch.setattr(program, "as_promised" if name == "died" else "as_it_should_be", lambda found: True)
        return program.main(), folder
    return ended


def said(folder):
    return json.loads((folder / "key-scan.json").read_text())["key_scan"]


@NAMES
def test_a_run_without_a_key_ends_as_it_did(keys, ends, name, capsys):
    code, folder = ends(name, "nothing")
    assert (code, said(folder)) == (0, "checked") and "Keep this folder private" not in capsys.readouterr().out
    assert not [path for path in Path(folder.parent / "state/ayw160-63").iterdir() if path.is_dir()]  # Virtax' key lay there meanwhile.


@NAMES
@pytest.mark.parametrize("which", [*ONLY_THERE, "key", *(f"ayw160-{n}/ssh_host_ed25519_key" for n in SERVERS), "rsa of 60", "rsa of 62"])
def test_a_key_of_each_server_is_found(keys, ends, name, which, tmp_path, capsys):
    with pytest.raises(SystemExit) as end:
        ends(name, keys[which])
    assert (end.value.code, said(tmp_path / "run")) == (KEY, "FOUND")
    assert "the search for keys of these servers says FOUND. Keep this folder private." in capsys.readouterr().out


@NAMES
@pytest.mark.parametrize("error", [RuntimeError("the servers are gone"), KeyboardInterrupt()], ids=["error", "Ctrl+C"])
@pytest.mark.parametrize("leak", [True, False])
def test_a_run_that_breaks_off_is_searched_too(keys, ends, name, error, leak, tmp_path, capsys):
    """What broke it off is told in any case, and a key says more than that."""
    with pytest.raises(SystemExit if leak else type(error)) as end:
        ends(name, keys[API] if leak else "nothing", error)
    told = capsys.readouterr()
    assert said(tmp_path / "run") == ("FOUND" if leak else "checked") and ("Keep this folder private" in told.out) == leak
    assert not leak or end.value.code == KEY and type(error).__name__ in told.err


@NAMES
def test_without_a_search_it_is_no_good_end(keys, ends, name, tmp_path, capsys):
    (tmp_path / "state/ayw160-61/ssh_host_ed25519_key").write_text("")
    with pytest.raises(SystemExit) as end:
        ends(name, "nothing")
    assert (end.value.code, said(tmp_path / "run")) == (KEY, "unchecked") and "says unchecked. Keep this folder private." in capsys.readouterr().out
