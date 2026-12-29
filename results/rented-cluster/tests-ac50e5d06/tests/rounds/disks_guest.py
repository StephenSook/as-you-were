# Runs in the machine beside work.py: disks_guest.py <port> <the disks as JSON, see disks_judge.py>. A caller names a disk and a
# writer, and says when to begin. The writer has a file of its own there, and each of its lines is flushed before the caller
# hears of its number. The next line is begun at once, so a crash finds something open on each disk. A line fills whole blocks:
# two in one block would heal each other, because Linux writes the whole block again from its memory.
from hashlib import sha256
import json
import os
import secrets
import socket
import sys
import threading
import time

SLOWLY = 96 << 20  # A file of this size grows only slowly from then on. The disks are small.
MOUNT = 60  # seconds in which a disk that was attached to the running machine has to be there


def record(life, disk, writer, number, size):
    """Every byte follows from the names, so whoever has them can tell what has to be on the disk."""
    head = f"{life} {disk} {writer} {number} ".encode()
    return (head + sha256(head).hexdigest().encode() * (size // 64))[:size - 1] + b"\n"


def begin(place, mounted, name):
    end = time.monotonic() + MOUNT
    while mounted and not os.path.ismount(place):
        if time.monotonic() > end:
            raise TimeoutError("no disk is mounted there")
        time.sleep(0.1)
    file = os.open(os.path.join(place, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND, 0o600)
    folder = os.open(place, os.O_DIRECTORY)
    os.fsync(folder)
    os.close(folder)
    return file


def write(talk, asked, life, disk, writer, size, file):
    over = threading.Event()
    threading.Thread(target=lambda: (asked.readline(), over.set()), daemon=True).start()
    number = 0
    while not over.is_set():
        line = record(life, disk, writer, number + 1, size)
        start = time.monotonic_ns()
        if os.write(file, line) != size:
            raise OSError("short write")
        os.fsync(file)
        number += 1
        talk.sendall(f"{number} {(time.monotonic_ns() - start) // 1000}\n".encode())
        if number * size > SLOWLY:
            time.sleep(0.1)
    talk.sendall(f"end {number}\n".encode())


def answer(talk, life, boot, disks):
    with talk, talk.makefile("rb") as asked:
        try:
            hello = json.loads(asked.readline(1024))
            disk, writer = hello["disk"], hello["writer"]
            plan = disks[disk]
            file = begin(plan["place"], plan["mounted"], f"lines-{disk}-{writer}")
            talk.sendall(json.dumps(dict(life=life, boot=boot, disk=disk, writer=writer,
                                         device=os.fstat(file).st_dev)).encode() + b"\n")
            if asked.readline(16) == b"go\n":
                write(talk, asked, life, disk, writer, plan["size"], file)
        except (OSError, ValueError, KeyError) as e:
            talk.sendall(f"error {type(e).__name__} {getattr(e, 'errno', None)}\n".encode())


def main():
    with open("/proc/sys/kernel/random/boot_id") as f:
        boot = f.read().strip()
    life, disks = secrets.token_hex(16), json.loads(sys.argv[2])
    with socket.create_server(("", int(sys.argv[1]))) as door:
        print(door.getsockname()[1], flush=True)
        while True:
            threading.Thread(target=answer, args=(door.accept()[0], life, boot, disks), daemon=True).start()


if __name__ == "__main__":
    main()
