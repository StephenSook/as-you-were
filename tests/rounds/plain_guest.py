# Runs in the machine. Keeps one value in its memory only and answers over TCP, one JSON object per line.
import hashlib
import json
import os
import socket
import threading
import time

boot = open("/proc/sys/kernel/random/boot_id").read().strip()
value = None
count = 0


def talk(connection):
    global value, count
    with connection, connection.makefile("rw") as f:
        for line in f:
            asked = json.loads(line)
            count += 1
            if "keep" in asked:
                value = asked["keep"]
            proof = hashlib.sha256(f"{value} {asked['q']}".encode()).hexdigest() if value else None
            f.write(json.dumps({"q": asked["q"], "count": count, "boot": boot, "proof": proof}) + "\n")
            f.flush()


# Only on this branch: the machine's own count, twice a second, on its disk and on its console. So it can be seen whether it
# ran while nothing of it came out.
def tick():
    with open("/root/ticks.txt", "a", buffering=1) as f:
        for n in range(10**9):
            line = f"tick {n} {time.clock_gettime(time.CLOCK_BOOTTIME):.3f} {time.time():.3f} {count}"
            f.write(line + "\n")
            os.fsync(f.fileno())
            print(line, flush=True)
            time.sleep(0.5)


threading.Thread(target=tick, daemon=True).start()

door = socket.create_server(("0.0.0.0", 8080))
while True:
    threading.Thread(target=talk, args=(door.accept()[0],), daemon=True).start()
