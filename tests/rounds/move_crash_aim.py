# SPDX-License-Identifier: Apache-2.0
# Runs in a server while a machine moves. It reads what the machine's monitor keeps of it on /keep and what the worker says of
# the rounds, tells each change to the outside, and in the wanted moment it tells the other server and panics this one's Linux.
# A log line alone would come too late for that: the log hands it on up to a quarter of a second after it was written.
import json
import mmap
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time

DOOR = 7701  # The outside listens there, and each of the two servers for the other one.
PAGE, BODY = 4096, 64
PHASES = "STARTING", "RUNNING", "PAUSED", "HANDED_OUT"  # virtax/worker/vmm/proto/virtax/vmm/kept.proto, Phase
SYSRQ = Path("/proc/sysrq-trigger")


def varint(data, at):
    said = shift = 0
    while True:
        byte = data[at]
        said, at, shift = said | (byte & 127) << shift, at + 1, shift + 7
        if byte < 128:
            return said, at


def newest(kept):
    """The number of the newest whole record and where it begins. The writer has its number at 0 while it writes one
    (virtax/worker/vmm/src/keep/record.rs)."""
    slot = (len(kept) - PAGE) // 2
    return max((int.from_bytes(kept[at:at + 8], "little"), at) for at in (PAGE, PAGE + slot))


def phase(kept, at):
    """Field 2 of the `Order` that begins here. A phase of 0 is not written down."""
    here = at + BODY
    end, said = here + int.from_bytes(kept[at + 8:at + 16], "little"), 0
    while here < end:
        key, here = varint(kept, here)
        if key & 7 == 0:
            value, here = varint(kept, here)
            said = value if key >> 3 == 2 else said
        elif key & 7 == 2:
            length, here = varint(kept, here)
            here += length
        else:
            raise ValueError(f"field {key >> 3} of an order is of kind {key & 7}")
    return PHASES[said]


class Aim:
    def __init__(self, name, machine, outside, other, when, wait_ms):
        self.name, self.machine, self.outside, self.other, self.when, self.wait = name, machine, outside, other, when, wait_ms / 1000
        self.out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.trigger, self.fired = SYSRQ.open("wb", buffering=0), threading.Lock()

    def tell(self, **more):
        self.out.sendto(json.dumps(dict(server=self.name, up_ns=time.monotonic_ns(), **more)).encode(), (self.outside, DOOR))

    def saw(self, what, **more):
        self.tell(saw=what, **more)
        if what == self.when and self.fired.acquire(blocking=False):
            if self.wait:
                time.sleep(self.wait)
            if self.other != "-":
                self.out.sendto(b"now", (self.other, DOOR))
            self.tell(panics="as wanted")
            self.trigger.write(b"c")

    def hears(self):
        door = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        door.bind(("0.0.0.0", DOOR))
        self.tell(listens=True)
        while door.recv(16) != b"now":
            pass
        if self.fired.acquire(blocking=False):
            self.tell(panics="the other one does")
            self.trigger.write(b"c")

    def rounds(self):
        log = subprocess.Popen(["journalctl", "-f", "-n", "0", "-o", "cat", "-u", "virtax-worker"], stdout=subprocess.PIPE, text=True,
                               errors="replace")
        for line in log.stdout:
            if self.machine in line and "a round of the move begins" in line:
                plain = re.sub(r"\x1b\[[0-9;]*m", "", line)
                self.saw("round " + re.search(r"\bround=(\d+)", plain)[1])

    def phases(self):
        path, kept, inode, had, turn = Path("/keep/machines") / self.machine / "order", None, None, None, 0
        while True:
            turn += 1
            if kept is None or turn % 50 == 0:
                # A monitor that is made ready for the machine makes the file anew.
                try:
                    at = path.stat()
                    if at.st_ino != inode and at.st_size > PAGE:
                        with path.open("rb") as file:
                            kept, inode, had = mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ), at.st_ino, None
                except FileNotFoundError:
                    if kept is not None:
                        kept = inode = had = None
                        self.saw("nothing kept")
            if kept is not None:
                number, at = newest(kept)
                if number and number != had:
                    said = phase(kept, at)
                    if int.from_bytes(kept[at:at + 8], "little") == number:
                        had = number
                        self.saw(said, number=number)
            time.sleep(0.0001)


def main():
    name, machine, outside, other, when, wait_ms = sys.argv[1:]
    os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(10))  # It sleeps nearly all the time, and its threads get the same.
    aim = Aim(name, machine, outside, other, when, float(wait_ms))
    for does in (aim.hears, aim.rounds):
        threading.Thread(target=does, daemon=True).start()
    aim.phases()


if __name__ == "__main__":
    main()
