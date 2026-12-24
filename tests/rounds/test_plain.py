"""The main control on plain virtax: a round that cannot go on ends by itself and says why."""
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import threading
import time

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
  "port allocate") echo '{"address": "127.0.0.1", "port": %d}' ;;
esac
"""


def play(folder, create, port=1, up=1, crash=""):
    """plain.sh with a server that is only this computer, and a vx that knows three commands."""
    for name, text in (("qemu/server.sh", SERVER.replace("esac", f"{crash}\nesac")), ("bin/vx", VX % (create, port))):
        path = folder / name
        path.parent.mkdir()
        path.write_text(text)
        path.chmod(0o755)
    (folder / "rounds").mkdir()
    shutil.copy(HERE.parent / "qemu/common.sh", folder / "qemu")
    for name in ("plain.sh", "plain.py", "plain_guest.py", "which-tree.sh", "any-owner.gitconfig", "packed-tree.txt"):
        shutil.copy(HERE / name, folder / "rounds")
    child = subprocess.Popen(
        ["bash", folder / "rounds/plain.sh", "run", "1", folder / "round"], stdout=subprocess.PIPE,
        text=True, start_new_session=True, stdin=subprocess.DEVNULL,
        env=dict(os.environ, PATH=f"{folder / 'bin'}:{os.environ['PATH']}", AYW_UP_SECONDS=str(up)))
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


def test_a_crash_that_fails_leaves_no_caller(tmp_path):
    """The caller has the lock of the server, and it is one of those that hold what play() reads: that ends only with the last."""
    with socket.create_server(("127.0.0.1", 0)) as door:
        port = door.getsockname()[1]
    # In a machine it listens on every address. Here others could reach it for as long as the test runs.
    program, door = (HERE / "plain_guest.py").read_text(), '("0.0.0.0", 8080)'
    assert program.count(door) == 1
    guest = subprocess.Popen(["python3", "-I", "-c", program.replace(door, f'("127.0.0.1", {port})')])
    try:
        code, said, meta = play(tmp_path, "echo '{\"id\": \"machine\"}'", port, 10, "  crash) echo planted >&2; exit 1 ;;")
    finally:
        guest.kill()
        guest.wait()
    assert (code, meta) == (2, {"broke_off": True}), said
    assert json.loads((tmp_path / "round/caller.jsonl").read_text().splitlines()[-1])["end"] == "time is over"


def test_an_answer_that_takes_longer_than_a_second_comes_through(tmp_path):
    """On a computer that is slow every answer is slow, and then no number of tries with one second each helps."""
    door = socket.create_server(("127.0.0.1", 0))

    def slowly():
        while True:
            try:
                other = door.accept()[0]
                with other, other.makefile("rw") as f:
                    asked = json.loads(f.readline())
                    time.sleep(1.3)
                    f.write(json.dumps({"q": asked["q"], "count": 1, "boot": "b", "proof": None}) + "\n")
                    f.flush()
            except OSError:
                if door.fileno() < 0:
                    return

    threading.Thread(target=slowly, daemon=True).start()
    file = tmp_path / "start.jsonl"
    run = subprocess.run(["python3", "-I", HERE / "plain.py", "ask", "127.0.0.1", str(door.getsockname()[1]), "30", file, "value", "--again"], timeout=60)
    door.close()
    assert run.returncode == 0, file.read_text()
    assert json.loads(file.read_text().splitlines()[-1])["end"] == "answered"


@pytest.mark.parametrize("answers,end", [(3, "TimeoutError: no answer"), (10 ** 9, "time is over")])
def test_a_caller_who_is_told_to_stop_says_how_it_stood(tmp_path, answers, end):
    door = socket.create_server(("127.0.0.1", 0))

    def talk():
        with door.accept()[0] as other, other.makefile("rw") as f:
            for number, line in enumerate(f, 1):
                if number <= answers:
                    f.write(json.dumps({"q": json.loads(line)["q"], "count": number, "boot": "b", "proof": None}) + "\n")
                    f.flush()

    threading.Thread(target=talk, daemon=True).start()
    file = tmp_path / "caller.jsonl"
    child = subprocess.Popen(["python3", "-I", HERE / "plain.py", "ask", "127.0.0.1", str(door.getsockname()[1]), "60", file, "value"])
    try:
        time.sleep(3)
        child.terminate()
        assert child.wait(10) == 0
    finally:
        child.kill()
        door.close()
    said = [json.loads(line) for line in file.read_text().splitlines()]
    assert said[-1]["end"] == end and ("asked" in said[-2]) == (answers == 3)
    # The question did arrive, only the answer did not come. So Linux will not send it again.
    assert said[-1].get("unconfirmed") == (0 if answers == 3 else None)


def test_a_caller_who_is_told_to_stop_right_after_a_question_does_not_wait_for_the_answer(tmp_path):
    """So it was when a round broke off: the server was gone before it could answer, and the caller stayed and kept it in use."""
    door, asked = socket.create_server(("127.0.0.1", 0)), threading.Event()

    def talk():
        with door.accept()[0] as other, other.makefile("rw") as f:
            f.readline()
            asked.set()
            f.readline()

    threading.Thread(target=talk, daemon=True).start()
    file = tmp_path / "caller.jsonl"
    child = subprocess.Popen(["python3", "-I", HERE / "plain.py", "ask", "127.0.0.1", str(door.getsockname()[1]), "60", file, "value"])
    try:
        assert asked.wait(20)
        child.terminate()
        child.wait(10)
    finally:
        child.kill()
        door.close()
    said = [json.loads(line) for line in file.read_text().splitlines()]
    assert ["asked" in said[0], said[-1]["end"], len(said)] == [True, "TimeoutError: no answer", 2]
