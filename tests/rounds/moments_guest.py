# Runs in the machine of moments.sh. It answers as plain_guest.py does: one value in its memory only, one JSON object per line. And it
# writes on the machine's own disk: a line each time that it starts, before all else, and the number of each question on the
# connection that handed the value over, before it answers. Whoever asks without a value is told what the disk had.
import hashlib
import json
import os
import socket
import threading
import time


def write(path, line):
    with open(path, "a") as file:
        file.write(f"{line}\n")
        file.flush()
        os.fsync(file.fileno())


def lines(path):
    if not os.path.exists(path):
        return []
    with open(path) as file:
        return file.read().splitlines()


def init_said():
    """What the machine's init wrote into its Linux' log until now. It says there when it starts the program, and when it is told that
    the machine came back after a crash of its server."""
    said, log = [], os.open("/dev/kmsg", os.O_RDONLY | os.O_NONBLOCK)
    try:
        while True:
            line = os.read(log, 8192).decode(errors="replace").split("\n")[0]
            if "virtax-init" in line:
                said.append(line[:200])
    except BlockingIOError:
        return said
    finally:
        os.close(log)


boot = open("/proc/sys/kernel/random/boot_id").read().strip()
last = (lines("/asked") or [0])[-1]
write("/begun", json.dumps({"boot": boot, "pid": os.getpid(), "utc": time.time(), "up": time.clock_gettime(time.CLOCK_BOOTTIME), "init": init_said()}))
value = None
count = 0


def talk(connection):
    global value, count
    mine = False
    with connection, connection.makefile("rw") as f:
        for line in f:
            asked = json.loads(line)
            count += 1
            if "keep" in asked:
                value, mine = asked["keep"], True
            if mine:
                write("/asked", asked["q"])
            proof = hashlib.sha256(f"{value} {asked['q']}".encode()).hexdigest() if value else None
            disk = {} if mine else {"disk": int(last), "begun": list(map(json.loads, lines("/begun"))), "init": init_said()}
            f.write(json.dumps({"q": asked["q"], "count": count, "boot": boot, "proof": proof, **disk}) + "\n")
            f.flush()


# A second start of this program in the same machine ends here, as a usual program does: the port is taken.
door = socket.create_server(("0.0.0.0", 8080))
while True:
    threading.Thread(target=talk, args=(door.accept()[0],), daemon=True).start()
