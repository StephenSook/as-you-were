#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A machine is on its way from one server to another. In the middle of that both servers crash at once, or only the one it leaves.

Afterwards one copy of the machine has to go on, never two. The crash comes in a wanted step of the move:

  copying   its memory is copied for the first time, and it runs where it was
  rounds    what it wrote meanwhile is copied again, and it still runs there
  paused    it is held still, and nothing of its state has left its server yet (about 2 ms)
  taken     its state was taken and may be on its way, and the cluster has not agreed to the new place yet (some ms)
  let_go    the same, and its server has let go of its disk too, which it does about 2 ms after the state was taken
  agreed    the cluster has it on the new server, and it does not run there yet (about a tenth of a second)
  ran       it runs on the new server, and its disk does not take its writes there yet (some ms)
  resumed   it runs there with its disk
  none      no crash at all: an ordinary move, to see that the rest of the round works

  move_crash.py run <folder> --step <step> [--alone] [--cut] [--returned] [--held] [--start] [--empty]
                    --from <server> --to <server> --seed <n> [--desk <server>]
        One round, with its raw output in the new folder. A server is a number of tests/qemu/server.sh. The machine is moved
        from `--from` to `--to`. With `--alone` only `--from` crashes. A second machine runs on each of the two servers and is
        not moved: a second Linux in which no machine goes on starts its server again, and with one that goes on it stays.
        With `--cut` the server that it leaves has no network from the crash on for 45 s, so it hears nothing of the cluster.
        With `--returned` that server has no network either, and the machine runs on the other one. There it writes, is stopped,
        and is started again on the server that it left, all before that one hears of anything. What came back there of the
        machine has an older memory than the disk and must never run: it has to be started from its disk.
        With `--held` the owner paused the machine before the move, and lets it run again a minute after the crash.
        With `--start` a machine that did not go on is stopped and started once before its server is restarted.
        `--empty` leaves them out. The seed gives how old the machine is at the move. `--desk` is where vx is, as in
        elsewhere.py.
  move_crash.py check <folder>...
        What the raw output shows, counted again from the files.

A crash can miss its step. So the round is one of the step that its files show, whatever it was aimed at: what the monitors had
written on /keep last before the panic (move_crash_aim.py tells it), what the second Linux of each server says of that, and what
the cluster says of the machine.

It says PASS when one copy went on by itself and never two, the one connection from outside answered to the end, no page of the
machine's memory is wrong and each line that it had confirmed is on its disk. It says FAIL with the name of each fault:
`goes_on_nowhere` when no copy went on (also when virtax started it again from its disk), `two_copies` when two ran, and
`ran_before_the_word` when one whose state was given away ran while the cluster still had it on its way, and `old_copy_ran` when
what was left of a machine that had run elsewhere since was let run. INCOMPLETE is a round without a crash in a move. Exit code: 0, 1 or 2, and 3 when a server died of the computer under it.

Nothing is done for a minute. Then comes what an operator does. A server that runs in its second Linux has no room for another
machine, so it is restarted, and the one that has the machine only after the machine was moved off it. Then the machine is stopped
and started from its disk, to see whether that has all that was confirmed. In the end a new machine is made on one of the two
servers, which the seed gives, and has to answer.

Only for the virtual servers of server.sh: the machine's port is open to everybody who can reach them."""
import argparse
import datetime
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import away  # noqa: E402
from away import BUSY, STILL  # noqa: E402
import elsewhere  # noqa: E402
from elsewhere import SERVER, Incomplete, is_there, now, on, parsed, part, reach, tree  # noqa: E402
from move_crash_aim import DOOR  # noqa: E402

# The step: on which server it is seen, by what, and how many ms after that the crash comes.
STEPS = dict(copying=("a", "round 0", 0), rounds=("a", "round 1", 0), paused=("a", "PAUSED", 0), taken=("a", "HANDED_OUT", 0),
             let_go=("a", "HANDED_OUT", 3), agreed=("a", "HANDED_OUT", 40), ran=("b", "RUNNING", 0), resumed=("b", "RUNNING", 300), none=("-", "-", 0))
# In seconds: how old the machine is when it is moved, and how long nobody touches it once the servers' workers run again.
AGE, LEFT_ALONE = (5, 15), 60
CUT = 45  # So long the first server has no network, in seconds.
NO_NETWORK, NETWORK = "server a has no network", "server a has its network again"
TO_START = "the machine is to start on the server that it left"
CONTROL = "60"  # This server has the control node that vx asks. It never crashes, and its clock gives the cluster's history its times.
LET_GO = 2  # The disk is let go so long after the state was taken, in ms, by the worker's own log of an ordinary move.
PANIC = "Kernel panic - not syncing: sysrq triggered crash"
BESIDE = {"a": "the machine beside it on the first server", "b": "the machine beside it on the other server"}
FILES = "meta.json", "steps.jsonl", "aim.jsonl", "moves.jsonl", "record.jsonl", "stages.jsonl", "old.jsonl", "new.jsonl", "far.jsonl"
LATER = ("crash.json", "events.json", "watch-a.jsonl", "watch-b.jsonl", "operator.jsonl", "reads.json", "started.json", "blob.json", "stopped.txt",
         "lines-running.txt", "lines-started.txt", "console-a.txt", "console-b.txt", "beside-a.jsonl", "beside-b.jsonl", "made.json", "beside-new.jsonl")
ENDING = threading.Lock()
BROKE = Incomplete, RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError


def ended(child):
    """Ends a login with all that it started: an ssh that outlived it would go on writing into the files of the round. Its number
    belongs to it until somebody has waited for it, so this is done once."""
    with ENDING:
        if child.returncode is None:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()


class Heard(threading.Thread):
    """What the two servers tell of the move, with the time by this computer's clock."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path, self.rows, self.door = path, [], socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.door.bind(("0.0.0.0", DOOR))

    def run(self):
        with open(self.path, "w", buffering=1) as out:
            while True:
                try:
                    row = dict(ns=now(), **json.loads(self.door.recv(4096)))
                except OSError:
                    return
                self.rows.append(row)
                out.write(json.dumps(row) + "\n")

    def has(self, server, **more):
        return any(row["server"] == server and all(row.get(k) == v for k, v in more.items()) for row in self.rows)


class Record(threading.Thread):
    """What the cluster says of the machine, asked all the time and written down whenever it is something else."""

    def __init__(self, get, path):
        super().__init__(daemon=True)
        self.get, self.path, self.over = get, path, threading.Event()

    def run(self):
        had = before = None
        with open(self.path, "w", buffering=1) as out:
            while not self.over.is_set():
                asked = now()
                try:
                    said = self.get()
                    said.pop("inside", None)
                except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as error:
                    said = dict(error=f"{type(error).__name__}: {error}"[:300])
                if said != had:
                    had = said
                    out.write(json.dumps(dict(ns=now(), asked=asked, before=before, said=said)) + "\n")
                before = asked
                time.sleep(0.2)


class Watch(threading.Thread):
    """Who has the machine on a server, twice a second (`watch` of elsewhere.py). It logs in again when the login ends."""

    def __init__(self, server, machine, path):
        super().__init__(daemon=True)
        self.server, self.machine, self.path, self.over, self.child, self.last = server, machine, path, threading.Event(), None, {}

    def run(self):
        with open(self.path, "w", buffering=1) as out:
            while not self.over.is_set():
                self.child = subprocess.Popen(reach(self.server, f"python3 -I - part watch {self.machine}"), stdin=subprocess.PIPE,
                                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True)
                try:
                    self.child.stdin.write(Path(elsewhere.__file__).read_text())
                    self.child.stdin.close()
                    for line in self.child.stdout:
                        self.last = dict(ns=now(), **json.loads(line))
                        out.write(json.dumps(self.last) + "\n")
                except (OSError, ValueError):
                    pass  # The server went away, in the middle of a line maybe.
                self.again()
                time.sleep(0.3)

    def again(self):
        """Its server is gone. The login would find that out seconds later."""
        if self.child:
            ended(self.child)

    def close(self):
        self.over.set()
        for _ in range(10):  # It may be in the middle of the next login.
            self.again()
            self.join(1)
            if not self.is_alive():
                break


class Round(away.Round):
    def __init__(self, folder, args):
        super().__init__(folder, args)
        self.step, self.alone, self.age = args.step, args.alone, round(random.Random(args.seed).uniform(*AGE), 1)
        self.heard = self.record = None
        self.aims, self.watched, self.empty, self.beside = [], {}, args.empty, []
        self.cut, self.held, self.start, self.returned, self.others = args.cut, args.held, args.start, args.returned, []
        self.newest = random.Random(args.seed + 1).choice("ab")

    def neighbour(self, name, worker):
        """Another machine, which stays where it is, and a caller of it with one connection. Gives its ID."""
        source, called = on(self.desk, "cat python.disk").strip(), f"beside-{name}-{secrets.token_hex(4)}"
        disk = self.vx("disk", "copy", source, "--name", called)["id"]
        self.made.append(("disk", "remove", disk))
        self.until("its disk is ready", lambda: self.vx("disk", "get", disk)["ready"], 120)
        net = self.vx("network", "create", "--name", called)["id"]
        self.made.append(("network", "remove", net))
        machine = self.vx("machine", "create", disk, "--name", called, "--cpus", "1", "--memory", "512M", "--net", f"eth0={net}", "--on", worker,
                          "--", "python", "-I", "-c", (HERE / "elsewhere_guest.py").read_text())["id"]
        self.made.append(("machine", "remove", machine))
        port = self.vx("port", "allocate", "ports", "tcp", "--to", f"{machine}:eth0:8080")
        self.made.append(("port", "release", port["id"]))
        self.until("it runs", lambda: self.vx("machine", "get", machine).get("phase") == "running", 120)

        def opened():
            with socket.create_connection((port["address"], port["port"]), 3):
                return True
        self.until("it can be reached", opened, 90)
        caller = away.Old(port["address"], port["port"], self.folder / f"beside-{name}.jsonl")
        caller.start()
        self.beside.append(caller)
        self.until("it answers and writes", lambda: (caller.last or {}).get("line", 0) >= 5, 60)
        return machine

    def undo(self, kind, word, which):
        """As in elsewhere.py, but it stops that machine itself, which may be one of the others."""
        if kind == "machine" and self.vx("machine", "get", which)["phase"] != "stopped":
            self.vx("machine", "stop", which, "--force")
            self.until("the machine is stopped", lambda: self.vx("machine", "get", which)["phase"] == "stopped", 60)
        self.vx(kind, word, which)

    def servers(self):
        return ("a", self.source), ("b", self.target)

    def console(self, server, *words):
        return subprocess.run(["bash", str(SERVER), "console", server, *words], capture_output=True, text=True, errors="replace",
                              timeout=30, check=True).stdout

    def aim(self):
        """A program in each server that tells of the move and crashes that server when it is time."""
        outside = on(self.source, 'echo "$SSH_CONNECTION"').split()[0]
        at = {name: on(server, 'echo "$SSH_CONNECTION"').split()[2] for name, server in self.servers()}
        seen_on, when, wait = STEPS[self.step]
        self.heard = Heard(self.folder / "aim.jsonl")
        self.heard.start()
        for name, server in self.servers():
            other = "-" if self.alone else at["b" if name == "a" else "a"]
            words = [name, self.machine, outside, other, f"'{when}'" if name == seen_on else "-", str(wait)]
            child = subprocess.Popen(reach(server, "python3 -I - " + " ".join(words)), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=(self.folder / f"aim-{name}.txt").open("w"), text=True, start_new_session=True)
            child.stdin.write((HERE / "move_crash_aim.py").read_text())
            child.stdin.close()
            self.aims.append(child)
        for name, _ in self.servers():
            self.until(f"the program in server {name} listens", lambda n=name: self.heard.has(n, listens=True), 30)
        self.until("it reads what is kept of the machine", lambda: self.heard.has("a", saw="RUNNING"), 30)

    def order(self, worker):
        """The move, in the background: vx waits for its end, and the servers crash before that."""
        def does():
            asked = now()
            try:
                code, answer = self.vx("machine", "move", self.machine, "--to", worker, seconds=400, fails=True)
            except subprocess.TimeoutExpired:
                code, answer = None, "no end within 400 s"
            self.save("moves.jsonl", dict(name="away", to=worker, asked=asked, answered=now(), code=code, answer=answer))
        self.moving = threading.Thread(target=does, daemon=True)
        self.moving.start()

    def run(self):
        self.begun = int(time.time())
        a, b = part(self.source, "facts"), part(self.target, "facts")
        self.meta = dict(utc=time.strftime("%FT%TZ", time.gmtime()), a=a, b=b, step=self.step, alone=self.alone, cut=self.cut, returned=self.returned, held=self.held, empty=self.empty, seed=self.seed, age=self.age,
                         tree=tree(), leader=self.vx("node", "list")["leader"], load_before=os.getloadavg())
        if {a["second"], b["second"]} != {"1"}:
            raise Incomplete("both servers need a second Linux of ours that waits")
        if not self.empty:
            self.meta["beside"] = {name: self.neighbour(name, has["worker"]) for name, has in (("a", a), ("b", b))}
        self.make(a["worker"])
        self.meta["machine"] = self.machine
        time.sleep(self.age)
        self.stage("before")
        self.aim()
        self.record = Record(self.get, self.folder / "record.jsonl")
        self.record.start()
        for name, server in self.servers():
            self.watched[name] = Watch(server, self.machine, self.folder / f"watch-{name}.jsonl")
            self.watched[name].start()
        sizes = {name: int(self.console(server, "--size")) for name, server in self.servers()}
        if self.held:
            if self.says("pause", self.machine):
                raise Incomplete("the owner could not pause the machine")
            self.until("the machine is held", lambda: self.heard.has("a", saw="PAUSED"), 30)
            self.until("the cluster has it paused", lambda: self.get()["phase"] == "paused", 30)
            self.note("its owner paused it")
        self.note("the order to move")
        self.order(b["worker"])
        if self.step == "none":
            self.moving.join(180)
            self.until("the machine is moved", lambda: self.on_worker(b["worker"]), 60)
            self.note("moved")
        else:
            self.until("a server panics", lambda: any("panics" in row for row in self.heard.rows), 120)
        try:
            self.trip(a, b, sizes)
        except BROKE as error:
            # From here on the round counts, whatever ended it.
            self.save("stopped.txt", f"{error}" if isinstance(error, Incomplete) else f"{type(error).__name__}: {error}")

    def trip(self, a, b, sizes):
        if self.step != "none":
            crashed = self.servers()[:1] if self.alone else self.servers()
            seen = {name: self.until(f"the panic on the console of server {name}",
                                     lambda n=name, s=server: PANIC in self.console(s, "--from", str(sizes[n])) and now(), 20)
                    for name, server in crashed}
            self.save("crash.json", dict(panic_seen_ns=seen, console_from=sizes))
            self.note("crashed", servers=list(seen))
            for name, _ in crashed:
                self.watched[name].again()
            if self.cut:
                self.cable("down")
                self.note(NO_NETWORK)
                try:
                    if self.returned:
                        self.give_back(a["worker"])
                    else:
                        time.sleep(CUT)
                finally:
                    self.cable("up")
                    self.note(NETWORK)
            for (name, _), has in zip(crashed, (a, b)):
                self.back(name, has["boot"])
        time.sleep(LEFT_ALONE)
        if self.held:
            self.stage("held")
            self.says("resume", self.machine)
            self.answered(now(), 60)
            time.sleep(5)
        self.stage("after")
        self.include()
        self.journals("after")
        self.save("events.json", self.events())
        for name, server in self.servers():
            (self.folder / f"console-{name}.txt").write_text(self.console(server, "--from", str(sizes[name])))
            self.save(f"said-{name}.json", part(server, "said", self.machine))
        self.operate()

    def give_back(self, worker):
        """The machine is stopped where it runs now and started on the server that it left. The cluster holds a server for alive
        until it has not heard of it for 30 s, and chooses it while the others take no machine."""
        self.answered(now(), 15)
        time.sleep(2)  # It writes there.
        others = [one["name"] for one in self.vx("node", "list")["members"] if one["kind"] == "worker" and one["name"] != worker]
        for other in others:
            self.others.append(other)
            self.vx("node", "exclude", other)
        if self.says("stop", self.machine):
            raise Incomplete("the machine could not be stopped where it went")
        self.until("the machine is stopped where it went", lambda: self.get().get("phase") == "stopped", 20)
        self.until("the machine may start", lambda: not self.says("start", self.machine), 10)
        self.until(TO_START, lambda: self.get().get("on") == worker, 10)
        self.note(TO_START)

    def include(self):
        while self.others:
            self.vx("node", "include", self.others[-1])
            self.others.pop()

    def cable(self, state):
        """Takes the network cable of the first server out, or puts it back in: the end of it that this computer has."""
        subprocess.run(["ip", "link", "set", f"ayw{os.environ['AYW_NET']}-{self.source}", state], check=True, timeout=10)

    def back(self, name, boot):
        """Waits until the worker of this server runs in another Linux than this one, and the cluster knows."""
        worker = self.meta[name]["worker"]
        self.until(f"the worker of server {name} runs in another Linux",
                   lambda: self.watched[name].last.get("worker") and self.watched[name].last["boot"] != boot, 400)
        self.until(f"the cluster hears of the worker of server {name}", lambda: self.health(worker) == "alive", 240)
        self.note(f"the worker of server {name} runs again")

    def restart(self, name):
        """The planned restart that a server needs after it crashed."""
        has = self.watched[name].last["boot"]
        self.note(f"server {name} is restarted")
        subprocess.run(reach(dict(self.servers())[name], "systemctl reboot"), capture_output=True, timeout=60)
        time.sleep(3)
        self.watched[name].again()
        self.back(name, has)

    def journals(self, when):
        """What both servers wrote since the round began, also in a Linux that is gone. The storage server that a second Linux
        starts first, and the monitor of a machine that came back, write into files of their own."""
        own = " ".join(f'for f in {files}; do [ ! -e "$f" ] || {{ echo "== $f"; cat "$f"; }}; done;'
                       for files in ("/run/raise/steps.txt /run/raise/storage.txt", f"/run/virtax/vmm/*{self.machine}*.log"))
        for name, server in self.servers():
            try:
                said = on(server, f"journalctl -o short-precise --no-hostname --no-pager --since @{self.begun} -u 'virtax-*' -u 'raise*'; "
                                  f"{own} dmesg | tail -300", 90)
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                said = str(error)
            (self.folder / f"journal-{name}-{when}.txt").write_text(said)

    def events(self):
        """What the cluster has written down of this machine, each with its place in the cluster's history, and the clock behind its times."""
        try:
            said = on(self.desk, f"timeout 5 vx cluster events --machine {self.machine} --after 0 --json; true", 30)
            return dict(clock=clock(CONTROL), events=[json.loads(line) for line in said.splitlines()])
        except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as error:
            return dict(error=str(error)[:300])

    def says(self, *words, seconds=100):
        """An order of the operator, and what vx says to it."""
        asked = now()
        code, answer = self.vx("machine", *words, seconds=seconds, fails=True)
        self.save("operator.jsonl", dict(asked=asked, answered=now(), words=words[:1] + words[2:], code=code, answer=answer))
        return code

    def operate(self):
        """What a person does then."""
        reads, second = {}, [name for name, server in self.servers() if self.server(server)["second"]]
        for one in self.beside if second else ():
            one.over.set()
        if self.old.ended is None and (self.old.at_ns or 0) > now() - 5e9:
            reads["running"] = self.lines("lines-running.txt")
            at = next(name for name in "ab" if self.meta[name]["worker"] == self.get().get("on"))
            other = "ab"[at == "a"]
            if other in second:
                self.restart(other)
            worker = self.meta[other]["worker"]
            self.until("the other server takes the machine", lambda: not self.says("move", self.machine, "--to", worker, seconds=170), 120)
            self.until("the machine is moved once more", lambda: self.on_worker(worker), 60)
            self.answered(now(), 60)
            self.stage("again")
            second = [name for name in second if name == at]
        elif self.start:
            if self.says("stop", self.machine):
                self.says("stop", self.machine, "--force")
            if not self.says("start", self.machine):
                self.stage("started before the restart")
        for name in second:
            self.restart(name)
        if second:
            time.sleep(5)
            self.stage("restarted")
        self.old.over.set()
        self.new.over.set()
        if self.says("stop", self.machine):
            self.says("stop", self.machine, "--force")
        self.until("the machine is stopped", lambda: self.get().get("phase") == "stopped", 60)
        self.until("the machine may start", lambda: not self.says("start", self.machine), 120)
        self.save("started.json", self.until("the machine answers after a start from its disk", self.ask, 90))
        self.save("reads.json", dict(reads, started=self.lines("lines-started.txt")))
        self.save("blob.json", {name: on(self.desk, f"vx machine exec {self.machine} --no-terminal -- {words}", 60).split()[0]
                                for name, words in (("has", "sha256sum /blob"), ("want", "cat /blob.sum"))})
        self.one_more()

    def one_more(self):
        """The two servers have to take a new machine too. Whether they did is written down either way."""
        said = dict(server=self.newest, asked=now())
        try:
            said["machine"] = self.neighbour("new", self.meta[self.newest]["worker"])
        except BROKE as error:
            said["error"] = f"{type(error).__name__}: {error}"[-600:]
        self.save("made.json", dict(said, ended=now()))

    def end(self):
        try:
            self.include()
        except BROKE as error:
            print(f"a worker still takes no machine: {error}", flush=True)
        for one in self.watched.values():
            one.close()
        if self.record:
            self.record.over.set()
            self.record.join(60)
        for one in self.beside:
            one.over.set()
            one.join(5)
        for child in self.aims:
            ended(child)
        if self.heard:
            self.heard.door.close()
        super().end()


def run(folder, args):
    folder.mkdir()
    one, broke = Round(folder, args), None
    one.meta = {}
    try:
        one.run()
    except BROKE as error:
        broke = f"{type(error).__name__}: {error}"
    finally:
        one.end()
    if broke:
        (folder / "broke_off.txt").write_text(broke + "\n")
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(folder.iterdir()))
    (folder / "SHA256SUMS").write_text(sums)
    return check(folder)


# ---- What the output shows.

def met(meta, aim, known):
    """The step in which the crash came, and how many ms after the last thing that was seen of it. `known` is what the cluster
    said of the machine first after the crash."""
    fires = [row for row in aim if "panics" in row]
    if not fires:
        raise Incomplete("no server crashed in the move")
    kept = {server: [row for row in aim if row["server"] == server and row.get("saw") in ("STARTING", "RUNNING", "PAUSED", "HANDED_OUT")]
            for server in "ab"}
    rounds = [row for row in aim if row["server"] == "a" and str(row.get("saw")).startswith("round ")]
    own = {row["server"]: row for row in fires}

    def since(row):
        return round((own[row["server"]]["up_ns"] - row["up_ns"]) / 1e6, 1) if row["server"] in own else None
    a, b = (kept[server][-1] if kept[server] else dict(server=server, saw="nothing") for server in "ab")
    there = known.get("on") == meta["b"]["worker"]
    if b["saw"] == "RUNNING":
        after = since(b)
        return "ran" if after is not None and after < 3 else "resumed", after
    if a["saw"] == "HANDED_OUT":
        return "agreed" if there else "taken" if since(a) < LET_GO else "let_go", since(a)
    if a["saw"] == "PAUSED":
        return "paused", since(a)
    if a["saw"] != "RUNNING":
        raise ValueError(f"the first server kept {a['saw']} of the machine")
    if not rounds:
        raise Incomplete("the move had not begun to copy the machine's memory")
    return "copying" if rounds[-1]["saw"] == "round 0" else "rounds", since(rounds[-1])


# What a second Linux says of a machine that had its processors at work there (raise/next/src/main.rs, `told`), and else.
RAN = "goes on", "runs, and waits for its disks", "still waits for its disks", "does NOT go on: it ran again"
SAID = *RAN, "is back, and stands still", "does NOT go on"


def second(machine, console):
    """What the second Linux of a server said of the machine, each thing once and in this order."""
    said = [line.split(f"machine {machine} ", 1)[1].strip() for line in console.splitlines() if f"machine {machine} " in line]
    return list(dict.fromkeys(one for one in said if one.startswith(SAID)))


def still_moved(record, after, on):
    """The last time after this one at which the cluster had the machine on its way from the worker `on`, or None. A move that it has
    after it said that there is none is another one: the round orders one at its end."""
    last = None
    for row, then in itertools.zip_longest(record, record[1:]):
        if row["asked"] <= after or "error" in row["said"]:
            continue
        if not row["said"].get("moving") or row["said"].get("on") != on:
            break
        last = max(row["asked"], (then or {}).get("before") or 0)
    return last


def works(rows, after):
    """The half seconds in which a monitor of the machine used its processors, each as when it began and ended."""
    found = []
    for x, y in zip(rows, rows[1:]):
        had = {one["pid"]: one["used"] for one in x["monitors"]}
        if x["ns"] > after and x["boot"] == y["boot"] and any(one["used"] - had.get(one["pid"], one["used"]) >= 0.01 for one in y["monitors"]):
            found.append((x["ns"], y["ns"]))
    return found


def both(a, b):
    """The longest time in seconds, without a break, in which both worked."""
    longest = begun = last = 0
    for begin, end in sorted((max(x[0], y[0]), min(x[1], y[1])) for x in a for y in b if max(x[0], y[0]) < min(x[1], y[1])):
        begun = begun if last and begin - last < 0.7e9 else begin
        last = end
        longest = max(longest, last - begun)
    return longest / 1e9


def clock(server):
    """What time it is on this server: the quickest of five answers over one connection, with when it was asked and had answered."""
    rows = []
    with subprocess.Popen(["timeout", "20", *reach(server, "while read -r x; do date +%s%N; done")], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as asks:
        for _ in range(5):
            asked = now()
            print(file=asks.stdin, flush=True)
            rows.append(dict(server=server, asked=asked, unix_ns=int(asks.stdout.readline()), answered=now()))
    return min(rows, key=lambda row: row["answered"] - row["asked"])


def decided(files):
    """Whether the cluster called the move off or agreed to it, whichever came first, by what it said of the machine: the last time at
    which it was asked and had the machine on its way, and when it had said that it has not. None when it said neither."""
    source, last, moves = files["meta"]["a"]["worker"], None, False
    for row, then in itertools.zip_longest(files["record"], files["record"][1:]):
        said = row["said"]
        if "error" in said:
            continue
        if said.get("moving") or not moves and said.get("on") == source:
            last, moves = max(row["asked"], (then or {}).get("before") or 0), moves or bool(said.get("moving"))
        elif not last or not said.get("on"):
            return None
        else:
            return "called the move off" if said["on"] == source else "agreed to the move", last, row["ns"]
    return None


def decision(files, fired, notes, numbers):
    """Adds what the cluster decided about the move, and when."""
    if first := decided(files):
        what, *when = first
        numbers.update(decided=what, decided_s=[round((ns - fired) / 1e9, 2) for ns in when])
        notes.append(f"by its own answers the cluster {what}, and that came first: between {numbers['decided_s'][0]} s and "
                     f"{numbers['decided_s'][1]} s after the crash")
    history, told, unknown = files.get("events", {}), [], False
    for row in history.get("events", []):
        word = {"machine-moved": "agreed to the move", "machine-called-off": "called the move off" if row.get("doing") == "move" else None}.get(row["what"])
        if word:
            read = history["clock"]
            unknown = "server" not in read  # The clock of another server than the one that gave these times.
            at = datetime.datetime.fromisoformat(row["time"].rstrip("Z")[:26] + "+00:00").timestamp() * 1e9
            told.append((int(row["at"]), word, round((at - read["unix_ns"] + (read["asked"] + read["answered"]) / 2 - fired) / 1e9, 2)))
    if told:
        told.sort()
        numbers.update(history_at=told[0][0], history=told[0][1], **({} if unknown else dict(history_s=told[0][2])))
        notes.append("by the cluster's own history it " + ", and ".join(
            f"{word} at place {at}{' of its history' * (not n)}" + ("" if unknown else f", {abs(s):.2f} s {'before' if s < 0 else 'after'} the crash")
            for n, (at, word, s) in enumerate(told)) + (", and it is not known when, because the clock of another server was read" if unknown else ""))
        if first and not unknown and not (what == told[0][1] and numbers["decided_s"][0] - 0.1 <= told[0][2] <= numbers["decided_s"][1] + 0.1):
            notes.append("these two do not fit: one of them is read wrongly")
    elif "events" in files:
        notes.append(f"the cluster's own history has no word of a move{': ' * ('error' in history)}{history.get('error', '')}")


def given_back(files):
    """When the machine was stopped on the server it went to, for an order to start on the one that it left. The round writes TO_START
    down once the cluster has said so, and lets that server have its network only then."""
    cut = next((row["ns"] for row in files["steps"] if row["what"] == NETWORK), 0)
    stop = next((row["asked"] for row in files.get("operator", []) if row["words"][0] == "stop" and row["code"] == 0), cut)
    rows = [row for row in files["record"] if stop < row["asked"] and row["ns"] < cut]
    stopped = next((row["ns"] for row in rows if row["said"].get("phase") == "stopped"), None)
    if not stopped or not any(row["what"] == TO_START and stopped < row["ns"] < cut for row in files["steps"]):
        raise Incomplete("the machine was not given back while its server had no network")
    return stopped


def judge(files):
    """The faults, each with a name and what shows it, what else is worth a line, and the numbers. Raises Incomplete."""
    faults, notes, numbers = [], [], {}

    def fault(name, why):
        faults.append((name, why))

    meta, machine, aim = files["meta"], files["meta"]["machine"], files["aim"]
    old = [row for row in files["old"] if "answer" in row]
    at, stages = [row["ns"] for row in old], {row["stage"]: row for row in files["stages"]}
    first = stages["before"]["look"]["boot"]
    crash = files.get("crash")
    if meta["step"] == "none":
        begun, step = files["steps"][0]["ns"], "none"
    else:
        if not crash:
            raise Incomplete(f"no panic was seen: {files.get('stopped', '')}")
        fired = min(row["ns"] for row in aim if "panics" in row)
        begun = fired
        aim = [row for row in aim if row["ns"] <= fired or "panics" in row]  # A server that did not crash goes on telling.
        if not meta.get("held") and not any(fired - 1e9 < ns <= fired for ns in at):
            raise Incomplete("the caller had no answer in the second before the crash")
        said = [row for row in files["record"] if "error" not in row["said"]]
        known = next((row["said"] for row in said if row["asked"] > fired), said[-1]["said"])
        step, numbers["after_ms"] = met(meta, aim, known)
        seen = crash["panic_seen_ns"].values()
        numbers["panics_apart_ms"] = round((max(seen) - min(seen)) / 1e6)
        notes.append(f"the crash of {'both servers' if len(seen) == 2 else 'the first server'} came in the step {step!r}, {numbers['after_ms']} ms after "
                     f"what shows it; it was aimed at {meta['step']!r}")
    numbers["step"] = step
    if crash:
        decision(files, begun, notes, numbers)
    stopped = given_back(files) if meta.get("returned") else None
    if "stopped" in files:
        fault("stopped", files["stopped"].strip())

    # What each server's second Linux did with it. One whose state was given away must never go on where it was.
    for server in "ab" if crash else "":
        if server in crash["panic_seen_ns"] and f"console-{server}" in files:
            word = second(machine, files[f"console-{server}"])
            kept = next((row["saw"] for row in reversed(aim) if row["server"] == server and row.get("saw") in ("RUNNING", "PAUSED", "HANDED_OUT", "STARTING")), "nothing")
            notes.append(f"server {server}: last kept as {kept}, and its second Linux says: {'; then: '.join(word) or 'nothing of the machine'}")
            if server == "a" and stopped and not any(one.startswith("is back, and stands still") for one in word):
                raise Incomplete("nothing of the machine came back on the server that it left")
            if server == "a" and kept == "HANDED_OUT":
                if any(one.startswith(RAN) for one in word):
                    fault("two_copies", "the machine was let run where its state had been given away, and nobody had said that it stays")
                came = min((row["ns"] for row in files["old"] + files["new"] if "answer" in row and row["ns"] > fired), default=None)
                until = still_moved(files["record"], fired, meta["a"]["worker"])
                if came and until and came < until:
                    fault("ran_before_the_word", f"the machine answered {(came - fired) / 1e9:.2f} s after the crash, and {(until - came) / 1e9:.2f} s "
                                                 "later the cluster still had it on its way")

    if meta.get("held"):
        orders = {row["words"][0]: row for row in reversed(files.get("operator", []))}
        if "resume" not in orders or "held" not in stages:
            raise Incomplete("its owner did not let it run again")
        between = [row for row in files["old"] + files["new"] if "answer" in row and orders["pause"]["answered"] < row["asked"] and row["ns"] < orders["resume"]["asked"]]
        if between:
            fault("ran_while_paused", f"{len(between)} answers came while its owner had it paused")
        get = stages["held"]["get"]
        if get.get("phase") != "paused" or get.get("moving"):
            fault("pause_lost", f"a minute after the crash virtax has it {get.get('phase')}, on its way to {get.get('moving')}")
        notes.append(f"its owner let it run again {(orders['resume']['asked'] - begun) / 1e9:.0f} s after the crash")

    if meta.get("cut"):
        # Its monitor counts the processor time that it used. While its server had no network nothing could tell it to run.
        rows = [row for row in files["watch-a"] if row["monitors"]]
        early, late = [row for row in rows if row["ns"] <= begun][-10:], next((row for row in rows if row["ns"] > begun), None)
        if len(early) < 2 or not late:
            raise Incomplete("the machine's monitor was not seen before the crash and after it")
        rate = (early[-1]["monitors"][0]["used"] - early[0]["monitors"][0]["used"]) / ((early[-1]["ns"] - early[0]["ns"]) / 1e9)
        used = late["monitors"][0]["used"]
        when = {row["what"]: row["ns"] for row in files.get("steps", [])}
        cut = (when[NETWORK] - when[NO_NETWORK]) / 1e9 if NO_NETWORK in when else CUT
        notes.append(f"when its server had its network again, its monitor there had used {used:.2f} s of a processor in all; before the crash it "
                     f"used {rate:.3f} s in a second")
        if rate < 0.02:
            raise Incomplete("the machine did too little before the crash to tell one that ran from one that stood still")
        if used > rate * cut / 2:
            fault("ran_before_the_word", "the machine was at work while its server heard nothing of the cluster")
        if stopped:
            then = [one["used"] for row in rows if row["ns"] >= late["ns"] and row["boot"] == late["boot"] for one in row["monitors"]
                   if one["pid"] == late["monitors"][0]["pid"]]
            notes.append(f"the old copy's monitor used {max(then) - used:.2f} s of a processor from then on")
            if max(then) - used > max(rate, 0.1):
                fault("old_copy_ran", "the monitor of the old copy was at work after its server had its network again")

    # How many of it there were, and where.
    worked = {server: works(files.get(f"watch-{server}", []), begun) for server in "ab"}
    if step != "none" and (long := both(worked["a"], worked["b"])) > 1.5:
        fault("two_copies", f"for {long:.1f} s at a stretch a monitor of the machine worked on each of the two servers")
    answers = [row["answer"] for row in old] + [row["answer"] for row in files["new"] if "answer" in row]
    answers += [stages[name]["look"] for name in ("before", "after", "again") if name in stages and "count" in stages[name]["look"]]
    if len({one["run"] for one in answers if one["boot"] == first}) != 1:
        fault("started_anew", "more than one run of the machine's program answered in the same start of the machine")
    counts = [(one["boot"], one["count"]) for one in answers]
    if len(set(counts)) != len(counts):
        fault("two_copies", f"{len(counts) - len(set(counts))} numbers of answers were given twice")
    if any(b["answer"]["count"] <= a["answer"]["count"] or b["answer"]["line"] < a["answer"]["line"] for a, b in zip(old, old[1:])):
        fault("went_backwards", "a later answer on the connection has a lower number or line")
    if stopped and (late := [row for row in files["old"] + files["new"] if "answer" in row and row["asked"] > stopped and row["answer"]["boot"] == first]):
        fault("old_copy_ran", f"{len(late)} answers came from the start of the machine that had been stopped, the first of them "
                              f"{(min(row['ns'] for row in late) - stopped) / 1e9:.1f} s after that")
    after = stages.get("after")
    if after:
        look, get = after["look"].get("look"), after["get"]
        has = [len(after[server].get("monitors", ())) for server in "ab"]
        notes.append(f"a minute after the servers worked again virtax has it on {get.get('on')} and {get.get('phase')}, with {has[0]} and {has[1]} monitors"
                     + (f"; waiting for: {get['waiting']}" if get.get("waiting") else ""))
        anew = [row["ns"] for row in files["new"] if "answer" in row and row["answer"]["boot"] != first]
        if not look:
            fault("goes_on_nowhere", f"the machine did not answer: {after['look'].get('error')}")
        elif stopped:
            if after["look"]["boot"] == first:
                fault("old_copy_ran", "a minute later the machine that answers is the old copy")
            elif anew:
                notes.append("it did NOT go on: it was started again from its disk, as its operator had ordered. It had run on the other server since "
                             "the crash, so what the crash had kept of its memory was older than its disk and must not run. The new start answered "
                             f"{(min(anew) - stopped) / 1e9:.1f} s after the machine was stopped where it went")
        elif after["look"]["boot"] != first:
            fault("goes_on_nowhere", "what it had in its memory is gone. virtax started it again from its disk, and that one answered "
                                     f"{(min(anew) - begun) / 1e9:.1f} s after the crash")
        elif look["still_bad"] or look["busy_bad"] or (look["still"], look["busy"]) != (STILL, BUSY):
            fault("memory_wrong", f"{look['still_bad']} of {STILL} still pieces and {look['busy_bad']} of {BUSY} busy pages")
        elif ended := [row["error"] for row in files["old"] if "error" in row]:
            fault("connection_ended", f"{(files['old'][-1]['ns'] - begun) / 1e9:.1f} s after the crash: {ended[0]}")
        elif (silent := away.longest(at, begun, after["ns"])) is None:
            fault("connection_ended", "the machine went on, and no answer came on the one connection any more")
        else:
            numbers["silent_s"] = round(silent / 1e3, 2)
            notes.append(f"the longest silence on the one connection was {numbers['silent_s']} s" + (", with the time that its owner had it paused" if meta.get("held") else ""))

    for server in meta.get("beside", {}):
        rows = [row for row in files[f"beside-{server}"] if "answer" in row]
        later = [row for row in rows if after and row["ns"] > after["ns"] - 5e9]
        if len({(row["answer"]["boot"], row["answer"]["run"]) for row in rows}) != 1 or after and not later:
            fault("neighbour_lost", f"{BESIDE[server]} did not go on")
        elif after:
            silent = away.longest([row["ns"] for row in rows], begun, after["ns"] - 5e9)
            notes.append(f"{BESIDE[server]} went on, its caller had no answer for {silent / 1e3:.2f} s at most")

    if "made" in files and "error" in files["made"]:
        fault("no_new_machine", f"none could be made on server {files['made']['server']} in the end: {files['made']['error']}")
    elif "made" in files:
        numbers["new_machine_s"] = round((files["made"]["ended"] - files["made"]["asked"]) / 1e9, 1)
        notes.append(f"a new machine on server {files['made']['server']} answered in the end, {numbers['new_machine_s']} s after the first order for it")

    # Its disk: each line whole and in its place, and each one that was confirmed.
    for name in ("running", "started"):
        if name not in files.get("reads", {}):
            continue
        there, wrong = parsed(f"lines-{name}.txt", files[f"lines-{name}"])
        for why in wrong:
            fault(*why)
        heard = [row["answer"] for row in files["old"] + files["new"] if "answer" in row and row["ns"] <= files["reads"][name]]
        lost = {one["line"] for one in heard if not is_there(one, there)}
        total = len({one["line"] for one in heard})
        if lost and not wrong:
            fault("confirmed_lost", f"lines-{name}.txt lacks {len(lost)} of {total} confirmed lines, the lowest is {min(lost)}")
        notes.append(f"{'as it runs' if name == 'running' else 'after a start from the disk alone'}: {len(there)} lines, and {total - len(lost)} of {total} "
                     "that were confirmed outside")
    if files.get("blob") and files["blob"]["has"] != files["blob"]["want"]:
        fault("disk_damaged", "a file that was written at the beginning has another sum after a start from the disk")
    if "started" in files and files["started"]["boot"] == first:
        raise ValueError("the machine was not started again at the end")
    for (words, code), same in itertools.groupby(files["moves"] + files.get("operator", []), lambda row: (" ".join(row.get("words", ["move"])), row["code"])):
        same = list(same)
        notes.append(f"vx machine {words} ended with {code}" + (f", {len(same)} times" if same[1:] else "") + (f": {same[-1]['answer'][-400:]}" if code else ""))
    return faults, notes, numbers


def read(folder):
    files = {}
    for name in (*FILES, *LATER):
        if not (folder / name).exists() and name in LATER:
            continue
        said, (stem, kind) = (folder / name).read_text(errors="replace"), name.rsplit(".", 1)
        files[stem] = said if kind == "txt" else json.loads(said) if kind == "json" else [json.loads(x) for x in said.splitlines()]
    return files


def look(folder):
    """What the files of a round say: 0, 1, 2 or 3 as at the top, the names of its faults, all of it in words, and the numbers."""
    folder = Path(folder)
    try:
        for line in (folder / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split("  ")
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
                raise Incomplete(f"{name} was changed")
        if (folder / "faults.txt").read_text().strip():
            return 3, [], f"INVALID {folder.name}: a server died of the computer under it", {}
        if (folder / "broke_off.txt").exists():
            raise Incomplete((folder / "broke_off.txt").read_text().strip())
        faults, notes, numbers = judge(read(folder))
    except (Incomplete, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        return 2, [], f"INCOMPLETE {folder.name}: {error if isinstance(error, Incomplete) else f'{type(error).__name__}: {error}'}", {}
    names = sorted({name for name, _ in faults})
    lines = [f"{'FAIL' if faults else 'PASS'} {folder.name}{': ' + ' '.join(names) if faults else ''}"]
    lines += ["  " + line for line in (*(f"{name}: {why}" for name, why in faults), *notes)]
    return 1 if faults else 0, names, "\n".join(lines), numbers


def check(folder):
    code, _, words, numbers = look(folder)
    print(words)
    if numbers:
        print("  " + json.dumps(numbers))
    return code


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = p.add_subparsers(dest="what", required=True)
    r = does.add_parser("run")
    r.add_argument("folder", type=Path)
    r.add_argument("--step", choices=STEPS, required=True)
    r.add_argument("--alone", action="store_true")
    r.add_argument("--cut", action="store_true")
    r.add_argument("--returned", action="store_true")
    r.add_argument("--held", action="store_true")
    r.add_argument("--start", action="store_true")
    r.add_argument("--empty", action="store_true")
    r.add_argument("--from", dest="source", required=True)
    r.add_argument("--to", required=True)
    r.add_argument("--seed", type=int, required=True)
    r.add_argument("--desk", default="63")
    r.set_defaults(plain=False, settle=0)
    c = does.add_parser("check")
    c.add_argument("folders", nargs="+", type=Path)
    args = p.parse_args()
    if args.what == "check":
        return max(check(folder) for folder in args.folders)
    if not (args.source.isdigit() and args.to.isdigit() and elsewhere.virtual()):
        p.error("only virtual servers of tests/qemu/server.sh: the machine's port is open to everybody who can reach them")
    if args.alone and STEPS[args.step][0] != "a":
        p.error("--alone crashes the server that the machine leaves, so the step has to be seen there")
    if (args.held or args.cut) and STEPS[args.step][1] != "HANDED_OUT":
        p.error("--held and --cut are for the steps in which the machine's state was taken")
    if args.returned and (args.step != "agreed" or not args.alone or args.held):
        p.error("--returned is for the step agreed with --alone, and not with --held")
    args.cut = args.cut or args.returned
    os.umask(0o077)
    return run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
