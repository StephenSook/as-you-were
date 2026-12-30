#!/usr/bin/env python3
"""A drive and a network card at full load, where each byte is known.

  busy.py echo <port>                               on the computer outside: sends back what it gets, on 127.0.0.1
  busy.py work <seconds> <address> <port> <drive>   in the test server: what it writes to the drive and what it sends over the
                                                    card has to come back the same. One line says how much that was
"""

import mmap
import os
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from queue import Queue

PIECE = 1 << 20
MESSAGE = 1 << 16
# So many messages of one connection are on their way at most.
AHEAD = 32
WORKERS = 4


def answer(caller):
    with caller:
        caller.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        while text := caller.recv(MESSAGE):
            caller.sendall(text)


def echo(port):
    with socket.create_server(("127.0.0.1", port)) as server, ThreadPoolExecutor(64) as callers:
        while True:
            callers.submit(answer, server.accept()[0])


def drive(path, worker, end):
    """Works in a quarter of the drive. The memory of a mapping lies as a drive without a cache wants it."""
    file = os.open(path, os.O_RDWR | os.O_DIRECT)
    pieces = os.lseek(file, 0, os.SEEK_END) // PIECE // WORKERS
    there, back = mmap.mmap(-1, PIECE), mmap.mmap(-1, PIECE)
    done = wrong = 0
    while time.monotonic() < end:
        at = (worker * pieces + done % pieces) * PIECE
        there[:] = os.urandom(PIECE)
        assert os.pwrite(file, there, at) == os.preadv(file, [back], at) == PIECE
        done, wrong = done + 1, wrong + (there[:] != back[:])
    os.close(file)
    return done * PIECE, wrong


def network(address, port, end):
    """One thread sends and one looks at what comes back, so the card always has work in both directions."""
    done = wrong = 0
    sent = Queue(AHEAD)
    with socket.create_connection((address, port), 10) as card, ThreadPoolExecutor(1) as beside:
        card.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

        def send():
            while time.monotonic() < end:
                there = os.urandom(MESSAGE)
                sent.put(there)
                card.sendall(there)
            sent.put(None)

        sender = beside.submit(send)
        while there := sent.get(timeout=30):
            back = b""
            while len(back) < MESSAGE:
                text = card.recv(MESSAGE - len(back))
                assert text, "the connection ended"
                back += text
            done, wrong = done + 1, wrong + (there != back)
        sender.result()
    return done * MESSAGE, wrong


def work(seconds, address, port, path):
    end = time.monotonic() + seconds
    with ThreadPoolExecutor(2 * WORKERS) as pool:
        drives = [pool.submit(drive, path, worker, end) for worker in range(WORKERS)]
        cards = [pool.submit(network, address, port, end) for _ in range(WORKERS)]
        sums = [[sum(numbers) for numbers in zip(*(one.result() for one in kind))] for kind in (drives, cards)]
    (on_drive, wrong), (on_card, more) = sums
    print(f"busy: {seconds} s, drive {on_drive >> 20} MiB, network {on_card >> 20} MiB there and back, {wrong + more} pieces wrong")


if sys.argv[1] == "echo":
    echo(int(sys.argv[2]))
else:
    work(int(sys.argv[2]), sys.argv[3], int(sys.argv[4]), sys.argv[5])
