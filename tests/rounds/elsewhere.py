#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A machine comes back after a crash, but an operator has had it started on another server meanwhile.

Two workers of one virtax cluster. A machine moves from the first to the second and runs there. The control nodes do not
hear of that: the calls of the second server to them are dropped, so for them the machine is still on its way. Then the
Linux of the second server crashes. The operator takes the server for lost and has the machine back on the first one, at once and
without its word: `vx machine back --silent`. virtax starts it there. The second Linux of the crashed server knows nothing
of this and brings the same machine back as well. Now there are two, and the one that the cluster does not have must end,
must not be started again there, and must not have written on the disk that is the other one's now.

virtax asks the worker that the machine moved to for 5 s, also with `--silent`, and gives the machine back only if that says
nothing. A second Linux can have the worker running again within that time: then virtax refuses, and there are never two.
With `--cut` the crashed server loses its network cable in the crash. It gets it back when the machine has answered on the
first server for 10 s, so in that time there are two.

The operator says with `--silent` that the machine does not run on the other server: that is what vx asks for, in its help.
After a crash that is true of virtax alone. With our second Linux it stops being true a few seconds later. So our vx refuses
this while the cluster still calls the other server alive, unless the operator adds `--now`. This round is about what follows
when an operator does that. So where vx knows `--now` it asks without it, which has to be refused, and then with it. And a round
with our build has two others beside it. With `--plain` it is virtax as its makers publish it: the server comes back without the
machine. With `--alive` the server does not crash at all, it only loses its network, and the operator is wrong from the start.
With `--late` the operator waits until the cluster calls the other server dead. Then our vx does not refuse either.

  elsewhere.py run <folder> --from <server> --to <server> [--either] [--cut] [--plain] [--alive] [--late]
                       [--desk <server>] [--caller <address>]
        One round, with its raw output in the new folder. A server is a number of tests/qemu/server.sh, or a name or
        address to log in to with ssh as root. `--to` is the one that crashes: it has a second Linux of ours loaded, and
        the control node that leads must not be on it: with `--either` the two are named the other way round then. `--desk`
        is where vx is (63, as tests/qemu/cluster.sh has it),
        with the ID of a disk made from the machines' image in ~/python.disk (cluster.py prepare).
        `--caller` is the address that this computer has for the servers. Only it may reach the machine's port then. Without
        it nothing begins, unless all servers are virtual ones of server.sh.
  elsewhere.py check <folder>...
        What the raw output shows, counted again from the files.

It says PASS, or FAIL with the name of each fault, or INCOMPLETE when the round did not get into that situation: then it
shows nothing, neither good nor bad. When virtax refused to give the machine back, it says what virtax answered, and end.json
and to.jsonl show where the machine was 30 s later. Exit code: 0, 1 or 2, and 3 when a server died of the computer under it. It
is 4 when a file may hold a key of a server (key_search.py): then nobody else may see the folder.

What it cannot show: what a caller was told by the machine here between its comeback and its end cannot be called back.
"""
import argparse
from contextlib import contextmanager
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
import tomllib
import zlib

HERE = Path(__file__).resolve().parent
SERVER = HERE.parent / "qemu/server.sh"
TABLE = "elsewhere"
# The port at which control nodes take what workers tell them (virtax/cluster/src/lib.rs, ports::NODES).
NODES = 7401
# A packet with a word in it is longer than this many bytes. A bare receipt, also one for several pieces, is shorter.
RECEIPT = 100
# How vx ends when it refuses something as things are.
REFUSED = 4
# What the worker writes when a machine that moved here runs.
RUNS = "a moved machine runs here, as it was told"
# What the worker writes when it ends such a machine, or finds that its monitor has ended it.
ENDED = ("must not run here", "is another worker's since: it is ended here")
# And what its monitor writes when it ends the machine itself.
MONITOR_ENDED = "it does not belong to this server any more"
# What virtax' own worker writes when a machine runs here that is another worker's, and it leaves it running.
KEPT = "it is kept running here"
TRIES = 5
# In seconds. So long after its worker runs again the crashed server may still have the machine, and so long it is
# watched. virtax' worker looks at its machines every 5 s.
ENDS_WITHIN, WATCHED = 30, 60
# And so long a machine may take to answer after an ordinary start from its disk. A good one takes a few seconds.
STARTS_WITHIN = 120
# How long the machine answers on the first server before the other one has its cable again, with --cut.
BOTH = 10
# In nanoseconds. A server between whose looks more time passed than this was not watched all the time.
UNWATCHED = 5e9
FILES = ("meta.json", "tries.jsonl", "crash.json", "back.json", "to.jsonl", "from.jsonl", "said.json", "caller.jsonl",
         "end.json", "reads.json", "lines-running.txt", "lines-started.txt", "kernel.txt", "faults.txt")
# Where a worker writes down which cards its machines have.
HELD = Path("/var/lib/virtax/worker/held.json")
# Where a worker's storage server keeps what is not in the pool yet (tests/qemu/cluster.sh, storage.local).
STORE = "/var/lib/virtax/storage"
A_LINE = "[0-9]+ [0-9a-f-]{36} [0-9]+[.][0-9]{3} [0-9a-f]{8}"


class Incomplete(Exception):
    """The round did not get to what it is made for."""


def now():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


# ---- What runs inside a server. It is sent there each time and not left there.

def shell(*words, seconds=20):
    done = subprocess.run(words, capture_output=True, text=True, timeout=seconds)
    return done.stdout if done.returncode == 0 else ""


def text(path):
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def facts():
    own = {}
    for part in ("worker", "control"):
        said = text(f"/etc/virtax/{part}.toml")
        own[part] = tomllib.loads(said)["own"]["name"] if said else None
    programs = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path("/usr/local/bin").glob("virtax-*"))}
    return dict(own, boot=text("/proc/sys/kernel/random/boot_id").strip(), programs=programs,
                second=text("/sys/kernel/kexec_crash_loaded").strip(), keeps=Path("/keep/machines").is_dir())


def each(folder, read):
    """What `read` says of each file in a folder of /proc. A file that the program closes meanwhile is left out, not the program."""
    for at in folder.iterdir():
        try:
            yield read(at)
        except FileNotFoundError:
            pass


def guest(pid, proc=Path("/proc")):
    """The processor time that the machine itself had in this monitor, as Linux takes it at its ticks, in steps of 10 ms."""
    return int((proc / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()[40]) / os.sysconf("SC_CLK_TCK")


def counter(pid, files, proc=Path("/proc"), sys=Path("/sys")):
    """KVM's folder of the machine that this monitor has, and how often a processor of it was let in, which ends in one exit each time.
    The folder is named after the THREAD that made the machine, which can have ended since, and after the number of its open file. In
    it each processor has the number of the thread that runs it, and 0 until one did. No folder and no count when none is surely its."""
    if "anon_inode:kvm-vm" not in files.values():
        return None, 0  # It has not made the machine yet.
    threads, own, idle = {at.name for at in (proc / str(pid) / "task").iterdir()}, [], []
    for folder in (sys / "kernel/debug/kvm").glob("[0-9]*-[0-9]*"):
        maker, file = folder.name.split("-")
        ours, runs = files.get(file) == "anon_inode:kvm-vm", {text(at).strip() for at in folder.glob("vcpu*/pid")}
        if runs & threads or ours and maker in threads:
            own.append(folder)
        elif ours and runs <= {"0"}:
            idle.append(folder)
    if not own and idle:
        return idle[0].name if len(idle) == 1 else None, 0  # Whichever is its, no processor of it was ever told to run.
    try:
        [one] = own
        return one.name, int(text(one / "exits"))
    except ValueError:
        return None, None


def cards_of(machine, held):
    """The names of the machine's cards by the worker's own record, or None when that does not read. A worker that has held nothing yet
    has none."""
    try:
        return set(json.loads(held.read_text()).get(machine, {}).get("taps", []))
    except FileNotFoundError:
        return set()
    except (OSError, ValueError):
        return None


def monitors(machine, proc=Path("/proc"), sys=Path("/sys"), held=HELD, unsure=None):
    """The monitors here that have this machine: when each began (in seconds of this Linux), the processor time it used, what the machine
    itself ran of it, and how many frames its network cards sent. Those of which it is not known whether they have it are put into
    `unsure`: they do not name it, and the record that says whose their cards are does not read."""
    cards = cards_of(machine, held)
    found, hertz = [], os.sysconf("SC_CLK_TCK")
    for folder in proc.glob("[0-9]*"):
        try:
            words = (folder / "cmdline").read_bytes().split(b"\0")
            if not words[0].endswith(b"/virtax-vmm"):
                continue
            ways = b" ".join(words).decode(errors="replace") + (folder / "maps").read_text()
            files = dict(each(folder / "fd", lambda at: (at.name, os.readlink(at))))
            ways += " ".join(files.values())
            has = {line.split()[-1] for info in each(folder / "fdinfo", Path.read_text) for line in info.splitlines()
                   if line.startswith("iff:")}
            if machine not in ways and cards is None and has:
                if unsure is not None:
                    unsure.append(int(folder.name))
                continue
            if machine not in ways and not (cards or set()) & has:
                continue
            kvm, exits = counter(folder.name, files, proc, sys)
            more = dict(guest=guest(folder.name, proc), exits=exits, kvm=kvm)
            sent = [int(text(at) or 0) for name in has if (at := sys / "class/net" / name / "statistics/rx_packets").exists()]
            stat = (folder / "stat").read_text().rsplit(")", 1)[1].split()
        except (FileNotFoundError, ProcessLookupError):
            continue
        if stat[0] != "Z":
            found.append(dict(pid=int(folder.name), began=int(stat[19]) / hertz, used=(int(stat[11]) + int(stat[12])) / hertz, **more,
                              sent=sum(sent) if sent else None))
    return sorted(found, key=lambda one: one["began"])


def all_monitors(machine):
    """The same for one look by itself, which is none when it is not known of each monitor whether it has the machine."""
    unsure = []
    found = monitors(machine, unsure=unsure)
    if unsure:
        raise SystemExit(f"whether the monitors {unsure} have {machine} is not known: {HELD} does not read")
    return found


class Counts(threading.Thread):
    """Reads every 20 ms what the machines of this server ran, beside the looks, which take much longer. So the count of a monitor that
    has ended is known to its last 20 ms, and so is when its machine ran first: `still` is when it was last seen not to have run yet,
    and `ran` when it was first seen that it had."""

    def __init__(self, machine, proc=Path("/proc"), sys=Path("/sys"), record=HELD):
        super().__init__(daemon=True)
        self.machine, self.proc, self.sys, self.held, self.record, self.unsure = machine, proc, sys, threading.Lock(), record, []
        self.folders, self.known = {}, {}

    def run(self):
        while True:
            self.read()
            time.sleep(0.02)

    def read(self):
        with self.held:
            here = {folder.name: text(folder / "exits") for folder in (self.sys / "kernel/debug/kvm").glob("[0-9]*-[0-9]*")}
            up = time.clock_gettime(time.CLOCK_BOOTTIME)
            for name, one in self.folders.items():
                one["here"] = name in here
            for name, said in here.items():
                one = self.folders.setdefault(name, dict(exits=None, still=None, ran=None, here=True, looked=False))
                if said.strip():  # Else it is taken away at this moment. What was read of it before stays, and so does the highest.
                    one["exits"] = max(int(said), one["exits"] or 0)
                    if not one["exits"]:
                        one["still"] = up
                    elif not one["ran"]:
                        one["ran"] = up
            for pid, one in self.known.items():
                try:
                    one["guest"] = max(one["guest"], guest(pid, self.proc))
                except (OSError, IndexError):
                    pass  # It has ended.

    def look(self):
        """The monitors of the machine, those that have ended since the last look, and how often KVM let in what came and went between."""
        self.read()
        with self.held:
            before = {name for name, one in self.folders.items() if one["here"]}
        self.unsure = []
        here = monitors(self.machine, self.proc, self.sys, self.record, self.unsure)
        self.read()
        with self.held:
            old, self.known = self.known, {}
            for one in here:
                had = old.pop(one["pid"], None) or dict(kvm=None, exits=None, guest=0)
                one["kvm"] = one["kvm"] or had["kvm"]
                self.known[one["pid"]] = one
                self.best(one, had)
            gone = [self.best(one, one) for one in old.values()]
            strays = [dict(kvm=name, exits=one["exits"]) for name, one in self.folders.items()
                      if one["exits"] and not one["here"] and not one["looked"] and name not in [had["kvm"] for had in (*here, *gone)]]
            for name in before:  # What has not run yet may still be made ready for a machine, and which one is not known then.
                self.folders[name]["looked"] |= self.folders[name]["here"] and bool(self.folders[name]["exits"])
            self.folders = {name: one for name, one in self.folders.items() if one["here"] or name in [had["kvm"] for had in here]}
            return [dict(one) for one in here], [{name: one[name] for name in ("pid", "guest", "exits", "still", "ran", "kvm")} for one in gone], strays

    def best(self, one, had):
        """The highest that was ever read of this monitor."""
        read = self.folders.get(one["kvm"], dict(exits=None, still=None, ran=None))
        one["exits"] = max((count for count in (one["exits"], had["exits"], read["exits"]) if count is not None), default=None)
        one.update(guest=max(one["guest"], had["guest"]), **{name: read[name] or had.get(name) for name in ("still", "ran")})
        return one


def watch(machine):
    """Twice a second: who has the machine here, what it ran, and since when this server's worker runs."""
    boot, counts, login = text("/proc/sys/kernel/random/boot_id").strip(), Counts(machine), time.clock_gettime(time.CLOCK_BOOTTIME)
    counts.start()
    while True:
        said = dict(line.split("=", 1) for line in shell(
            "systemctl", "show", "--property=ActiveState,ActiveEnterTimestampMonotonic", "virtax-worker").splitlines())
        since = int(said.get("ActiveEnterTimestampMonotonic", 0)) / 1e6 if said.get("ActiveState") == "active" else None
        here, gone, strays = counts.look()
        print(json.dumps(dict(boot=boot, up=time.clock_gettime(time.CLOCK_BOOTTIME), worker=since, monitors=here, gone=gone, strays=strays,
                              unsure=counts.unsure, login=login)), flush=True)  # What it knows of monitors that have ended begins at its login.
        time.sleep(0.5)


def unmute():
    subprocess.run(["nft", "delete", "table", "inet", TABLE], capture_output=True)


def mute(machine, seconds=90):
    """Drops what this server tells the control nodes, from now on, and says when the moving machine runs here. What they tell
    this server still comes, and so do its receipts for it: without those they would soon send nothing more, and it would not
    hear of the move. This cannot wait for a line of the worker's log: the log hands a new line on up to a quarter of a second
    late, and from its last page until it is told, a machine takes some hundredths of a second."""
    unmute()
    log = subprocess.Popen(["journalctl", "-f", "-n", "0", "-o", "cat", "-u", "virtax-worker"], stdout=subprocess.PIPE, text=True)
    signal.signal(signal.SIGALRM, lambda *_: log.kill())
    signal.alarm(seconds)
    drop = subprocess.run(["nft", "-f", "-"], text=True, input=f"table inet {TABLE} {{ chain out {{ "
                          f"type filter hook output priority 0; tcp dport {NODES} ip length > {RECEIPT} counter drop; }}; }}\n")
    print(json.dumps(dict(listens=True, dropped=drop.returncode == 0)), flush=True)
    runs = any(machine in line and RUNS in line for line in log.stdout)
    log.kill()
    counted = subprocess.run(["nft", "list", "table", "inet", TABLE], capture_output=True, text=True).stdout
    print(json.dumps(dict(runs=runs, packets=int((re.search(r"packets (\d+)", counted) or [0, 0])[1]))), flush=True)


def said(machine):
    """What this server wrote of the machine since its Linux began, and the machine's lines that lie on the server's own drive."""
    journal = shell("journalctl", "-b", "-o", "short-monotonic", "--no-hostname", seconds=60).splitlines()
    own = shell("bash", "-c", f"LC_ALL=C grep -raohxE '{A_LINE}' {STORE} | sort -u; true", seconds=60).splitlines()
    return dict(boot=text("/proc/sys/kernel/random/boot_id").strip(), journal=[line for line in journal if machine in line],
                steps=[line for line in text("/run/raise/steps.txt").splitlines() if machine in line],
                ended=text("/var/lib/virtax/raised/last.json"), own=own)


PARTS = dict(facts=facts, monitors=all_monitors, watch=watch, mute=mute, unmute=unmute, said=said)


# ---- The round, from outside of the servers.

def reach(server, command):
    if server.isdigit():
        return ["bash", str(SERVER), "ssh", server, command]
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "ServerAliveInterval=5", f"root@{server}", command]


def on(server, command, seconds=60, **more):
    done = subprocess.run(reach(server, command), capture_output=True, text=True, timeout=seconds, **more)
    if done.returncode:
        raise RuntimeError(f"{command.split()[0]} on a server: exit {done.returncode}: {(done.stderr or done.stdout).strip()[-300:]}")
    return done.stdout


def part(server, *words, seconds=60):
    out = on(server, "python3 -I - part " + " ".join(words), seconds, input=Path(__file__).read_text())
    return json.loads(out) if out.strip() else None


# The folders of rounds that are over, and the lock for whoever writes into one or ends it.
OVER, WRITING = set(), threading.Lock()


class Lines:
    """The file of a thread that can outlive its round: it waits for a server that is gone, or hears a machine that was left as it is.
    Once it is shut nothing more comes into it."""
    every = []

    def __init__(self, path):
        with WRITING:
            self.file, self.lock = open(os.devnull if Path(path).parent in OVER else path, "w", buffering=1), threading.Lock()
            self.every.append(self)

    def write(self, text):
        with self.lock:
            if not self.file.closed:
                self.file.write(text)

    def shut(self):
        with self.lock:
            self.file.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.shut()


def shut(folder):
    """From now on no thread of the round writes into its folder: not into a file that it has open, and not with save()."""
    with WRITING:
        OVER.add(Path(folder))
    while Lines.every:
        Lines.every.pop().shut()


def sums(folder):
    """Writes down the sum of each file of a round, once all of them are shut."""
    shut(folder)
    said = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(folder.iterdir()))
    (folder / "SHA256SUMS").write_text(said)


class Listens:
    """A part that goes on running in a server. Each of its lines is kept with the time by this computer's clock. Another program
    than this one can be sent there with `code`."""

    def __init__(self, server, *words, path=None, code=None):
        self.heard, self.news, self.out = [], threading.Condition(), Lines(path) if path else None
        self.child = subprocess.Popen(reach(server, "python3 -I - part " + " ".join(words)), stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        self.child.stdin.write(code or Path(__file__).read_text())
        self.child.stdin.close()
        self.thread = threading.Thread(target=self.listen, daemon=True)
        self.thread.start()

    def listen(self):
        for line in self.child.stdout:
            try:
                one = dict(ns=now(), **json.loads(line))
            except ValueError:  # Cut in the middle, with its server.
                continue
            with self.news:
                self.heard.append(one)
                if self.out:
                    self.out.write(json.dumps(one) + "\n")
                self.news.notify_all()
        with self.news:
            self.news.notify_all()

    def until(self, wanted, seconds):
        """The first line that is so, or none."""
        with self.news:
            return self.news.wait_for(lambda: next((one for one in self.heard if wanted(one)), None), seconds)

    def close(self):
        try:  # All that it started: an ssh that outlived it would go on bringing lines, and the join would wait for them.
            os.killpg(self.child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.child.wait()
        self.thread.join(10)
        with self.news:  # What the other server still says now is no part of the round.
            out, self.out = self.out, None
        if out:
            out.shut()


class Caller(threading.Thread):
    """Asks the machine ten times a second over one connection, and over a new one when that brings nothing for a second."""

    def __init__(self, host, port, path):
        super().__init__(daemon=True)
        self.at, self.path, self.over, self.last = (host, int(port)), path, threading.Event(), None
        self.at_ns = None

    def run(self):
        q = 0
        with Lines(self.path) as out:
            while not self.over.is_set():
                try:
                    with socket.create_connection(self.at, 1) as s, s.makefile("rw") as f:
                        while not self.over.is_set():
                            q += 1
                            asked = now()
                            f.write(json.dumps(dict(q=q)) + "\n")
                            f.flush()
                            answer = f.readline()
                            if not answer:
                                raise ConnectionError("closed by the other side")
                            self.last = json.loads(answer)
                            self.at_ns = now()
                            out.write(json.dumps(dict(ns=self.at_ns, asked=asked, answer=self.last)) + "\n")
                            time.sleep(0.1)
                except OSError as error:
                    out.write(json.dumps(dict(ns=now(), error=f"{type(error).__name__}: {error}")) + "\n")
                    time.sleep(0.1)


class Round:
    def __init__(self, folder, args):
        self.folder, self.source, self.target, self.desk = folder, args.source, args.to, args.desk
        self.either, self.plain, self.alive, self.late = args.either, args.plain, args.alive, args.late
        self.cut = args.cut or args.alive
        self.machine = self.caller = None
        self.made, self.listening = [], []
        # virtax takes a public port off the network card before the server's own filter sees the packet. The servers of
        # server.sh have a private network on this computer. On any other server only the caller is let in.
        self.callers = [str(ipaddress.ip_network(args.caller))] if args.caller else []

    def vx(self, *words, seconds=60, fails=False):
        """What vx says as JSON. With `fails` its exit code and all that it said, also of a refusal."""
        command = " ".join(["vx", *("'" + str(w).replace("'", "'\\''") + "'" for w in words)])
        if fails:
            done = subprocess.run(reach(self.desk, command + " --json"), capture_output=True, text=True, timeout=seconds)
            return done.returncode, (done.stdout + done.stderr).strip()
        return json.loads(on(self.desk, command.replace(" '--' ", " --json -- ", 1) if "--" in words else command + " --json", seconds))

    def save(self, name, what):
        with WRITING:
            if self.folder in OVER:
                return  # Whoever comes so late is no part of the round.
            with (self.folder / name).open("a" if name.endswith(".jsonl") else "x") as file:
                file.write((what if isinstance(what, str) else json.dumps(what)) + "\n")

    def get(self):
        got = self.vx("machine", "get", self.machine)
        got.get("inside", {}).pop("env", None)
        return got

    def until(self, what, true, seconds):
        end = time.monotonic() + seconds
        while not (found := true()):
            if time.monotonic() > end:
                raise Incomplete(f"{what}: not within {seconds} s")
            time.sleep(0.3)
        return found

    def on_worker(self, worker):
        got = self.get()
        return got.get("on") == worker and got["phase"] == "running" and not got.get("moving")

    def health(self, worker):
        """What the cluster calls a worker: alive, or dead when it has not heard of it for a while."""
        return next(one["health"] for one in self.vx("node", "list")["members"] if one.get("name") == worker)

    def lines(self, name):
        """The machine's own lines, as it reads them itself. When that began: what it had confirmed by then must be there."""
        asked = now()
        (self.folder / name).write_text(on(self.desk, f"vx machine exec {self.machine} --no-terminal -- cat /lines", 60))
        return asked

    def port_to(self, machine):
        """A public port that leads to this machine, for the callers of this round and for no one else. The programs whose rounds
        stand on this one ask for theirs here too."""
        port = self.vx("port", "allocate", "ports", "tcp", "--to", f"{machine}:eth0:8080",
                       *(word for block in self.callers for word in ("--from", block)))
        self.made.append(("port", "release", port["id"]))
        # virtax says itself who is let in. Without callers it is everybody, and then the address has to be a private one.
        if (port.get("from") or []) != self.callers or not self.callers and ipaddress.ip_address(port["address"]).is_global:
            # At once, and not at the end: a round of loop.py that is lost leaves all that it made where it is.
            self.vx("port", "release", port["id"])
            self.made.pop()
            raise ValueError("the port is open to others")
        return port

    def make(self, worker):
        source = on(self.desk, "cat python.disk").strip()
        name = f"elsewhere-{secrets.token_hex(4)}"
        disk = self.vx("disk", "copy", source, "--name", name)["id"]
        self.made.append(("disk", "remove", disk))
        self.until("the machine's disk is ready", lambda: self.vx("disk", "get", disk)["ready"], 120)
        net = self.vx("network", "create", "--name", name)["id"]
        self.made.append(("network", "remove", net))
        self.machine = self.vx("machine", "create", disk, "--name", name, "--cpus", "2", "--memory", "512M", "--net", f"eth0={net}",
                               "--on", worker, "--", "python", "-I", "-c", (HERE / "elsewhere_guest.py").read_text())["id"]
        self.made.append(("machine", "remove", self.machine))
        port = self.port_to(self.machine)
        self.until("the machine runs", lambda: self.on_worker(worker), 120)
        self.caller = Caller(port["address"], port["port"], self.folder / "caller.jsonl")
        self.caller.start()
        self.until("the machine answers and writes", lambda: (self.caller.last or {}).get("line", 0) >= 10, 60)

    def move_unheard(self, source, target):
        """Moves the machine so that it runs on the target and the control nodes have not heard so. virtax says itself
        whether it is so: asked for the machine back, it answers that the worker it moved to runs it."""
        for number in range(1, TRIES + 1):
            mute = Listens(self.target, "mute", self.machine)
            self.listening.append(mute)
            if not (mute.until(lambda one: "listens" in one, 30) or {}).get("dropped"):
                raise Incomplete("what the target tells the control nodes could not be dropped")
            began = now()
            self.vx("machine", "move", self.machine, "--to", target)
            seen = mute.until(lambda one: "runs" in one, 100) or {}
            code, answer = self.vx("machine", "back", self.machine, fails=True) if seen.get("runs") else (None, "")
            unheard = code not in (0, None) and "the worker the machine moved to runs it" in answer
            self.save("tries.jsonl", dict(number=number, began=began, seen=seen, back=code, answer=answer, unheard=unheard))
            if unheard:
                return
            part(self.target, "unmute")
            # The control nodes heard of it first, or the move did not come to its end. Once more, from the start.
            self.until("the machine has a place again", lambda: self.on_worker(source) or self.on_worker(target), 90)
            if self.on_worker(target):
                self.vx("machine", "move", self.machine, "--to", source)
                self.until("the machine is where it began", lambda: self.on_worker(source), 90)
        raise Incomplete(f"in {TRIES} moves the control nodes heard each time that the machine runs on the target")

    def crash(self):
        """A real panic of the target's Linux. Under server.sh its console shows it. Linux alone would stand still from then on.
        With virtax alone it is told before to start again 10 s after a panic: so somebody has seen to it that the server comes back."""
        asked = now()
        if self.target.isdigit():
            done = subprocess.run(["bash", str(SERVER), "crash", self.target, *(["--restart", "10"] if self.plain else [])],
                                  capture_output=True, text=True, timeout=60)
            if done.returncode:
                raise Incomplete(f"the target did not crash: {done.stderr.strip()[-300:]}")
            return dict(line.split("=", 1) for line in done.stdout.splitlines())
        subprocess.Popen(reach(self.target, "echo c > /proc/sysrq-trigger"), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        time.sleep(1)
        return dict(asked_ns=str(asked), panic="not seen: only the other boot ID shows it")

    def cable(self, state):
        """Takes the target's network cable out, or puts it back in: the end of it that this computer has."""
        card = f"ayw{os.environ.get('AYW_NET', '88')}-{self.target}"
        subprocess.run(["ip", "link", "set", card, state], check=True, timeout=10)
        return now()

    def word(self, knows_now):
        """The operator's word that the machine does not run on the target: what vx says to it, and, when it knows `--now`, what it
        said before without that."""
        words, before = ("machine", "back", self.machine, "--silent"), None
        code, answer = self.vx(*words, fails=True)
        if knows_now:
            before = dict(code=code, answer=answer)
            if code == REFUSED and "--now" in answer:
                code, answer = self.vx(*words, "--now", fails=True)
        return code, answer, before

    def boot(self):
        try:
            return on(self.target, "cat /proc/sys/kernel/random/boot_id", 10).strip()
        except (RuntimeError, subprocess.TimeoutExpired):
            return ""

    def run(self):
        source, target = part(self.source, "facts"), part(self.target, "facts")
        leader = self.vx("node", "list")["leader"]
        if self.either and leader == target["control"]:
            self.source, self.target, source, target = self.target, self.source, target, source
        self.meta = dict(utc=time.strftime("%FT%TZ", time.gmtime()), source=source, target=target, leader=leader, tree=tree(), cut=self.cut,
                         plain=self.plain, alive=self.alive, late=self.late, load_before=os.getloadavg())
        if self.plain and target["second"] == "1":
            raise Incomplete("the target has a second Linux, so this is not virtax alone")
        if not self.plain and (target["second"] != "1" or not target["keeps"]):
            raise Incomplete("the target has no second Linux of ours that brings machines back")
        if leader == target["control"]:
            raise Incomplete("the control node that leads is on the target: name the two servers the other way round")
        self.make(source["worker"])
        self.meta["machine"] = self.machine
        self.move_unheard(source["worker"], target["worker"])
        time.sleep(5)
        self.meta["ran_on_target"] = bool(self.caller.last) and now()
        knows_now = "--now" in on(self.desk, "vx machine back --help")
        self.listening.append(Listens(self.source, "watch", self.machine, path=self.folder / "from.jsonl"))
        if not self.listening[-1].until(lambda one: True, 30):
            raise Incomplete("the first server could not be watched")

        if self.alive:
            # Its calls to the control nodes are let through again while its cable is out.
            on(self.target, f"systemd-run --collect --quiet sh -c 'sleep 5; nft delete table inet {TABLE}'")
            crash = dict(asked_ns=str(now()), panic=None)
        else:
            crash = self.crash()
        try:
            if self.cut:
                crash["cable_out_ns"] = self.cable("down")
            if self.late:
                self.until("the cluster calls the target dead", lambda: self.health(target["worker"]) == "dead", 90)
            asked = now()
            code, answer, without = self.word(knows_now)
            back = dict(asked=asked, answered=now(), code=code, answer=answer, without_now=without)
            self.save("back.json", back)
            if self.cut and code == 0:
                self.until("the machine answers on the first server", lambda: (self.caller.at_ns or 0) > back["answered"], 60)
                time.sleep(BOTH)
        finally:
            if self.cut:
                crash["cable_in_ns"] = self.cable("up")
            self.save("crash.json", crash)
        if code:
            self.refused(target)
            raise Incomplete(f"virtax did not give the machine back to the first server: {answer[-300:]}")

        self.back_again(target)
        watched = Listens(self.target, "watch", self.machine, path=self.folder / "to.jsonl")
        self.listening.append(watched)
        if not watched.until(lambda one: one["worker"] is not None, 180):
            raise Incomplete("the target's worker does not run again within 180 s")
        time.sleep(WATCHED)
        for one in self.listening[-2:]:
            one.close()
        self.save("said.json", part(self.target, "said", self.machine))
        self.save("end.json", dict(ns=now(), machine=self.get(), nodes=self.vx("node", "list")))

        reads = dict(running=self.lines("lines-running.txt"))
        kernel = on(self.desk, f"vx machine exec {self.machine} --no-terminal -- dmesg", 60)
        self.save("kernel.txt", kernel)
        # Once more from the disk alone, without what the machine's Linux still has in its memory.
        old = self.caller.last["boot"]
        self.vx("machine", "stop", self.machine)
        self.until("the machine is stopped", lambda: self.get()["phase"] == "stopped", 60)
        self.vx("machine", "start", self.machine)
        try:
            self.until("the machine answers after a start from its disk", lambda: self.caller.last["boot"] != old, STARTS_WITHIN)
        except Incomplete:  # That is an answer to what the round asks: its disk is not to be used any more.
            self.save("no-start.json", dict(part(self.source, "said", self.machine), machine=self.get()))
            (self.folder / "lines-started.txt").write_text("")
            self.save("reads.json", dict(reads, started=None))
            return
        time.sleep(2)
        reads["started"] = self.lines("lines-started.txt")
        self.save("reads.json", reads)

    def back_again(self, target):
        if self.alive:
            self.until("the target can be reached", self.boot, 60)
        else:
            self.until("another Linux on the target", lambda: self.boot() not in ("", target["boot"]), 180)

    def refused(self, target):
        """Where the machine is 30 s after virtax said no."""
        self.back_again(target)
        self.listening.append(Listens(self.target, "watch", self.machine, path=self.folder / "to.jsonl"))
        time.sleep(30)
        self.save("said.json", part(self.target, "said", self.machine))
        self.save("end.json", dict(ns=now(), machine=self.get(), nodes=self.vx("node", "list")))

    def end(self):
        """Whatever happened: nothing of the round is left in the servers, and what is left is written down."""
        left = []
        if self.caller:
            self.caller.over.set()
            self.caller.join(10)
        for one in self.listening:
            one.close()
        for undo in [lambda: part(self.target, "unmute"), *(lambda w=words: self.undo(*w) for words in reversed(self.made))]:
            try:
                undo()
            except (RuntimeError, Incomplete, ValueError, subprocess.SubprocessError) as error:
                left.append(str(error))
        if left:
            self.save("left.txt", "\n".join(left))
        self.save("faults.txt", "\n".join(filter(None, (self.faults(server) for server in (self.source, self.target)))))
        self.save("meta.json", dict(self.meta, load_after=os.getloadavg()))

    def undo(self, kind, word, which):
        if kind == "machine" and self.get()["phase"] != "stopped":
            self.vx("machine", "stop", which, "--force")
            self.until("the machine is stopped", lambda: self.get()["phase"] == "stopped", 60)
        self.vx(kind, word, which)

    @staticmethod
    def faults(server):
        """The lines on a console that say: it died of the computer under it."""
        if not server.isdigit():
            return ""
        done = subprocess.run(["bash", str(SERVER), "faults", server], capture_output=True, text=True, timeout=60)
        return done.stdout.strip() if done.returncode in (0, 3) else f"not read: {done.stderr.strip()}"


@contextmanager
def searched_after(folder, args):
    """Around a round: when it is over, however it ended, nobody writes into its folder any more, and then its files are searched for the
    keys of its servers. The program for that is not asked for above, because this file is sent to the servers by itself, too."""
    sys.path.insert(0, str(HERE))
    import key_search
    with key_search.searched_after(folder, **key_search.of(args)):
        try:
            yield
        finally:
            shut(folder)


def for_others(folder):
    """Ends the look at a folder that nobody else may see."""
    sys.path.insert(0, str(HERE))
    import key_search
    if why := key_search.why_not(folder, "SHA256SUMS"):
        raise Incomplete(why)


def tree():
    return subprocess.run(["bash", str(HERE / "which-tree.sh")], capture_output=True, text=True, check=True).stdout.strip()


def run(folder, args):
    folder.mkdir()
    with searched_after(folder, args):
        one, broke = Round(folder, args), None
        one.meta = {}
        try:
            one.run()
        except Incomplete as error:
            broke = str(error)
        except (RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
            broke = f"{type(error).__name__}: {error}"
        finally:
            one.end()
        if broke:
            (folder / "broke_off.txt").write_text(broke + "\n")
    sums(folder)
    return check(folder)


# ---- What the output shows.

def parsed(name, said):
    """The machine's lines, each as its words. A fault if one of them is not whole, or not the next one."""
    found, faults = [], []
    for at, line in enumerate(said.splitlines(), 1):
        words = line.split(" ")
        if len(words) != 4 or words[3] != f"{zlib.crc32(' '.join(words[:3]).encode()):08x}":
            faults.append(("disk_damaged", f"{name}, line {at} is not as it was written: {line[:80]!r}"))
            break
        if int(words[0]) != at:
            faults.append(("written_by_both", f"{name}, line {at} has the number {words[0]}"))
            break
        found.append(words)
    changes = [b[1] for a, b in zip(found, found[1:]) if a[1] != b[1]]
    if len(set(changes)) != len(changes) or found and found[0][1] in changes:
        faults.append(("written_by_both", f"{name}: after another start of the machine an earlier one wrote again"))
    return found, faults


def is_there(answer, lines):
    """Whether the line that the machine confirmed with this answer is among `lines`, and is that very one."""
    number = answer["line"]
    return not number or number <= len(lines) and (lines[number - 1][1], lines[number - 1][3]) == (answer["boot"], answer["mark"])


def judge(files):
    """The faults, each with a name and what shows it, and what else is worth a line. Raises Incomplete."""
    faults, notes = [], []

    def fault(name, why):
        faults.append((name, why))

    meta, back, end, told = files["meta"], files["back"], files["end"], files["said"]
    machine, source, target = meta["machine"], meta["source"]["worker"], meta["target"]["worker"]
    # Did it come to what the round is made for?
    if not files["tries"] or not files["tries"][-1]["unheard"]:
        raise Incomplete("the control nodes had heard that the machine runs on the target")
    if back["code"] != 0:
        raise Incomplete("virtax did not give the machine back to the first server")
    plain, alive = meta.get("plain"), meta.get("alive")
    if alive and told["boot"] != meta["target"]["boot"]:
        raise Incomplete("the target's Linux did not stay the one that it was")
    if not alive and (not files["crash"].get("panic") or told["boot"] == meta["target"]["boot"]):
        raise Incomplete("the target's Linux did not crash")
    if before := back.get("without_now"):
        if meta.get("late"):
            if before["code"] != 0:
                fault("refused", f"the cluster called the target dead, and vx wanted --now all the same: {before['answer'][-300:]}")
        elif before["code"] == 0:
            fault("not_refused", "vx knows --now, and gave the machine away without it right after the last word of its server")
    crashed, moved = int(files["crash"]["asked_ns"]), files["tries"][-1]["began"]
    # A look that could not tell whose a monitor is did not see whether the machine was there.
    seen, first = ([one for one in files[name] if not one.get("unsure")] for name in ("to", "from"))
    reads = files["reads"]
    # It ran there also when its monitor ended it because its disk was given away.
    ran = re.compile(rf"machine {re.escape(machine)} (goes on|runs, and waits|does NOT go on: it ran again)")
    came = [line for line in told["steps"] if ran.search(line)]
    if not came and not plain and not alive:
        raise Incomplete(f"the machine did not come back on the target, so there were never two of it: {told['steps'][-1:]}")
    works = [one for one in seen if one["worker"] is not None]
    if not works or any(one["boot"] != told["boot"] for one in seen):
        raise Incomplete("it was not one Linux on the target whose worker ran")
    if not first:
        raise Incomplete("the first server was not watched")
    began, last = works[0]["ns"], min(seen[-1]["ns"], first[-1]["ns"])  # Until then both were watched.

    def pause(looks):
        return max((b["ns"] - a["ns"] for a, b in zip(looks, looks[1:])), default=0)

    if last - began < (WATCHED - 10) * 1e9 or pause(seen) > UNWATCHED:
        raise Incomplete("the two servers were not watched long enough, or the target not all the time")
    if first[0]["ns"] > crashed or pause(first) > UNWATCHED:
        raise Incomplete("the first server was not watched from before the crash on, all the time")
    if any(one["boot"] != meta["source"]["boot"] for one in first):
        raise Incomplete("it was not one Linux on the first server")
    if not moved < crashed <= back["asked"] <= back["answered"] < began or not last <= reads["running"] <= (reads["started"] or reads["running"]):
        raise Incomplete("it did not happen in the order that this round is made for")
    if not files["kernel"].strip():
        raise Incomplete("what the machine's Linux said was not read")
    if meta.get("cut"):
        cut, again = files["crash"]["cable_out_ns"], files["crash"]["cable_in_ns"]
        if not crashed < cut <= back["asked"] or not back["answered"] + BOTH * 1e9 < again < began:
            raise Incomplete("the target's cable was not out from the crash until the machine had answered on the first server")
    if came:
        notes.append(f"the target: {came[-1].strip()}")
    began_at = min(one["ns"] - one["up"] * 1e9 for one in seen)  # The target's own clock, set beside this computer's.

    # Both workers run all the time, the target's from its return on: one that falls and is started again hides what it does.
    for server, looks in ((target, [one for one in seen if one["ns"] >= began]), (source, first)):
        since = {one["worker"] for one in looks}
        if len(since) != 1 or None in since:
            fault("worker_fell", f"{server} was not seen running all the time as the one that it was: since {sorted(map(str, since))}")

    # The target: the machine ends, for the reason that it is another server's now, and stays ended.
    late = [one for one in seen if one["ns"] > began + ENDS_WITHIN * 1e9]
    here = [one for one in late if one["monitors"]]
    if here:
        used = [sum(m["used"] for m in one["monitors"]) for one in here]
        name = "two_run" if used[-1] > used[0] else "monitor_left"
        fault(name, f"{ENDS_WITHIN} s after its worker {'had its network' if alive else 'ran'} again the target still has the machine, seen {len(here)} times of "
                    f"{len(late)}, and its processors used {used[-1] - used[0]:.2f} s in that time")
    own = [m for one in seen for m in one["monitors"] if one["worker"] is not None
           and m["began"] > ((crashed - began_at) / 1e9 if alive else one["worker"])]
    if own:
        fault("started_on_target", f"the target's worker started the machine itself: process {own[0]['pid']}")
    # What a server that did not crash wrote before this round's loss of its network is no word on it.
    since = began_at + int(re.search(r"(\d+) ms ", came[-1])[1]) * 1e6 if came else crashed
    journal = [line for line in told["journal"] if not alive or (at := re.match(r"\[ *([\d.]+)\]", line))
               and began_at + float(at[1]) * 1e9 > since]
    had = [one["ns"] for one in seen if one["monitors"]]
    ends = [float(found[1]) for line in journal if any(sentence in line for sentence in (*ENDED, MONITOR_ENDED))
            and (found := re.match(r"\[ *([\d.]+)\]", line))]
    until = began_at + ends[0] * 1e9 if ends else None
    # That no look has a monitor of the machine does not say that it had ended. The journal has to say it, and of a time before the first look,
    # which took a moment itself.
    unseen, unknown = "no look at the target shows a monitor of the machine", []
    if (came or alive and not here) and not any(sentence in line for line in journal for sentence in ENDED):
        if had:
            fault("no_reason_told", "the target's worker does not write why the machine ended")
        else:
            unknown.append(f"{unseen}, and its worker does not write that it ended it")
    if not had and ends and until > seen[0]["ns"] + 1e9:
        unknown.append(f"{unseen}, and by its journal it had one until {(until - seen[0]['ns']) / 1e9:.1f} s after the first look")
    # From then on only the machine on the first server can have answered.
    gone = next((one["ns"] for one in seen if not had or one["ns"] > had[-1]), last) + 1e9
    what = "the loss of its network" if alive else "the crash"
    notes.append(f"the machine was last seen on the target {(had[-1] - crashed) / 1e9:.1f} s after {what}" if had else
                 "the target did not bring it back" if not came and not alive else
                 unseen if unknown else "the machine had ended on the target before it could be looked at")
    if kept := [line for line in journal if KEPT in line]:
        notes.append(f"the target's worker leaves it running: {kept[0].strip()[:300]}")

    # For how long there were two, by the time from which the target's machine went on.
    if had and not ends and (alive or came):
        notes.append(f"virtax gave it to the first server between {(back['asked'] - crashed) / 1e9:.1f} and "
                     f"{(back['answered'] - crashed) / 1e9:.1f} s. So there were two for at least "
                     f"{(had[-1] - back['answered']) / 1e9:.1f} s, until the target was looked at last")
    if ends:
        notes.append(f"on the target the machine went on {(since - crashed) / 1e9:.1f} s after the order to crash and was ended at "
                     f"{(until - crashed) / 1e9:.1f} s, by the times that server wrote. virtax gave it back to the first one between "
                     f"{(back['asked'] - crashed) / 1e9:.1f} and {(back['answered'] - crashed) / 1e9:.1f} s. So there were two for at most "
                     f"{max(0, until - max(since, back['asked'])) / 1e9:.1f} s")
        if meta.get("cut"):
            notes.append(f"the target had no network from {(cut - crashed) / 1e9:.1f} to {(again - crashed) / 1e9:.1f} s: with it again, its "
                         f"machine was there for {max(0, until - again) / 1e9:.1f} s")

    # The first server: it runs there, once, and that is what virtax says.
    tail = [one for one in first if one["ns"] > first[-1]["ns"] - 10e9]
    if {len(one["monitors"]) for one in tail} != {1} or tail[-1]["monitors"][0]["used"] <= tail[0]["monitors"][0]["used"]:
        fault("not_running_once", f"the first server has {[len(one['monitors']) for one in tail]} monitors of it at the end, or it stands still")
    got = end["machine"]
    if got.get("on") != source or got["phase"] != "running":
        fault("wrong_owner", f"virtax has it on {got.get('on')} ({target} is the target) and {got['phase']}")

    # Who answered from outside.
    answers = [one for one in files["caller"] if "answer" in one]
    times = [last - 20e9, *(one["ns"] for one in answers if last - 20e9 < one["ns"] < last), last]
    at_last = [one["answer"] for one in answers if last - 20e9 < one["ns"] < last]
    who = {(one["boot"], one["run"]) for one in at_last}
    counts = [one["count"] for one in at_last]
    longest = max(b - a for a, b in zip(times, times[1:])) / 1e9
    if len(at_last) < 20 or longest > 5:
        fault("silent", f"{len(at_last)} answers in the last 20 s before the end of the watch, the longest pause {longest:.1f} s")
    elif len(who) != 1 or any(b <= a for a, b in zip(counts, counts[1:])):
        fault("two_answer", f"in the last 20 s {len(who)} different starts of it answered, or one counted backwards")
    old = [one["answer"] for one in answers if one["ns"] < moved][-1]
    theirs = old["boot"], old["run"]
    if theirs in who:
        notes.append("the first server went on with the machine as it was when it moved, so which of the two gave an answer "
                     "cannot be told")
    else:
        late = sum(one["ns"] > back["answered"] and (one["answer"]["boot"], one["answer"]["run"]) == theirs for one in answers)
        notes.append("the first server went on with a start of it from its disk")
        notes.append(f"answers that came from the target's machine after it was given away: {late}")

    # Its disk: each line whole and in its place, and the same from the disk alone. Nothing is lost that was confirmed before the
    # move, or by the machine that goes on: its answers name the newest line and that line's sum.
    running, wrong = parsed("lines-running.txt", files["lines-running"])
    started, more = parsed("lines-started.txt", files["lines-started"])
    faults += wrong + more
    no_start = reads["started"] is None
    if no_start:
        why = [line.strip() for line in files["no-start"]["journal"] if "ERROR" in line and "disk" in line]
        fault("not_from_its_disk", f"stopped and started again on the first server it did not answer within {STARTS_WITHIN} s, "
                                   f"and virtax has it {files['no-start']['machine']['phase']}. The last that the worker there says "
                                   f"of its disk: {why[-1][-330:] if why else 'nothing'}")
    for name, there, bad in (("running", running, wrong), ("started", started, more)):
        if name == "started" and no_start:
            continue
        due = [one["answer"] for one in answers if one["ns"] < moved or gone < one["ns"] < reads[name]]
        lost = [one for one in due if not is_there(one, there)]
        if lost and not bad:
            fault("confirmed_lost", f"lines-{name}.txt has {len(there)} lines, and line {lost[0]['line']} is not there as the machine "
                                    f"had confirmed it, nor are {len(lost) - 1} later answers' lines")
    if not wrong and not more and not no_start and (started[:len(running)] != running or len(started) <= len(running)):
        fault("disk_damaged", f"after a start from the disk alone {len(started)} lines are there, and not the {len(running)} and new ones")
    errors = re.findall(r".*(?:EXT4-fs error|I/O error|corrupt).*", files["kernel"])
    if errors:
        fault("disk_damaged", f"the machine's Linux says: {errors[0].strip()[:160]}")
    sums = {(one["answer"]["line"], one["answer"]["mark"]) for one in answers}
    read = running if no_start else started
    heard = sum((int(words[0]), words[3]) in sums for words in read)
    notes.append(f"the sums of {heard} of the {len(read)} lines were heard outside as well")
    between = {one["answer"]["line"]: one["answer"] for one in answers if moved < one["ns"] < crashed}
    kept = sum(is_there(one, running) for number, one in between.items() if number > old["line"])
    if new := sum(number > old["line"] for number in between):
        notes.append(f"of {new} lines confirmed between the order to move and {what} {kept} are on the disk; which of them "
                     "virtax keeps is its own rule for `--silent`")
    # What the target's machine wrote after the crash: the lines on that server's own drive that come after the last one heard
    # of before it, and two more that it can have written until the panic. They must not be on the machine's disk. That a line
    # which was heard outside is among them shows that they can be found there.
    own, there = [line.split(" ") for line in told["own"]], {tuple(words) for words in running + started}
    own = [words for words in own if words[1] == old["boot"] and words[3] == f"{zlib.crc32(' '.join(words[:3]).encode()):08x}"]
    before = [one["answer"]["line"] for one in answers if moved < one["ns"] < back["asked"]]
    if before and any((int(words[0]), words[3]) in sums for words in own):
        alone = [words for words in own if int(words[0]) > max(before) + 2]
        if mixed := [words for words in alone if tuple(words) in there]:
            fault("written_by_both", f"{len(mixed)} lines that the target's machine wrote after {what} are on the disk")
        notes.append(f"{len(alone)} lines that the target's machine wrote after {what} were found on that server's own drive, and "
                     f"{len(mixed)} of them are on the machine's disk")
    else:
        notes.append(f"which lines the target's machine wrote after {what} could not be read from that server's drive")
    if unknown and not faults:
        raise Incomplete("; ".join(unknown))
    return faults, notes + unknown


def look(folder):
    """What the files of a round say: 0, 1, 2 or 3 as at the top, the names of its faults, and all of it in words."""
    folder = Path(folder)
    try:
        for line in (folder / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split("  ")
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
                raise Incomplete(f"{name} was changed")
        for_others(folder)
        if (folder / "faults.txt").read_text().strip():
            return 3, [], f"INVALID {folder.name}: a server died of the computer under it"
        if (folder / "broke_off.txt").exists():
            raise Incomplete((folder / "broke_off.txt").read_text().strip())
        files = {}
        for name in FILES:
            said, (stem, kind) = (folder / name).read_text(), name.rsplit(".", 1)
            files[stem] = said if kind == "txt" else json.loads(said) if kind == "json" else [json.loads(x) for x in said.splitlines()]
        if files["reads"]["started"] is None:
            files["no-start"] = json.loads((folder / "no-start.json").read_text())
        faults, notes = judge(files)
    except (Incomplete, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        return 2, [], f"INCOMPLETE {folder.name}: {error if isinstance(error, Incomplete) else f'{type(error).__name__}: {error}'}"
    names = sorted({name for name, _ in faults})
    lines = [f"{'FAIL' if faults else 'PASS'} {folder.name}{': ' + ' '.join(names) if faults else ''}"]
    for line in [*(f"{name}: {why}" for name, why in faults), *notes, f"load of the computer: {files['meta']['load_before'][0]:.0f} "
                 f"before, {files['meta']['load_after'][0]:.0f} after"]:
        lines.append("  " + line)
    return 1 if faults else 0, names, "\n".join(lines)


def check(folder):
    code, _, words = look(folder)
    print(words)
    return code


def virtual():
    return os.environ.get("AYW_RIG", "qemu") == "qemu"


def caller(said):
    """The one address from which this computer reaches the machine's port."""
    address = ipaddress.ip_address(said)
    if address.is_unspecified:
        raise ValueError(said)
    return address


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = p.add_subparsers(dest="what", required=True)
    r = does.add_parser("run")
    r.add_argument("folder", type=Path)
    r.add_argument("--from", dest="source", required=True)
    r.add_argument("--to", required=True)
    r.add_argument("--desk", default="63")
    r.add_argument("--caller", type=caller)
    r.add_argument("--either", action="store_true")
    r.add_argument("--cut", action="store_true")
    r.add_argument("--plain", action="store_true")
    r.add_argument("--alive", action="store_true")
    r.add_argument("--late", action="store_true")
    c = does.add_parser("check")
    c.add_argument("folders", nargs="+", type=Path)
    inside = does.add_parser("part")
    inside.add_argument("name", choices=PARTS)
    inside.add_argument("rest", nargs="*")
    args = p.parse_args()
    if args.what == "run" and args.late and not (args.cut or args.alive):
        p.error("--late needs --cut or --alive: a server that crashed and has its network is heard of again too soon")
    if args.what == "run" and (args.cut or args.alive) and not args.to.isdigit():
        p.error("--cut and --alive take the cable out of a server of server.sh, and only of one")
    if args.what == "run" and not args.caller and not (virtual() and all(s.isdigit() for s in (args.source, args.to, args.desk))):
        p.error("--caller is missing: these are not all virtual servers of server.sh, and the machine's port would be open to all")
    if args.what == "part":
        if (found := PARTS[args.name](*args.rest)) is not None:
            print(json.dumps(found))
        return 0
    if args.what == "check":
        return max(check(folder) for folder in args.folders)
    os.umask(0o077)
    return run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
