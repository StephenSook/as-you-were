"""How often each processor of a virtual server moved from one real processor to another, and, with "pin", each bound to one of
them so that it never does. Usage: moves.py count|pin <process of its QEMU> <its QMP socket>
A line per processor: which, its thread, the moves since it was made, the real processors that it may use."""
import json
import os
import socket
import sys
import time

what, process, place = sys.argv[1:]
with socket.socket(socket.AF_UNIX) as asked:
    asked.settimeout(20)
    asked.connect(place)
    lines = asked.makefile("rw")
    lines.readline()
    for command in "qmp_capabilities", "query-cpus-fast":
        lines.write(json.dumps({"execute": command}) + "\n")
        lines.flush()
        while "return" not in (said := json.loads(lines.readline())):
            if "error" in said:
                raise SystemExit(f"{command}: {said['error']}")
threads = {one["cpu-index"]: one["thread-id"] for one in said["return"]}
real = sorted(os.sched_getaffinity(0))
if what == "pin":
    if len(real) < len(threads):
        raise SystemExit(f"{len(threads)} processors, and only {len(real)} real ones to bind them to")
    for at, thread in threads.items():
        os.sched_setaffinity(thread, {real[at]})
for at, thread in sorted(threads.items()):
    with open(f"/proc/{process}/task/{thread}/sched") as f:
        moves = next(int(line.split(":")[1]) for line in f if line.startswith("se.nr_migrations"))
    print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW), f"processor={at} thread={thread} moves={moves} may={','.join(map(str, sorted(os.sched_getaffinity(thread))))}")
