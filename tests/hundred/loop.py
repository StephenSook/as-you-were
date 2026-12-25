#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One machine and one connection from outside, while the servers under the machine crash in turn.

  loop.py plan [--seed <n>] [--rounds <n>]
        What the seed says of each round: the pause since the crash before, and the processor that panics.
  loop.py run <new folder> --servers <A> <B> [--seed <n>] [--rounds <n>] [--last <hh:mm>]
        The machine starts on A. In each round the server under it panics, its second Linux runs the machine on, virtax moves the
        machine to the other server, and the one that crashed is restarted. Then that is protected again, and the next round is
        its neighbour's. The next crash comes when the seed says so, and later when a server is not ready yet. After `--last`,
        in UTC, no server crashes any more.
  loop.py try <new folder> --servers <A> <B>
        The same for two rounds without a crash.
  loop.py control <new folder> --servers <A> <B>
        One round in which our second Linux is taken out of the server before it crashes. Then the server restarts as it would with
        virtax alone. The machine and its connection have to be lost, and this has to see it.
  loop.py check <folder>
        The loop's own count, once more from the file.

It stops at the first fault, whatever it is, and leaves the machine and the servers as they are. It never begins again by itself.
A fault is: the connection ends, a line of the machine is missing or comes twice or answers another number, another start of the
machine or of its program answers, a page of its memory is wrong, or a step does not come to its end in its time.
Exit code: 0 all rounds held (control: the loss was seen), 1 a fault, 2 it did not begin, 3 a server died of the computer under it,
4 it ended before its last round without a fault, because the time was over or a second Linux had little memory left."""
import argparse
from bisect import bisect_left, bisect_right
import json
import os
from pathlib import Path
import random
import re
import secrets
import shlex
import socket
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "rounds"))
import elsewhere  # noqa: E402
from elsewhere import SERVER, Incomplete, now, on, part, reach, tree  # noqa: E402
from packets import Capture, way  # noqa: E402

YES = "protected against a crash of this server's Linux: yes"
NONE = "this server keeps machines: 0 now"
PANIC = "Kernel panic - not syncing: sysrq triggered crash"
PAUSES, PROCESSORS = (90, 110), 2  # s from one crash to the next, and how many processors each of the two servers has
ASKS = 0.05  # s between a line of the machine and the next number
# In seconds: from the moment that the cluster has the machine again until the loop looks, and from the move to the restart.
SETTLE, REST = 3, 5
# This part of a second Linux's memory may be in use. When it is more, the series ends before a machine could stand still for that.
FULL = 0.79
UNITS = "systemd-journal-flush.service ssh.service virtax-storage.service virtax-worker.service raise-net.service"
# What a server that crashed says of its memory, of what grows on its drive, and of the steps that brought the machine back.
HELD = f"""free -m | sed -n 2p; ps -eo rss,etimes,args --sort=-rss | head -12 | cut -c1-120
du -xk -d 2 /var/log /var/lib /var/cache /boot /etc /usr/lib/raise 2> /dev/null | sort -rn | head -14 | sed 's/$/ KiB on the drive/'
ls /var/log/journal/* | wc -l | sed 's/$/ files of the journal/'
for unit in {UNITS}; do echo "$(systemctl show -P ActiveEnterTimestampMonotonic $unit) us $unit"; done
/usr/lib/raise/raise status 2>&1
grep -H . /run/raise/steps.txt /run/raise/net.txt 2> /dev/null; true"""
STATUS = ("/usr/lib/raise/raise status 2>&1; echo $?; cat /proc/sys/kernel/random/boot_id; free -m | sed -n 2p; "
          "df -m --output=avail / /keep | tail -n +2 | xargs")
# Runs in a server: how many monitors there have this machine. One of virtax's that waits for its first machine is not counted.
HAVE = "import sys; its = dict(__name__='part', __file__='/part/part.py'); exec(sys.stdin.read(), its); print(len(its['monitors'](sys.argv[1])))"
PACK = "import gzip, shutil, sys; out = gzip.GzipFile(fileobj=sys.stdout.buffer, mode='wb'); shutil.copyfileobj(open('/numbers', 'rb'), out); out.close()"


class Loss(Exception):
    """A fault, or a step that did not come to its end after the first crash."""


def plan(seed, rounds):
    """For each round the pause before its crash in seconds, and the processor that panics."""
    draw = random.Random(seed)
    return [(draw.randint(*PAUSES), draw.randrange(PROCESSORS)) for _ in range(rounds)]


def utc(ns=None):
    """A moment of the raw clock, or this one, as the time of day in UTC."""
    at = time.time() - (0 if ns is None else (now() - ns) / 1e9)
    return time.strftime("%T", time.gmtime(at)) + f".{int(at % 1 * 1000):03d}"


class Count:
    """The loop's own count. It takes each line of the machine as it comes, and `wrong` says of the first fault what it is."""

    def __init__(self):
        self.count, self.who, self.up, self.looks, self.wrong = 0, None, 0.0, 0, None

    def take(self, number, line):
        if self.wrong:
            return
        try:
            count, asked, boot, run, up, looks, bad = line.split()
            count, asked, up, looks, bad = int(count), int(asked), float(up), int(looks), int(bad)
        except ValueError:
            self.wrong = f"no line of the machine came for {number}: {line[:80]!r}"
            return
        if self.who and (boot, run) != self.who:
            self.wrong = f"another start answers {number}: {boot} {run} after {' '.join(self.who)}"
        elif count != self.count + 1:
            self.wrong = f"the machine's count {count} came after its count {self.count}: " + ("a line came twice" if count <= self.count else "a line is missing")
        elif asked != number:
            self.wrong = f"the line for {asked} came as the one for {number}"
        elif up < self.up:
            self.wrong = f"the machine's clock went back, from {self.up} to {up} s"
        elif bad:
            self.wrong = f"{bad} pages of the machine's memory were wrong when it answered {number}"
        else:
            self.count, self.who, self.up, self.looks = count, (boot, run), up, looks


def again(folder):
    """The same count from the file. Says what it found, and whether it is good."""
    own = Count()
    with (folder / "caller.txt").open() as file:
        for row in file:
            _, _, number, line = row.rstrip("\n").split(" ", 3)
            own.take(int(number), line)
    if own.wrong or not own.count:
        return f"LOST after {own.count:,} lines: {own.wrong or 'not one came'}", False
    return f"HELD: {own.count:,} lines on one connection from one start of the machine and of its program, none missing, none twice, no wrong page", True


class Caller(threading.Thread):
    """The one connection. It is opened once and never again: when it ends, `ended` says how. Each line that comes is in the file before
    the next number is sent."""

    def __init__(self, to, folder):
        super().__init__(daemon=True)
        self.to, self.folder, self.over, self.lock = to, folder, threading.Event(), threading.Lock()
        self.own, self.at, self.ended, self.packets, self.port = Count(), [], None, None, None
        self.socket = socket.socket()

    def run(self):
        asked, number = now(), 0
        with open(self.folder / "caller.txt", "x", buffering=1) as out, self.socket as s:
            try:
                here, there = way(f"{self.to[0]}:{self.to[1]}")
                s.bind((here, 0))
                self.port = s.getsockname()[1]
                self.packets = Capture(self.folder / "packets.pcap", now(), here, [self.port])
                s.settimeout(5)
                s.connect(there)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                s.settimeout(400)
                with s.makefile("rb") as f:
                    while not self.over.is_set():
                        asked, number = now(), number + 1
                        s.sendall(b"%d\n" % number)
                        line = f.readline()
                        moment = now()
                        if not line.endswith(b"\n"):
                            raise ConnectionError("no line came until the end" if self.over.is_set() else "closed by the other side")
                        line = line[:-1].decode()
                        out.write(f"{asked} {moment} {number} {line}\n")
                        with self.lock:
                            self.own.take(number, line)
                            self.at.append(moment)
                        time.sleep(ASKS)
            except (OSError, ValueError) as error:
                self.ended = f"{type(error).__name__}: {error}"
                out.write(f"{asked} {now()} {number} {self.ended}\n")
            if self.packets:
                self.packets.stop()

    def end(self):
        """Stops it. A number that still waits for its line is written down as one without it."""
        self.over.set()
        self.join(3)
        if self.is_alive():
            self.socket.shutdown(socket.SHUT_RDWR)
            self.join(40)

    def longest(self, begin, end):
        """The longest time between two lines that touches this span, in ms, and the moment that ended it."""
        with self.lock:
            at = self.at[max(bisect_left(self.at, begin) - 1, 0):bisect_right(self.at, end) + 1]
        gaps = [(b - a, b) for a, b in zip(at, at[1:])]
        return (max(gaps)[0] / 1e6, max(gaps)[1]) if gaps else (0, 0)

    def forget(self, before):
        """Keeps in memory what is asked for from this moment on. The file has all of it."""
        with self.lock:
            del self.at[:max(bisect_left(self.at, before) - 1, 0)]


class Loop(elsewhere.Round):
    def __init__(self, folder, args):
        self.folder, self.desk, self.args = folder, args.desk, args
        self.names = dict(zip("AB", args.servers))
        self.machine = self.caller = None
        self.made, self.callers, self.facts, self.consoles = [], [], {}, {}
        self.meta, self.rounds, self.crashed, self.early = {}, [], False, None

    # ---- What the steps stand on.

    def still(self):
        if self.caller and self.caller.own.wrong:
            raise Loss(self.caller.own.wrong)
        if self.caller and self.caller.ended:
            raise Loss(f"the connection ended: {self.caller.ended}")

    def until(self, what, true, seconds, rest=0.2):
        end, last = time.monotonic() + seconds, None
        while True:
            self.still()
            try:
                if found := true():
                    return found
            except (RuntimeError, ValueError, KeyError, StopIteration, OSError, subprocess.TimeoutExpired) as error:
                last = f"{type(error).__name__}: {error}"
            if time.monotonic() > end:
                raise (Loss if self.crashed else Incomplete)(f"{what}: not within {seconds} s ({last})")
            time.sleep(rest)

    def status(self, n):
        """What raise says of a server: its lines and its code."""
        said = on(n, STATUS, 30).splitlines()
        return dict(lines=said[:-4], code=int(said[-4]), memory=[int(word) for word in said[-2].split()[1:]], drives=[int(word) for word in said[-1].split()])

    def protected(self, n):
        said = self.status(n)
        return said if said["code"] == 0 and YES in said["lines"] else None

    def held(self, number, name, when):
        try:
            text = on(self.names[name], HELD, 30)
        except (RuntimeError, subprocess.SubprocessError) as error:
            text = f"not read: {error}\n"
        with (self.folder / "second-linux.txt").open("a") as file:
            file.write(f"---- round {number}, server {name}, {when}\n{text}\n")

    def monitors(self, n):
        return int(on(n, shlex.join(["python3", "-I", "-c", HAVE, self.machine]), 30, input=Path(elsewhere.__file__).read_text()))

    def boot_of(self, n):
        return on(n, "cat /proc/sys/kernel/random/boot_id", 10).strip()

    def console(self, n, begin):
        return subprocess.run(["bash", str(SERVER), "console", n, "--from", str(begin)], capture_output=True, timeout=60, check=True).stdout

    def ends(self, n):
        return int(subprocess.run(["bash", str(SERVER), "console", n, "--size"], capture_output=True, text=True, timeout=30, check=True).stdout)

    def looked(self):
        """Waits until the machine has looked at all of its memory once more. That takes it a tenth of a second, every 5 s."""
        since = self.caller.own.looks
        self.until("the machine looks at its memory", lambda: self.caller.own.looks > since, 60)

    # ---- The machine.

    def make(self, worker):
        source, name = on(self.desk, "cat python.disk").strip(), f"hundred-{secrets.token_hex(4)}"
        disk = self.vx("disk", "copy", source, "--name", name)["id"]
        self.made.append(("disk", "remove", disk))
        self.until("the machine's disk is ready", lambda: self.vx("disk", "get", disk)["ready"], 120)
        net = self.vx("network", "create", "--name", name)["id"]
        self.made.append(("network", "remove", net))
        self.machine = self.vx("machine", "create", disk, "--name", name, "--cpus", "2", "--memory", "512M", "--net", f"eth0={net}",
                               "--on", worker, "--", "python", "-I", "-c", (HERE / "machine.py").read_text(), "/numbers", "8080")["id"]
        self.made.append(("machine", "remove", self.machine))
        port = self.vx("port", "allocate", "ports", "tcp", "--to", f"{self.machine}:eth0:8080")
        self.made.append(("port", "release", port["id"]))
        at = (port["address"], int(port["port"]))
        self.until("the machine runs", lambda: self.on_worker(worker), 120)
        # This one says nothing, so the machine does not count it.
        self.until("its port is open", lambda: socket.create_connection(at, 2).close() is None, 60)
        self.caller = Caller(at, self.folder)
        self.caller.start()
        self.until("the machine answers and has looked at its memory", lambda: self.caller.own.looks > 1, 60)

    def inside(self, *words, seconds=30):
        done = subprocess.run(reach(self.desk, shlex.join(["vx", "machine", "exec", self.machine, "--no-terminal", "--", *words])), capture_output=True, timeout=seconds)
        if done.returncode:
            raise RuntimeError(f"{words[0]} in the machine: exit {done.returncode}: {(done.stderr or done.stdout).decode(errors='replace').strip()[-300:]}")
        return done.stdout

    # ---- One round.

    def crash(self, n, processor):
        """A panic on this processor. When: the last look at the server's console that did not show it yet."""
        begin, panic = self.ends(n), now()
        most, order = panic + 20 * 10**9, subprocess.Popen(["timeout", "30", *reach(n, f"taskset -c {processor} sh -c 'echo c > /proc/sysrq-trigger'")],
                                                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            while True:
                look = now()
                if found := re.search(r"Kernel panic - not syncing: .*(?=\r?\n)", self.console(n, begin).decode(errors="replace").replace("\0", "")):
                    break
                panic = look
                if look > most:
                    raise Loss(f"server {n} did not panic within 20 s")
        finally:
            order.terminate()  # Its login never ends in order. This program ends it with itself.
            order.wait()
        if found[0].strip() != PANIC:
            raise Loss(f"server {n} panicked by itself, before it was told to: {found[0].strip()}")
        return panic, begin

    def falls(self, n, processor):
        """The server crashes, and the machine answers again. When it panicked, how long the caller heard nothing and what the second
        Linux says of its own time, both in ms, and what took how long since the panic."""
        boot, self.crashed = self.boot_of(n), True
        panic, begin = self.crash(n, processor)
        # A last line of the dying Linux can still come after the moment from which the panic is counted. So the end of the longest
        # silence is taken and not simply the next line.
        self.until("the machine answers after the crash", lambda: now() - panic > 1e9 and self.caller.at[-1] > max(self.caller.longest(panic, now())[1], panic) + 3e8,
                   60 if self.args.what == "control" else 180, 0.05)
        silent, back = self.caller.longest(panic, now())
        self.until("the crashed server has another Linux", lambda: self.boot_of(n) != boot, 180)
        took = dict(answers=round((back - panic) / 1e6), login=round((now() - panic) / 1e6))
        said = self.until("its console says that the machine goes on", lambda: re.search(r"(\d+) ms machine \S+ goes on", self.console(n, begin).decode(errors="replace")), 60)
        return panic, round(silent), int(said[1]), took

    def round(self, number, due, processor):
        """Plays one, and says when its server panicked."""
        began, here = now(), self.get()["on"]  # Asked each time: a move changes it.
        a = next(name for name in "AB" if self.facts[name]["worker"] == here)
        b = "B" if a == "A" else "A"
        first, other, to = self.names[a], self.names[b], self.facts[b]["worker"]
        for name in "AB":
            if not self.protected(self.names[name]):
                raise (Loss if self.crashed else Incomplete)(f"server {name} is not protected before round {number}")
        boot = self.boot_of(first)
        if self.args.what == "control":
            on(first, "systemctl stop raise-watch.timer; sysctl -qw kernel.panic=2; /usr/lib/raise/raise disarm; grep -qx 0 /sys/kernel/kexec_crash_loaded")
        while now() < due:
            self.still()
            time.sleep(0.05)
        late, before, load = (now() - due) / 1e9, self.caller.own.count, os.getloadavg()
        silent, goes_on = None, None
        if self.args.what == "try":
            panic, took = now(), {}
        else:
            panic, silent, goes_on, took = self.falls(first, processor)
        if self.args.what == "control":
            return panic

        def step(name):
            took[name] = round((now() - panic) / 1e6)
        self.until("the crashed server's worker runs again", lambda: self.health(here) == "alive", 120)
        step("worker")
        self.until("the cluster has the machine there", lambda: self.on_worker(here), 60)
        step("in_cluster")
        time.sleep(SETTLE)
        self.looked()
        step("looked")
        back = self.status(first)
        step("status")
        self.held(number, a, "the machine is back")
        step("asked_more")

        asked, tries = now(), 0
        while True:
            code, answer = self.vx("machine", "move", self.machine, "--to", to, seconds=170, fails=True)
            tries += 1
            if code == 0:
                break
            self.save("refused.jsonl", dict(round=number, to=to, code=code, answer=answer[-2000:], ns=now()))
            if now() - asked > 90e9:
                raise Loss(f"virtax did not move the machine: {answer[-300:]}")
            self.still()
            time.sleep(1)
        self.until("the machine is on the other server", lambda: self.on_worker(to), 120)
        moved = now()
        step("moved")
        left = self.until("the crashed server keeps nothing of it", lambda: (said := self.status(first)) and NONE in said["lines"] and self.monitors(first) == 0 and said, 60)
        step("empty")
        self.held(number, a, "the machine has left")
        time.sleep(REST)

        restart, second = now(), self.boot_of(first)
        subprocess.run(reach(first, "systemctl reboot"), capture_output=True, timeout=60)
        self.until("the crashed server has a new Linux after its restart", lambda: self.boot_of(first) not in (second, boot), 400)
        step("restarted")
        self.until("its worker runs again", lambda: self.health(here) == "alive", 240)
        own = self.until("raise calls it protected again", lambda: self.protected(first), 240)
        ready = now()
        step("protected")
        beside = self.until("the machine is on the other server alone", lambda: self.on_worker(to) and (said := self.protected(other)) and
                            (self.monitors(other), self.monitors(first)) == (1, 0) and said, 60)
        self.looked()
        self.still()
        end = now()
        row = dict(round=number, server=a, processor=processor, panic_utc=utc(panic), late_s=round(late, 1), silent_ms=silent, goes_on_ms=goes_on,
                   move_silent_ms=round(self.caller.longest(asked, restart)[0]), restart_silent_ms=round(self.caller.longest(restart, end)[0]),
                   moved_to=b, move_s=round((moved - asked) / 1e9, 1), move_tries=tries, ready_s=round((ready - restart) / 1e9, 1), after_panic_ms=took,
                   work_s=round((end - panic) / 1e9, 1), whole_s=round((end - began) / 1e9, 1), lines=[before, self.caller.own.count], up_s=self.caller.own.up,
                   looks=self.caller.own.looks, connection=self.caller.port, second_linux_mib=dict(with_machine=back["memory"], without=left["memory"]),
                   other_mib=beside["memory"], drives_free_mib={a: own["drives"], b: beside["drives"]}, load=[round(one, 2) for one in load])
        self.rounds.append(row)
        self.save("tried.jsonl" if self.args.what == "try" else "rounds.jsonl", row)
        fell = "no crash, a trial" if silent is None else f"panic {row['panic_utc']} on processor {processor}, silent {silent:,} ms"
        text = (f"{number:3} {a}  {fell}, moved after {took['moved'] / 1000:.1f} s with {row['move_silent_ms']} ms, protected after {took['protected'] / 1000:.1f} s, "
                f"lines to {row['lines'][1]:,}, up {row['up_s']:,.0f} s, load {load[0]:.1f}")
        print(text, flush=True)
        with (self.folder / "rounds.txt").open("a") as file:
            file.write(text + "\n")
        self.caller.forget(restart)
        all_of_it, used = max((back["memory"], left["memory"]), key=lambda one: one[1])[:2]
        if silent is not None and used > FULL * all_of_it:
            self.early = f"after round {number} the second Linux of server {a} had {used:,} of {all_of_it:,} MiB in use, and the next one could have none left"
        return panic

    # ---- All of it.

    def run(self):
        for name, n in self.names.items():
            self.consoles[name] = self.ends(n)
            self.facts[name] = part(n, "facts")
            if self.facts[name]["second"] != "1" or not self.facts[name]["keeps"]:
                raise Incomplete(f"server {name} has no second Linux of ours that waits")
            if NONE not in self.status(n)["lines"]:
                raise Incomplete(f"server {name} keeps machines of somebody else, perhaps of an earlier start of this program")
            if (has := int(on(n, "nproc"))) != PROCESSORS:
                raise Incomplete(f"server {name} has {has} processors")
        self.meta.update(utc=time.strftime("%FT%TZ", time.gmtime()), what=self.args.what, seed=self.args.seed, rounds_asked=self.args.rounds, servers=self.facts, tree=tree(),
                         load_before=os.getloadavg())
        self.make(self.facts["A"]["worker"])
        self.meta.update(machine=self.machine, start=self.caller.own.who, connection=self.caller.port)
        before = now()
        for number, (pause, processor) in enumerate(plan(self.args.seed, self.args.rounds), 1):
            due = before + dict(run=pause, control=10).get(self.args.what, 0) * 10**9
            if self.args.last and time.time() + max(due - now(), 0) / 1e9 > self.args.last:
                self.early = f"the time was over after {number - 1} rounds"
            if self.early:
                break
            before = self.round(number, due, processor)
        else:
            self.early = None  # The last round needs no next one.

    def end(self, lost):
        caller, self.caller = self.caller, None  # What the end does to it is no loss.
        if caller and caller.ident:
            caller.end()
            self.meta.update(packets=caller.packets and caller.packets.said, lines=caller.own.count, looks=caller.own.looks)
            if self.args.what == "control" and self.crashed:
                self.tidy(self.from_its_disk)
            try:
                (self.folder / "numbers.txt.gz").write_bytes(self.inside("python", "-I", "-c", PACK, seconds=300))
            except (RuntimeError, subprocess.SubprocessError) as error:
                self.left(f"the machine's file was not read: {error}")
        if lost and self.machine:
            self.fetch()
        for name in self.consoles:
            (self.folder / f"console-{name}.txt").write_bytes(self.console(self.names[name], self.consoles[name]))
        faults = "\n".join(filter(None, (self.faults(n) for n in self.names.values())))
        self.save("faults.txt", faults)
        # After a loss the machine and all of its objects stay as they are, on the servers' disks. In a control the loss is wanted.
        if not lost or self.args.what == "control":
            for words in reversed(self.made):
                self.tidy(lambda: self.undo(*words))
        self.save("meta.json", dict(self.meta, rounds=len(self.rounds), early=self.early, load_after=os.getloadavg()))
        return faults

    def tidy(self, step):
        try:
            step()
        except (RuntimeError, Incomplete, Loss, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            self.left(str(error))

    def left(self, text):
        with (self.folder / "left.txt").open("a") as file:
            file.write(text + "\n")

    def from_its_disk(self):
        """After a control: the server restarts by itself and is protected again, and the machine starts anew, so that its file can be read."""
        self.until("raise calls the server protected again", lambda: self.protected(self.names["A"]), 300)
        if self.get()["phase"] != "running":
            self.vx("machine", "start", self.machine)
        self.until("the machine runs", lambda: self.on_worker(self.facts["A"]["worker"]), 120)
        self.until("it can be asked", lambda: self.inside("cat", "/proc/uptime"), 60)

    def fetch(self):
        """What the servers wrote, as it is now."""
        for name, n in self.names.items():
            for what, command in (("journal.txt", "journalctl -b -o short-monotonic --no-hostname --no-pager"),
                                  ("journal-before.txt", "journalctl -b -1 -o short-monotonic --no-hostname --no-pager"),
                                  ("raise.txt", "/usr/lib/raise/raise status 2>&1; cat /run/raise/steps.txt /run/raise/*.json 2> /dev/null; ls -lR /keep/machines /keep/raise; free -m; ps -eo pid,rss,etime,args"),
                                  ("kept.tar.gz", "tar -czf - --ignore-failed-read --exclude=programs /keep/raise /run/raise /var/lib/virtax/raised /var/lib/virtax/worker 2> /dev/null | head -c 50000000")):
                self.keeps(f"at-the-loss-{name}-{what}", n, command)
        for what, command in (("machine", f"vx machine get {self.machine}; vx machine get {self.machine} --json"), ("nodes", "vx node list; vx node list --json")):
            self.keeps(f"at-the-loss-{what}.txt", self.desk, command)

    def keeps(self, name, n, command):
        try:
            said = subprocess.run(reach(n, command), capture_output=True, timeout=90)
            (self.folder / name).write_bytes(said.stdout or said.stderr)
        except subprocess.TimeoutExpired as error:
            self.left(str(error))


def run(folder, args):
    folder.mkdir()
    loop, lost = Loop(folder, args), None
    try:
        loop.run()
    except (Loss, Incomplete, RuntimeError, ValueError, KeyError, IndexError, StopIteration, OSError, subprocess.SubprocessError) as error:
        lost = f"{error}" if isinstance(error, (Loss, Incomplete)) else f"{type(error).__name__}: {error}"
        word = "LOST" if loop.crashed else "NOT BEGUN"
        text = f"{word} in round {len(loop.rounds) + 1} at {utc()} UTC: {lost}"
        print(text, flush=True)
        (folder / "stopped.txt").write_text(text + "\n")
    faults = loop.end(lost)
    if faults.strip():
        print(f"INVALID: a server died of the computer under it:\n{faults}", flush=True)
        return 3
    good = False
    if (folder / "caller.txt").exists():
        text, good = again(folder)
        (folder / "own-count.txt").write_text(text + "\n")
        print(text, flush=True)
    if (folder / "left.txt").exists():
        print(f"left: {(folder / 'left.txt').read_text()}", flush=True)
    print(f"{len(loop.rounds)} of {args.rounds} rounds{'' if args.what == 'run' else ', ' + args.what}, " +
          ("stopped" if lost else f"ended early: {loop.early}" if loop.early else "ended as planned"), flush=True)
    if lost and not loop.crashed:
        return 2
    if args.what == "control":
        print("the control was seen: the connection was lost" if lost and not good else "THE CONTROL FAILED: no loss was seen", flush=True)
        return 0 if lost and not good else 1
    return 1 if lost or not good else 4 if loop.early else 0


def when(text):
    """The next time that a clock in UTC shows this, in seconds."""
    hours, minutes = map(int, text.split(":"))
    at = time.time()
    today = at - at % 86400 + hours * 3600 + minutes * 60
    return today if today > at else today + 86400


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = p.add_subparsers(dest="what", required=True)
    draws = argparse.ArgumentParser(add_help=False)
    draws.add_argument("--seed", type=int, default=1)
    draws.add_argument("--rounds", type=int, default=100)
    plays = argparse.ArgumentParser(add_help=False)
    plays.add_argument("folder", type=Path)
    plays.add_argument("--servers", nargs=2, required=True, metavar=("A", "B"))
    plays.add_argument("--desk", default="63")
    does.add_parser("plan", parents=[draws])
    does.add_parser("run", parents=[plays, draws]).add_argument("--last", type=when)
    for what in ("try", "control"):
        does.add_parser(what, parents=[plays])
    does.add_parser("check").add_argument("folder", type=Path)
    args = p.parse_args()
    if args.what == "plan":
        print("\n".join(f"{number:3} {'BA'[number % 2]}  pause {pause:3} s, processor {processor}" for number, (pause, processor) in enumerate(plan(args.seed, args.rounds), 1)))
        return 0
    if args.what == "check":
        text, good = again(args.folder)
        print(text)
        return 0 if good else 1
    if args.what != "run":
        args.seed, args.rounds, args.last = 1, 2 if args.what == "try" else 1, None
    if not (all(n.isdigit() for n in args.servers) and elsewhere.virtual()):
        p.error("only virtual servers of tests/qemu/server.sh: the machine's port is open to everybody who can reach them")
    os.umask(0o077)
    return run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
