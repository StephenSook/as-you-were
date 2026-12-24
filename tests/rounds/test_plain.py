"""The main control on plain virtax: a round that cannot go on ends by itself and says why."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess

import pytest

HERE = Path(__file__).resolve().parent
SERVER = """#!/usr/bin/env bash
case $1 in
  console) if [ "$3" = --size ]; then echo 0; fi ;;
  show) echo address=127.0.0.1 ;;
  ssh) shift 2; exec bash -c "$*" ;;
  session) shift 2; AYW_SESSION=1 exec "$@" ;;
esac
"""
VX = """#!/usr/bin/env bash
case "$1 $2" in
  "network create") echo '{"id": "net"}' ;;
  "machine create") %s ;;
  "port allocate") echo '{"address": "127.0.0.1", "port": 1}' ;;
esac
"""


def play(folder, create):
    """plain.sh with a server that is only this computer, and a vx that knows three commands."""
    for name, text in (("qemu/server.sh", SERVER), ("bin/vx", VX % create)):
        path = folder / name
        path.parent.mkdir()
        path.write_text(text)
        path.chmod(0o755)
    (folder / "rounds").mkdir()
    for name in ("plain.sh", "plain.py", "plain_guest.py"):
        shutil.copy(HERE / name, folder / "rounds")
    child = subprocess.Popen(
        ["bash", folder / "rounds/plain.sh", "run", "1", folder / "round"], stdout=subprocess.PIPE,
        text=True, start_new_session=True, stdin=subprocess.DEVNULL,
        env=dict(os.environ, PATH=f"{folder / 'bin'}:{os.environ['PATH']}", AYW_UP_SECONDS="1"))
    try:
        said = child.communicate(timeout=20)[0]
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()
    return child.returncode, said, json.loads((folder / "round/meta.json").read_text())


@pytest.mark.parametrize("create,why", [
    ("exec sleep 60", "the machine was not up after 1 seconds"),
    ("exit 1", "virtax did not make the network, the machine or the port"),
    ("echo '{\"id\": \"machine\"}'", "the machine runs, but its program gave no answer within 1 seconds")])
def test_a_machine_that_never_comes_up(tmp_path, create, why):
    code, said, meta = play(tmp_path, create)
    assert code == 2 and meta == {"broke_off": why}
    assert f"INCOMPLETE round: the round broke off: {why}\n" in said
