# SPDX-License-Identifier: Apache-2.0
# Runs in a server while a machine moves. It reads what the machine's monitor keeps of it on /keep and what the worker says of
# the rounds, tells each change to the outside, and in the wanted moment it tells the other server and panics this one's Linux.
# `journalctl` would come too late for that: it hands a line on up to a quarter of a second after it was written. So the lines are read
# from the journal's own file.
import json
import mmap
import os
from pathlib import Path
import re
import socket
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


def written(journal, end):
    """What was put into a journal's file from the byte `end` on, up to its last object, and where that one begins. The header has its
    place at 136 (systemd's JOURNAL_FILE_FORMAT). It is not read yet: journald may still write it, and an entry follows each line."""
    last = int.from_bytes(journal[136:144], "little")
    return journal[end:last], max(last, end)


def begun(machine, text):
    """The numbers of the rounds that the worker says it begins with the machine. A short line lies there as it was written."""
    lines = (re.sub(rb"\x1b\[[0-9;]*m", b"", line) for line in re.findall(rb"[^\0\n]*a round of the move begins[^\0\n]*", text))
    return [int(re.search(rb"\bround=(\d+)", line)[1]) for line in lines if machine.encode() in line]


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
        path = Path("/var/log/journal") / Path("/etc/machine-id").read_text().strip() / "system.journal"
        inode, journal, end = None, b"", 0
        while True:
            at = path.stat()
            if at.st_ino != inode or at.st_size != len(journal):
                with path.open("rb") as file:
                    journal = mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ)
                # The first file is read from here on, and one that journald begins when that is full from its beginning.
                end = written(journal, 0)[1] if inode is None else end if at.st_ino == inode else 0
                inode = at.st_ino
            for _ in range(20):
                text, end = written(journal, end)
                for number in begun(self.machine, text):
                    self.saw(f"round {number}")
                time.sleep(0.001)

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
