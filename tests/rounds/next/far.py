# SPDX-License-Identifier: Apache-2.0
"""The far end of the connections that machines open with reach.py. It says something on each one every 100 ms, as
whoever waits for an answer does, so it is told when nobody is there any more.

    far.py <address> <port> <file>

It writes one JSON line when a machine says its first word, one for each time without a word that is longer than 200 ms,
one when a connection ends, and on SIGTERM one for each that is still open. It says what it saw, and gives no verdict."""
import json
import signal
import socket
import sys
import threading
import time

GAP = 0.2


def main():
    address, port, path = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    # A list, because an Event has a lock, and a signal that meets the wait on it holding that lock never comes back.
    out, ends, lock = open(path, "x", buffering=1), [], threading.Lock()
    peers = []

    def write(**what):
        with lock:
            out.write(json.dumps(what) + "\n")

    def hear(peer, seen):
        try:
            for line in peer.makefile():
                now = time.time()
                name, boot, number = line.split()
                if not seen["last"]:
                    write(machine=name, began=round(now, 3))
                elif now - seen["last"] > GAP:
                    write(machine=name, silent_from=round(seen["last"], 3), seconds=round(now - seen["last"], 3))
                seen.update(machine=name, last=now, count=seen["count"] + 1)
                seen["boots"].add(boot)
                seen["out_of_order"] += int(number) != seen["count"] - 1
            how = "closed"
        except OSError as error:
            how = type(error).__name__
        seen["ended"] = how
        write(**told(seen), at=round(time.time(), 3))

    def told(seen):
        return {**seen, "boots": sorted(seen["boots"]), "last": round(seen["last"], 3)}

    def tell(peer, seen):
        while True:
            time.sleep(0.1)
            if ends or seen["ended"] is not None:
                return
            try:
                peer.sendall(b"and?\n")
            except OSError:
                return

    def accept(server):
        while True:
            peer = server.accept()[0]
            seen = {"machine": None, "last": 0, "count": 0, "out_of_order": 0, "boots": set(), "ended": None}
            peers.append(seen)
            for work in (hear, tell):
                threading.Thread(target=work, args=(peer, seen), daemon=True).start()

    threading.Thread(target=accept, args=(socket.create_server((address, port)),), daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: ends.append(True))
    while not ends:
        time.sleep(0.05)
    for seen in peers:
        if seen["ended"] is None:
            write(**told(seen))


main()
