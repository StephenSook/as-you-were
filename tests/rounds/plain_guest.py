# Runs in the machine. Keeps one value in its memory only and answers over TCP, one JSON object per line.
import hashlib
import json
import socket
import threading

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


door = socket.create_server(("0.0.0.0", 8080))
while True:
    threading.Thread(target=talk, args=(door.accept()[0],), daemon=True).start()
