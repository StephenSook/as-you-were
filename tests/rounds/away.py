#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A server crashes, its machine goes on in the second Linux, and then it is moved to another server and home again.

After a comeback nothing waits behind the second Linux, and the restart that makes the server ready for the next crash would
end the machine. This round is the way around that, with virtax's own live move: the machine leaves the crashed server, that
one is restarted while the machine runs on the other one, and then it comes home. One connection from outside is held through
all of it and never opened a second time.

With `--plain` it is virtax as its makers publish it, without a crash: the same two moves and the same restart between them.
That shows which part of what a caller notices is virtax's own.

  away.py run <folder> --from <server> --to <server> --seed <n> --settle <s> [--plain] [--desk <server>]
        One round, with its raw output in the new folder. A server is a number of tests/qemu/server.sh. `--from` is the one
        that crashes and is restarted. `--settle` is the time between the comeback and the order to move, 0: at once. With
        --plain it is the time from the moment at which a crash would have come. The seed gives how old the machine is then,
        and how long it is on the other server before the first one is restarted. `--desk` is where vx is, as in elsewhere.py.
  away.py check <folder>...
        What the raw output shows, counted again from the files.

It says PASS when the machine went on all the way: the one connection from outside answered to the end, it was one start of
the machine and one run of its program, no page of its memory was wrong, each line that it had confirmed is on its disk, it was
on one server at a time, and the server that crashed is ready for the next crash. It says FAIL with the name of each fault.

Two faults were added on 27 December 2026, after the rounds that count: `times_go_back` on the one connection, and
`look_out_of_time` when a look at the machine does not lie between its two steps. A server that was told to crash still
answers for some ms, and in copies of the counted rounds the judge took an answer and a look that were put there.
Once the order to crash was given (with --plain the order to move) a round counts, whatever ends it. INCOMPLETE is a round
that ended before, or whose caller had no answer in the second before the crash was ordered. Exit code: 0, 1 or 2, and 3 when a
server died of the computer under it. It is 4 when a file may hold a key of a server (key_search.py): then nobody else may see
the folder.

The machine opens a connection to the outside itself as well. That one still leaves by the server on which it was opened, so it
can end when that server is restarted, with virtax alone as well. It is written down whether it did. Ending earlier is a fault.

Only for the virtual servers of server.sh: the machine's port is open to everybody who can reach them."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import secrets
import socket
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import elsewhere  # noqa: E402
from elsewhere import SERVER, Incomplete, is_there, now, on, parsed, part, reach, tree  # noqa: E402

# Where the outside listens for the connection that the machine opens.
FAR = 7700
# In seconds: how old the machine is when its server crashes, and how long it is on the other server before the restart.
AGE, REST = (20, 40), (10, 20)
# What the machine looks at in its memory (away_guest.py): pieces that never change, and pages that change all the time.
STILL, BUSY = 256, 16384
YES = "protected against a crash of this server's Linux: yes"
FILES = ("meta.json", "steps.jsonl", "old.jsonl", "new.jsonl", "far.jsonl")
LATER = ("moves.jsonl", "stages.jsonl", "reads.json", "started.json", "blob.json", "lines-running.txt", "lines-started.txt")


class Old(threading.Thread):
    """One connection for the whole life of the machine. It asks again 20 ms after each answer and never opens another one."""

    def __init__(self, host, port, path):
        super().__init__(daemon=True)
        self.at, self.path, self.over = (host, int(port)), path, threading.Event()
        self.last = self.at_ns = self.ended = None

    def run(self):
        q = 0
        with elsewhere.Lines(self.path) as out:
            try:
                with socket.create_connection(self.at, 5) as s, s.makefile("rw") as f:
                    s.settimeout(400)
                    out.write(json.dumps(dict(ns=now(), local=s.getsockname()[1])) + "\n")
                    while not self.over.is_set():
                        q += 1
                        asked = now()
                        f.write(json.dumps(dict(q=q)) + "\n")
                        f.flush()
                        answer = f.readline()
                        if not answer:
                            raise ConnectionError("closed by the other side")
                        said = json.loads(answer)
                        if said["q"] != q:
                            raise ConnectionError(f"the answer to {said['q']} came to {q}")
                        self.at_ns, self.last = now(), said
                        out.write(json.dumps(dict(ns=self.at_ns, asked=asked, answer=said)) + "\n")
                        time.sleep(0.02)
            except (OSError, ValueError) as error:
                self.ended = f"{type(error).__name__}: {error}"
                out.write(json.dumps(dict(ns=now(), error=self.ended)) + "\n")


class New(threading.Thread):
    """Opens a connection of its own for each question, about three times a second, and gives each one two seconds."""

    def __init__(self, host, port, path):
        super().__init__(daemon=True)
        self.at, self.path, self.over = (host, int(port)), path, threading.Event()

    def run(self):
        with elsewhere.Lines(self.path) as out:
            while not self.over.is_set():
                asked = now()
                try:
                    with socket.create_connection(self.at, 2) as s, s.makefile("rw") as f:
                        s.settimeout(2)
                        f.write('{"q": 1}\n')
                        f.flush()
                        said = dict(answer=json.loads(f.readline()))
                except (OSError, ValueError) as error:
                    said = dict(error=f"{type(error).__name__}: {error}")
                out.write(json.dumps(dict(ns=now(), asked=asked, **said)) + "\n")
                time.sleep(0.3)


class Far(threading.Thread):
    """The outside, for the connection that the machine opens itself: it sends each number back and writes it down."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path, self.door, self.lock = path, socket.create_server(("0.0.0.0", FAR)), threading.Lock()

    def run(self):
        with elsewhere.Lines(self.path) as self.out:
            while True:
                try:
                    accepted = self.door.accept()
                except OSError:
                    return
                threading.Thread(target=self.one, args=accepted, daemon=True).start()

    def write(self, address, **more):
        with self.lock:
            self.out.write(json.dumps(dict(ns=now(), of=address[1], **more)) + "\n")

    def one(self, connection, address):
        how = "closed"
        with connection, connection.makefile("rw") as f:
            try:
                for line in f:
                    self.write(address, line=line.split())
                    f.write(line.split()[0] + "\n")
                    f.flush()
            except OSError as error:
                how = f"{type(error).__name__}: {error}"
            self.write(address, ended=how)


# Runs in the crashed server: how much memory is left there, and how large virtax's programs are, once a second, in MiB.
MEMORY = """
import json, pathlib, time
wanted = {"MemTotal", "MemFree", "MemAvailable", "Slab"}
boot = open("/proc/sys/kernel/random/boot_id").read().strip()
while True:
    said = {}
    for line in open("/proc/meminfo"):
        name, rest = line.split(":", 1)
        if name in wanted:
            said[name] = int(rest.split()[0]) >> 10
    for p in pathlib.Path("/proc").glob("[0-9]*/status"):
        try:
            lines = dict(l.split(":", 1) for l in p.read_text().splitlines() if ":" in l)
        except (OSError, ValueError):
            continue
        name = lines["Name"].strip()
        if name.startswith("virtax"):
            said[name] = said.get(name, 0) + (int(lines.get("RssAnon", "0").split()[0]) >> 10)
    print(json.dumps(dict(boot=boot, **said)), flush=True)
    time.sleep(1)
"""


class Memory(threading.Thread):
    """Asks a server for its memory once a second, on a login that stays. When that ends, with its server, it logs in again."""

    def __init__(self, server, path):
        super().__init__(daemon=True)
        self.server, self.path, self.over, self.child = server, path, threading.Event(), None

    def run(self):
        with elsewhere.Lines(self.path) as out:
            while not self.over.is_set():
                self.child = subprocess.Popen(reach(self.server, "python3 -I -"), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                              stderr=subprocess.DEVNULL, text=True)
                try:
                    self.child.stdin.write(MEMORY)
                    self.child.stdin.close()
                    for line in self.child.stdout:
                        out.write(json.dumps(dict(ns=now(), **json.loads(line))) + "\n")
                except (OSError, ValueError):
                    pass  # The server went away, in the middle of a line maybe.
                self.child.kill()
                self.child.wait()
                time.sleep(1)

    def close(self):
        self.over.set()
        if self.child:
            self.child.kill()


# What a server says of itself, a line each: its Linux, whether that is a second one, its memory, what lies in the kept folders,
# and all of `raise status` with its code. Its monitors are asked for apart: virtax has some there that wait for a machine.
ASKS = ("cat /proc/sys/kernel/random/boot_id; grep -c raise.boot= /proc/cmdline; free -m | sed -n 2p; "
        "ls /keep/machines /keep/raise 2>&1 | xargs; [ ! -x /usr/lib/raise/raise ] || /usr/lib/raise/raise status 2>&1; echo $?")


class Round(elsewhere.Round):
    def __init__(self, folder, args):
        self.folder, self.source, self.target, self.desk = folder, args.source, args.to, args.desk
        self.plain, self.settle, self.seed = args.plain, args.settle, args.seed
        dice = random.Random(args.seed)
        self.age, self.rest = (round(dice.uniform(*span), 1) for span in (AGE, REST))
        self.machine = self.old = self.new = self.far = self.memory = None
        self.made, self.callers = [], []

    def until(self, what, true, seconds):
        """As in elsewhere.py, but a cluster that has no leader for a moment is asked again."""
        end, last = time.monotonic() + seconds, None
        while True:
            try:
                if found := true():
                    return found
            except (RuntimeError, ValueError, KeyError, StopIteration, OSError, subprocess.TimeoutExpired) as error:
                last = f"{type(error).__name__}: {error}"
            if time.monotonic() > end:
                raise Incomplete(f"{what}: not within {seconds} s ({last})")
            time.sleep(0.3)

    def note(self, what, **more):
        row = dict(ns=now(), utc=time.strftime("%T", time.gmtime()), what=what, **more)
        self.save("steps.jsonl", row)
        print(row["utc"], what, json.dumps(more)[:300], flush=True)

    def make(self, worker):
        here = on(self.source, 'echo "$SSH_CONNECTION"').split()[0]  # Our address, as the servers see it.
        self.far = Far(self.folder / "far.jsonl")
        self.far.start()
        source = on(self.desk, "cat python.disk").strip()
        name = f"away-{secrets.token_hex(4)}"
        disk = self.vx("disk", "copy", source, "--name", name)["id"]
        self.made.append(("disk", "remove", disk))
        self.until("the machine's disk is ready", lambda: self.vx("disk", "get", disk)["ready"], 120)
        net = self.vx("network", "create", "--name", name)["id"]
        self.made.append(("network", "remove", net))
        self.machine = self.vx("machine", "create", disk, "--name", name, "--cpus", "2", "--memory", "1G", "--net", f"eth0={net}",
                               "--on", worker, "--", "python", "-I", "-c", (HERE / "away_guest.py").read_text(), here, str(FAR))["id"]
        self.made.append(("machine", "remove", self.machine))
        port = self.vx("port", "allocate", "ports", "tcp", "--to", f"{self.machine}:eth0:8080")
        self.made.append(("port", "release", port["id"]))
        self.port = (port["address"], port["port"])
        self.until("the machine runs", lambda: self.on_worker(worker), 120)
        self.until("the machine answers", self.ask, 90)
        self.old, self.new = Old(*self.port, self.folder / "old.jsonl"), New(*self.port, self.folder / "new.jsonl")
        self.old.start()
        self.new.start()
        self.until("the machine answers and writes", lambda: (self.old.last or {}).get("line", 0) >= 10, 60)

    def ask(self):
        """The machine looks at all that it holds in its memory, and answers on a connection of its own."""
        with socket.create_connection(self.port, 3) as s, s.makefile("rw") as f:
            s.settimeout(60)
            f.write(json.dumps(dict(q=0, look=True)) + "\n")
            f.flush()
            return json.loads(f.readline())

    def stage(self, name):
        """Everything about the machine at one moment: its memory, what the cluster says, who runs it, what raise says."""
        found = dict(ns=now(), stage=name)
        for key, asked in (("look", self.ask), ("get", self.get), ("text", lambda: on(self.desk, f"vx machine get {self.machine}", 30)),
                           ("nodes", lambda: self.vx("node", "list")), ("a", lambda: self.server(self.source)), ("b", lambda: self.server(self.target))):
            try:
                found[key] = asked()
            except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as error:
                found[key] = dict(error=f"{type(error).__name__}: {error}")
        self.save("stages.jsonl", found)

    def server(self, n):
        said = on(n, ASKS).splitlines()
        return dict(boot=said[0], second=int(said[1]), monitors=part(n, "monitors", self.machine), memory=said[2], kept=said[3],
                    status=said[4:-1], code=int(said[-1]))

    def answered(self, after, seconds):
        """When the old connection had its next answer after this time."""
        return self.until("the old connection has an answer", lambda: self.old.ended or (self.old.at_ns or 0) > after and self.old.at_ns, seconds)

    def move(self, to, name):
        """virtax's own live move. A refusal is kept, and asked again for a minute: the worker may not follow the cluster yet."""
        begun = now()
        while True:
            asked = now()
            code, answer = self.vx("machine", "move", self.machine, "--to", to, seconds=170, fails=True)
            self.save("moves.jsonl", dict(name=name, to=to, asked=asked, answered=now(), code=code, answer=answer))
            if code == 0:
                break
            if asked - begun > 60e9:
                raise Incomplete(f"virtax refused to move the machine {name}: {answer[-300:]}")
            time.sleep(1)
        self.until(f"the machine is moved {name}", lambda: self.on_worker(to), 120)
        self.note(f"moved {name}", asked=asked, there=now())

    def journals(self, when):
        """What both servers wrote since their Linux began."""
        for name, n in (("a", self.source), ("b", self.target)):
            try:
                said = on(n, "journalctl -b -o short-monotonic --no-hostname --no-pager -u 'virtax-*' -u 'raise*'; cat /run/raise/steps.txt 2> /dev/null; dmesg | tail -300", 90)
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                said = str(error)
            (self.folder / f"journal-{name}-{when}.txt").write_text(said)

    def linux(self):
        return on(self.source, "cat /proc/sys/kernel/random/boot_id", 10).strip()

    def another_linux(self, before, worker):
        self.until("another Linux on the first server", lambda: self.linux() != before, 400)
        self.until("the first server's worker runs again", lambda: self.health(worker) == "alive", 240)

    def run(self):
        a, b = part(self.source, "facts"), part(self.target, "facts")
        self.meta = dict(utc=time.strftime("%FT%TZ", time.gmtime()), a=a, b=b, plain=self.plain, seed=self.seed, settle=self.settle,
                         age=self.age, rest=self.rest, tree=tree(), leader=self.vx("node", "list")["leader"], load_before=os.getloadavg())
        if {a["second"], b["second"]} != ({"0"} if self.plain else {"1"}):
            raise Incomplete("both servers need a second Linux of ours that waits, and with --plain neither may have one")
        self.make(a["worker"])
        self.memory = Memory(self.source, self.folder / "memory-a.jsonl")
        self.memory.start()
        time.sleep(self.age)
        self.stage("before")
        self.meta.update(machine=self.machine, begun=now())
        try:
            self.trip(a, b)
        except (Incomplete, RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            # From here on the round counts, whatever ended it.
            self.save("stopped.txt", f"{error}" if isinstance(error, Incomplete) else f"{type(error).__name__}: {error}")

    def trip(self, a, b):
        if self.plain:
            time.sleep(self.settle)
        else:
            said = subprocess.run(["bash", str(SERVER), "crash", self.source], capture_output=True, text=True, timeout=60)
            self.save("crash.json", dict(line.split("=", 1) for line in said.stdout.splitlines() if "=" in line))
            if said.returncode:
                raise Incomplete(f"the first server did not crash: {said.stderr.strip()[-300:]}")
            self.note("crashed")
            self.answered(now(), 180)
            self.another_linux(a["boot"], a["worker"])
            if self.settle:
                self.until("the cluster has the machine on the first server", lambda: self.on_worker(a["worker"]), 120)
                time.sleep(self.settle)
                self.stage("back")
        self.move(b["worker"], "away")
        self.answered(now(), 60)
        time.sleep(self.rest)
        self.stage("away")
        self.journals("away")
        before, asked = self.linux(), now()
        subprocess.run(reach(self.source, "systemctl reboot"), capture_output=True, timeout=60)
        self.note("restart", asked=asked)
        self.another_linux(before, a["worker"])
        if not self.plain:
            on(self.source, "for _ in $(seq 240); do /root/raise/programs/raise loaded > /dev/null && exit 0; sleep 1; done; exit 1", 300)
        self.note("ready")
        time.sleep(15)
        self.stage("restarted")
        self.journals("restarted")
        self.move(a["worker"], "home")
        self.answered(now(), 60)
        time.sleep(5)
        self.stage("home")
        self.journals("home")
        reads = dict(running=self.lines("lines-running.txt"))
        # Once more from its disk alone, without what the machine's Linux still has in its memory.
        self.old.over.set()
        self.new.over.set()
        self.vx("machine", "stop", self.machine)
        self.until("the machine is stopped", lambda: self.get()["phase"] == "stopped", 90)
        self.vx("machine", "start", self.machine)
        self.save("started.json", self.until("the machine answers after a start from its disk", self.ask, 180))
        self.save("reads.json", dict(reads, started=self.lines("lines-started.txt")))
        self.save("blob.json", {name: on(self.desk, f"vx machine exec {self.machine} --no-terminal -- {words}", 60).split()[0]
                                for name, words in (("has", "sha256sum /blob"), ("want", "cat /blob.sum"))})

    def end(self):
        """Nothing of a round that came to its end is left in the servers. One that stopped leaves them as they are."""
        if self.memory:
            self.memory.close()
        if self.far:
            self.far.door.close()
        for one in (self.old, self.new):
            if one and one.ident:
                one.over.set()
                one.join(5)
        if (self.folder / "stopped.txt").exists():
            self.stage("stopped")
            self.journals("stopped")
        else:
            for words in reversed(self.made):
                try:
                    self.undo(*words)
                except (RuntimeError, Incomplete, ValueError, subprocess.SubprocessError) as error:
                    with (self.folder / "left.txt").open("a") as file:
                        file.write(f"{error}\n")
        self.save("faults.txt", "\n".join(filter(None, (self.faults(server) for server in (self.source, self.target)))))
        self.save("meta.json", dict(self.meta, load_after=os.getloadavg()))


def run(folder, args):
    folder.mkdir()
    with elsewhere.searched_after(folder, args):
        one, broke = Round(folder, args), None
        one.meta = {}
        try:
            one.run()
        except (Incomplete, RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            broke = f"{type(error).__name__}: {error}"
        finally:
            one.end()
        if broke:
            (folder / "broke_off.txt").write_text(broke + "\n")
    elsewhere.sums(folder)
    return check(folder)


# ---- What the output shows.

def longest(at, begin, end):
    """The longest time between two answers that touches this span, in ms. Without an answer after it there is no such time."""
    gaps = [b - a for a, b in zip(at, at[1:]) if b >= begin and a <= end]
    return round(max(gaps) / 1e6, 1) if gaps and at[-1] >= end else None


def judge(files):
    """The faults, each with a name and what shows it, what else is worth a line, and the times. Raises Incomplete."""
    faults, notes, times = [], [], {}

    def fault(name, why):
        faults.append((name, why))

    meta, stopped = files["meta"], files.get("stopped")
    plain, machine, begun = meta["plain"], meta["machine"], meta["begun"]
    old = [row for row in files["old"] if "answer" in row]
    at = [row["ns"] for row in old]
    steps = {row["what"]: row for row in files["steps"]}
    if not old or at[0] > begun:
        raise Incomplete("the machine did not answer before")
    if not plain:
        crash = files.get("crash") or {}
        if not crash.get("panic"):
            raise Incomplete("the first server did not crash")
        begun = int(crash["asked_ns"])
        # It asks fifty times a second. A crash of a machine that did not answer already would show nothing of the comeback.
        if not any(begun - 1e9 < ns <= begun for ns in at):
            raise Incomplete("the caller had no answer in the second before the order to crash")

    # The one connection from outside, and who answered on it.
    if any(b < a for a, b in zip(at, at[1:])):
        fault("times_go_back", "an answer on the connection came before the one that it follows")
    if ended := [row["error"] for row in files["old"] if "error" in row]:
        fault("connection_ended", f"{(files['old'][-1]['ns'] - begun) / 1e9:.1f} s after the start of it all: {ended[0]}")
    if len([row for row in files["old"] if "local" in row]) != 1:
        fault("connection_ended", "it was not one connection")
    looks = [(row["stage"], row["look"]) for row in files.get("stages", []) if row["stage"] != "stopped"]
    answers = [row["answer"] for row in files["old"] + files["new"] if "answer" in row] + [said for _, said in looks if "count" in said]
    starts = {(one["boot"], one["run"]) for one in answers}
    if len(starts) != 1:
        fault("started_anew", f"{len({one['boot'] for one in answers})} starts of the machine answered, and {len(starts)} of its program")
    said = [row["answer"] for row in old]
    if any(b["count"] <= a["count"] or b["up"] <= a["up"] or b["line"] < a["line"] for a, b in zip(said, said[1:])):
        fault("went_backwards", "a later answer on the connection has a lower counter, line or time")
    counts = [(one["boot"], one["count"]) for one in answers]
    if len(set(counts)) != len(counts):
        fault("two_answered", f"{len(counts) - len(set(counts))} numbers of answers were given twice")
    if stopped is not None:
        fault("stopped", stopped.strip())
        return faults, notes, times

    # Its memory, looked at by itself at each station.
    stages = {row["stage"]: row for row in files["stages"]}
    due = ["before", *(["back"] if meta["settle"] and not plain else []), "away", "restarted", "home"]
    if [name for name, _ in looks] != due:
        raise ValueError(f"the stations are {[name for name, _ in looks]} and not {due}")
    # Each look comes after its step, and before the next one was ordered.
    dead = begun if plain else int(crash["panic_after_ns"])
    order = dict(before=(0, begun), back=(dead, steps["moved away"]["asked"]), away=(steps["moved away"]["there"], steps["restart"]["asked"]),
                 restarted=(steps["ready"]["ns"], steps["moved home"]["asked"]), home=(steps["moved home"]["there"], float("inf")))
    for name, (after, until) in order.items():
        if name in stages and not after < stages[name]["ns"] < until:
            fault("look_out_of_time", f"{name}: the look at the machine does not lie between its two steps")
    for name, one in looks:
        look = one.get("look")
        if not look:
            fault("no_answer", f"{name}: on a connection of its own the machine did not answer: {one}")
        elif look["still_bad"] or look["busy_bad"]:
            fault("memory_wrong", f"{name}: {look['still_bad']} of {STILL} still pieces and {look['busy_bad']} of {BUSY} busy pages")
        elif (look["still"], look["busy"]) != (STILL, BUSY):
            raise ValueError(f"{name}: the machine looked at another amount of its memory")

    # Where it was, by what virtax says and by the monitors that had it.
    a, b = meta["a"]["worker"], meta["b"]["worker"]
    for name, worker, has in (("before", a, (1, 0)), ("away", b, (0, 1)), ("restarted", b, (0, 1)), ("home", a, (1, 0))):
        row = stages[name]
        if row["get"].get("on") != worker or row["get"].get("phase") != "running":
            fault("wrong_place", f"{name}: virtax has it on {row['get'].get('on')} and {row['get'].get('phase')}")
        ran = tuple(len(row[server]["monitors"]) if "monitors" in row[server] else None for server in "ab")
        if ran != has:
            fault("not_once", f"{name}: {ran[0]} and {ran[1]} monitors of it on the two servers, and not {has[0]} and {has[1]}")
        if not plain and name in ("away", "restarted") and machine in row["a"].get("kept", machine):
            fault("left_behind", f"{name}: the first server still keeps something of the machine")
    linux = [stages[name]["a"].get("boot") for name in ("before", "away", "restarted")]
    second = [stages[name]["a"].get("second") for name in ("before", "away", "restarted")]
    if (len(set(linux)), second) != ((2, [0, 0, 0]) if plain else (3, [0, 1, 0])):
        fault("wrong_linux", f"the first server ran {len(set(linux))} Linuxes, and those of a crash are {second}")
    if not plain:
        for name, server in (("away", "b"), ("restarted", "a"), ("home", "a"), ("home", "b")):
            if YES not in stages[name][server].get("status", []) or stages[name][server].get("code") != 0:
                fault("not_ready", f"{name}: raise status does not call the {'first' if server == 'a' else 'other'} server protected")
        if YES in stages["away"]["a"].get("status", []):
            fault("not_ready", "away: raise status calls the first server protected, though nothing waits behind its second Linux")

    # The connection that the machine opened itself: until the first server is restarted it goes on.
    first, restart = said[0]["boot"], steps["restart"]["asked"]
    own = [row for row in files["far"] if "line" in row and row["line"][1] == first]
    if len({row["of"] for row in own}) != 1 or [int(row["line"][0]) for row in own] != list(range(1, len(own) + 1)):
        fault("own_connection", "what the machine sent on its own connection did not come once each and in order")
    elif own[-1]["ns"] < restart - 2e9:
        fault("own_connection", f"the machine's own connection fell silent {(restart - own[-1]['ns']) / 1e9:.1f} s before the restart of the first server")
    else:
        rest = sum(row["ns"] > steps["ready"]["ns"] for row in own)
        notes.append(f"the connection that the machine opened itself {'went on after' if rest else 'ended with'} the restart of the first server"
                     + ("" if rest else f": {said[-1]['far_ended']}"))
        times["own_went_on"] = bool(rest)

    # Its disk: each line whole and in its place, and each one that was confirmed.
    reads, last = files["reads"], max(row["ns"] for row in old)
    for name in ("running", "started"):
        there, wrong = parsed(f"lines-{name}.txt", files[f"lines-{name}"])
        faults += wrong
        heard = [row["answer"] for row in files["old"] + files["new"] if "answer" in row and row["ns"] <= reads[name]]
        lost = {one["line"] for one in heard if not is_there(one, there)}
        if lost and not wrong:
            fault("confirmed_lost", f"lines-{name}.txt lacks {len(lost)} of {len({one['line'] for one in heard})} confirmed lines, the lowest is {min(lost)}")
        notes.append(f"{'as it runs' if name == 'running' else 'after a start from the disk alone'}: {len(there)} lines, and "
                     f"{len({one['line'] for one in heard} - lost)} of {len({one['line'] for one in heard})} that were confirmed outside")
    if files["blob"]["has"] != files["blob"]["want"]:
        fault("disk_damaged", "a file that was written at the beginning has another sum after a start from the disk")
    if files["started"]["boot"] == first:
        raise ValueError("the machine was not started again at the end")

    # How long nothing came on the connection, from each step until the next one.
    away, home, ready = steps["moved away"], steps["moved home"], steps["ready"]
    if last < home["there"]:
        fault("silent", "nothing came on the connection after the machine was home again")
    # Each span ends where the next one begins, so that no silence falls between two of them.
    spans = dict(away=(away["asked"], restart), restart=(restart, home["asked"]), home=(home["asked"], last))
    if not plain:
        spans = dict(crash=(int(crash["panic_after_ns"]), away["asked"]), **spans)
    for name, span in spans.items():
        times[f"{name}_silent_ms"] = longest(at, *span)
    for name, row in (("away", away), ("home", home)):
        times[f"{name}_took_s"] = round((row["there"] - row["asked"]) / 1e9, 2)
        times[f"{name}_orders"] = sum(one["name"] == name for one in files["moves"])
    times["ready_s"] = round((ready["ns"] - restart) / 1e9, 1)
    failed = sum("error" in row and away["asked"] <= row["asked"] <= home["there"] for row in files["new"])
    tried = sum(away["asked"] <= row["asked"] <= home["there"] for row in files["new"])
    times["new_failed"], times["new_tried"] = failed, tried
    notes.append(f"from the order to move away until it was home {tried - failed} of {tried} new connections had their answer")
    notes.append("the longest silences on the connection: " + ", ".join(f"{name} {times[f'{name}_silent_ms']} ms" for name in spans))
    waits = stages["home"]["get"].get("waiting")
    notes.append(f"at the end vx machine get has {'nothing' if not waits else 'something'} at Waiting for{f': {waits[:90]}' if waits else ''}")
    return faults, notes, times


def read(folder):
    files = {}
    for name in (*FILES, *LATER, "crash.json", "stopped.txt"):
        if not (folder / name).exists() and name not in FILES:
            continue
        said, (stem, kind) = (folder / name).read_text(), name.rsplit(".", 1)
        files[stem] = said if kind == "txt" else json.loads(said) if kind == "json" else [json.loads(x) for x in said.splitlines()]
    return files


def look(folder):
    """What the files of a round say: 0, 1, 2 or 3 as at the top, the names of its faults, all of it in words, and the times."""
    folder = Path(folder)
    try:
        for line in (folder / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split("  ")
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
                raise Incomplete(f"{name} was changed")
        elsewhere.for_others(folder)
        if (folder / "faults.txt").read_text().strip():
            return 3, [], f"INVALID {folder.name}: a server died of the computer under it", {}
        if (folder / "broke_off.txt").exists():
            raise Incomplete((folder / "broke_off.txt").read_text().strip())
        faults, notes, times = judge(read(folder))
    except (Incomplete, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        return 2, [], f"INCOMPLETE {folder.name}: {error if isinstance(error, Incomplete) else f'{type(error).__name__}: {error}'}", {}
    names = sorted({name for name, _ in faults})
    lines = [f"{'FAIL' if faults else 'PASS'} {folder.name}{': ' + ' '.join(names) if faults else ''}"]
    lines += ["  " + line for line in (*(f"{name}: {why}" for name, why in faults), *notes)]
    return 1 if faults else 0, names, "\n".join(lines), times


def check(folder):
    code, _, words, times = look(folder)
    print(words)
    if times:
        print("  " + json.dumps(times))
    return code


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = p.add_subparsers(dest="what", required=True)
    r = does.add_parser("run")
    r.add_argument("folder", type=Path)
    r.add_argument("--from", dest="source", required=True)
    r.add_argument("--to", required=True)
    r.add_argument("--seed", type=int, required=True)
    r.add_argument("--settle", type=int, required=True)
    r.add_argument("--desk", default="63")
    r.add_argument("--plain", action="store_true")
    c = does.add_parser("check")
    c.add_argument("folders", nargs="+", type=Path)
    args = p.parse_args()
    if args.what == "check":
        return max(check(folder) for folder in args.folders)
    if not (args.source.isdigit() and args.to.isdigit() and elsewhere.virtual()):
        p.error("only virtual servers of tests/qemu/server.sh: the machine's port is open to everybody who can reach them")
    os.umask(0o077)
    return run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
