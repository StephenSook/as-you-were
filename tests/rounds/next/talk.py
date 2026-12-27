# SPDX-License-Identifier: Apache-2.0
"""The program of a machine beside the judged one. On a connection whose first line is `tell` it says a line every 50 ms,
on one whose first line is `ask` it answers each line. Every line has this Linux' own id and its clock."""
import socket
import threading
import time

BOOT = open("/proc/sys/kernel/random/boot_id").read().strip()


def serve(peer):
    with peer, peer.makefile() as lines:
        if lines.readline().strip() == "tell":
            number = 0
            while True:
                peer.sendall(f"{BOOT} {time.monotonic():.3f} {number}\n".encode())
                number += 1
                time.sleep(0.05)
        for line in lines:
            peer.sendall(f"{BOOT} {time.monotonic():.3f} {line.strip()}\n".encode())


server = socket.create_server(("", 8080))
while True:
    threading.Thread(target=serve, args=(server.accept()[0],), daemon=True).start()
