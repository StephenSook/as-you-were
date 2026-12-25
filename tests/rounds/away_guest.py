# Runs in the machine. One thread writes numbered lines to the disk and has each one synced before anybody hears of it, as
# elsewhere_guest.py does. Beside that it holds 256 MiB that never change, each with its sum, and 64 MiB of which one page
# after another gets a new number all the time, with what each has to hold noted apart. Asked to, it looks at all of it. It
# also opens one connection to the outside itself, at its start, sends a number on it ten times a second and reads it back.
import hashlib
import json
import os
import secrets
import socket
import sys
import threading
import time
import zlib

boot = open("/proc/sys/kernel/random/boot_id").read().strip()
run, confirmed, count = secrets.token_hex(8), (0, ""), 0
MIB, PAGE = 1 << 20, 4096
still = [os.urandom(MIB) for _ in range(256)]
sums = [hashlib.sha256(piece).digest() for piece in still]
busy, numbers = bytearray(64 * MIB), [0] * (64 * MIB // PAGE)
turn, taking, counting = 0, threading.Lock(), threading.Lock()
far = dict(back=0, at=None, ended=None)


def write():
    global confirmed
    file = open("/lines", "a+b")
    file.seek(0)
    had = file.read()
    if not had.endswith(b"\n"):
        had = had[:had.rfind(b"\n") + 1]
        file.truncate(len(had))
    number = had.count(b"\n")
    while True:
        text = f"{number + 1} {boot} {time.time():.3f}".encode()
        mark = f"{zlib.crc32(text):08x}"
        file.write(text + f" {mark}\n".encode())
        file.flush()
        os.fsync(file.fileno())
        number += 1
        confirmed = (number, mark)
        time.sleep(0.05)


def churn():
    global turn
    while True:
        with taking:
            for _ in range(64):
                turn += 1
                at = turn * 7 % len(numbers)
                numbers[at] = turn
                busy[at * PAGE:at * PAGE + 8] = busy[at * PAGE + PAGE - 8:at * PAGE + PAGE] = turn.to_bytes(8, "little")
        time.sleep(0.01)


def look():
    bad = sum(hashlib.sha256(piece).digest() != had for piece, had in zip(still, sums))
    wrong, all_of_it = 0, 0
    for start in range(0, len(numbers), 1024):
        with taking:
            for at in range(start, start + 1024):
                want = numbers[at].to_bytes(8, "little")
                wrong += busy[at * PAGE:at * PAGE + 8] != want or busy[at * PAGE + PAGE - 8:at * PAGE + PAGE] != want
                all_of_it += 1
        time.sleep(0)
    return dict(still_bad=bad, still=len(still), busy_bad=wrong, busy=all_of_it, turn=turn)


def reach_out(host, port):
    """One connection that the machine opened. It is never opened again: `far` says how far it came, and how it ended."""
    try:
        with socket.create_connection((host, port), 10) as s, s.makefile("rw") as f:
            s.settimeout(400)
            while True:
                f.write(f"{far['back'] + 1} {boot}\n")
                f.flush()
                if f.readline().strip() != str(far["back"] + 1):
                    raise ConnectionError("closed, or another number")
                far.update(back=far["back"] + 1, at=time.time())
                time.sleep(0.1)
    except OSError as error:
        far["ended"] = f"{type(error).__name__}: {error}"


def talk(connection):
    global count
    with connection, connection.makefile("rw") as f:
        for line in f:
            asked = json.loads(line)
            seen = look() if asked.get("look") else None
            with counting:  # No two answers have one number.
                count += 1
                mine = count
            number, mark = confirmed
            f.write(json.dumps({"q": asked["q"], "count": mine, "boot": boot, "run": run, "line": number, "mark": mark, "far": far["back"], "far_ended": far["ended"],
                                "up": time.clock_gettime(time.CLOCK_BOOTTIME), **({"look": seen} if seen else {})}) + "\n")
            f.flush()


if not os.path.exists("/blob"):
    # Written once and never read again until the machine starts from its disk.
    with open("/blob.new", "wb") as file:
        file.write(b"".join(still[:32]))
        file.flush()
        os.fsync(file.fileno())
    with open("/blob.sum", "w") as file:
        file.write(hashlib.sha256(b"".join(still[:32])).hexdigest())
        file.flush()
        os.fsync(file.fileno())
    os.rename("/blob.new", "/blob")
    os.sync()
threading.Thread(target=write, daemon=True).start()
threading.Thread(target=churn, daemon=True).start()
if len(sys.argv) > 2:
    threading.Thread(target=reach_out, args=(sys.argv[1], int(sys.argv[2])), daemon=True).start()
door = socket.create_server(("0.0.0.0", 8080))
while True:
    threading.Thread(target=talk, args=(door.accept()[0],), daemon=True).start()
