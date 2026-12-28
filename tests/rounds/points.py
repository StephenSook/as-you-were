#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A server's Linux panics, and a person with virtax alone starts its machine again from the last saved point, on another server.

A point is a machine at one instant: its memory, its processors, its devices and its disks. virtax makes it for copies of a
machine and for going back to an earlier state. This round measures what it gives after a crash, which is not what it is made
for, since whoever knows virtax will ask that first.

All of it is virtax as its makers publish it, used the way their own pages say. A program at the desk (points_keeper.py) takes
a point every `--every` seconds, has the copy of its disk ready before it is needed, and pins the point to the other worker.
The points lie in the pool that all servers share. When the machine has not answered for 2 s, the program starts a new one from
the last point that is ready, on the other worker, and routes the public port to it. No person would be as quick. With `--list` it
does not only wait for the command that starts the machine: it also looks with `vx machine list`, as a person would, and routes
the port as soon as one of the two says that the machine runs.

Without `--plain` it is the same machine with the same callers and the same crash, but with our build and its second Linux.
Then no points are taken, and no new machine is made.

The callers are here, outside of the servers. One keeps a single connection open for as long as it lasts. One opens a new
connection for each question. A third one gets a number every 5 ms, so its longest pause shows how long a point holds the
machine still. The machine says at the end which of their questions it remembers.

  points.py run <folder> --from <server> --to <server> --every <seconds> --part <0 to 1>
                [--plain [--list]] [--points <n>] [--desk <server>]
        One round, with its raw output in the new folder. A server is a number of tests/qemu/server.sh. `--from` has the
        machine and crashes. If the control node that leads is on it, the two are named the other way round: a cluster that
        has to choose a leader first would answer the program later. With `--plain` it starts again by itself 10 s after the
        panic. The crash comes when `--part` of the time from point `--points` to the next one is over (3 points, or as many as
        a minute has). With our build it comes as long after the begin. `--desk` is where vx is (63). A round does not begin
        when there is another machine in the cluster, and it leaves none, also when it stopped.
  points.py check <folder>...
        What the raw output shows, counted again from the files.

From the panic on, a round counts. It says COUNTED with the numbers, or NOT BACK when no machine went on with the memory of
before, or FAULTS with what was wrong or cannot be said, beside the numbers that hold. INCOMPLETE: the server did not panic, or
the files are not those of the round. Exit code: 0, 1, 1 or 2, and 3 when a server died of the computer under it.

What it cannot show: how long any of this takes on real servers. These are virtual ones, and the virtual machines are in them.

Only for the virtual servers of server.sh: the machine's port is open to everybody who can reach them."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shlex
import socket
import statistics
import subprocess
import sys
import threading
import time
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import away  # noqa: E402
import elsewhere  # noqa: E402
from elsewhere import SERVER, Incomplete, Listens, now, on, part, tree  # noqa: E402

# In seconds: how long the machine has to go on, and how long after the crash the callers go on in any case.
BACK, WATCHED = 120, 60
# A Linux that panics says so first and stops its processors after that. So a machine can answer for a moment longer. The crash's
# silence is the pause STOPPED after the panic was seen. One that is no longer than QUIET says nothing of a crash.
QUIET, STOPPED = 0.5, 1
BEGUN, OVER = "it counts from here", "the watch is over"
NO_ROOM = "no worker has room for the machine"
PROGRAMS = "programs.txt"
# What three.sh finds on the three servers, the desk first.
THERE = {(n, f"virtax-{name}") for n, names in enumerate(("control ingress", "control worker vmm", "control worker vmm"), 1)
         for name in names.split()}
FILES = ("meta.json", "begin.json", "crash.json", "steps.jsonl", "keeper.jsonl", "old.jsonl", "new.jsonl", "looks.jsonl",
         "end.json")
LINES = "lines-new.txt", "lines-old.txt"
BROKE = Incomplete, RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError
MISSING = OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, StopIteration, RuntimeError


class New(threading.Thread):
    """Opens a connection of its own for each question and gives each one a second. One begins every 0.1 s, also while others
    still wait. So a try that hangs holds up none after it, and no silence is longer because of how this caller asks."""

    def __init__(self, host, port, path):
        super().__init__(daemon=True)
        self.at, self.path, self.over, self.last = (host, int(port)), path, threading.Event(), {}
        self.lock = threading.Lock()

    def run(self):
        asking, begun, q = [], time.monotonic(), 0
        with open(self.path, "w", buffering=1) as out:
            while not self.over.is_set():
                q, asking = q + 1, [one for one in asking if one.is_alive()]
                asking.append(threading.Thread(target=self.one, args=(out, q), daemon=True))
                asking[-1].start()
                self.over.wait(max(0, begun + q * 0.1 - time.monotonic()))
            for one in asking:
                one.join()

    def one(self, out, q):
        asked = now()
        try:
            said = dict(answer=ask(self.at, dict(who="new", q=q), 1))
        except (OSError, ValueError) as error:
            said = dict(error=f"{type(error).__name__}: {error}")
        with self.lock:
            row = dict(ns=now(), asked=asked, q=q, **said)
            if "answer" in said:
                self.last = row
            out.write(json.dumps(row) + "\n")


class Pulse(threading.Thread):
    """Gets a number from the machine every 5 ms and writes down when."""

    def __init__(self, host, port, path):
        super().__init__(daemon=True)
        self.at, self.path, self.over = (host, int(port)), path, threading.Event()

    def run(self):
        with open(self.path, "w") as out:
            try:
                with socket.create_connection(self.at, 5) as s, s.makefile("rw") as f:
                    f.write('{"pulse": true}\n')
                    f.flush()
                    while not self.over.is_set() and (line := f.readline()):
                        out.write(f"{line.strip()} {now()}\n")
            except OSError as error:
                out.write(f"ended {now()} {type(error).__name__}: {error}\n")


def ask(at, question, seconds):
    until = time.monotonic() + seconds
    with socket.create_connection(at, seconds) as s, s.makefile("rw") as f:
        s.settimeout(max(0.001, until - time.monotonic()))
        f.write(json.dumps(question) + "\n")
        f.flush()
        return json.loads(f.readline())


class Round(away.Round):
    def __init__(self, folder, args):
        self.folder, self.source, self.target, self.desk = folder, args.source, args.to, args.desk
        self.plain, self.list, self.every, self.part = args.plain, args.list, args.every, args.part
        self.points = args.points or max(3, 60 // args.every + 1)
        self.machine = self.old = self.new = self.pulse = self.keeper = self.far = self.memory = None
        self.made, self.callers = [], []

    def make(self, worker, other):
        source, name = on(self.desk, "cat python.disk").strip(), f"points-{secrets.token_hex(4)}"
        disk = self.vx("disk", "copy", source, "--name", name)["id"]
        self.made.append(("disk", "remove", disk))
        self.until("the machine's disk is ready", lambda: self.vx("disk", "get", disk)["ready"], 120)
        net = self.vx("network", "create", "--name", name)["id"]
        self.made.append(("network", "remove", net))
        self.machine = self.with_room("machine", "create", disk, "--name", name, "--cpus", "2", "--memory", "1G",
                                      "--net", f"eth0={net}", "--on", worker, "--",
                                      "python", "-I", "-c", (HERE / "points_guest.py").read_text())["id"]
        self.made.append(("machine", "remove", self.machine))
        port = self.vx("port", "allocate", "ports", "tcp", "--to", f"{self.machine}:eth0:8080")
        self.made.append(("port", "release", port["id"]))
        self.port = (port["address"], port["port"])
        self.until("the machine runs", lambda: self.on_worker(worker), 120)
        self.until("the machine answers", lambda: self.look("before"), 90)
        self.port_id = port["id"]
        self.save("begin.json", self.shown())
        self.told = dict(machine=self.machine, name=name, net=net, on=other, every=self.every, address=port["address"],
                         port=port["port"], port_id=port["id"], list=self.list)

    def with_room(self, *words):
        """A cluster that has just started refuses a machine for a moment: it does not know yet what room its workers have."""
        end = time.monotonic() + 60
        while True:
            try:
                return self.vx(*words)
            except RuntimeError as error:
                if NO_ROOM not in str(error) or time.monotonic() > end:
                    raise
            time.sleep(1)

    def shown(self):
        return dict(machine=self.get(), port=self.vx("port", "get", self.port_id))

    def look(self, when):
        """The machine sums up the memory that never changes, and answers on a connection of its own."""
        said = ask(self.port, dict(who="look", q=0, look=True), 60)
        self.save("looks.jsonl", dict(ns=now(), when=when, answer=said))
        return said

    def callers_begin(self):
        self.old = away.Old(*self.port, self.folder / "old.jsonl")
        self.new, self.pulse = (kind(*self.port, self.folder / name) for kind, name in ((New, "new.jsonl"), (Pulse, "pulse.txt")))
        for one in (self.old, self.new, self.pulse):
            one.start()
        self.until("the machine answers and writes", lambda: (self.old.last or {}).get("line", 0) >= 10 and self.new.last, 60)

    def heard(self, what, **more):
        return lambda one: one["what"] == what and all(one.get(key) == value for key, value in more.items())

    def run(self):
        a, b, leader = part(self.source, "facts"), part(self.target, "facts"), self.vx("node", "list")["leader"]
        if leader == a["control"]:
            self.source, self.target, a, b = self.target, self.source, b, a
        self.meta = dict(utc=time.strftime("%FT%TZ", time.gmtime()), a=a, b=b, crashes=self.source, every=self.every, part=self.part,
                         points=self.points, plain=self.plain, list=self.list, tree=tree(), virtax=on(self.desk, "vx version").strip(),
                         leader=leader, load_before=os.getloadavg())
        if {a["second"], b["second"]} != ({"0"} if self.plain else {"1"}):
            raise Incomplete("both servers need a second Linux of ours that waits, and with --plain neither may have one")
        if beside := self.machines():
            raise Incomplete(f"there are machines that are not of this round: {' '.join(one['id'] for one in beside)}")
        self.make(a["worker"], b["worker"])
        self.callers_begin()
        time.sleep(5)
        self.note(BEGUN)
        begun = now()
        if self.plain:
            begun = self.keep()
        crash = begun + (self.points - 1 + self.part) * self.every * 1e9
        time.sleep(max(0, (crash - now()) / 1e9 - 1))
        self.meta.update(machine=self.machine, leader_before=self.vx("node", "list")["leader"])
        if self.meta["leader_before"] == a["control"]:
            raise Incomplete("the control node that leads is on the server that was to crash")
        if self.keeper and self.keeper.until(self.heard("lost"), 0):
            raise Incomplete("the program took the machine for lost before the crash")
        if self.old.ended:
            raise Incomplete(f"the open connection ended before the crash: {self.old.ended}")
        time.sleep(max(0, (crash - now()) / 1e9))
        try:
            self.trip(a)
        except BROKE as error:
            # From here on the round counts, whatever ended it.
            self.save("stopped.txt", f"{error}" if isinstance(error, Incomplete) else f"{type(error).__name__}: {error}")

    def keep(self):
        """Has points taken from now on, and says when the first was asked for."""
        self.keeper = Listens(self.desk, shlex.quote(json.dumps(self.told)), path=self.folder / "keeper.jsonl",
                              code=(HERE / "points_keeper.py").read_text())
        first = self.keeper.until(self.heard("asked", point=1), 30)
        if not first:
            raise Incomplete("no point was asked for")
        return first["ns"]

    def trip(self, a):
        self.note("ordered")
        said = subprocess.run(["bash", str(SERVER), "crash", self.source, *(["--restart", "10"] if self.plain else [])],
                              capture_output=True, text=True, timeout=60)
        crashed = now()
        self.save("crash.json", dict(line.split("=", 1) for line in said.stdout.splitlines() if "=" in line))
        if said.returncode:
            raise Incomplete(f"the server did not crash: {said.stderr.strip()[-300:]}")
        self.save("steps.jsonl", dict(ns=crashed, what="crashed"))
        copy = self.from_a_point() if self.plain else None
        self.until("the machine answers again", lambda: self.new.last["asked"] > crashed + STOPPED * 1e9, BACK)
        self.look("after")
        time.sleep(max(0, WATCHED - (now() - crashed) / 1e9))
        self.note(OVER)
        # The server that crashed comes back. With virtax alone the first machine is started there again, from its own disk.
        self.another_linux(a["boot"], a["worker"])
        self.until("the first machine runs on its server", lambda: self.on_worker(a["worker"]), 180)
        first = self.machine
        if copy:
            self.lines("lines-old.txt")
            self.machine = copy
        self.lines("lines-new.txt")
        self.save("end.json", self.shown())
        self.machine = first
        self.journals("end")

    def from_a_point(self):
        """Waits for the program at the desk, and gives the machine that it started."""
        said = self.keeper.until(lambda one: one["what"] in ("routed", "not started"), BACK) or {}
        if said.get("what") != "routed":
            raise Incomplete(f"no machine was started from a point: {said.get('why', 'the program said nothing')}")
        return self.keeper.until(self.heard("runs"), 1)["machine"]

    def machines(self):
        return self.vx("machine", "list")["machines"]

    def undone(self, does):
        """What cannot be done is written down, and the rest is done all the same."""
        try:
            return does()
        except (RuntimeError, Incomplete, ValueError, KeyError, subprocess.SubprocessError) as error:
            with (self.folder / "left.txt").open("a") as file:
                file.write(f"{type(error).__name__}: {error}\n")

    def end(self):
        """Nothing of a round is left in the servers, also when it stopped: the next one would run beside its machines."""
        if self.keeper:
            heard = self.keeper.heard
            gone = {one["id"] for one in heard if one["what"] == "removed"}
            self.made += [("point", "remove", one["id"]) for one in heard if one["what"] == "captured" and one["id"] not in gone]
            self.made += [("disk", "remove", one["disk"]) for one in heard if one["what"] == "copying" and one["disk"] not in gone]
            machines = [one["machine"] for one in heard if one["what"] in ("left", "runs")]
            self.keeper.close()
            # When the command that starts a machine does not come back, nobody says the machine's id. Its name is known.
            machines += [one["id"] for one in self.undone(self.machines) or [] if one.get("name") == f"{self.told['name']}-again"]
            self.made += [("machine", "remove", one) for one in dict.fromkeys(machines)]
        if self.pulse:
            self.pulse.over.set()
        super().end()
        # away.py leaves a round that stopped as it is. By now its files say all that is asked of it here.
        if (self.folder / "stopped.txt").exists():
            for words in reversed(self.made):
                self.undone(lambda words=words: self.undo(*words))

    def undo(self, kind, word, which):
        mine, self.machine = self.machine, which if kind == "machine" else self.machine
        try:
            super().undo(kind, word, which)
        finally:
            self.machine = mine


# ---- What the output shows.

def lines_of(text):
    """The machine's lines by their numbers. A line whose sum is wrong is none."""
    found = {}
    for line in text.splitlines():
        what, _, mark = line.rpartition(" ")
        if f"{zlib.crc32(what.encode()):08x}" != mark:
            raise Incomplete(f"a line of the machine's file is not whole: {line[:80]}")
        found[int(what.split()[0])] = mark
    return found


def chains(lines):
    """For each line the sum over the sums of all lines up to it, as the machine makes it (points_guest.py)."""
    found, chain, n = {}, 0, 1
    while n in lines:
        found[n] = chain = zlib.crc32(lines[n].encode(), chain)
        n += 1
    return found


def pauses(pulse, windows, begin, end):
    """The longest pause in the pulse that touches each of these windows, and the longest one that touches none, in ms. One that
    began before `begin` counts in full for a window, and otherwise from `begin` on."""
    gaps = [(a, b) for a, b in zip(pulse, pulse[1:]) if begin < b <= end]
    touch = [[g for g in gaps if g[1] >= opens and g[0] <= stop] for opens, stop in windows]
    if not all(touch) or not gaps or gaps[-1][1] < end - 1e9:
        raise Incomplete("the pulse was not there all the time until the crash")
    inside = {g for found in touch for g in found}
    longest = lambda some: round(max(b - a for a, b in some) / 1e6, 1)  # noqa: E731
    return [longest(found) for found in touch], longest([(max(a, begin), b) for a, b in gaps if (a, b) not in inside])


class Case:
    """A round after the panic of its server. Each part below takes what it needs, says its faults and adds its numbers."""

    def __init__(self, files):
        self.files, self.plain, crash = files, files["meta"]["plain"], files["crash"]
        self.steps = {row["what"]: row["ns"] for row in files["steps"]}
        # The panic came after `panic`, and it had been seen by `seen`. The last answer before the silence came at `last`.
        self.asked, self.panic, self.seen = int(crash["asked_ns"]), int(crash["panic_after_ns"]), self.steps["crashed"]
        rows = {who: [row for row in files[who] if "answer" in row] for who in ("old", "new")}
        came, still = sorted(row["ns"] for had in rows.values() for row in had), self.seen + STOPPED * 1e9
        self.last = max((ns for ns in came if ns <= still), default=self.seen)
        # Two pauses, or none: then it cannot be said which one the crash made.
        others = [b - a for a, b in zip(came, came[1:]) if self.panic < b <= still]
        self.answers_on = min((ns for ns in came if ns > still), default=float("inf")) - self.last <= QUIET * 1e9 or \
            max(others, default=0) > QUIET * 1e9
        self.before = {who: [row for row in had if row["ns"] <= self.last] for who, had in rows.items()}
        self.after = {who: [row for row in had if row["ns"] > self.last] for who, had in rows.items()}
        self.runs = {row["answer"]["run"] for had in self.before.values() for row in had}
        self.numbers = dict(every=files["meta"]["every"], panic_unsure_ms=round((self.seen - self.panic) / 1e6, 1))
        # Each step of the program at the desk with each point. One that was refused was asked for again: the last time counts.
        self.points, self.at = {}, {}
        for one in files["keeper"]:
            if "point" in one:
                self.points.setdefault(one["point"], {})[one["what"]] = one["ns"]
            else:
                self.at.setdefault(one["what"], one["ns"])
        self.whole = {n: at for n, at in self.points.items() if at.get("ready", self.panic) < self.panic}

    def seconds(self, begin, end):
        return round((end - begin) / 1e9, 2)

    def callers(self):
        for who, had in self.before.items():
            if not had or had[-1]["ns"] < self.asked - 1e9:
                yield "silent_before", f"the {who} caller had no answer in the second before the order to crash"
        if len(self.runs) != 1:
            yield "started_before", "the machine started more than once before the crash"
        if self.at.get("lost", self.panic) < self.panic:
            yield "lost_before", "the program took the machine for lost before the crash"
        self.numbers["answered_on_ms"] = round(max(0, self.last - self.panic) / 1e6, 1)
        if self.answers_on:
            yield "answered_on", f"within {STOPPED} s after the panic was seen the machine did not stop, or it answered again"
        if any(row.get("asked", 0) > row["ns"] for who in ("old", "new") for row in self.files[who]):
            yield "wrong_times", "an answer came before its question"

    def cost(self):
        """What the points cost before the crash, as a caller sees it."""
        begun = [at for at in self.points.values() if at["asked"] < self.asked]
        self.numbers.update(points=len(self.whole), points_failed=sum(at.get("failed", self.asked) < self.asked for at in begun))
        pulse, windows = self.files["pulse"], [(at["asked"], at["ready"]) for at in self.whole.values()]
        if pulse[0] > self.steps[BEGUN]:
            raise Incomplete("the pulse began too late")
        still, other = pauses(pulse, windows, self.steps[BEGUN], self.asked)
        self.numbers.update(still_ms=still, otherwise_most_ms=other)
        if still:
            took = [self.seconds(*window) for window in windows]
            self.numbers.update(still_middle_ms=round(statistics.median(still), 1), still_most_ms=max(still),
                                ready_middle_s=round(statistics.median(took), 2), ready_most_s=max(took))
        return ()

    def silence(self):
        """From the last answer before the crash to the first one with the memory of before. In all, and for each caller."""
        right = {who: [row for row in had if row["answer"]["run"] in self.runs] for who, had in self.after.items()}
        self.first = min((had[0] for had in right.values() if had), key=lambda row: row["ns"], default=None)
        self.numbers["went_on"] = bool(self.first)
        if not self.first:
            yield "not_back", self.files.get("stopped", "").strip() or "nothing answered with the memory of before"
            return
        if wrong := sum(len(had) - len(right[who]) for who, had in self.after.items()):
            yield "started_anew", f"{wrong} answers came from a machine that began anew"
        if self.answers_on:
            return
        begun = sorted(row["asked"] for row in self.files["new"] if "asked" in row)
        slept = max((b - a for a, b in zip(begun, begun[1:]) if b > self.last and a < self.first["ns"]), default=0)
        if slept > QUIET * 1e9:
            yield "caller_slept", f"for {slept / 1e9:.2f} s of the silence nobody began to ask, so it may have been shorter"
        self.numbers["silent_s"] = self.seconds(max(had[-1]["ns"] for had in self.before.values()), self.first["ns"])
        for who, had in right.items():
            if had:
                self.numbers[f"{who}_silent_s"] = self.seconds(self.before[who][-1]["ns"], had[0]["ns"])
        if right["new"]:
            self.numbers["first_took_s"] = self.seconds(right["new"][0]["asked"], right["new"][0]["ns"])
        self.numbers["same_boot_id"] = self.first["answer"]["boot"] == self.before["new"][-1]["answer"]["boot"]

    def program(self):
        """What the time after the crash went to when a program started the machine from a point, and from which."""
        if not self.plain:
            return
        used = next(one["point"] for one in self.files["keeper"] if one["what"] == "starts")
        newest = max(n for n, at in self.points.items() if at.get("ready", self.at["lost"]) < self.at["lost"])
        if used != newest:
            yield "not_the_last_point", f"point {newest} was ready and point {used} was used"
        if self.first["ns"] < self.at["lost"]:
            yield "early", "the machine answered before the program had taken it for lost"
        self.numbers.update(
            point_age_s=self.seconds(self.points[used]["asked"], self.panic), noticed_s=self.seconds(self.panic, self.at["lost"]),
            started_s=self.seconds(self.at["lost"], self.at["runs"]), routed_s=self.seconds(self.at["runs"], self.at["routed"]),
            after_notice_s=self.seconds(self.at["lost"], self.first["ns"]))
        if self.first["ns"] < self.at["lost"]:  # Then it is not known what ended the silence.
            for key in ("silent_s", "old_silent_s", "new_silent_s", "first_took_s", "after_notice_s"):
                self.numbers.pop(key, None)

    def memory(self):
        looks = {row["when"]: row["answer"] for row in self.files["looks"]}
        if next(row["ns"] for row in self.files["looks"] if row["when"] == "after") < self.first["ns"]:
            yield "looked_early", "the machine was asked what it remembers before it had answered again"
        if {one["run"] for one in looks.values()} != self.runs or looks["after"]["still"] != looks["before"]["still"]:
            yield "wrong_memory", "the memory that never changes is another one after the crash"
        knows = looks["after"]["knows"]
        self.numbers["answers_gone"] = sum(not any(begin <= row["answer"]["q"] <= end for begin, end in knows.get(who, []))
                                           for who, had in self.before.items() for row in had)

    def writes(self):
        """A line that a caller heard of was synced to the disk before, and so was each one below it. The sum that came with the
        answer says whether all of them are there."""
        heard = {row["answer"]["line"]: row["answer"] for had in self.before.values() for row in had if row["answer"]["line"]}
        last, new, old = max(heard), self.files["lines-new"], self.files["lines-old"] if self.plain else {}

        def whole(lines):
            sums = chains(lines)
            return max((n for n, answer in heard.items() if sums.get(n) == answer["chain"]), default=0)

        known = {**(old if whole(old) == last else {}), **{n: answer["mark"] for n, answer in heard.items()}}
        rest = range(whole(new) + 1, last + 1)
        gone = [n for n in rest if n not in new or n in known and new[n] != known[n]]
        self.numbers["writes_gone"] = len(gone)
        if gone and gone != list(range(gone[0], last + 1)):
            yield "wrong_lines", "lines are missing on the machine's disk that are not its last ones"
        elif unsure := [n for n in rest if n in new and n not in known]:
            yield "unsure_lines", f"{len(unsure)} lines are on the machine's disk and may not be the ones that were there"
        if self.plain:
            self.numbers["writes_on_old_disk"] = sum(n <= whole(old) for n in gone)
            if whole(old) != last:
                yield "old_disk", f"the first machine's own disk has all lines up to {whole(old)}, and a caller had heard of {last}"

    def connection(self):
        """The connection that was open at the crash. Each round is watched for the same time, and what comes later counts for
        nothing: then the round itself tidies up."""
        over = self.seen + WATCHED * 1e9
        if self.steps[OVER] < over:
            raise Incomplete(f"nobody watched for {WATCHED} s")
        end = next((row for row in self.files["old"] if "error" in row and row["ns"] <= over), None)
        said = [row["ns"] for row in self.after["old"] if row["ns"] <= over]
        self.numbers["old_went_on"] = False
        if end and end["ns"] < self.asked:
            yield "ended_before", "the open connection had ended before the crash"
        elif end:
            self.numbers.update(old_ended_s=self.seconds(self.panic, end["ns"]), old_ended=end["error"])
        elif said and said[-1] > over - 5e9:
            self.numbers["old_went_on"] = True
        else:
            self.numbers["old_waited_s"] = self.seconds(said[-1] if said else self.panic, over)

    def names(self):
        """What is new for whoever goes by the machine's id, its address or the public port. And is it the machine that we mean?"""
        begin, end, there = self.files["begin"], self.files["end"], self.files["meta"]["b" if self.plain else "a"]["worker"]
        nets = [[one["address"] for one in ends["machine"]["shape"]["devices"] if one.get("address")] for ends in (begin, end)]
        if not all(nets):
            raise Incomplete("the addresses of the machine are not there")
        self.numbers.update(same_id=begin["machine"]["id"] == end["machine"]["id"], same_address=nets[0] == nets[1],
                            same_port=all(begin["port"][key] == end["port"][key] for key in ("address", "port")))
        if end["port"]["to"]["machine"] != end["machine"]["id"]:
            yield "wrong_port", "the public port does not lead to the machine that is taken for the one that went on"
        if end["machine"]["on"] != there:
            yield "wrong_worker", f"the machine is on {end['machine']['on']} and not on {there}"


def judge(files):
    """The faults, each with a name and what shows it, and the numbers. Raises Incomplete when the server did not panic. From
    there on a round counts. What cannot be said of it is a fault too, and takes away no other number."""
    if not files["crash"].get("panic") or not any(row["what"] == "crashed" for row in files["steps"]):
        raise Incomplete("the server did not crash")
    case, faults = Case(files), []
    parts = [case.callers, case.cost, case.silence, case.program, case.memory, case.writes, case.connection, case.names]
    for does in parts:
        try:
            faults += does()
        except (Incomplete, *MISSING) as error:
            why = str(error) if isinstance(error, Incomplete) else f"{type(error).__name__}: {error}"
            faults.append((f"no_{does.__name__}", f"this cannot be said of the round: {why}"))
        if does == case.silence and not case.numbers.get("went_on"):
            break
    if "stopped" in files and case.numbers.get("went_on"):
        faults.append(("stopped", files["stopped"].strip()))
    return faults, case.numbers


def read(folder):
    files = dict(steps=[], keeper=[], looks=[], crash={})
    for name in (*FILES, "stopped.txt"):
        if (folder / name).exists() or name in ("meta.json", "old.jsonl", "new.jsonl"):
            said, (stem, kind) = (folder / name).read_text(), name.rsplit(".", 1)
            files[stem] = said if kind == "txt" else json.loads(said) if kind == "json" else [json.loads(x) for x in said.splitlines()]
    for name in LINES:
        if (folder / name).exists():
            files[name[:-4]] = lines_of((folder / name).read_text())
    pulse = [line.split() for line in (folder / "pulse.txt").read_text().splitlines() if line[0] != "e"]
    if [int(number) for number, _ in pulse] != list(range(1, len(pulse) + 1)):
        raise Incomplete("a number of the pulse is missing")
    files["pulse"] = [int(ns) for _, ns in pulse]
    return files


def same_programs(text, meta):
    """three.sh lays the sums of the programs beside a round with our release when it is over, so the round's own list lacks them."""
    said = {side["worker"]: side["programs"] for side in (meta["a"], meta["b"])}
    laid = [(int(n), name, digest) for _, n, name, digest in map(str.split, text.splitlines())]
    if meta["plain"] or sorted(one[:2] for one in laid) != sorted(THERE) or \
            any(said[f"worker-{n}"].get(name) != digest for n, name, digest in laid if n > 1):
        raise Incomplete(f"{PROGRAMS} is not of this round")


APART = "The servers' own journals are not in this folder yet. No number is read from them:"


def look(folder):
    """What the files of a round say: 0, 1, 2 or 3 as at the top, the names of its faults, all of it in words, and the numbers."""
    folder = Path(folder)
    try:
        sums = dict(reversed(line.split("  ")) for line in (folder / "SHA256SUMS").read_text().splitlines())
        there = {p.name for p in folder.iterdir()}
        apart = sorted(name for name in sums.keys() - there if name.startswith("journal-"))
        if other := (sums.keys() ^ there) - {"SHA256SUMS", PROGRAMS, *apart}:
            raise Incomplete(f"the list of the files and the files differ: {' '.join(sorted(other))}")
        for name, digest in sums.items():
            if name not in apart and hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
                raise Incomplete(f"{name} was changed")
        if (folder / "faults.txt").read_text().strip():
            return 3, [], f"INVALID {folder.name}: a server died of the computer under it", {}
        if (folder / "broke_off.txt").exists():
            raise Incomplete((folder / "broke_off.txt").read_text().strip())
        files = read(folder)
        if (folder / PROGRAMS).exists():
            same_programs((folder / PROGRAMS).read_text(), files["meta"])
        faults, numbers = judge(files)
    except (Incomplete, *MISSING) as error:
        return 2, [], f"INCOMPLETE {folder.name}: {error if isinstance(error, Incomplete) else f'{type(error).__name__}: {error}'}", {}
    names = sorted({name for name, _ in faults})
    verdict = "COUNTED" if not faults else "NOT BACK" if "not_back" in names else "FAULTS"
    lines = [f"{verdict} {folder.name}{': ' + ' '.join(names) if faults else ''}", *(f"  {name}: {why}" for name, why in faults)]
    if apart:
        lines.append(f"  {APART} {' '.join(apart)}")
    return 1 if faults else 0, names, "\n".join(lines), numbers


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
    r.add_argument("--from", dest="source", required=True)
    r.add_argument("--to", required=True)
    r.add_argument("--every", type=int, required=True)
    r.add_argument("--part", type=float, required=True)
    r.add_argument("--plain", action="store_true")
    r.add_argument("--list", action="store_true")
    r.add_argument("--points", type=int)
    r.add_argument("--desk", default="63")
    c = does.add_parser("check")
    c.add_argument("folders", nargs="+", type=Path)
    args = p.parse_args()
    if args.what == "check":
        return max(check(folder) for folder in args.folders)
    if args.list and not args.plain:
        p.error("--list is for --plain: with our build no machine is started from a point")
    if not (args.source.isdigit() and args.to.isdigit() and elsewhere.virtual()):
        p.error("only virtual servers of tests/qemu/server.sh: the machine's port is open to everybody who can reach them")
    os.umask(0o077)
    return run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
