#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One machine, two servers that crash in turn, and one connection from outside that stays open over all of it.

Round after round: the Linux of the server under the machine panics. The machine goes on in that server's second Linux. It
moves to the other server while it runs, with virtax's own live move. The crashed server is restarted, and when `raise status`
calls it protected again, the next round begins, now under the other server. It is the same machine all the time, and from the
third round on a server crashes that crashed before.

  loop.py run <folder> --servers <A> <B> --rounds <n> [--every <s>] [--settle <s>] [--rest <s>] [--minutes <m>]
              [--desk <server>] [--way tcp|proxy|unsaid] [--each <n>] [--visitor <name>] [--door <who>]
              [--site <address>] [--console <address>] [--film <address>]
        The servers are numbers of tests/qemu/server.sh, with a second Linux of ours loaded. `--every`: a crash comes each
        so many seconds by the clock, and later when a server is not ready yet. 0: as soon as both are. `--settle` is the
        time from the comeback to the order to move, `--rest` from the move to the restart. With `--minutes` no round begins
        that could not end within that time. `--desk` is where vx is. `--way` is what the page says of its way to a visitor:
        only kernels forward on it (tcp), or a proxy ends his connection and has one of its own to the machine (proxy). Without a
        measurement of that way it is `unsaid`, and the page claims neither. `--each` lets one address have so many
        connections and no more. 0 is no such bound, and right behind a proxy, where all visitors have one address. The line
        "the machine runs" says whether the machine sees its callers' own addresses. `--door` lets visitors in through door.sh
        as soon as the page knows what the loop does: `all`, or a proxy's address alone, as the door was opened. Behind it, too,
        all visitors have one address. `--visitor` is the line of a request in which a proxy writes the visitor's, for `--each`.
        Only for a proxy that puts its own word in place of what the visitor wrote there: that has to be seen first, by a request
        with a made-up one. And only with a door for that proxy alone: whoever comes past it writes there what he likes.
        `--site` is the address of our own site. A page of that address alone may ask the machine for /state from a visitor's
        browser, to say whether this page is there. Nothing else of the machine is opened by it.

        `--film` is where the page's link to a film leads. Without one it has no such link.
        `--console` is the address at which visitors reach console.py. The page listens there too, on a second stream, and hears
        of a panic while the machine is silent.

  loop.py try <folder> --servers <A> <B> [...]
        The same rounds, two of them, without their crash: the machine moves there and back, and each server is restarted once.
        So every order but that of the crash is given once, before anything can be lost by one that is wrong. What the second
        Linux of a crashed server answers cannot be tried so.

The machine serves a page (guest.py, page/). It hears of this loop by `vx machine exec` and by nothing else.

It writes a line for each round and stops at the first loss: a connection that ended, another start of the machine, an answer
that came twice or out of order, a wrong page of its memory, a machine that is on both servers or on none, or a step that does
not come to its end. Then everything that the servers wrote is fetched, and nothing begins again. Exit code: 0 when all rounds
that were asked for came to their end, 1 for a loss, 2 when it did not get to its first crash, 3 when a server died of the
computer under it, 4 when it ended early because the memory of a second Linux was nearly full. This is a look and no judge: nothing of it is counted.

Only for the virtual servers of server.sh: the machine's port is open to everybody who can reach them."""
import argparse
from bisect import bisect_left, bisect_right
from collections import deque
import hashlib
import http.client
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import socket
import struct
import subprocess
import sys
import tarfile
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "rounds"), str(HERE)]
import elsewhere  # noqa: E402
from console import STAMP, shown  # noqa: E402
from elsewhere import SERVER, Incomplete, now, on, part, reach, tree  # noqa: E402

YES = "protected against a crash of this server's Linux: yes"
NONE = "this server keeps machines: 0 now"
# This part of a second Linux's memory may be in use. When it is more, the loop ends before a machine could stand still for that.
FULL = 0.79
# What a server says of who holds its memory, what grows on its drive, and after a crash of the steps that brought the machine and
# its network back. All but the drive is gone at the next start.
HELD = """cat /proc/meminfo; ps -eo rss,etimes,args --sort=-rss | head -30 | cut -c1-140
awk 'NR > 2 { print int($3 * $4 / 1024), "KiB of slab", $1 }' /proc/slabinfo | sort -rn | head -12
awk '$3 == "tmpfs" || $3 == "ramfs" || $2 == "/keep" { print $2 }' /proc/mounts | sort -u | while read -r at; do df -k "$at" | tail -n 1; du -xk -d 3 "$at" 2> /dev/null | sort -rn | head -15; done
du -xk -d 2 /var/log /var/lib /var/cache /boot /etc /usr/lib/raise 2> /dev/null | sort -rn | head -30 | sed 's/$/ on the drive/'
/usr/lib/raise/raise status 2>&1; grep -H . /sys/module/virtax_host/parameters/* 2> /dev/null
grep -H . /run/raise/steps.txt /run/raise/net.txt 2> /dev/null; true"""
# How long the loop may say nothing to the machine, in seconds. The page calls the loop silent after more than that.
AGAIN = 20
# How long a round takes at the most when nothing is wrong, in seconds: for --minutes.
A_ROUND = 150


# Runs in a server: how many monitors there have this machine. One of virtax's that waits for its first machine is not counted.
HAVE = "import sys; its = dict(__name__='part', __file__='/part/part.py'); exec(sys.stdin.read(), its); print(len(its['monitors'](sys.argv[1])))"


class Loss(Exception):
    """Something of the machine was lost, or a step did not come to its end after the first crash."""


def files_of(page):
    return sorted(one for one in page.iterdir() if one.suffix in (".html", ".css", ".js", ".woff2"))


def packed(page):
    """The page for the machine. There it is read by somebody who owns nothing, whatever its files may here."""
    def readable(one):
        one.mode = 0o644
        return one
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for file in files_of(page):
            tar.add(file, file.name, filter=readable)
    return out.getvalue()


def page_comes(at, page):
    """Asks for each file of the page as a visitor does. The loop's own two connections would go on without any page."""
    for file in files_of(page):
        asks = http.client.HTTPConnection(*at, timeout=5)
        try:
            asks.request("GET", "/" if file.name == "index.html" else f"/{file.name}")
            reply = asks.getresponse()
            if reply.status != 200 or reply.read() != file.read_bytes():
                raise ValueError(f"{file.name} came as {reply.status}, or not as it is here")
        except http.client.HTTPException as error:
            raise ValueError(f"{file.name} came torn: {error!r}") from error
        finally:
            asks.close()
    return True


def memory_of(said):
    return dict(zip(("total", "used", "free", "shared", "cache", "available"), map(int, said["memory"][1:])))


def utc(ns=None):
    """A moment of the raw clock, or this one, as the time of day in UTC."""
    ago = 0 if ns is None else (now() - ns) / 1e9
    at = time.time() - ago
    return time.strftime("%T", time.gmtime(at)) + f".{int(at % 1 * 1000):03d}"


def takes():
    """What all servers of this folder take from this computer: processor time so far in seconds, and memory now in GiB."""
    state, ticks, pages = os.environ.get("AYW_STATE", "").encode(), 0, 0
    for folder in Path("/proc").glob("[0-9]*"):
        try:
            words = (folder / "cmdline").read_bytes()
            if state and state + b"/" in words and b"qemu-system" in words.split(b"\0")[0]:
                after = (folder / "stat").read_text().rsplit(")", 1)[1].split()
                ticks, pages = ticks + int(after[11]) + int(after[12]), pages + int((folder / "statm").read_text().split()[1])
        except (OSError, IndexError):  # It ended meanwhile.
            pass
    return ticks / os.sysconf("SC_CLK_TCK"), pages * os.sysconf("SC_PAGE_SIZE") / 2**30


class Listener(threading.Thread):
    """One connection. It is opened once and never again: when it ends, `ended` says how."""

    def __init__(self, at, path):
        super().__init__(daemon=True)
        self.address, self.path, self.over, self.lock = at, path, threading.Event(), threading.Lock()
        self.at, self.last, self.ended, self.port, self.wrong = [], None, None, None, None

    def run(self):
        with open(self.path, "w", buffering=1 << 16) as self.out:
            try:
                with socket.create_connection(self.address, 5) as s, s.makefile("rb") as f:
                    s.settimeout(400)
                    self.here, self.port = s.getsockname()  # Not `name`: a thread has one, and it is text.
                    self.talk(s, f)
            except (OSError, ValueError, KeyError, IndexError) as error:
                self.ended = f"{type(error).__name__}: {error}"
                self.out.write(json.dumps(dict(ns=now(), error=self.ended)) + "\n")

    def in_proc(self):
        """This end of the connection as /proc/net/tcp writes it."""
        return "".join(f"{int(part):02X}" for part in reversed(self.here.split("."))) + f":{self.port:04X}"

    @staticmethod
    def head(f):
        """The head of an answer: its fields. An end of the connection is an error."""
        first = f.readline()
        if not first:
            raise ConnectionError("closed by the other side")
        if first.split()[1] != b"200":
            raise ConnectionError(f"the machine said {first!r}")
        fields = {}
        while (line := f.readline()) not in (b"\r\n", b""):
            name, value = line.decode().split(":", 1)
            fields[name.lower()] = value.strip()
        return fields

    def heard(self, said):
        moment = now()
        with self.lock:
            self.at.append(moment)
            self.last = said
        return moment

    def longest(self, begin, end):
        """The longest time between two answers that touches this span, in ms, and the answer that ended it."""
        with self.lock:
            at = self.at[max(bisect_left(self.at, begin) - 1, 0):bisect_right(self.at, end) + 1]
        gaps = [(b - a, b) for a, b in zip(at, at[1:])]
        return (max(gaps)[0] / 1e6, max(gaps)[1]) if gaps else (None, None)

    def forget(self, before):
        """Keeps in memory what a round from this moment on asks for. The file has all of it."""
        with self.lock:
            del self.at[:max(bisect_left(self.at, before) - 1, 0)]


class Wire(threading.Thread):
    """The packets of our own connections, as they pass this computer's end. After a crash they say what a wait was made of: when this end
    said something again, and when the machine was first heard."""

    def __init__(self, to, card):
        super().__init__(daemon=True)
        self.to, self.over, self.seen, self.tap = (socket.inet_aton(to[0]), to[1]), threading.Event(), deque(maxlen=50000), None
        if card:
            # 3 is every kind of packet: with one kind alone a socket does not see what is sent.
            self.tap = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(3))
            self.tap.bind((card, 3))
            self.tap.settimeout(1)

    def run(self):
        with self.tap:
            while not self.over.is_set():
                try:
                    data, (_, kind, *_) = self.tap.recvfrom(120)
                except TimeoutError:
                    continue
                if kind == 0x0800:
                    self.saw(now(), data)

    def saw(self, moment, data):
        inner = (data[0] & 15) * 4
        if data[0] >> 4 != 4 or len(data) < inner + 20 or data[9] != 6:
            return
        a, b = data[12:16], data[16:20]
        a_port, b_port, sequence = struct.unpack_from("!HHL", data, inner)
        if self.to in ((a, a_port), (b, b_port)):
            out = self.to == (b, b_port)
            self.seen.append((moment, a_port if out else b_port, out, sequence, int.from_bytes(data[2:4], "big") - inner - (data[inner + 12] >> 4) * 4))

    def wait(self, port, panic, begin, end):
        """Each packet of one connection in a silence: ms after the panic, its way, its bytes, and whether they were there before."""
        before, found = set(), []
        for moment, own, out, sequence, size in list(self.seen):
            if own == port:
                if begin < moment <= end:
                    found.append([round((moment - panic) / 1e6), "out" if out else "in", size, size > 0 and (out, sequence) in before])
                before.add((out, sequence) if size else None)
        return found if len(found) < 40 else found[:20] + found[-20:]


class Asker(Listener):
    """Asks 20 ms after each answer. This is the connection that the line of a round is about."""

    def __init__(self, at, path, own):
        super().__init__(at, path)
        self.own = own

    def talk(self, s, f):
        while not self.over.is_set():
            asked = now()
            s.sendall(f"GET {self.own} HTTP/1.1\r\nHost: machine\r\n\r\n".encode())
            fields = self.head(f)
            said = json.loads(f.read(int(fields["content-length"])))
            before = self.last
            if before and (said["count"] <= before["count"] or said["up"] <= before["up"]):
                self.wrong = f"answer {said['count']} at {said['up']} s came after {before['count']} at {before['up']} s"
            if before and (said["boot"], said["run"]) != (before["boot"], before["run"]):
                self.wrong = f"another start of the machine answers: {said['boot']} after {before['boot']}"
            moment = self.heard(said)
            self.out.write(json.dumps([asked, moment, said["count"], said["up"], said["look"]["times"], said["look"]["ever_bad"]]) + "\n")
            time.sleep(0.02)


class Stream(Listener):
    """Has the page's one answer that does not end, as a browser has it. What is written down is each gap of more than 0.3 s,
    and what the page was told. After a panic it checks the link of its chain, as a browser does."""

    def mine(self, said):
        """`fitted` is how many panics this stream went through with a link that leads to the one before it."""
        if self.link is None:
            self.link = said["link"]
        else:
            if (went := said["survived"]) <= self.fitted or said["link"] is None:
                raise ValueError(f"the page's answer went through {went} panics after {self.fitted}, with the link {said['link']}")
            back = bytes.fromhex(said["link"])
            for _ in range(went - self.fitted):
                back = hashlib.sha256(back).digest()
            if back.hex() != self.link:
                self.wrong = f"after {went} panics the machine did not know what it had drawn for this answer"
            self.link, self.fitted = said["link"], went

    def talk(self, s, f):
        s.sendall(b"GET /stream HTTP/1.1\r\nHost: machine\r\n\r\n")
        self.head(f)
        number, before = 0, now()
        self.link, self.fitted = None, 0
        while not self.over.is_set():
            line = f.readline()
            if not line:
                raise ConnectionError("closed by the other side")
            if not line.startswith(b"data: "):
                continue
            said = json.loads(line[6:])
            number += 1
            if said["n"] != number:
                self.wrong = f"number {said['n']} of the page's answer came as the {number}."
            if "mine" in said:
                self.mine(said["mine"])
            moment = self.heard(said["n"])
            if "state" in said:  # What the page showed, for a look at it afterwards.
                self.out.write(json.dumps(dict(ns=moment, n=number, state=said["state"])) + "\n")
            if moment - before > 3e8:
                self.out.write(json.dumps(dict(ns=moment, n=number, after_ms=round((moment - before) / 1e6, 1))) + "\n")
            before = moment


class Teller(threading.Thread):
    """Tells the machine what the loop does. While its server is down that fails, and is tried again with what is newest."""

    def __init__(self, tell):
        super().__init__(daemon=True)
        self.tell, self.news, self.over = tell, threading.Condition(), False
        self.what, self.due, self.number, self.told = None, None, 0, 0
        self.failed, self.why = 0, None

    def say(self, due, **what):
        with self.news:
            self.what, self.due, self.number = dict(self.what or {}, **what), due, self.number + 1
            self.news.notify_all()

    def run(self):
        while not self.over:
            with self.news:
                self.news.wait_for(lambda: self.number > self.told or self.over, AGAIN)
                if self.what is None:
                    continue
                number, what, due = self.number, self.what, self.due
            # In seconds from this moment, and not as a time of day: the machine's clocks are its own.
            what, left = dict(what), None if due is None else round((due - now()) / 1e9, 1)
            if (panic := what.pop("panicked", None)) is not None:
                what["ago"] = round((now() - panic) / 1e9, 3)
            try:
                self.tell(json.dumps(dict(what, next_in=left)))
                self.told = number
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                self.failed, self.why = self.failed + 1, f"{type(error).__name__}: {str(error)[-200:]}"
                time.sleep(0.5)

    def heard(self, seconds):
        """Whether the newest was told within this time."""
        end = time.monotonic() + seconds
        while self.told < self.number and time.monotonic() < end:
            time.sleep(0.1)
        return self.told >= self.number


class Loop(elsewhere.Round):
    def __init__(self, folder, args):
        self.folder, self.desk, self.args = folder, args.desk, args
        self.names = dict(zip("AB", args.servers))
        self.machine = self.asker = self.stream = self.teller = self.wire = None
        self.made, self.callers, self.facts = [], [], {}
        self.meta, self.rounds, self.crashed, self.early = {}, [], False, False

    # ---- What the steps stand on.

    def still(self):
        """Raises a loss when one of the two connections shows one."""
        for name, one in (("the connection", self.asker), ("the page's answer", self.stream)):
            if one and one.ended:
                raise Loss(f"{name} ended: {one.ended}")
            if one and one.wrong:
                raise Loss(f"{name}: {one.wrong}")
        if self.asker and self.asker.last and self.asker.last["look"]["ever_bad"]:
            raise Loss(f"the machine's memory is wrong: {self.asker.last['look']}")

    def until(self, what, true, seconds):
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
            time.sleep(0.3)

    def note(self, what, **more):
        self.save("steps.jsonl", dict(ns=now(), at_utc=round(time.time(), 3), utc=utc(), what=what, **more))
        print(f"  {utc()} {what} {json.dumps(more)[:240] if more else ''}".rstrip(), flush=True)

    def inside(self, words, data, seconds=30):
        done = subprocess.run(reach(self.desk, shlex.join(["vx", "machine", "exec", self.machine, "--no-terminal", "--input", "--", *words])),
                              input=data, capture_output=True, timeout=seconds)
        if done.returncode:
            raise RuntimeError(f"{words[0]} in the machine: exit {done.returncode}: {(done.stderr or done.stdout).decode(errors='replace').strip()[-300:]}")

    def tell(self, text):
        self.inside(["sh", "-c", "cat > /state.new && chmod 644 /state.new && mv /state.new /state.json"], text.encode(), 10)

    def status(self, n):
        """What raise says of a server: its lines and its code."""
        said = on(n, "/usr/lib/raise/raise status 2>&1; echo $?; cat /proc/sys/kernel/random/boot_id; free -m | sed -n 2p; df -m --output=avail / /keep | tail -n +2 | xargs", 30).splitlines()
        return dict(lines=said[:-4], code=int(said[-4]), boot=said[-3], memory=said[-2].split(), drives=said[-1].split())

    def held(self, number, name, when):
        """Writes down what the server that crashed says of its memory and its steps: a sum alone does not say why it grows."""
        try:
            text = on(self.names[name], HELD, 30)
        except (RuntimeError, subprocess.SubprocessError) as error:
            text = f"not read: {error}\n"
        with (self.folder / "second-linux.txt").open("a") as file:
            file.write(f"---- round {number}, server {name}, {when}\n{text}\n")

    def monitors(self, n):
        return int(on(n, shlex.join(["python3", "-I", "-c", HAVE, self.machine]), 30, input=Path(elsewhere.__file__).read_text()))

    def protected(self, n):
        said = self.status(n)
        return said if said["code"] == 0 and YES in said["lines"] else None

    def boot_of(self, n):
        return on(n, "cat /proc/sys/kernel/random/boot_id", 10).strip()

    # ---- The machine.

    def make(self, worker):
        source, name = on(self.desk, "cat python.disk").strip(), f"live-{secrets.token_hex(4)}"
        own = f"/{secrets.token_hex(16)}"
        disk = self.vx("disk", "copy", source, "--name", name)["id"]
        self.made.append(("disk", "remove", disk))
        self.until("the machine's disk is ready", lambda: self.vx("disk", "get", disk)["ready"], 120)
        net = self.vx("network", "create", "--name", name)["id"]
        self.made.append(("network", "remove", net))
        self.machine = self.vx("machine", "create", disk, "--name", name, "--cpus", "2", "--memory", "512M", "--net", f"eth0={net}",
                               "--on", worker, "--", "python", "-I", "-c", (HERE / "guest.py").read_text(), own, str(self.args.each), self.args.visitor,
                               self.args.site, self.args.console)["id"]
        self.made.append(("machine", "remove", self.machine))
        port = self.vx("port", "allocate", "ports", "tcp", "--to", f"{self.machine}:eth0:8080")
        self.made.append(("port", "release", port["id"]))
        self.port = (port["address"], int(port["port"]))
        self.until("the machine runs", lambda: self.on_worker(worker), 120)
        self.until("the page is in the machine", lambda: self.inside(
            ["python", "-I", "-c", "import os, sys, tarfile; tarfile.open(fileobj=sys.stdin.buffer, mode='r|').extractall('/www.new'); os.rename('/www.new', '/www')"], packed(HERE / "page")) is None, 60)
        self.until("each file of the page comes to a visitor", lambda: page_comes(self.port, HERE / "page"), 30)
        self.asker, self.stream = Asker(self.port, self.folder / "asker.jsonl", own), Stream(self.port, self.folder / "stream.jsonl")
        card = json.loads(subprocess.run(["ip", "-j", "route", "get", self.port[0]], capture_output=True, text=True, check=True, timeout=10).stdout)[0]["dev"]
        self.wire = Wire(self.port, card)
        for one in (self.wire, self.asker, self.stream):
            one.start()
        self.until("the machine answers and has looked at its memory", lambda: self.asker.last and self.asker.last["look"]["times"] > 1 and self.stream.last, 60)

    # ---- One round.

    def crash(self, n):
        done = subprocess.run(["bash", str(SERVER), "crash", n], capture_output=True, text=True, timeout=60)
        said = dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)
        if done.returncode:
            raise Loss(f"server {n} did not crash as it was told: {done.stderr.strip()[-300:]}")
        return said

    def console_since(self, n, begin):
        done = subprocess.run(["bash", str(SERVER), "console", n, "--from", begin], capture_output=True, timeout=30)
        return shown(done.stdout.decode(errors="replace"))

    def looked(self):
        """Waits for a look of the machine at all of its memory that began after this moment."""
        since = self.asker.last["up"]
        self.until("the machine looks at its memory", lambda: self.asker.last["look"]["up"] > since, 60)
        return self.asker.last["look"]

    def falls(self, n, a):
        """The server crashes, and the machine answers again. When it panicked, when that answer came, and what its page shows of it."""
        boot, self.crashed = self.boot_of(n), True
        crash = self.crash(n)
        panic = int(crash["panic_after_ns"])
        self.note("the server panicked", server=a, at=round(time.time() - (now() - panic) / 1e9, 3))
        # Within these seconds the longest silence is the one of the crash. A last answer of the dying Linux can still come
        # after the moment from which the panic is counted, so the end of that silence is taken and not simply the next answer.
        self.until("the machine answers after the crash", lambda: self.asker.at[-1] - panic > 1e9 and self.asker.longest(panic, now())[1] and
                   self.asker.at[-1] > self.asker.longest(panic, now())[1] + 5e8, 180)
        back = self.asker.longest(panic, now())[1]
        self.note("the machine answers", server=a, after_ms=round((back - panic) / 1e6))
        self.until("the crashed server has another Linux", lambda: self.boot_of(n) != boot, 180)
        lines = self.until("its console says that the machine goes on", lambda: (found := self.console_since(n, crash["console_from"])) and
                           any("goes on" in line for line in found) and found, 60)
        return panic, back, dict(server=a, at=time.time() - (now() - panic) / 1e9, lines=lines, panic=re.sub(STAMP, "", crash["panic"], count=1).strip())

    def round(self, number, due):
        began, (used, _) = now(), takes()
        here = self.get()["on"]  # Asked each time: a move changes it.
        a = next(name for name in "AB" if self.facts[name]["worker"] == here)
        b = "B" if a == "A" else "A"
        first, other = self.names[a], self.names[b]
        for name in (a, b):
            if not self.protected(self.names[name]):
                raise Loss(f"server {name} is not protected before round {number}")
        if due:
            while now() < due:
                self.still()
                time.sleep(0.2)
        next_due = max(due, now()) + self.args.every * 10**9 if self.args.every else None

        opened, before = self.asker.port, self.asker.last
        boot = self.boot_of(first)
        if self.args.what == "try":
            panic = back = now()
            self.note("no crash, this is a trial", server=a, console=self.console_since(first, "0"))
            self.teller.say(next_due, phase="back", on=a)
            went_on = waits = None
        else:
            panic, back, died = self.falls(first, a)
            went_on = next((int(ms) for ms in re.findall(r"(\d+) ms machine \S+ goes on", "\n".join(died["lines"]))), None)
            waits = {}
            for name, one in (("asker", self.asker), ("page", self.stream)):
                length, heard = one.longest(panic, now())
                waits[name] = self.wire.wait(one.port, panic, heard - int(length * 1e6), heard)
            self.teller.say(next_due, phase="back", on=a, crashes=number, died=died, panicked=panic)
        self.until("the crashed server's worker runs again", lambda: self.health(here) == "alive", 120)
        self.until("the cluster has the machine there", lambda: self.on_worker(here), 60)
        time.sleep(self.args.settle)
        self.looked()
        back_there = self.status(first)
        self.held(number, a, "the machine is back")

        self.teller.say(next_due, phase="moving")
        asked, tries = now(), 0
        to = self.facts[b]["worker"]
        while True:
            code, answer = self.vx("machine", "move", self.machine, "--to", to, seconds=170, fails=True)
            tries += 1
            self.save("moves.jsonl", dict(round=number, to=to, code=code, answer=answer, ns=now()))
            if code == 0:
                break
            if now() - asked > 90e9:
                raise Loss(f"virtax did not move the machine: {answer[-300:]}")
            self.still()
            time.sleep(1)
        self.until("the machine is on the other server", lambda: self.on_worker(to), 120)
        there = now()
        self.note("moved", to=b, took_s=round((there - asked) / 1e9, 1), tries=tries)
        self.teller.say(next_due, phase="restarting", on=b)
        left = self.until("the crashed server keeps nothing of it", lambda: (said := self.status(first)) and NONE in said["lines"] and self.monitors(first) == 0 and said, 60)
        self.held(number, a, "the machine has left")
        time.sleep(self.args.rest)
        self.looked()

        restart, second = now(), self.boot_of(first)
        subprocess.run(reach(first, "systemctl reboot"), capture_output=True, timeout=60)
        self.until("the crashed server has a new Linux after its restart", lambda: self.boot_of(first) not in (second, boot), 400)
        self.until("its worker runs again", lambda: self.health(here) == "alive", 240)
        self.until("raise calls it protected again", lambda: self.protected(first), 240)
        ready = now()
        own = self.status(first)["drives"]
        beside = self.until("the machine is on the other server alone", lambda: self.on_worker(to) and (said := self.protected(other)) and
                            (self.monitors(other), self.monitors(first)) == (1, 0) and said, 60)
        look = self.looked()
        if self.args.what == "run" and self.stream.fitted != number:
            raise Loss(f"the machine has shown {self.stream.fitted} links of the page's own chain after {number} panics")
        self.teller.say(next_due, phase="steady", on=b)
        self.still()

        end, last = now(), self.asker.last
        spans = dict(panic=(panic, asked), move=(asked, restart), restart=(restart, end))
        silent = {name: round(self.asker.longest(*span)[0]) for name, span in spans.items()}
        page = {name: round(self.stream.longest(*span)[0]) for name, span in spans.items()}
        used, memory = takes()[0] - used, takes()[1]
        row = dict(round=number, server=a, panic_utc=utc(panic), first_answer_ms=round((back - panic) / 1e6), silent_ms=silent, page_silent_ms=page,
                   moved_to=b, move_s=round((there - asked) / 1e9, 1), move_tries=tries, ready_s=round((ready - restart) / 1e9, 1),
                   round_s=round((end - began) / 1e9, 1), boot=last["boot"], run=last["run"], connection=self.asker.port, same_connection=opened == self.asker.port,
                   answers=[before["count"], last["count"]], page_answers=self.stream.last, look=look, up_s=last["up"], fitted=self.stream.fitted, streams=last["tally"],
                   # With the machine, and after it has left.
                   back_mib=memory_of(back_there), second_linux_mib=memory_of(left), goes_on_ms=went_on, wait=waits,
                   other_available_mib=int(beside["memory"][-1]), told_failed=self.teller.failed,
                   # Of / and of /keep. What each crash leaves behind shows here when many rounds are played.
                   drives_free_mib={a: own, b: beside["drives"]},
                   all_servers=dict(processors=round(used / ((end - began) / 1e9), 2), memory_gib=round(memory, 1)))
        self.rounds.append(row)
        self.save("tried.jsonl" if self.args.what == "try" else "rounds.jsonl", row)
        self.line(row)
        for one in (self.asker, self.stream):
            one.forget(restart)
        return next_due

    def line(self, row):
        look, silent, page = row["look"], row["silent_ms"], row["page_silent_ms"]
        tried = self.args.what == "try"
        fell = "no crash, a trial" if tried else f"panic {row['panic_utc']} UTC  goes on after {row['goes_on_ms']} ms, first answer after {row['first_answer_ms']:,} ms"
        text = (f"round {row['round']}  server {row['server']}  {fell}  "
                f"longest silence {'before the move' if tried else 'panic'}/move/restart {silent['panic']:,}/{silent['move']:,}/{silent['restart']:,} ms  "
                f"(page {page['panic']:,}/{page['move']:,}/{page['restart']:,})  moved to {row['moved_to']} in {row['move_s']} s  "
                f"protected again after {row['ready_s']} s  boot {row['boot'][:8]}  connection {row['connection']}: answers {row['answers'][0]:,} to {row['answers'][1]:,}  "
                f"memory look {look['times']}: {look['still_bad']} of {look['still']} MiB, {look['busy_bad']} of {look['busy']} pages wrong  "
                f"memory in use {row['back_mib']['used']:,} and then {row['second_linux_mib']['used']:,} of {row['second_linux_mib']['total']:,} MiB")
        print(text, flush=True)
        with (self.folder / ("tried.txt" if tried else "rounds.txt")).open("a") as file:
            file.write(text + "\n")

    # ---- All of it.

    def run(self):
        for name, n in self.names.items():
            self.facts[name] = part(n, "facts")
            if self.facts[name]["second"] != "1" or not self.facts[name]["keeps"]:
                raise Incomplete(f"server {name} has no second Linux of ours that waits")
            if NONE not in self.status(n)["lines"]:
                raise Incomplete(f"server {name} keeps machines of somebody else, perhaps of an earlier start of this program")
        self.meta.update(utc=time.strftime("%FT%TZ", time.gmtime()), servers=self.facts, tree=tree(), args={k: str(v) for k, v in vars(self.args).items()},
                         load_before=os.getloadavg())
        begun = time.monotonic()
        self.make(self.facts["A"]["worker"])
        self.meta.update(machine=self.machine, boot=self.asker.last["boot"], since=time.time() - self.asker.last["up"])
        self.teller = Teller(self.tell)
        self.teller.start()
        due = now() + self.args.every * 10**9 if self.args.every else None
        self.teller.say(due, since=self.meta["since"], crashes=0, every=self.args.every, phase="steady", on="A", died=None, stopped=None, way=self.args.way, film=self.args.film)
        if not self.teller.heard(30):
            raise Incomplete(f"the machine could not be told what the loop does: {self.teller.why}")
        # As the machine's own Linux has it: who is at the other end of the connection that is open since before the first crash.
        ends = on(self.desk, f"vx machine exec {self.machine} --no-terminal -- cat /proc/net/tcp")
        own = self.asker.in_proc()
        self.meta.update(callers_own_address=own in ends)
        self.note("the machine runs", port=self.port[1], connection=self.asker.port, page=self.stream.port, callers_own_address=own in ends)
        if self.args.door:
            done = subprocess.run(["bash", str(HERE / "door.sh"), "to", self.port[0], str(self.port[1])], capture_output=True, text=True, timeout=30)
            if done.returncode:
                raise Incomplete(f"the door did not open: {done.stderr.strip()}")
            self.note("visitors can come in")
        self.play(begun, due)

    def play(self, begun, due):
        why = f"all {self.args.rounds} rounds were played."
        for number in range(1, self.args.rounds + 1):
            if self.args.minutes and time.monotonic() - begun > self.args.minutes * 60 - A_ROUND - self.args.every:
                why = f"its time was over after {number - 1} rounds."
                break
            due = self.round(number, due)
            worst = max((self.rounds[-1][when] for when in ("back_mib", "second_linux_mib")), key=lambda one: one["used"])
            if self.args.what == "run" and worst["used"] > FULL * worst["total"]:
                self.early = True
                why = f"after round {number} the second Linux of server {self.rounds[-1]['server']} had {worst['used']:,} of {worst['total']:,} MiB in use. The next round could have none left."
                break
        self.teller.say(None, stopped=dict(at=time.time(), why=why))
        self.note("ended early" if self.early else "ended as planned", why=why, told=self.teller.heard(30))

    def fetch(self):
        """Everything that the servers wrote, as it is now."""
        for name, n in self.names.items():
            for what, command in (("journal", "journalctl -b -o short-monotonic --no-hostname --no-pager"), ("before", "journalctl -b -1 -o short-monotonic --no-hostname --no-pager"),
                                  ("raise", "/usr/lib/raise/raise status 2>&1; cat /run/raise/steps.txt /run/raise/*.json 2> /dev/null; ls -lR /keep/machines /keep/raise; free -m; ps -eo pid,rss,etime,args")):
                try:
                    said = subprocess.run(reach(n, command), capture_output=True, timeout=90)
                    text = said.stdout + said.stderr
                except subprocess.TimeoutExpired as error:
                    text = str(error).encode()
                (self.folder / f"{what}-{name}.txt").write_bytes(text)
            # The kept memory of the machines is not among it: that is too much to fetch.
            packs = "tar -czf - --ignore-failed-read --exclude=programs /keep/raise /run/raise /var/lib/virtax/raised /var/lib/virtax/worker 2> /dev/null | head -c 50000000"
            try:
                (self.folder / f"kept-{name}.tar.gz").write_bytes(subprocess.run(reach(n, packs), capture_output=True, timeout=90).stdout)
            except subprocess.TimeoutExpired as error:
                (self.folder / f"kept-{name}.txt").write_text(str(error))
        for what, command in (("get", f"vx machine get {self.machine}; vx machine get {self.machine} --json"), ("nodes", "vx node list; vx node list --json")):
            try:
                said = subprocess.run(reach(self.desk, command), capture_output=True, timeout=60)
                (self.folder / f"vx-{what}.txt").write_bytes(said.stdout + said.stderr)
            except subprocess.TimeoutExpired as error:
                (self.folder / f"vx-{what}.txt").write_text(str(error))

    def end(self, lost):
        if lost and self.machine:
            self.fetch()
            if self.teller:
                self.teller.say(None, stopped=dict(at=time.time(), why="something was lost. The servers are shown as they were last known. "
                                                                   "It is looked into before anything begins again."))
                self.save("told-of-the-loss.txt", str(self.teller.heard(30)))
        if self.teller:
            self.teller.over = True
        for one in (self.asker, self.stream, self.wire):
            if one and one.ident:
                one.over.set()
                one.join(5)
        self.asker = self.stream = None  # What the end does to them is no loss.
        for name, n in self.names.items():
            done = subprocess.run(["bash", str(SERVER), "console", n], capture_output=True, timeout=60)
            (self.folder / f"console-{name}.txt").write_bytes(done.stdout)
        faults = "\n".join(filter(None, (self.faults(n) for n in self.names.values())))
        self.save("faults.txt", faults)
        # After a loss the machine and all of its objects stay as they are, on the servers' disks.
        if not lost:
            for words in reversed(self.made):
                try:
                    self.undo(*words)
                except (RuntimeError, Incomplete, Loss, ValueError, subprocess.SubprocessError) as error:
                    with (self.folder / "left.txt").open("a") as file:
                        file.write(f"{error}\n")
        self.save("meta.json", dict(self.meta, rounds=len(self.rounds), load_after=os.getloadavg()))
        return faults


def run(folder, args):
    folder.mkdir()
    loop, lost = Loop(folder, args), None
    try:
        loop.run()
    except (Loss, Incomplete, RuntimeError, ValueError, KeyError, IndexError, StopIteration, OSError, subprocess.SubprocessError) as error:
        lost = f"{error}" if isinstance(error, (Loss, Incomplete)) else f"{type(error).__name__}: {error}"
        word = "LOSS" if loop.crashed else "NOT BEGUN"
        print(f"{word} in round {len(loop.rounds) + 1} at {utc()} UTC: {lost}", flush=True)
        loop.note("stopped by a loss" if loop.crashed else "stopped before the first crash", why=lost)
        (folder / f"{word.replace(' ', '_')}.txt").write_text(f"{utc()} UTC, in round {len(loop.rounds) + 1}: {lost}\n")
    faults = loop.end(lost)
    if faults.strip():
        print(f"INVALID: a server died of the computer under it:\n{faults}", flush=True)
        return 3
    left = (folder / "left.txt").read_text() if (folder / "left.txt").exists() else ""
    if left:
        print(f"not removed: {left}", flush=True)
    print(f"{len(loop.rounds)} rounds{' without a crash' if args.what == 'try' else ''}, {'stopped' if lost else 'ended early' if loop.early else 'ended as planned'}", flush=True)
    return (1 if loop.crashed else 2) if lost or (left and args.what == "try") else 4 if loop.early else 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = p.add_subparsers(dest="what", required=True)
    r = argparse.ArgumentParser(add_help=False)
    r.add_argument("folder", type=Path)
    r.add_argument("--servers", nargs=2, required=True, metavar=("A", "B"))
    r.add_argument("--rounds", type=int)
    r.add_argument("--every", type=int, default=0)
    r.add_argument("--settle", type=float, default=3)
    r.add_argument("--rest", type=float, default=5)
    r.add_argument("--minutes", type=float, default=0)
    r.add_argument("--desk", default="63")
    r.add_argument("--way", choices=("tcp", "proxy", "unsaid"), default="unsaid")
    r.add_argument("--each", type=int, default=0)
    r.add_argument("--visitor", default="-")
    r.add_argument("--door", metavar="all|ADDRESS")
    r.add_argument("--site", default="-", metavar="https://HOST")
    r.add_argument("--console", default="-", metavar="https://HOST")
    r.add_argument("--film", metavar="https://ADDRESS")
    for what in ("run", "try"):
        does.add_parser(what, parents=[r])
    args = p.parse_args()
    if args.rounds is None:
        if args.what == "run":
            p.error("run needs --rounds")
        args.rounds = 2
    if not (all(n.isdigit() for n in args.servers) and elsewhere.virtual()):
        p.error("only virtual servers of tests/qemu/server.sh: the machine's port is open to everybody who can reach them")
    if args.each and args.visitor == "-" and (args.door or args.way != "tcp"):
        p.error("all visitors have one address there: without --visitor, --each would be a bound for all of them together")
    if args.visitor != "-":
        if args.visitor.lower() == "forwarded":
            p.error("a proxy may hand on Forwarded as the visitor wrote it")
        if args.way == "tcp":
            p.error("--visitor is the word of a proxy: without one, visitors would write it themselves")
        if args.door in (None, "all"):
            p.error("--visitor needs a --door for the proxy alone: whoever comes past it would write there what he likes")
    for name in ("site", "console"):
        if (one := getattr(args, name)) != "-" and not re.fullmatch(r"https://[a-z0-9-]+(\.[a-z0-9-]+)+(:[0-9]+)?", one):
            p.error(f"--{name} is one address as a browser names it: https, the host in small letters, and nothing after it")
    if args.door not in (None, "all"):
        try:
            ipaddress.IPv4Address(args.door)
        except ValueError:
            p.error("--door is for all, or for one address")
        if args.way == "tcp":
            p.error("--door for one address is for a proxy, and with one no connection of a visitor ends in the machine")
    if args.film and not re.fullmatch(r"https://[a-z0-9-]+(\.[a-z0-9-]+)+/[A-Za-z0-9/._~?=&%-]*", args.film):
        p.error("--film is one address: https, a host and a path")
    os.umask(0o077)
    return run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
