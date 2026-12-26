# Runs in the machine. Answers each question over UDP with what it knows of all of them: when, by its own clock, each one
# came in. It never asks its network card by itself, so a packet that nobody tells it of stays unseen.
import json
import socket
import threading
import time

came = {}
longest = [0.0, 0.0]  # the longest pause of this program, and when it ended


def answer(number, now, boot):  # In one packet, which is all that a public port carries: so only the last 20 that came
    last = dict(list(came.items())[-20:])
    return json.dumps({"q": number, "now": now, "came": last, "longest": longest, "boot": boot}).encode()


def beat():
    last = time.monotonic()
    while True:
        time.sleep(0.05)
        now = time.monotonic()
        if now - last > longest[0]:
            longest[:] = now - last, now
        last = now


threading.Thread(target=beat, daemon=True).start()
door = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
door.bind(("0.0.0.0", 8080))
with open("/proc/sys/kernel/random/boot_id") as file:
    boot = file.read().strip()
while True:
    said, whence = door.recvfrom(2048)
    now = time.monotonic()
    number = json.loads(said)["q"]
    came.setdefault(number, now)
    door.sendto(answer(number, now, boot), whence)
