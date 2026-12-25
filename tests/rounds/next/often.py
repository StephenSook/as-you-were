# SPDX-License-Identifier: Apache-2.0
"""What a caller waits for when it asks all the time: a number every 5 ms on one old connection to talk.py, and how long
each answer took. Numbers go out whether the last one was answered or not, so one long wait is seen by all that were
sent in it, and the longest of these is the wait.

    often.py <address> <port> <file>

On SIGTERM it writes one JSON line for each answer that took longer than 10 ms, and a last line with the counts."""
import json
import signal
import socket
import sys
import threading
import time

EVERY, LONG = 0.005, 0.010


def main():
    address, port, path = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    # A list, because an Event has a lock, and a signal that meets the wait on it holding that lock never comes back.
    ends, sent, took = [], [], []
    peer = socket.create_connection((address, port), 10)
    peer.settimeout(None)
    peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    peer.sendall(b"ask\n")
    boots, wrong = set(), []

    def listen():
        try:
            for line in peer.makefile():
                now = time.time()
                boot, _, number = line.split()
                boots.add(boot)
                if int(number) != len(took):
                    wrong.append(int(number))
                    return
                took.append(now - sent[len(took)])
            # No question need have failed yet. Our own end comes after the last line was written.
            wrong.append("the machine ended the connection")
        except (OSError, ValueError, IndexError) as error:
            wrong.append(f"{type(error).__name__}: {error}")

    listener = threading.Thread(target=listen, daemon=True)
    listener.start()
    signal.signal(signal.SIGTERM, lambda *_: ends.append(True))
    with open(path, "x") as out:
        begun, broke = time.time(), None
        # By the clock, so that a late wake-up here does not make the caller ask less often.
        while True:
            time.sleep(max(0, begun + len(sent) * EVERY - time.time()))
            if ends:
                break
            sent.append(time.time())
            try:
                peer.sendall(f"{len(sent) - 1}\n".encode())
            except OSError as error:
                broke = str(error)
                break
        late = max((after - before for before, after in zip(sent, sent[1:])), default=0)
        time.sleep(2)  # For the answers to the last numbers.
        for at, seconds in zip(list(sent), list(took)):
            if seconds > LONG:
                out.write(json.dumps(dict(sent=round(at, 4), took_ms=round(seconds * 1000, 1))) + "\n")
        out.write(json.dumps(dict(asked=len(sent), answered=len(took), boots=sorted(boots), wrong=wrong, broke=broke,
                                  longest_pause_here_ms=round(late * 1000, 1))) + "\n")
    peer.shutdown(socket.SHUT_RDWR)


main()
