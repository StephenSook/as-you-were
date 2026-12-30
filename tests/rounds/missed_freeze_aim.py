# SPDX-License-Identifier: Apache-2.0
# Runs in the servers while missed_freeze.py orders a move.
#   hold <name> <outside>                   holds this server's control node still when it hears "hold", and lets it go at "go"
#   aim <machine> <outside> <control>...    on the server that has the machine: when its worker begins to switch the move, it says "hold" to
#                                           each control node, and it writes down by its own clock when all of them stood
# The worker's lines are read from the journal's own file: `journalctl` hands a line on up to a quarter of a second after it was written.
import json
import mmap
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import threading
import time

DOOR, AIM = 7701, 7702  # The outside and each `hold` listen at the first one, `aim` at the second one.
# The third line that the worker writes then, all within a tenth of a millisecond. The two before it are longer than 512 bytes, and journald
# packs those: they do not lie in its file as they were written.
SWITCHES = b"moving the machine: it is held still"


def tell(out, outside, name, **more):
    out.sendto(json.dumps(dict(server=name, **more)).encode(), (outside, DOOR))


def stands(pid, proc=Path("/proc")):
    return (proc / str(pid) / "stat").read_text().rsplit(") ", 1)[1][0] == "T"


def hold(name, outside):
    out, door = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2))
    door.bind(("0.0.0.0", DOOR))
    pid = int(subprocess.run(["systemctl", "show", "-p", "MainPID", "--value", "virtax-control.service"], capture_output=True, text=True,
                             check=True).stdout)
    if pid < 2:
        raise SystemExit("no control node runs here")
    tell(out, outside, name, listens=True, pid=pid)
    while True:
        word, who = door.recvfrom(16)
        if word == b"hold":
            os.kill(pid, signal.SIGSTOP)
            end = time.monotonic() + 2
            while not stands(pid) and time.monotonic() < end:
                time.sleep(0.0002)
            if stands(pid):
                out.sendto(name.encode(), (who[0], AIM))
                tell(out, outside, name, held=True)
        elif word == b"go":
            os.kill(pid, signal.SIGCONT)
            tell(out, outside, name, freed=True)
            return


def written(journal, end):
    """What was put into a journal's file from the byte `end` on, as in move_crash_aim.py."""
    last = int.from_bytes(journal[136:144], "little")
    return journal[end:last], max(last, end)


def switches(machine, text):
    """Whether the worker says there that it holds this machine still for its move."""
    lines = (re.sub(rb"\x1b\[[0-9;]*m", b"", line) for line in re.findall(rb"[^\0\n]*" + SWITCHES + rb"[^\0\n]*", text))
    return any(machine.encode() in line for line in lines)


def answers(door, controls, tells):
    stood = set()
    while len(stood) < controls:
        stood.add(door.recv(16))
    tells(all_held=time.time())


def aim(machine, outside, *controls):
    out, door = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2))
    door.bind(("0.0.0.0", AIM))
    threading.Thread(target=answers, args=(door, len(controls), lambda **more: tell(out, outside, "a", **more)), daemon=True).start()
    path = Path("/var/log/journal") / Path("/etc/machine-id").read_text().strip() / "system.journal"
    inode, journal, end = None, b"", 0
    while True:
        at = path.stat()
        if at.st_ino != inode or at.st_size != len(journal):
            with path.open("rb") as file:
                journal = mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ)
            end = written(journal, 0)[1] if inode is None else end if at.st_ino == inode else 0
            if inode is None:
                tell(out, outside, "a", listens=True)
            inode = at.st_ino
        for _ in range(20):
            text, end = written(journal, end)
            if switches(machine, text):
                for control in controls:
                    out.sendto(b"hold", (control, DOOR))
                tell(out, outside, "a", switches=time.time())
                while True:  # The answers still come in the other thread.
                    time.sleep(60)
            time.sleep(0.001)


if __name__ == "__main__":
    os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(10))  # It sleeps nearly all the time, and its threads get the same.
    dict(hold=hold, aim=aim)[sys.argv[1]](*sys.argv[2:])
