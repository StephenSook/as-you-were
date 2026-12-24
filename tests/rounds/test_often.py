"""Does next/often.py say of its connection when it was whole, and when the machine had ended it? A machine on loopback
answers here, as next/talk.py does. It can end its side in order and still read: then no question of the caller fails."""
import json
from pathlib import Path
import signal
import socket
import subprocess
import sys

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
