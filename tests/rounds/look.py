#!/usr/bin/env python3
"""Only on this branch. Records each second how a test server is, to tell apart afterwards: the virtual computer stood still, its
Linux hung, or only its network was gone. look.py <folder of the server> <its address> <folder for the recording>

look.jsonl     each second: processor time of each thread of QEMU, what its monitor says, the length and end of the serial console,
               whether the server answers a ping, the processor time that this computer itself did not get
registers.txt  info registers of all processors, every 5 s, and every second while the caller waits for an answer
"""
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import threading
import time

server, address, out = pathlib.Path(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])


class Monitor:
    def __init__(self):
        self.link = None

    def ask(self, line, seconds=2):
        """What the monitor says to this, or why it says nothing."""
        try:
            if not self.link:
                self.link = socket.socket(socket.AF_UNIX)
                self.link.settimeout(seconds)
                self.link.connect(str(server / "look"))
                self.read(seconds)
            self.link.sendall(line.encode() + b"\n")
            return self.read(seconds)
        except OSError as error:
            if self.link:
                self.link.close()
            self.link = None
            return f"NOTHING: {type(error).__name__} {error}"

    def read(self, seconds):
        said, end = b"", time.monotonic() + seconds
        while not said.rstrip().endswith(b"(qemu)"):
            self.link.settimeout(max(0.01, end - time.monotonic()))
            part = self.link.recv(65536)
            if not part:
                raise OSError("closed")
            said += part
        text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", said.decode(errors="replace")).replace("\r", "")
        return text.split("\n", 1)[-1].removesuffix("(qemu) ").strip()


processors = {}  # of which process, and which of its threads are processors of the server


def threads(pid):
    """Of each thread its state, the nanoseconds that it ran, and those that it had to wait for a processor of this computer."""
    if processors.get("pid") != pid:
        found = re.findall(r"CPU #(\d+):.*thread_id=(\d+)", monitor.ask("info cpus"))
        if found:
            processors.clear()
            processors.update({thread: f"CPU {number}" for number, thread in found}, pid=pid)
    found = {}
    for task in pathlib.Path(f"/proc/{pid}/task").glob("*"):
        try:
            state = (task / "stat").read_text().rsplit(") ", 1)[1][0]
            ran, waited, _ = (task / "schedstat").read_text().split()
            found[processors.get(task.name, f"other {task.name}")] = [state, int(ran), int(waited)]
        except (OSError, IndexError, ValueError):
            pass
    return found


def silent():
    """Seconds since the caller's last answer, or None when no caller asks."""
    files = sorted(server.parent.glob("try-*/caller.jsonl"))
    try:
        with open(files[-1], "rb") as file:
            file.seek(max(0, file.seek(0, 2) - 4000))
            lines = [json.loads(x) for x in file.read().split(b"\n")[1:-1]]
        last = [x for x in lines if "answer" in x][-1]
    except (OSError, ValueError, IndexError):
        return None
    return None if "end" in lines[-1] else (time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - last["ns"]) / 1e9


def crashed():
    return any("round: planted crash" in x.read_text(errors="replace") for x in server.parent.glob("try-*.log"))


pings = {"answered": None}


def ping():
    while True:
        done = subprocess.run(["ping", "-n", "-c1", "-W1", address], capture_output=True)
        if done.returncode == 0:
            pings["answered"] = time.time()
        time.sleep(1)


threading.Thread(target=ping, daemon=True).start()
monitor, count, asked = Monitor(), 0, False
with open(out / "look.jsonl", "a", buffering=1) as record, open(out / "registers.txt", "a", buffering=1) as registers:
    while True:
        began = time.monotonic()
        try:
            pid = int((server / "qemu.pid").read_text())
            os.stat(f"/proc/{pid}")
        except (OSError, ValueError):
            time.sleep(0.5)
            continue
        wait, count = silent(), count + 1
        row = {"at": time.time(), "raw": time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW), "pid": pid, "silent": wait}
        row["threads"] = threads(pid)
        row["status"] = monitor.ask("info status")
        try:
            with open(server / "console.txt", "rb") as console:
                row["console"] = console.seek(0, 2)
                console.seek(max(0, row["console"] - 160))
                row["last"] = console.read().decode(errors="replace")
        except OSError:
            pass
        row["ping"] = pings["answered"]
        row["computer"] = pathlib.Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:]
        row["load"] = pathlib.Path("/proc/loadavg").read_text().split()[:3]
        record.write(json.dumps(row) + "\n")
        if count % 5 == 0 or (wait or 0) > 3:
            registers.write(f"==== {row['at']:.3f} silent {wait}\n{monitor.ask('info registers -a')}\n")
        if (wait or 0) > 15 and not asked and not crashed():
            # Nothing was planted, and the machine is silent. Linux itself is asked over the serial line what its processors do.
            asked = True
            for letter in b"lwt":
                registers.write(f"==== {time.time():.3f} break and {chr(letter)}: {monitor.ask('chardev-send-break console')}\n")
                try:
                    with socket.socket(socket.AF_UNIX) as line:
                        line.settimeout(2)
                        line.connect(str(server / "console"))
                        line.sendall(bytes([letter]))
                        time.sleep(1.5)
                except OSError as error:
                    registers.write(f"the serial line takes nothing: {error}\n")
        time.sleep(max(0, 1 - (time.monotonic() - began)))
