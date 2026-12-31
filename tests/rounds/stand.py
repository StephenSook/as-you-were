"""A stand-in for the server, for tests only. It plays the server's console, its boot IDs and the
machine list. The guest's program, both connections, the clock and the record are the real ones."""
import json
from hashlib import sha256
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from uuid import uuid4

from judge import VIRTAX
from virtax import Rig, TODAY
from witness import clock

VERSION = f"vx {TODAY}, built from {VIRTAX[TODAY]}."
LINE = "[   12.000000] Kernel panic - not syncing: sysrq triggered crash"
GOES = "[   12.000000] virtax_host: this kernel goes over to the second one, as it was told to"
KERNEL = "6.18.66-played"
ARGUMENTS = "console=ttyS0 nousershstk"
SECOND = "7.0.0-played-second"
BEGINS = 60  # So many seconds a guest may take to begin. On a crowded computer 5 were too few, and no test is about this.
# These tests may be allowed any part of a computer, and another part a moment later. A guest has all of its own,
# counts them from 0, and does not see where the computer lets them run.
PROCESSORS = """
import os, threading
mine, bind, its = sorted(os.sched_getaffinity(0)), os.sched_setaffinity, threading.local()
of_all = set(range(len(mine)))
def set_processors(pid, cpus):
    global of_all
    its.cpus = set(cpus)
    if threading.current_thread() is threading.main_thread():
        of_all = its.cpus  # The other threads begin with those of the first one.
    try:
        bind(pid, {mine[cpu] for cpu in cpus})
    except OSError:
        pass  # Taken from these tests in the meantime. The thread runs on another one.
os.sched_getaffinity = lambda pid: set(getattr(its, "cpus", of_all))
os.sched_setaffinity = set_processors
"""
# One Linux runs every guest here, so each start gets a boot ID and a kernel name of its own.
GUEST = PROCESSORS + """
import pathlib, sys, time
work, kernel, boot, cpus, idle = sys.argv[1:6]
del sys.argv[1:6]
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
# A processor that Linux no longer has.
all_of_them = os.sched_getaffinity
os.sched_getaffinity = lambda pid: all_of_them(pid) - ({1} if pathlib.Path("processor-1-gone").exists() else set())
# A disk that lost one block. Linux still has it in its memory and shows it to an ordinary read.
opened = os.open
def lossy(path, flags, *a, **k):
    lost, again = pathlib.Path("lost-block"), pathlib.Path("written-again")
    if not str(path).startswith("witness.numbers-"):
        return opened(path, flags, *a, **k)
    if flags & os.O_APPEND and again.exists():  # So many numbers later the program puts the lost one back.
        again.write_text(str(left := int(again.read_text()) - 1))
        if not left:
            lost.unlink()
            again.unlink()
    if flags & os.O_DIRECT and lost.exists():
        data, at = bytearray(read_bytes(path)), int(lost.read_text()) * 4096
        data[at:at+4096] = bytes(4096)
        path = "surface"
        pathlib.Path(path).write_bytes(data)
    return opened(path, flags, *a, **k)
read_bytes = lambda p: pathlib.Path(p).read_bytes()
os.open = lossy
source = read(pathlib.Path(work))
assert source.count("IDLE = 150 ") == 1
exec(compile(source.replace("IDLE = 150 ", f"IDLE = {idle} "), work, "exec"),
     {"__name__": "__main__", "__file__": work})
"""

# What a real server has where vx is, and what it is called here: five secrets that lie only there.
VIRTAX = "/root/cluster/.virtax-state/"
HOLDS = {VIRTAX + "api-key": "api", VIRTAX + "kek": "kek", VIRTAX + "node-key": "node", VIRTAX + "ca-key.pem": "ca",
         "/root/.ssh/id_ed25519": "inner"}


class Stand(Rig):
    patience = 2
    looks = 2  # s. How long a new connection waits at most for the guest.

    def __init__(self, folder, *, cpus=2, away=None, slow=0.5, new=False, reset=False,
                 lost=False, takeover=False, forgets=False, idle=150, lingers=0, boots=0.3, rearms=None,
                 kind="qemu"):
        """A crash freezes the guest: for good, or for `away` seconds. With `new` another start
        of it answers at the same address, with `reset` the connections end at once. With `lost`
        the server knows no such machine when it is back. With `takeover` a second Linux starts
        with the record of the crash, and with `forgets` the disk lost a confirmed number: for good, or until
        the guest has written so many more. The old Linux
        `lingers` for so many seconds after its last line, or longer until the caller has had an answer in
        them, and the next one can be asked after `boots` seconds. After `rearms` more it is protected again.
        No server is back at once: the caller
        has to have read the last answer and sent the request that meets the crash."""
        super().__init__(7, kind=kind)
        self.folder, self.cpus = folder, cpus
        self.orders = folder / "orders.jsonl"
        self.away, self.slow, self.new, self.reset = away, slow, new, reset
        self.lost, self.known = lost, True
        self.takeover, self.forgets, self.idle = takeover, forgets, idle
        self.loaded = takeover  # Is a second Linux ready for the next crash?
        self.lingers, self.boots, self.rearms = lingers, boots, rearms
        self.dying = None
        self.arguments, self.second_boot = ARGUMENTS, None
        self.after_crash, self.extra = "", ""  # What the console shows of the next Linux.
        self.listener = ["tail", "-n", "0", "-F", str(folder / "witness.console")]
        self.children = []
        self.deaf = False  # Does the console show nothing of what the server says?
        self.worker, self.found = uuid4().hex, 0  # This start of virtax's worker, and when it had found the machine.
        self.finds = 0.3  # So many seconds after its start it has.
        self.tells = 1.5  # So many seconds after a new start the caller hears that its old connections are gone. None: not from here.
        self.began = clock() - 100 * 10**9  # Since when does this Linux run?
        self.played = {name: 2 * uuid4().hex for name in ("login", "host", *HOLDS.values())}  # Its keys.
        for name, file in (("login", "key"), ("host", "ssh_host_ed25519_key")):
            (folder / file).write_text(f"-----BEGIN PLAYED-----\n{self.played[name]}\n-----END PLAYED-----\n")
        # What the driver of a real server says of it, and of the other one that hears its console.
        self.shown = [f"folder={folder}", "address=server.example", "host_key=ssh-ed25519 AAAAserver",
                      "listener_address=listener.example", "listener_key=ssh-ed25519 AAAAlistener",
                      f"listener_boot={uuid4()}", f"login_file={folder / 'key'}"]
        self.machine, self.version, self.on = "m-played", VERSION, "played"
        self.boot, self.text = str(uuid4()), "a line of an earlier boot\n"
        self.start()

    def holds(self):
        """Its programs. Each has a hash of its own, and with a second Linux they are all of one release."""
        ours = ["raise", "raise-first", "raise-net", "raise-next", "raise-state"] if self.takeover else []
        made = {name: sha256(name.encode()).hexdigest() for name in ("virtax-vmm", "virtax-worker", "virtax_host", *ours)}
        there = {("/usr/lib/raise/" if name in ours else "/usr/local/bin/") + name: value
                 for name, value in made.items() if name != "virtax_host"}
        image = "/usr/lib/raise/second-6.8.0-played.img"
        if self.takeover:
            there[image] = sha256(b"image").hexdigest()
        return dict(node=self.on, programs=there, running={name: [made[name]] for name in made if name not in ours},
                    release=made if self.takeover else None,
                    second=dict(boot=self.boot, kernel="1" * 64, image=image, loaded="2" * 64) if self.loaded else None)

    def protection(self):
        """What `raise loaded` says there, and what the Linux after a crash has written of itself."""
        if self.rearms is not None and clock() - self.began > (self.boots + self.rearms) * 10**9:
            self.loaded = True
        why = [] if self.loaded else ["no second Linux is loaded yet"]
        up = (clock() - self.began) // 10**6
        server = dict(boot=self.boot, at_ms=up, lacks=why)
        grown = dict(cpus=self.cpus, memory_kb=2000000, micros=700000, reasons=[])
        return "\n".join([self.boot, f"{up // 1000}.{up % 1000 // 10:02} 1.00", str(self.cpus), "2000000", str(len(why)), json.dumps(server),
                          json.dumps(grown) if self.second_boot == self.boot else "",
                          *(f"NOT PROTECTED: {reason}" for reason in why)]) + "\n"

    def start(self):
        self.log = self.folder / f"guest-{len(self.children)}.log"
        with self.log.open("x") as out:
            self.children.append(subprocess.Popen(
                [sys.executable, "-c", GUEST, str(Path(__file__).with_name("work.py")),
                 KERNEL, str(uuid4()), str(self.cpus), str(self.idle), "0"],
                cwd=self.folder, stdout=out, env={"PATH": os.environ["PATH"]}))
        end = time.monotonic() + BEGINS
        while not (first := self.log.read_text()).endswith("\n"):
            if self.children[-1].poll() is not None or time.monotonic() > end:
                raise RuntimeError("the played guest did not begin")
            time.sleep(0.01)
        self.target = f"localhost:{int(first)}"

    def stop(self):
        for child in self.children:
            child.kill()
            child.wait(timeout=5)

    def key_files(self, folder):
        return super().key_files(folder) if self.kind == "metal" else [folder / "key", folder / "ssh_host_ed25519_key"]

    def inspection(self, timeout=2):
        return super().inspection(min(timeout, self.looks))

    def ear(self):
        return self.listener

    def call(self, action, *args, timeout=120):
        if self.dying:  # The driver has read the last line, or it would not ask for the next thing.
            child, self.dying = self.dying, None
            self.later(0, self.linger, child)
        if action == "show" and self.kind == "metal":
            return "\n".join(self.shown) + "\n"
        if action == "ssh":
            up = f"{(clock() - self.began) // 10**7 / 100:.2f} 0.00"  # Linux leaves out what is less than a hundredth.
            if "/dev/kmsg" in args[0]:
                if not self.deaf:
                    self.text += "[   11.000000] " + args[0].split("<1>")[1].split("'")[0] + "\n"
                return ""
            if "systemctl restart virtax-worker" in args[0]:
                old, self.worker, self.found = self.worker, uuid4().hex, clock() + self.finds * 10**9
                return f"{old}\n{self.worker}\n"
            if "journalctl" in args[0]:
                assert f"_SYSTEMD_INVOCATION_ID={self.worker} " in args[0]
                return f"found a machine running id={self.machine}\n" if clock() >= self.found else ""
            if "/usr/local/bin/vx" in args[0]:
                return f"{sha256(b'vx').hexdigest()}  /usr/local/bin/vx\n"
            if "/run/raise/load.json" in args[0]:
                return json.dumps(self.holds())
            if args[0].startswith("cat /root/"):
                return self.played[HOLDS[args[0].removeprefix("cat ")]] + "\n"
            if args[0] == "cat /etc/ssh/ssh_host_*_key":
                return (self.folder / "ssh_host_ed25519_key").read_text()
            if "/proc/cpuinfo" in args[0]:
                return f"6.8.0-played\nmodel name : played\n{self.arguments}\n"
            if "SHA256SUMS" in args[0]:
                return f"{'0' * 64}  SHA256SUMS\n"
            if "/proc/vmcore" in args[0]:
                there = self.second_boot == self.boot
                return f"{SECOND}\n#1 SMP played\n{self.boot}\n{up}\n" if there else ""
            if "raise loaded" in args[0]:
                return self.protection()
            if "kexec_crash_loaded" in args[0]:
                return f"{int(self.loaded)}\n"
            if "virtax-vmm" in args[0]:
                return f"{self.children[-1].pid}\n"
            if args[0].startswith("kill -"):
                how, pid = args[0].split()[1:3]
                assert int(pid) == self.children[-1].pid
                if how == "-STOP":
                    self.halt(self.children[-1], signal.SIGSTOP)
                else:
                    assert how == "-CONT"
                    self.children[-1].send_signal(signal.SIGCONT)
                return ""
            return f"{self.boot}\nN\n{up}\n"
        if action == "console":
            return str(len(self.text)) if args[0] == "--size" else self.text[int(args[1]):]
        if action == "wait":
            time.sleep(self.boots)
            self.text += self.after_crash + self.extra
            if self.new and self.tells is not None:
                # The old connections are known to no program there now. The caller hears that a moment later.
                self.later(self.tells, self.children[-2].kill)
            return ""
        assert action == "crash"
        # It is told to go over to another Linux, or it crashes.
        goes = args[:1] == ("--by",)
        end = GOES if goes else LINE
        before, start, self.loaded = self.boot, len(self.text), False
        time.sleep(self.slow)
        asked = self.order()
        child = self.children[-1]
        if self.lingers:
            self.dying = child
        else:
            self.end(child)
        if self.forgets:
            if self.forgets is not True:
                (self.folder / "written-again").write_text(str(self.forgets))
            # The last number can still be on its way. The one before it was confirmed.
            (self.folder / "lost-block").write_text(str(self.numbers() - 2))
        self.text += end + "\n"
        self.died = clock()
        self.boot, self.began = str(uuid4()), clock()
        self.second_boot = self.boot if self.takeover else None
        release, record = (SECOND, " elfcorehdr=0x34000000") if self.takeover else ("6.8.0-played", "")
        self.after_crash = (f"[    0.000000] Linux version {release} (played)\n"
                            f"[    0.000000] Kernel command line: {ARGUMENTS}{record}\n")
        self.known = not self.lost
        if self.new:
            self.start()
        return (f"planted={'change' if goes else 'sysrq'}\nasked_ns={asked}\nconsole_from={start}\n"
                f"boot_before={before}\npanic={end}\n")

    def order(self):
        """When the order to crash went out. The machine ran on for a moment after it."""
        asked = clock()
        self.run_on(0.3)
        return asked

    def numbers(self):
        """How many numbers the guest has on its disk for the newest caller."""
        files = [path.stat() for path in self.folder.glob("witness.numbers-*")]
        return max(files, key=lambda s: s.st_mtime_ns).st_size // 4096 if files else 0

    def run_on(self, seconds):
        """The machine runs on for so long, and until the caller has had an answer in that time, however slow
        the disk of this computer is: the guest answers when a number is on it. Of three new numbers the
        second can be one that the guest sent without being asked. The third was asked for by a caller that
        had the answer to one of the two. A caller that asks nothing more is not waited for."""
        end, had = clock() + seconds * 10**9, self.numbers()
        for _ in range(1000):
            if clock() >= end and self.numbers() >= had + 3:
                return
            time.sleep(0.01)

    def linger(self, child):
        self.run_on(self.lingers)
        self.end(child)

    def end(self, child):
        self.halt(child, signal.SIGKILL if self.reset else signal.SIGSTOP)
        if self.away is not None:
            self.later(self.away, self.wake, child)

    @staticmethod
    def halt(child, how):
        """Only when Linux says so do all threads of the guest stand still, or are gone. Until then some of them run on."""
        child.send_signal(how)
        if child.returncode is None:
            os.waitid(os.P_PID, child.pid, os.WSTOPPED | os.WEXITED | os.WNOWAIT)

    def wake(self, child):
        with (self.folder / "went-on").open("a") as file:
            file.write(f"{clock()}\n")
        child.send_signal(signal.SIGCONT)

    @staticmethod
    def later(seconds, *what):
        timer = threading.Timer(seconds, what[0], what[1:])
        timer.daemon = True
        timer.start()

    def vx(self, *args, timeout=60):
        action = args[:2]
        if action == ("machine", "get"):
            if not self.known:
                raise RuntimeError("vx machine get")
            up = self.children[-1].poll() is None
            return json.dumps(dict(id=self.machine, phase="running" if up else "stopped",
                                   on=self.on, made="played", shape=dict(cpus=self.cpus)))
        if action == ("machine", "stop"):
            if not self.known:
                raise RuntimeError("vx machine stop")
            self.stop()
            return ""
        assert action == ("machine", "start")
        self.known = True
        self.start()
        return ""
