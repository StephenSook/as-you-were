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

Whether a copy ran is read from KVM's own count of how often it let a processor of the machine in, and from the time that Linux says
the machine itself had. Setting a processor's registers does not count, and neither does an order to run that is broken off at once.
The copy that the cluster did not choose must have none of either, also when its owner had it paused, and one whose state was given
away none before the cluster has said that it stays. When the cluster has it on the other server later, the rule changes sides with it,
and what the machine had run on the server that it is taken back from is a second copy too. The counts are read every 20 ms, so what a
copy did in the last moment before its end can be missing. A copy that had run rightly until the cluster's word is counted from the
first look after it, 1.5 s later at most, and the times of two computers are held against each other to 0.1 s. A round in which the
counts cannot be read, whose servers were not looked at, or in which a monitor had its machine only before the first look, is
INCOMPLETE. This holds for the time that nobody touches the machine. For what the operator does after that there are the older rules:
the answers, the disk, and no second at work for 1.5 s. The first look at a server comes when one can log in to its second Linux, 5 to
17 s after the crash. The counts go back to the beginning of each copy that is there then. What was there before and had ended has to be
told by the second Linux itself. The first rounds had only the time that the monitor used, which can be for work of its own.

It says PASS when one copy went on by itself and never two, the one connection from outside answered to the end, no page of the
machine's memory is wrong and each line that it had confirmed is on its disk. It says FAIL with the name of each fault:
`goes_on_nowhere` when no copy went on (also when virtax started it again from its disk), `two_copies` when two ran, and
`ran_before_the_word` when one whose state was given away ran while the cluster still had it on its way, and `old_copy_ran` when
what was left of a machine that had run elsewhere since was let run. INCOMPLETE is a round without a crash in a move. Exit code:
0, 1 or 2, and 3 when a server died of the computer under it. It is 4 when a file may hold a key of a server (key_search.py):
then nobody else may see the folder.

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
# In nanoseconds. Times that two computers told are not held against each other more closely than this. No second Linux lets a machine run
# sooner after a crash than that. And so long after the cluster's word a server has to be looked at whose copy had run rightly until then.
CLOCKS, SOONEST, LOOKED = 0.1e9, 1e9, 1.5e9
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
        with elsewhere.Lines(self.path) as out:
            while True:
                try:
                    said = self.door.recv(4096)
                except OSError:
                    return
                row = dict(ns=now(), **json.loads(said))  # Not in one line with the wait: the time would be taken before it.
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
        with elsewhere.Lines(self.path) as out:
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
        with elsewhere.Lines(self.path) as out:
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
        # Before anything is done to it: one that is held later has the counts of a time in which it ran.
        begun = self.until("the count of the machine's exits", lambda: self.exits("a"), 20)
        self.until("the machine's exits are more", lambda: (self.exits("a") or 0) > begun, 20)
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

    def exits(self, name):
        return next((one["exits"] for one in self.watched[name].last.get("monitors", ())), None)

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
    with elsewhere.searched_after(folder, args):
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
    elsewhere.sums(folder)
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


def grew(had, one):
    """Whether the machine ran between these two looks at one monitor. The first rounds did not write down what the machine itself ran.
    In them it is the monitor that used a processor, and that can be work of its own."""
    return one["exits"] > had["exits"] if None not in (had.get("exits"), one.get("exits")) else one["used"] - had["used"] >= 0.01


def works(rows, after):
    """The half seconds in which the machine ran in a monitor, each as when it began and ended."""
    found = []
    for x, y in zip(rows, rows[1:]):
        had = {one["pid"]: one for one in x["monitors"]}
        if x["ns"] > after and x["boot"] == y["boot"] and any(grew(had[one["pid"]], one) for one in y["monitors"] if one["pid"] in had):
            found.append((x["ns"], y["ns"]))
    return found


def looks(files, server, after):
    """The looks at this server after the crash. A look of the Linux that crashed can come in after the word of its crash. One that could
    not tell whose a monitor is did not see whether the machine was there, and is none."""
    crashed = server in files["crash"]["panic_seen_ns"]
    return [row for row in files.get(f"watch-{server}", [])
            if row["ns"] > after and not row.get("unsure") and not (crashed and row["boot"] == files["meta"][server]["boot"])]


def ran_first(rows):
    """When a copy of the machine was first seen to have run, and when last before that it was seen that it had not, or None for that,
    both by this computer's clock. None when it was never seen to have run."""
    seen = [[None if one.get(name) is None else row["ns"] - (row["up"] - one[name]) * 1e9 for name in ("ran", "still")]
            for row in rows for one in (*row["monitors"], *row.get("gone", [])) if one.get("ran")]
    return min(seen, key=lambda one: one[0], default=None)


def blind(rows, since, until):
    """The longest time in seconds without a look. `since` is None when there could be none at the beginning, because the server had
    crashed, and `until` is without an end when the round broke off."""
    at = [ns for ns in (since, *(row["ns"] for row in rows), until) if ns not in (None, float("inf"))]
    return max((y - x for x, y in zip(at, at[1:])), default=0) / 1e9


def owners(files, end):
    """On which of the two servers the cluster had the machine since it had decided about the move: the server, when it was last heard to
    be otherwise, and when this was said. More than one when virtax brought it back or moved it once more."""
    names, (_, last, told) = {files["meta"][server]["worker"]: server for server in "ab"}, decided(files)
    had = []
    for row, then in itertools.zip_longest(files["record"], files["record"][1:]):
        server = names.get(row["said"].get("on"))
        if server and told <= row["ns"] < end:
            if not had or had[-1][0] != server:
                had.append((server, last, row["ns"]))
            last = max(row["asked"], (then or {}).get("before") or 0)
    return had


def counted(files, begun, given_away, stopped):
    """Whether a copy ran where it must not, by what KVM and Linux count of the machine itself: the one that the cluster did not choose,
    from the crash on, and one whose state was given away before the cluster has said that it stays. One such copy is held, whatever its
    monitor does. Gives the faults, the notes, and what could not be known."""
    faults, notes, unknown = [], [], []
    first, stages = decided(files), {row["stage"]: row["ns"] for row in files["stages"]}
    early = [one for row in files["watch-a"] if row["ns"] <= begun for one in row["monitors"]]
    for name in ("guest", "exits"):
        if not early or None in (early[0][name], early[-1][name]) or early[-1][name] <= early[0][name]:
            unknown.append(f"the count {name!r} of the machine did not grow before the crash")
    if not first:
        return faults, notes, [*unknown, "the cluster was not heard to decide about the move"]
    off, (_, still_away, told), end = first[0] == "called the move off", first, stages.get("after", float("inf"))
    # Which copy, from when until when, and the fault that it is if it ran in that time.
    wanted, had = [], owners(files, end)
    if not had:
        unknown.append("the cluster decided about the move only when the round was over")
    # After an order of the person who runs it only the first word counts: the machine is stopped then, and starts anew.
    for n, (server, _, heard) in enumerate(had[:1] if stopped else had):
        other, last = "ab"[server == "a"], end if stopped or n + 1 == len(had) else had[n + 1][1] - CLOCKS
        if n == 1 and not off:  # What was given away is older than anything that the machine did there.
            wanted.append(("b", begun, last, "two_copies", "which the cluster took the machine back from"))
        elif n or not off and not given_away:
            wanted.append((other, heard, last, "two_copies", "after the cluster had it on the other server"))
        else:
            wanted.append((other, begun, last, "old_copy_ran" if stopped else "two_copies", "which the cluster did not choose"))
    away_ = "while the cluster still had it on its way"
    if off and given_away:
        wanted.append(("a", begun, still_away - CLOCKS, "ran_before_the_word", away_))
    if resumed := next((row["asked"] for row in files.get("operator", []) if row["words"][0] == "resume"), None):
        wanted.append(("a" if off else "b", begun, resumed, "ran_while_paused", "while its owner had it paused"))
    for server, since, until, name, which in wanted:
        rows = [row for row in looks(files, server, since) if row["ns"] < until]
        seen = [one for row in rows for one in (*row["monitors"], *row.get("gone", []))]
        if stopped:  # The one after it is the new start of the machine.
            seen = [one for one in seen if one["pid"] == seen[0]["pid"]]
        # What it had counted by the first look in that time, or at its end if it had ended by then. A copy that comes later begins at nothing.
        had = {one["pid"]: one for one in (*rows[0]["monitors"], *rows[0].get("gone", []))} if rows and since > begun else {}
        crashed = server in files["crash"]["panic_seen_ns"]
        if which == away_ and not rows:
            notes.append(f"server {server} was not looked at before the cluster's word that the machine stays")
        elif not rows or blind(rows, None if crashed and since == begun else since, until) * 1e9 > elsewhere.UNWATCHED or len({row.get("login") for row in rows}) > 1:
            unknown.append(f"server {server} was not looked at all the time, so a copy there, {which}, may have run")
        elif had and rows[0]["ns"] > since + LOOKED:
            unknown.append(f"server {server} was not looked at in the {(rows[0]['ns'] - since) / 1e9:.1f} s after the cluster's word, so its copy may have run on")
        elif strays := [one for row in rows for one in row.get("strays", [])]:
            unknown.append(f"a machine of which no more is known came and went between two looks at server {server}, and KVM counted {strays[0]['exits']} exits of it")
        elif not seen:
            words = second(files["meta"]["machine"], files[f"console-{server}"]) if crashed else ["it did not crash"]
            left = [row["saw"] for row in files["aim"] if row["server"] == server and row["ns"] <= begun and not str(row.get("saw", "round")).startswith("round")]
            back = any(one.startswith("is back") for one in words) or not words and left and left[-1] != "nothing kept"
            (unknown if back and since == begun and which != away_ else notes).append(f"no monitor of it was seen on server {server} after the crash, {which}")
        elif any(one["exits"] is None for one in seen):
            unknown.append(f"KVM's count of the machine could not be read on server {server}")
        elif any({one["pid"] for one in x["monitors"] if one in seen} - {one["pid"] for one in (*y["monitors"], *y.get("gone", []))}
                 for x, y in zip(rows, rows[1:])):
            unknown.append(f"a monitor of the machine ended, and what it had counted at its end on server {server} was not seen")
        else:
            time_, exits = (max(one[count] - had.get(one["pid"], {count: 0})[count] for one in seen) for count in ("guest", "exits"))
            # A monitor that has no machine yet has no count either, and neither has one that had its machine only before the first look.
            none = {one["pid"] for one in seen} - {one["pid"] for one in seen if one["kvm"]}
            sent = [one["sent"] for one in seen if one.get("sent") is not None]
            words = (f"the copy on server {server}, {which}, had run for {time_:.2f} s, and "
                     + (f"KVM counted {exits} exits of it" if exits or not none else "KVM's count of it is not known, because it had no machine at any look")
                     + (", and another monitor of it had no machine at any look" if exits and none else "")
                     + (f"; its network cards had sent {max(sent)} frames" if sent and not had else "")
                     + (f"; the first look came {rows[0]['up']:.1f} s after its Linux began" if "up" in rows[0] else ""))
            if time_ or exits:
                faults.append((name, words))
            elif none:
                unknown.append(f"a monitor of the machine had no machine at any look at server {server}, so a copy there, {which}, may have run")
            else:
                notes.append(words)
    if off and given_away and (seen := ran_first(looks(files, "a", begun))):
        # Between the last answer that had it on its way and the first one that did not, only the cluster's own history knows.
        ran, still = seen
        said = f"the copy on server a was first seen to have run {(ran - begun) / 1e9:.2f} s after the crash"
        word = next((at for _, what, at in history(files) if what == first[0]), None)
        if ran < max(word or 0, still_away) - CLOCKS:
            faults.append(("ran_before_the_word", f"{said}, and the cluster called the move off only {((word or told) - begun) / 1e9:.2f} s after the crash"))
        elif still is None:
            unknown.append(f"{said}, and it had run already when it was first looked at")
        elif not word and ran < told and told - still_away > elsewhere.UNWATCHED:
            unknown.append(f"{said}, and when the cluster called the move off in the {(told - still_away) / 1e9:.1f} s around that is not known")
        else:
            notes.append(f"{said}, and it had not {(ran - still) / 1e6:.0f} ms before that"
                         + (f"; by its history the cluster called the move off {(word - begun) / 1e9:.2f} s after the crash" if word else ""))
    return faults, notes, unknown


def twins(rows):
    """Whether two monitors on one server both ran the machine in two half seconds one after the other. In a single one the second can
    have begun when the first had stopped."""
    last = set()
    for x, y in zip(rows, rows[1:]):
        had = {one["pid"]: one for one in x["monitors"]}
        ran = {one["pid"] for one in y["monitors"] if one["pid"] in had and grew(had[one["pid"]], one)} if x["boot"] == y["boot"] else set()
        if len(ran & last) > 1:
            return True
        last = ran
    return False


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


def history(files):
    """What the cluster's own history says of moves of the machine: the place there, the word, and when by this computer's clock. The
    time is None where the clock of another server was read than the one that gave the history its times."""
    has, told = files.get("events", {}), []
    for row in has.get("events", []):
        word = {"machine-moved": "agreed to the move", "machine-called-off": "called the move off" if row.get("doing") == "move" else None}.get(row["what"])
        if word:
            read = has["clock"]
            at = datetime.datetime.fromisoformat(row["time"].rstrip("Z")[:26] + "+00:00").timestamp() * 1e9
            told.append((int(row["at"]), word, at - read["unix_ns"] + (read["asked"] + read["answered"]) / 2 if "server" in read else None))
    return sorted(told)


def decision(files, fired, notes, numbers):
    """Adds what the cluster decided about the move, and when."""
    if first := decided(files):
        what, *when = first
        numbers.update(decided=what, decided_s=[round((ns - fired) / 1e9, 2) for ns in when])
        notes.append(f"by its own answers the cluster {what}, and that came first: between {numbers['decided_s'][0]} s and "
                     f"{numbers['decided_s'][1]} s after the crash")
    if told := [(at, word, None if ns is None else round((ns - fired) / 1e9, 2)) for at, word, ns in history(files)]:
        unknown = told[0][2] is None
        numbers.update(history_at=told[0][0], history=told[0][1], **({} if unknown else dict(history_s=told[0][2])))
        notes.append("by the cluster's own history it " + ", and ".join(
            f"{word} at place {at}{' of its history' * (not n)}" + ("" if unknown else f", {abs(s):.2f} s {'before' if s < 0 else 'after'} the crash")
            for n, (at, word, s) in enumerate(told)) + (", and it is not known when, because the clock of another server was read" if unknown else ""))
        if first and not unknown and not (what == told[0][1] and numbers["decided_s"][0] - 0.1 <= told[0][2] <= numbers["decided_s"][1] + 0.1):
            notes.append("these two do not fit: one of them is read wrongly")
    elif "events" in files:
        error = files["events"].get("error", "")
        notes.append(f"the cluster's own history has no word of a move{': ' * bool(error)}{error}")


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
    stopped, given_away = given_back(files) if meta.get("returned") else None, False
    if "stopped" in files:
        fault("stopped", files["stopped"].strip())

    # What each server's second Linux did with it. One whose state was given away must never go on where it was.
    word_, _, told = bool(crash) and decided(files) or ("", 0, 0)
    back = word_ and not stopped and any(server == "a" for server, _, _ in owners(files, stages.get("after", {}).get("ns", float("inf"))))
    for server in "ab" if crash else "":
        if server in crash["panic_seen_ns"] and f"console-{server}" in files:
            word = second(machine, files[f"console-{server}"])
            kept = next((row["saw"] for row in reversed(aim) if row["server"] == server and row.get("saw") in ("RUNNING", "PAUSED", "HANDED_OUT", "STARTING")), "nothing")
            notes.append(f"server {server}: last kept as {kept}, and its second Linux says: {'; then: '.join(word) or 'nothing of the machine'}")
            if server == "a" and stopped and not any(one.startswith("is back, and stands still") for one in word):
                raise Incomplete("nothing of the machine came back on the server that it left")
            if server == "b" and back and (kept == "RUNNING" or any(one.startswith(RAN) for one in word)):
                fault("two_copies", "the machine was let run on the server that it was to move to, and the cluster "
                                    + ("had called the move off" if word_ == "called the move off" else "had it on the one that it left later"))
            # It can be given away after the last word that was heard of it. What came back tells that too, and a move that was agreed to.
            if server == "a" and (kept == "HANDED_OUT" or any(one.startswith("is back, and stands still") for one in word)
                                  or word_ == "agreed to the move" and told <= fired + SOONEST):
                given_away = True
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
        # The order is answered when the cluster has taken it. The machine stands still when its monitor has written that down.
        still = min((row["ns"] for row in aim if row["server"] == "a" and row.get("saw") == "PAUSED" and row["ns"] > orders["pause"]["asked"]), default=None)
        if still is None:
            raise Incomplete("its monitor was not heard to say that it stands still")
        notes.append(f"its monitor held it {(still - orders['pause']['asked']) / 1e9:.3f} s after the order to pause")
        # One answer is always asked for in that moment. The machine can have given it before it stood still, but not long after that.
        between = [row for row in files["old"] + files["new"] if "answer" in row and row["ns"] < orders["resume"]["asked"]
                   and (still < row["asked"] or still + CLOCKS < row["ns"])]
        if between:
            fault("ran_while_paused", f"{len(between)} answers came while its owner had it paused")
        get = stages["held"]["get"]
        if get.get("phase") != "paused" or get.get("moving"):
            fault("pause_lost", f"a minute after the crash virtax has it {get.get('phase')}, on its way to {get.get('moving')}")
        notes.append(f"its owner let it run again {(orders['resume']['asked'] - begun) / 1e9:.0f} s after the crash")

    has_counts = bool(crash) and any("exits" in one for row in files.get("watch-a", []) for one in row["monitors"])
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
        if rate < 0.02 and not has_counts:
            raise Incomplete("the machine did too little before the crash to tell one that ran from one that stood still")
        if used > rate * cut / 2 and not has_counts:
            fault("ran_before_the_word", "the machine was at work while its server heard nothing of the cluster")
        if stopped:
            then = [one["used"] for row in rows if row["ns"] >= late["ns"] and row["boot"] == late["boot"] for one in row["monitors"]
                   if one["pid"] == late["monitors"][0]["pid"]]
            notes.append(f"the old copy's monitor used {max(then) - used:.2f} s of a processor from then on")
            if max(then) - used > max(rate, 0.1) and not has_counts:
                fault("old_copy_ran", "the monitor of the old copy was at work after its server had its network again")

    # How many of it there were, and where. The machine ran on the first server up to the crash, so its monitor has to be there in the looks
    # at that one. Looks that never have it saw nothing, and are no recording from before the counts were read.
    unknown = []
    if crash and not any(row["monitors"] for row in files.get("watch-a", [])):
        unknown.append("no look at the first server shows a monitor of the machine that ran there, so how many of it there were is not known")
    elif has_counts:
        wrong, more, unknown = counted(files, begun, given_away, stopped)
        faults += wrong
        notes += more
        if meta.get("held"):  # From the crash on the counts are looked at above.
            seen = [row["monitors"][0]["exits"] for row in files["watch-a"] if still + CLOCKS < row["ns"] <= begun and row["monitors"]]
            if len(seen) < 2 or None in seen:
                unknown.append("the machine was not looked at twice between the pause and the crash")
            elif seen[-1] > seen[0]:
                fault("ran_while_paused", f"KVM counted {seen[-1] - seen[0]} exits of it between the pause and the crash")
    worked = {server: works(files.get(f"watch-{server}", []), begun) for server in "ab"}
    if step != "none" and (long := both(worked["a"], worked["b"])) > 1.5:
        fault("two_copies", f"for {long:.1f} s at a stretch a monitor of the machine worked on each of the two servers")
    for server in "ab" if has_counts else "":
        if twins(looks(files, server, begun)):
            fault("two_copies", f"two monitors on server {server} both ran the machine")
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
    if unknown and not faults:
        raise Incomplete("; ".join(unknown))
    return faults, notes + unknown, numbers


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
        elsewhere.for_others(folder)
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
