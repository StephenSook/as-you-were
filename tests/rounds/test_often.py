"""Does next/often.py say of its connection when it was whole, and when the machine had ended it? A machine on loopback
answers here, as next/talk.py does. It can end its side in order and still read: then no question of the caller fails."""
import json
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

import pytest

OFTEN = Path(__file__).resolve().parent / "next/often.py"


@pytest.mark.parametrize("ends", [None, "in the middle", "after the last answer"])
def test_a_connection_that_the_machine_ended_is_no_whole_one(tmp_path, ends):
    name = tmp_path / "heard.jsonl"
    with socket.create_server(("127.0.0.1", 0)) as server:
        server.settimeout(10)
        caller = subprocess.Popen([sys.executable, "-I", OFTEN, "127.0.0.1", str(server.getsockname()[1]), name])
        try:
            peer = server.accept()[0]
            peer.settimeout(1)
            with peer, peer.makefile("r") as asked:
                assert asked.readline() == "ask\n"
                for number in range(60):
                    assert int(asked.readline()) == number
                    if ends == "in the middle" and number == 30:
                        peer.shutdown(socket.SHUT_WR)
                    elif ends != "in the middle" or number < 30:
                        peer.sendall(f"boot 0 {number}\n".encode())
                caller.send_signal(signal.SIGTERM)
                try:
                    for number in asked:  # Those that were on their way.
                        if ends != "in the middle":
                            peer.sendall(f"boot 0 {number}".encode())
                except TimeoutError:
                    pass
                if ends == "after the last answer":
                    peer.shutdown(socket.SHUT_WR)
                assert caller.wait(20) == 0
        finally:
            caller.kill()
    counts = json.loads(name.read_text().splitlines()[-1])
    assert counts["broke"] is None and counts["asked"] >= 60, counts
    assert (counts["answered"] == counts["asked"]) == (ends != "in the middle"), counts
    assert counts["wrong"] == (["the machine ended the connection"] if ends else []), counts


# The end comes while the caller waits and holds a lock of that wait. Without this one run in a thousand meets that moment.
MEETS = """import os, runpy, signal, sys, threading
wait = threading.Condition.wait
def met(self, timeout=None):
    if threading.current_thread() is threading.main_thread() and signal.getsignal(signal.SIGTERM) != signal.SIG_DFL:
        os.kill(os.getpid(), signal.SIGTERM)
    return wait(self, timeout)
threading.Condition.wait = met
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


@pytest.mark.parametrize("program, connections", [("often.py", 1), ("hear.py", 2)])
def test_a_caller_ends_whenever_it_is_told_to(tmp_path, program, connections):
    name = tmp_path / "heard.jsonl"
    with socket.create_server(("127.0.0.1", 0)) as server:
        server.settimeout(10)
        caller = subprocess.Popen([sys.executable, "-I", "-c", MEETS, OFTEN.with_name(program), "127.0.0.1",
                                   str(server.getsockname()[1]), name])
        try:
            peers = [server.accept()[0] for _ in range(connections)]
            time.sleep(0.5)
            caller.send_signal(signal.SIGTERM)
            assert caller.wait(15) == 0
        finally:
            caller.kill()
            for peer in peers:
                peer.close()
    assert '"asked"' in name.read_text()


def test_a_listener_waits_for_a_machine_whose_program_only_begins(tmp_path):
    name = tmp_path / "heard.jsonl"
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    caller = subprocess.Popen([sys.executable, "-I", OFTEN.with_name("hear.py"), "127.0.0.1", str(port), name])
    try:
        time.sleep(1.5)
        assert caller.poll() is None, "it ended before the program of the machine listened"
        with socket.create_server(("127.0.0.1", port)) as server:
            server.settimeout(10)
            peers = [server.accept()[0] for _ in range(2)]
            time.sleep(0.5)
            caller.send_signal(signal.SIGTERM)
            assert caller.wait(15) == 0
            for peer in peers:
                peer.close()
    finally:
        caller.kill()
    assert '"asked"' in name.read_text()


def test_the_far_end_ends_whenever_it_is_told_to(tmp_path):
    name = tmp_path / "far.jsonl"
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    far = subprocess.Popen([sys.executable, "-I", "-c", MEETS, OFTEN.with_name("far.py"), "127.0.0.1", str(port), name])
    try:
        for _ in range(100):
            try:
                peer = socket.create_connection(("127.0.0.1", port), 1)
                break
            except ConnectionRefusedError:
                time.sleep(0.05)
        with peer:
            peer.sendall(b"m1 b1 0\n")
            assert peer.recv(5) == b"and?\n"
            far.send_signal(signal.SIGTERM)
            assert far.wait(15) == 0
    finally:
        far.kill()
    assert '"count": 1' in name.read_text()
