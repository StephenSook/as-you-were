# Runs in the machine. One thread writes numbered lines to the disk, each with its Linux' boot ID, the time and a checksum,
# and has each one synced before anybody hears of it. The others answer over TCP, one JSON object per line.
import json
import os
import secrets
import socket
import threading
import time
import zlib

boot = open("/proc/sys/kernel/random/boot_id").read().strip()
run, confirmed, count = secrets.token_hex(8), 0, 0


def write():
    global confirmed
    file = open("/lines", "a+b")
    file.seek(0)
    had = file.read()
    if not had.endswith(b"\n"):
        # The line that was being written when the machine ended. Nobody heard of it.
        had = had[:had.rfind(b"\n") + 1]
        file.truncate(len(had))
    number = had.count(b"\n")
    while True:
        text = f"{number + 1} {boot} {time.time():.3f}".encode()
        file.write(text + b" %08x\n" % zlib.crc32(text))
        file.flush()
        os.fsync(file.fileno())
        number += 1
        confirmed = number
        time.sleep(0.2)


def talk(connection):
    global count
    with connection, connection.makefile("rw") as f:
        for line in f:
            count += 1
            f.write(json.dumps({"q": json.loads(line)["q"], "count": count, "boot": boot, "run": run, "line": confirmed}) + "\n")
            f.flush()


threading.Thread(target=write, daemon=True).start()
door = socket.create_server(("0.0.0.0", 8080))
while True:
    threading.Thread(target=talk, args=(door.accept()[0],), daemon=True).start()
