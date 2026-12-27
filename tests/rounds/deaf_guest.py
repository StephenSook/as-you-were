# Runs in the machine and tells whether each of its processors still gets its timer, and each queue of its card its interrupts.
# For each processor one process that is bound to it counts, and sleeps 100 ms between two counts: it needs that processor's own
# timer. Whoever connects is told the counts, what /proc/interrupts has for the timers and the virtio queues and to which processor
# each queue belongs, and on which processor the connection came in. A processor that is gone is not in the answer: Linux moves its
# process to another one, where it counts on. deaf.py asks it. These are functions alone, and the last line of the program calls one
# of them:
#   beside(<port>)   while the program below it goes on, for as long as that one runs
#   alone(<port>)    by itself, also when the one who started it is gone
import json
import mmap
import os
import socket
import time

SO_INCOMING_CPU = 49


def interrupts():
    with open("/proc/interrupts") as file:
        first, *lines = file.read().splitlines()
    width, found = len(first.split()), {}
    for number, *rest in map(str.split, lines):
        if number == "LOC:":
            found["timer"] = {"counts": [int(x) for x in rest[:width]]}
        elif "virtio" in rest[-1]:
            try:
                with open(f"/proc/irq/{number[:-1]}/effective_affinity_list") as file:
                    to = file.read().strip()
            except OSError:
                to = None
            found[rest[-1]] = {"counts": [int(x) for x in rest[:width]], "to": to}
    return found


def tells(port, starter):
    own, processors = os.getpid(), sorted(os.sched_getaffinity(0))
    counts = mmap.mmap(-1, 8 * len(processors))
    for place, processor in enumerate(processors):
        if os.fork() == 0:
            os.sched_setaffinity(0, {processor})
            count = 0
            while os.getppid() == own:
                time.sleep(0.1)
                count += 1
                counts[8 * place:8 * place + 8] = count.to_bytes(8, "little")
            os._exit(0)
    with open("/proc/sys/kernel/random/boot_id") as file:
        started = file.read().strip()
    door = socket.create_server(("0.0.0.0", port), backlog=1024)
    door.settimeout(1)
    while starter in (None, os.getppid()):
        try:
            other, _ = door.accept()
        except TimeoutError:
            continue
        with other:
            try:
                there = os.sched_getaffinity(0)
                said = {"boot": started, "processors": [x for x in processors if x in there], "interrupts": interrupts(),
                        "came_in": other.getsockopt(socket.SOL_SOCKET, SO_INCOMING_CPU),
                        "counts": [int.from_bytes(counts[8 * i:8 * i + 8], "little") for i, x in enumerate(processors) if x in there]}
                other.settimeout(5)
                other.sendall(json.dumps(said).encode() + b"\n")
            except OSError:
                pass  # Whoever asked is gone.


def beside(port):
    starter = os.getpid()
    if os.fork() == 0:
        try:
            tells(port, starter)
        finally:
            os._exit(0)


def alone(port):
    if os.fork() == 0:
        os.setsid()
        nothing = os.open(os.devnull, os.O_RDWR)
        for one in range(3):
            os.dup2(nothing, one)
        try:
            tells(port, None)
        finally:
            os._exit(0)


