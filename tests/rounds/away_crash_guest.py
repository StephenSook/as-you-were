# SPDX-License-Identifier: Apache-2.0
# Runs in the machine. It opens one connection to the outside, once, and only reads from it, as a download does. Whoever asks
# at its port hears how many bytes it has by then, the SHA-256 of them, and how the connection ended if it did.
import hashlib
import json
import secrets
import socket
import sys
import threading

boot = open("/proc/sys/kernel/random/boot_id").read().strip()
run, count, counting = secrets.token_hex(8), 0, threading.Lock()
has = dict(got=0, sum=hashlib.sha256().hexdigest(), ended=None)


def read(host, port):
    global has
    digest, got = hashlib.sha256(), 0
    try:
        with socket.create_connection((host, port), 10) as s:
            s.settimeout(None)
            while piece := s.recv(1 << 16):
                digest.update(piece)
                got += len(piece)
                has = dict(got=got, sum=digest.hexdigest(), ended=None)
        has = dict(has, ended="the outside said that this was all")
    except OSError as error:
        has = dict(has, ended=f"{type(error).__name__}: {error}")


def talk(connection):
    global count
    with connection, connection.makefile("rw") as f:
        for line in f:
            with counting:  # No two answers have one number.
                count += 1
                mine = count
            f.write(json.dumps(dict(q=json.loads(line)["q"], count=mine, boot=boot, run=run, **has)) + "\n")
            f.flush()


threading.Thread(target=read, args=(sys.argv[1], int(sys.argv[2])), daemon=True).start()
door = socket.create_server(("0.0.0.0", 8080))
while True:
    threading.Thread(target=talk, args=(door.accept()[0],), daemon=True).start()
