# SPDX-License-Identifier: Apache-2.0
"""Stands before talk.py in the program of a machine. On each of the machine's processors a thread sleeps for a
millisecond again and again, and writes down each time that it woke more than 5 ms late: then the machine stood still, or
its processor was at something else. Port 8081 tells all of it."""
import json
import os
import socket
import threading
import time

SLEEP, LATE = 0.001, 0.005
stood = {processor: [] for processor in sorted(os.sched_getaffinity(0))}


def watch(processor):
    os.sched_setaffinity(0, {processor})
    last = time.monotonic()
    while True:
        time.sleep(SLEEP)
        now = time.monotonic()
        if now - last > SLEEP + LATE:
            stood[processor].append((round(last, 4), round((now - last - SLEEP) * 1000, 1)))
        last = now


def tell(door):
    while True:
        with door.accept()[0] as peer:
            peer.sendall(json.dumps(dict(now=time.monotonic(), stood=stood)).encode())


for processor in stood:
    threading.Thread(target=watch, args=(processor,), daemon=True).start()
threading.Thread(target=tell, args=(socket.create_server(("", 8081)),), daemon=True).start()
