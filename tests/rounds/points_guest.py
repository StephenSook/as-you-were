# Runs in the machine. One thread writes numbered lines to the disk and has each one synced before anybody hears of it, as
# elsewhere_guest.py does. It also remembers in its memory which questions of each caller it answered, as pairs of a first and a
# last number. Whoever asks for a look hears that: so it shows what a machine from an earlier moment no longer knows. Beside that
# it holds 256 MiB that never change, and writes a few bytes into 1000 pages of others each second, which are 4 MiB. Who asks for
# the pulse gets a number every 5 ms. With each answer goes a sum over the sums of all lines up to the last one that is synced:
# so whoever has the file later can tell whether each of them is there, also those that no caller heard of.
import hashlib
import json
import os
import secrets
import socket
import threading
import time
import zlib

boot = open("/proc/sys/kernel/random/boot_id").read().strip()
run, confirmed, knows, lock = secrets.token_hex(8), (0, "", 0), {}, threading.Lock()
MIB, PAGE = 1 << 20, 4096
still, busy = [os.urandom(MIB) for _ in range(256)], bytearray(64 * MIB)


def write():
    global confirmed
    file = open("/lines", "a+b")
    file.seek(0)
    had = file.read()
    if not had.endswith(b"\n"):
        # The line that was being written when the machine ended. Nobody heard of it.
        had = had[:had.rfind(b"\n") + 1]
        file.truncate(len(had))
    number, chain = had.count(b"\n"), 0
    for line in had.splitlines():
        chain = zlib.crc32(line.rpartition(b" ")[2], chain)
    while True:
        text = f"{number + 1} {boot} {time.time():.3f}".encode()
        mark = f"{zlib.crc32(text):08x}"
        file.write(text + f" {mark}\n".encode())
        file.flush()
        os.fsync(file.fileno())
        number, chain = number + 1, zlib.crc32(mark.encode(), chain)
        confirmed = (number, mark, chain)
        time.sleep(0.05)


def churn():
    turn = 0
    while True:
        for _ in range(1024 // 50):
            turn += 1
            at = turn * PAGE % len(busy)
            busy[at:at + 8] = turn.to_bytes(8, "little")
        time.sleep(0.02)


def talk(connection):
    with connection, connection.makefile("rw") as f:
        for line in f:
            asked = json.loads(line)
            number = 0
            while "pulse" in asked:
                number += 1
                f.write(f"{number}\n")
                f.flush()
                time.sleep(0.005)
            q, number, mark, chain = asked["q"], *confirmed
            with lock:
                spans = knows.setdefault(asked.get("who", "old"), [[q, q]])
                if spans[-1][1] == q - 1:
                    spans[-1][1] = q
                elif spans[-1][1] != q:
                    spans.append([q, q])
                said = dict(q=q, boot=boot, run=run, line=number, mark=mark, chain=chain)
                if "look" in asked:
                    said["knows"] = json.loads(json.dumps(knows))
            if "look" in asked:
                said["still"] = hashlib.sha256(b"".join(still)).hexdigest()
            f.write(json.dumps(said) + "\n")
            f.flush()


for work in (write, churn):
    threading.Thread(target=work, daemon=True).start()
door = socket.create_server(("0.0.0.0", 8080))
while True:
    threading.Thread(target=talk, args=(door.accept()[0],), daemon=True).start()
