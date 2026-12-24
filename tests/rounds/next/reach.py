# SPDX-License-Identifier: Apache-2.0
"""The program of a machine that has opened a connection to the outside: a line every 50 ms with its name, this Linux'
own id and a number. What comes back is read and thrown away. When the connection ends it stays, and opens no other.

    reach.py <address> <port> <name>"""
import socket
import sys
import threading
import time

BOOT = open("/proc/sys/kernel/random/boot_id").read().strip()


def read(peer):
    while peer.recv(4096):
        pass


peer = socket.create_connection((sys.argv[1], int(sys.argv[2])))
threading.Thread(target=read, args=(peer,), daemon=True).start()
number = 0
while True:
    try:
        peer.sendall(f"{sys.argv[3]} {BOOT} {number}\n".encode())
    except OSError:
        threading.Event().wait()
    number += 1
    time.sleep(0.05)
