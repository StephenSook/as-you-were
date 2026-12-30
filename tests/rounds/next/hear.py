# SPDX-License-Identifier: Apache-2.0
"""Holds two connections to talk.py from outside of the server: on one it only listens, on the other it sends a number
every 50 ms whether the last one was answered or not. So numbers are on their way while the server is dead.

    hear.py <address> <port> <file>

It writes one JSON line for each time without a word that is longer than 200 ms, and on SIGTERM one with the counts. It
says what it saw, and gives no verdict: that is for run.py."""
import json
import signal
import socket
import sys
import threading
import time

GAP = 0.2
# In seconds. A machine that has just been made runs before its program listens.
BEGINS = 30


def connect(address, port):
    end = time.monotonic() + BEGINS
    while True:
        try:
            return socket.create_connection((address, port), 10)
        except ConnectionRefusedError:
            if time.monotonic() > end:
                raise
            time.sleep(0.1)


def main():
    address, port, path = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    # A list, because an Event has a lock, and a signal that meets the wait on it holding that lock never comes back.
    out, ends = open(path, "x", buffering=1), []
    lock, ended = threading.Lock(), {}

    def write(**what):
        with lock:
            out.write(json.dumps(what) + "\n")

    def listen(kind, peer):
        boots, count, wrong, last = set(), 0, 0, None
        said = None
        try:
            for line in peer.makefile():
                now = time.time()
                boot, clock, number = line.split()
                boots.add(boot)
                wrong += int(number) != count
                count = int(number) + 1
                if last and now - last[0] > GAP:
                    write(kind=kind, silent_from=round(last[0], 3), seconds=round(now - last[0], 3),
                          guest_clock=round(float(clock) - last[1], 3), next_number=int(number))
                last = now, float(clock)
            said = "the connection was closed"
        except (OSError, ValueError) as error:
            said = f"{type(error).__name__}: {error}"
        finally:
            ended[kind] = dict(kind=kind, boots=sorted(boots), answered=count, out_of_order=wrong,
                               ended=None if ends else said, last=last and round(last[0], 3))

    peers, threads = {}, []
    for kind in ("tell", "ask"):
        peers[kind] = connect(address, port)
        peers[kind].settimeout(None)
        peers[kind].sendall(f"{kind}\n".encode())
        threads.append(threading.Thread(target=listen, args=(kind, peers[kind]), daemon=True))
        threads[-1].start()
    signal.signal(signal.SIGTERM, lambda *_: ends.append(True))
    sent = 0
    while True:
        time.sleep(0.05)
        if ends:
            break
        try:
            peers["ask"].sendall(f"{sent}\n".encode())
            sent += 1
        except OSError as error:
            write(kind="ask", cannot_send=str(error))
            while not ends:
                time.sleep(0.05)
    time.sleep(2)  # For the answers to the last numbers.
    for peer in peers.values():
        peer.shutdown(socket.SHUT_RDWR)
    for thread in threads:
        thread.join(5)
    for kind, found in ended.items():
        write(**found, **({"asked": sent} if kind == "ask" else {}))


main()
