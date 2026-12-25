# Runs in the machine of late-release.sh. Both of its processors count without a pause, each on a number of its own, so the
# machine is hardly ever outside of its own code. Whoever connects is told which start of the machine this is and the counts.
# Ten times a second it writes the time and the start onto its own disk and has that synced: a start that ran while nobody
# heard of it is in there too.
import json
import mmap
import os
import socket
import time

boot = open("/proc/sys/kernel/random/boot_id").read().strip()
processors = sorted(os.sched_getaffinity(0))
counts = mmap.mmap(-1, 4096)
own = memoryview(counts).cast("Q")
for place, processor in enumerate(processors):
    if os.fork() == 0:
        os.sched_setaffinity(0, {processor})
        count = 0
        while True:
            count += 1
            own[place] = count
if os.fork() == 0:
    with open("/beats", "a", buffering=1) as beats:
        while True:
            beats.write(f"{time.time_ns()} {boot}\n")
            os.fsync(beats.fileno())
            time.sleep(0.1)
door = socket.create_server(("0.0.0.0", 8080), backlog=1024)
while True:
    other, _ = door.accept()
    with other:
        try:
            other.settimeout(5)
            other.sendall(json.dumps({"boot": boot, "counts": list(own[:len(processors)])}).encode() + b"\n")
        except OSError:
            pass  # Whoever asked is gone.
