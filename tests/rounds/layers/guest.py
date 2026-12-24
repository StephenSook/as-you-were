# Runs in the machine: fills 48 MiB of its memory with bytes that only it has, and goes on changing some of them.
import os
import time

pages = [bytearray(os.urandom(4096)) for _ in range(12288)]
at = 0
while True:
    for _ in range(64):
        pages[at % len(pages)][:] = os.urandom(4096)
        at += 1
    time.sleep(0.05)
