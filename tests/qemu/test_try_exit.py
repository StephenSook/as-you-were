import importlib
import sys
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
