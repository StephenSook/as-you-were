"""A stand-in for the server, for tests only. It plays the server's console, its boot IDs and the
machine list. The guest's program, both connections, the clock and the record are the real ones."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from uuid import uuid4

from judge import VERSION
from virtax import Rig
from witness import clock

LINE = "[   12.000000] Kernel panic - not syncing: sysrq triggered crash"
KERNEL = "6.18.66-played"
# One Linux runs every guest here, so each start gets a boot ID and a kernel name of its own.
GUEST = """
import os, pathlib, runpy, sys, time
work, kernel, boot, cpus = sys.argv[1:5]
del sys.argv[1:5]
os.sched_setaffinity(0, range(int(cpus)))
real, read = os.uname(), pathlib.Path.read_text
os.uname = lambda: os.uname_result((real[0], real[1], kernel, real[3], real[4]))
pathlib.Path.read_text = lambda p, *a, **k: (
    boot if str(p) == "/proc/sys/kernel/random/boot_id" else read(p, *a, **k))
sleep = time.sleep
def nap(seconds):
    while pathlib.Path("timer-1-dead").exists() and os.sched_getaffinity(0) == {1}:
        sleep(0.05)
    sleep(seconds)
time.sleep = nap
runpy.run_path(work, run_name="__main__")
"""


class Stand(Rig):
    def __init__(self, folder, *, cpus=2, away=None, slow=0.5, new=False, reset=False,
                 lost=False):
        """A crash freezes the guest: for good, or for `away` seconds. With `new` another start
        of it answers at the same address, with `reset` the connections end at once. With `lost`
        the server knows no such machine when it is back."""
        super().__init__(7)
        self.folder, self.cpus = folder, cpus
        self.away, self.slow, self.new, self.reset = away, slow, new, reset
        self.lost, self.known = lost, True
        self.children = []
        self.machine, self.version = "m-played", VERSION
        self.boot, self.text = str(uuid4()), "a line of an earlier boot\n"
        self.start()

    def start(self):
        self.log = self.folder / f"guest-{len(self.children)}.log"
        with self.log.open("x") as out:
            self.children.append(subprocess.Popen(
                [sys.executable, "-c", GUEST, str(Path(__file__).with_name("work.py")),
                 KERNEL, str(uuid4()), str(self.cpus), "0"],
                cwd=self.folder, stdout=out, env={"PATH": os.environ["PATH"]}))
        for _ in range(500):
            if (first := self.log.read_text()).endswith("\n"):
                break
            time.sleep(0.01)
        self.target = f"localhost:{int(first)}"

    def stop(self):
        for child in self.children:
            child.kill()
            child.wait(timeout=5)

    def inspection(self, timeout=2):
        return super().inspection(min(timeout, 2))

    def call(self, action, *args, timeout=120):
        if action == "ssh":
            if "/proc/cpuinfo" in args[0]:
                return f"6.8.0-played\nmodel name : played\n{'0' * 64}  SHA256SUMS\n"
            return self.boot + "\nN\n"
        if action == "console":
            return str(len(self.text)) if args[0] == "--size" else self.text[int(args[1]):]
        if action == "wait":
            return ""
        assert action == "crash"
        before, start = self.boot, len(self.text)
        time.sleep(self.slow)
        asked = clock()
        time.sleep(0.1)
        child = self.children[-1]
        child.send_signal(signal.SIGKILL if self.reset else signal.SIGSTOP)
        self.text += LINE + "\n"
        self.boot = str(uuid4())
        if self.away is not None:
            timer = threading.Timer(self.away, child.send_signal, [signal.SIGCONT])
            timer.daemon = True
            timer.start()
        self.known = not self.lost
        if self.new:
            self.start()
        return (f"planted=sysrq\nasked_ns={asked}\nconsole_from={start}\n"
                f"boot_before={before}\npanic={LINE}\n")

    def vx(self, *args, timeout=60):
        action = args[:2]
        if action == ("machine", "logs"):
            return self.log.read_text()
        if action == ("machine", "get"):
            if not self.known:
                raise RuntimeError("vx machine get")
            up = self.children[-1].poll() is None
            return json.dumps(dict(id=self.machine, phase="running" if up else "stopped",
                                   on="played", made="played"))
        if action == ("machine", "stop"):
            if not self.known:
                raise RuntimeError("vx machine stop")
            self.stop()
            return ""
        assert action == ("machine", "start")
        self.known = True
        self.start()
        return ""
