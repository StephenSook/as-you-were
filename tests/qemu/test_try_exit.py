import importlib
from pathlib import Path
import shlex
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def try_py(monkeypatch):
    if sys.platform == "win32":
        for name in ("fcntl", "termios", "grp", "pwd"):
            monkeypatch.setitem(sys.modules, name, SimpleNamespace())
    return importlib.import_module("try")


@pytest.mark.parametrize("asked", [True, False])
@pytest.mark.parametrize("error", [None, RuntimeError, KeyboardInterrupt])
def test_sudo_ends_only_when_we_asked(try_py, monkeypatch, asked, error):
    monkeypatch.delenv("AYW_JOINED", raising=False)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(try_py.os, "getuid", lambda: 1000, raising=False)
    monkeypatch.setattr(try_py, "own_folder", Mock())
    monkeypatch.setattr(try_py, "take", Mock(return_value=[]))
    monkeypatch.setattr(try_py, "look", Mock(return_value=try_py.doctor.Report()))
    monkeypatch.setattr(try_py.doctor, "kind", lambda: ("test", False))
    monkeypatch.setattr(try_py.doctor, "show", Mock())
    monkeypatch.setattr(try_py.doctor, "password", lambda: asked)
    monkeypatch.setattr(try_py.doctor, "cable", Mock())
    monkeypatch.setattr(try_py, "awake", Mock())
    run = Mock(return_value=SimpleNamespace(returncode=0))
    monkeypatch.setattr(try_py.subprocess, "run", run)

    def rounds(*args):
        assert [call.args[0] for call in run.call_args_list] == ([["sudo", "-v"]] if asked else [])
        if error:
            raise error
        return 0

    monkeypatch.setattr(try_py, "rounds", rounds)
    if error:
        with pytest.raises(error):
            try_py.main(["plain"])
    else:
        assert try_py.main(["plain"]) == 0
    assert [call.args[0] for call in run.call_args_list] == ([["sudo", "-v"], ["sudo", "-k"]] if asked else [])


def test_forget_after_the_last_server(try_py, monkeypatch, capsys):
    with tempfile.TemporaryDirectory() as folder:
        state = Path(folder) / "one's state"
        cache = Path(folder) / "one's cache"
        state.mkdir(mode=0o700)
        cache.mkdir()
        monkeypatch.setattr(try_py, "STATE", state)
        monkeypatch.setattr(try_py, "CACHE", cache)
        monkeypatch.setattr(try_py.doctor, "leaves", lambda *args: [])
        if sys.platform == "win32":
            monkeypatch.setattr(try_py, "own_folder", Mock())

        for name in ("key", "key.pub", "one.session", "two.session", "times.json", "repaired.json", "repair-1.log", "ours-1.log"):
            (state / name).touch()
        for name in ("try-1", "ours-1", "folder.session"):
            (state / name).mkdir()
        (state / "try-1/key").touch()
        outside = cache / "key"
        outside.touch()
        (state / "link.session").symlink_to(outside)

        # A server on another network still needs the keys.
        monkeypatch.setenv("AYW_NET", "88")
        other = state / "aywt89-1"
        other.mkdir()
        (other / "made-by-try").touch()
        assert try_py.forget() == 0
        assert (state / "key").exists() and (state / "one.session").exists()
        assert "rm -rf" not in capsys.readouterr().out
        (other / "made-by-try").unlink()
        other.rmdir()

        assert try_py.forget() == 0
        left = {"try-1", "ours-1", "ours-1.log", "repair-1.log", "times.json", "repaired.json", "link.session", "folder.session"}
        assert {path.name for path in state.iterdir()} == left
        assert (state / "link.session").is_symlink() and outside.exists() and (state / "try-1/key").exists()
        said = capsys.readouterr().out
        assert str(state) in said and all(name in said for name in left)
        commands = [shlex.split(line) for line in said.splitlines() if line.strip().startswith("rm ")]
        assert commands == [["rm", "-rf", "--", str(state), str(cache)]]
