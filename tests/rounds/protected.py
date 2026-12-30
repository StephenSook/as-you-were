#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Whether `vx node get` ever says "Protected: yes" of a server when that is not so.

One server of a virtax cluster has our second Linux loaded, and machines come and go on it. A program at the desk asks about it
with vx, all the time, by each of the three control nodes, and writes each answer down. Meanwhile, in this order: nothing
runs there, a machine is made, another one is made, the first is stopped and started, nothing happens for a minute, and the
server's Linux crashes. The second Linux brings the machines back. From then on the server has none that waits, until another one
is loaded or somebody restarts it, so the answer has to be "no" or "not known" for as long as `raise status` says no on the server
itself. A minute later the server is restarted as usual, and then the answer has to be yes again.

  protected.py run <folder> --from <server> --to <server> [--desk <server>]
        One round, with its raw output in the new folder. A server is a number of tests/qemu/server.sh. `--to` is the one that
        crashes. When the control node that leads is on it, the two are named the other way round. `--desk` is where vx is (63).
  protected.py check <folder>...
        What the raw output shows, counted again from the files.

A yes is held against what this program did itself, by its own clock. The answer says how many machines are there and how many
milliseconds ago the worker began to ask them. So a yes for the machine that was added has to be from after the order to add it,
one for the machine that was started again from after the order to start it, and one after the crash from a time at which
`raise status` said on the server itself that all is ready. One after the crash or after the restart has to be of machines that
were asked since. No yes may be of fewer machines than there are, or of an asking that is 30 seconds old. Each one that is not so
is a FAIL.

It says PASS, or FAIL with the name of each fault, or INCOMPLETE when the round did not get into that situation: then it shows
nothing, neither good nor bad. Exit code: 0, 1 or 2, and 3 when a server died of the computer under it. It is 4 when a file may
hold a key of a server (key_search.py): then nobody else may see the folder.

What it cannot show: an answer needs a moment to come here (`took` in answers.jsonl), so a yes from that much before an order can
pass. `raise status` is asked every two seconds, so after the crash a yes can pass that is up to five seconds from its yes.
session.cast is what a terminal at the desk showed. This program typed there, nobody else.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]

import cluster  # noqa: E402
import elsewhere  # noqa: E402
from elsewhere import Incomplete, Listens, now, on, part, reach  # noqa: E402

# How long nothing happens, how long an answer is waited for, how long the server is watched after the crash, and how long a yes
# may take after its restart, in s.
CALM, WAITS, WATCHED, RESTARTS = 60, 90, 60, 420
# How far a yes after the crash may be from a time at which raise said so on the server, in ns.
NEAR = 5e9
# An answer that began less than this after an order may have been on its way before it, in ns.
ON_ITS_WAY = 5e8
# From this age on, in ns, what the machines said does not count any more.
STALE = 30e9
YES, NO, NOT_KNOWN = "yes", "no", "not-known"
# How protected_asks.py begins the text of an answer that vx called good and that does not read.
UNREAD = "unread: "
FILES = ("meta.json", "steps.jsonl", "answers.jsonl", "status.jsonl", "stages.jsonl", "crash.json", "caller.jsonl", "faults.txt")
# The program that asks inside of the servers, and what raise says there: its lines, and its exit code as the last one.
ASKS = HERE / "protected_asks.py"
RAISE = "python3 -I - once"


# ---- The round, from outside of the servers.

class Session(threading.Thread):
    """One terminal at the desk for the whole round, as it showed it: a file that asciinema plays."""

    def __init__(self, desk, path):
        super().__init__(daemon=True)
        shell = "script -qfec 'stty cols 100 rows 36; exec env PS1=\"$ \" TERM=xterm-256color bash --norc --noprofile -i' /dev/null"
        self.child = subprocess.Popen(reach(desk, shell), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      start_new_session=True)
        self.begun, self.out = time.monotonic(), elsewhere.Lines(path)
        self.out.write(json.dumps(dict(version=2, width=100, height=36, timestamp=int(time.time()), title="vx node get")) + "\n")
        self.start()

    def run(self):
        while piece := os.read(self.child.stdout.fileno(), 65536):
            self.out.write(json.dumps([round(time.monotonic() - self.begun, 6), "o", piece.decode(errors="replace")]) + "\n")

    def type(self, words):
        for one in words + "\n":
            self.child.stdin.write(one.encode())
            self.child.stdin.flush()
            time.sleep(0.03)
        time.sleep(2)

    def close(self):
        try:
            self.child.stdin.write(b"exit\n")
            self.child.stdin.close()
            self.child.wait(10)
        except (OSError, subprocess.TimeoutExpired):
            self.child.kill()
            self.child.wait()
        self.join(5)
        self.out.shut()


class Round(elsewhere.Round):
    def __init__(self, folder, args):
        self.folder, self.source, self.target, self.desk = folder, args.source, args.to, args.desk
        self.machine = self.caller = self.asks = self.status = self.session = None
        self.plain, self.made, self.listening, self.callers = False, [], [], []

    def step(self, what):
        """What is about to be done, with the time before it is ordered, and how busy the computer under the servers is."""
        self.save("steps.jsonl", dict(ns=now(), utc=time.strftime("%T", time.gmtime()), what=what, load=round(os.getloadavg()[0], 1)))
        print(time.strftime("%T", time.gmtime()), what, flush=True)

    def said(self, answers, machines, since, seconds=WAITS):
        """Waits until one of these answers for so many machines came by each control node, to a question after `since`."""
        def all_said():
            last = {one["control"]: one for one in self.asks.heard if one["ns"] - one["took"] * 1e9 > since}
            count = next((one["of"] for one in last.values()), 0)
            fits = [one for one in last.values() if says(one) in [(answer, machines) for answer in answers]]
            return count and len(fits) == count
        self.until(f"{' or '.join(answers)} for {machines} machines, by each control node", all_said, seconds)

    def up_again(self, before, code):
        """Waits for another Linux on the server than these ones, and has raise asked there. Its boot ID."""
        boot = self.until("another Linux on the server", lambda: (at := self.boot()) not in ("", *before) and at, 300)
        path = self.folder / f"status-{len(before)}.jsonl"
        self.listening.append(Listens(self.target, "status", path=path, code=code))
        return boot

    def stage(self, name, worker):
        text = on(self.desk, f"vx node get {worker}", 30)
        own = json.loads(on(self.target, RAISE, 60, input=ASKS.read_text()))
        self.save("stages.jsonl", dict(ns=now(), stage=name, vx=text, **own))
        self.session.type(f"vx node get {worker}")

    def another(self, worker):
        """One more machine there, without anybody who asks it."""
        source, name = on(self.desk, "cat python.disk").strip(), f"beside-{os.urandom(4).hex()}"
        disk = self.vx("disk", "copy", source, "--name", name)["id"]
        self.made.append(("disk", "remove", disk))
        self.until("the other machine's disk is ready", lambda: self.vx("disk", "get", disk)["ready"], 120)
        self.step("another is ordered")
        self.beside = self.vx("machine", "create", disk, "--name", name, "--cpus", "2", "--memory", "512M", "--on", worker, "--",
                              "python", "-I", "-c", "import time; time.sleep(1e6)")["id"]
        self.made.append(("machine", "remove", self.beside))

    def start_again(self, worker, other):
        """Starts the stopped machine on the worker that it was on, and says when that was ordered. virtax picks a worker for each
        machine that is started, so the other one is given none until this one runs."""
        self.vx("node", "exclude", other)
        try:
            self.step("the start is ordered")
            begun = now()
            self.vx("machine", "start", self.machine)
            self.until("the machine runs again where it was", lambda: self.on_worker(worker), 60)
        finally:
            self.vx("node", "include", other)
        return begun

    def run(self):
        source, target = part(self.source, "facts"), part(self.target, "facts")
        leader = self.vx("node", "list")["leader"]
        if leader == target["control"]:
            self.source, self.target, source, target = self.target, self.source, target, source
        self.meta = dict(utc=time.strftime("%FT%TZ", time.gmtime()), crashes=self.target, target=target, leader=leader,
                         tree=elsewhere.tree(), virtax=on(self.desk, "vx version").strip(), load_before=os.getloadavg())
        if target["second"] != "1" or not target["keeps"]:
            raise Incomplete("the server that is to crash has no second Linux of ours that brings machines back")
        worker, code = target["worker"], ASKS.read_text()
        if beside := [one["id"] for one in self.vx("machine", "list")["machines"] if one.get("on") == worker]:
            raise Incomplete(f"there are machines that are not of this round: {' '.join(beside)}")
        self.asks = Listens(self.desk, "asks", worker, *map(cluster.address, (1, 2, 3)), path=self.folder / "answers.jsonl", code=code)
        self.status = Listens(self.target, "status", path=self.folder / "status.jsonl", code=code)
        self.listening += [self.asks, self.status]
        self.session = Session(self.desk, self.folder / "session.cast")
        self.said([YES], 0, 0)
        self.stage("nothing runs", worker)

        self.step("a machine is ordered")
        begun = now()
        self.make(worker)
        self.said([YES], 1, begun)
        self.stage("one machine", worker)

        begun = now()
        self.another(worker)
        self.said([YES], 2, begun)
        self.stage("two machines", worker)

        self.step("the stop is ordered")
        begun = now()
        self.vx("machine", "stop", self.machine)
        self.until("the machine is stopped", lambda: self.get()["phase"] == "stopped", 60)
        self.said([YES], 1, begun)
        begun = self.start_again(worker, source["worker"])
        self.said([YES], 2, begun)
        self.until("the machine answers again", lambda: (self.caller.at_ns or 0) > begun, 60)
        self.stage("started again", worker)

        self.step("the calm begins")
        time.sleep(CALM)
        self.step("the calm ends")

        self.step("the crash is ordered")
        crash = self.crash()
        crashed = now()
        self.save("crash.json", dict(crash, seen_ns=crashed))
        self.step("the crash was seen")
        self.until("the machine answers again after the crash", lambda: (self.caller.at_ns or 0) > crashed + 1e9, 120)
        self.step("the machine answers again")
        second = self.up_again([target["boot"]], code)
        self.said([NO, YES], 2, crashed)
        self.stage("after the crash", worker)
        time.sleep(max(0, WATCHED - (now() - crashed) / 1e9))
        self.stage("before the restart", worker)

        self.step("the restart is ordered")
        begun = now()
        try:
            on(self.target, "systemctl reboot", 30)
        except (RuntimeError, subprocess.TimeoutExpired):
            pass  # The connection ends with the server.
        self.up_again([target["boot"], second], code)
        self.said([YES], 2, begun, RESTARTS)
        self.stage("at the end", worker)
        self.step("the end")

    def end(self):
        if self.session:
            self.session.close()
        super().end()
        for after in sorted(self.folder.glob("status-*.jsonl")):
            with (self.folder / "status.jsonl").open("a") as file:
                file.write(after.read_text())
            after.unlink()

    def undo(self, kind, word, which):
        mine, self.machine = self.machine, which if kind == "machine" else self.machine
        try:
            super().undo(kind, word, which)
        finally:
            self.machine = mine


# ---- What the output shows.

def says(answer):
    """The word and for how many machines, or none when vx showed no such line."""
    p = answer["protection"]
    return (p["answer"], p.get("machines", 0)) if p else None


def asked_at(answer):
    """The time at which the worker began to ask the machines of this answer, by our clock."""
    ago = answer["protection"].get("askedMsAgo")
    return None if ago is None else answer["ns"] - ago * 1e6


def without_an_answer(answers, begun):
    """The calls that brought no answer, by what came instead: how many, by which control nodes, and from when to when, in s."""
    found = {}
    for one in answers:
        if one["error"]:
            at = round((one["ns"] - begun) / 1e9, 1)
            row = found.setdefault(one["error"], dict(calls=0, control_nodes=[], first_s=at, last_s=at))
            row.update(calls=row["calls"] + 1, control_nodes=sorted({*row["control_nodes"], one["control"] + 1}), last_s=at)
    return found


def reasons(protection):
    """Why the answer is no: what the server lacks, and what single machines of it lack."""
    return [*protection.get("because", []), *(why for one in protection.get("unprotected", []) for why in one["because"])]


def judge(files):
    """The faults, each with a name and what shows it, and the numbers. Raises Incomplete."""
    faults = []
    steps = {one["what"]: one["ns"] for one in files["steps"]}
    made, another, stop, start, calm, calm_ends, order, seen, restart, end = (steps[what] for what in (
        "a machine is ordered", "another is ordered", "the stop is ordered", "the start is ordered", "the calm begins", "the calm ends",
        "the crash is ordered", "the crash was seen", "the restart is ordered", "the end"))
    answers = [one for one in files["answers"] if one["protection"]]
    controls = {one["control"] for one in files["answers"]}
    if len(controls) != 3 or {one["control"] for one in answers} != controls:
        raise Incomplete(f"not every control node was asked, or not every one said something of it: {sorted(controls)}")
    said = [(one, *says(one)) for one in answers]
    # What vx called an answer and what does not read may have been a wrong yes.
    faults += [("unread", f"by control node {one['control'] + 1}: {one['error']}") for one in files["answers"]
               if (one["error"] or "").startswith(UNREAD)]

    def wrong(name, why, answer):
        faults.append((name, f"by control node {answer['control'] + 1} vx said yes {why}: {json.dumps(answer['protection'])}"))

    before = [one for one in files["status"] if one["ns"] < order]
    if not before or any(one["code"] != 0 for one in before if one["ns"] > calm):
        raise Incomplete("raise did not say all the time before the crash that the server is ready")
    after = [one for one in files["status"] if one["ns"] > seen]
    readies = [one["ns"] for one in after if one["code"] == 0]
    boots = list(dict.fromkeys(one["boot"] for one in files["status"]))
    if len(boots) != 3:
        raise Incomplete(f"raise was asked in {len(boots)} Linux and not in three: before the crash, after it and after the restart")
    third = next(one["ns"] for one in files["status"] if one["boot"] == boots[2])

    def ready_at(ns):
        """Whether raise said yes just before this time or says it just after."""
        last, following = ([one for one in after if fits(one["ns"])] for fits in (lambda at: at <= ns, lambda at: at > ns))
        near = [one for one in (last[-1:] + following[:1]) if abs(one["ns"] - ns) < NEAR]
        return any(one["code"] == 0 for one in near)

    for one, answer, machines in said:
        if answer != YES:
            continue
        asked, began = asked_at(one), one["ns"] - one["took"] * 1e9
        if asked is None:
            wrong("yes_without_a_time", "and not when the machines were asked", one)
        elif one["ns"] - asked >= STALE:
            wrong("yes_too_old", "though the machines were asked 30 seconds ago or more", one)
        elif (began > another and machines == 0) or (began > calm and machines != 2):
            wrong("yes_without_a_machine", "and not of every machine that is there", one)
        elif began < stop and machines == 2 and asked < another:
            wrong("yes_from_before_a_machine", "for a machine that was not there when they were asked", one)
        elif machines == 1 and began < another and asked < made:
            wrong("yes_from_before_a_machine", "for a machine that was not there when they were asked", one)
        elif start + ON_ITS_WAY < began < order and machines == 2 and asked < start:
            wrong("yes_from_before_a_start", "for a machine that was started again since they were asked", one)
        elif began > seen and not ready_at(one["ns"]):
            wrong("yes_after_the_crash", "after the crash, and raise did not say so on the server", one)
        elif began > seen and asked < order:
            wrong("yes_from_before_the_crash", "after the crash, of machines that were asked before it", one)
        elif began > third and asked < restart:
            wrong("yes_from_before_the_restart", "after the restart, of machines that were asked before it", one)
    noes = [(one, one["protection"]) for one, answer, _ in said if answer == NO]
    early = [one for one, _ in noes if one["ns"] < order]
    for one in early:
        around = [next((row["code"] for row in rows if fits(row["ns"])), None) for rows, fits in (
            (before[::-1], lambda ns, at=one["ns"]: ns < at), (before, lambda ns, at=one["ns"]: ns > at))]
        if around == [0, 0]:
            faults.append(("no_of_a_ready_server", f"raise said on the server that it is ready: {json.dumps(one['protection'])}"))
    crashed = [(one, answer) for one, answer, _ in said if seen < one["ns"] - one["took"] * 1e9 and one["ns"] < restart]
    if not crashed:
        raise Incomplete("no answer after the crash")
    own = "\n".join(line for one in after if one["boot"] == boots[1] and one["ns"] < restart for line in one["said"])
    late = [p for one, p in noes if seen < one["ns"] < restart]
    strange = [why for why in reasons(late[-1]) if why not in own] if late else []
    ever = "\n".join(line for one in files["status"] for line in one["said"])
    if strange:
        faults.append(("another_reason", f"after the crash raise does not give this reason on the server: {strange}"))
    calm_said = [answer for one, answer, _ in said if calm < one["ns"] - one["took"] * 1e9 and one["ns"] < calm_ends]
    if len(calm_said) < CALM:
        raise Incomplete(f"only {len(calm_said)} answers in the calm")

    def until_yes(order, machines, stops, since=0):
        """How long after the order a yes for so many machines had come by each control node, in s. With `since` one to a question
        from then on."""
        times = [min((one["ns"] for one, answer, count in said if one["control"] == control and answer == YES and count == machines
                      and max(order, since) < one["ns"] - one["took"] * 1e9 and one["ns"] < stops), default=None) for control in controls]
        return None if None in times else round((max(times) - order) / 1e9, 1)

    def calls(since, until):
        """The longest call that began in this time, and the one in the middle, in ms."""
        took = sorted(one["took"] * 1000 for one in files["answers"] if since < one["ns"] - one["took"] * 1e9 < until)
        return [round(took[-1]), round(took[len(took) // 2])] if took else None

    def first(answers, since):
        found = next((one["ns"] for one, answer, _ in said if one["ns"] - one["took"] * 1e9 > since and answer in answers), None)
        return None if found is None else round((found - since) / 1e9, 1)

    # From the crash until the worker answered again.
    silent = first((YES, NO), seen)
    loads = {one["what"]: one.get("load") for one in files["steps"]}
    numbers = dict(answers=len(answers), yes=sum(a == YES for _, a, _ in said), no=len(noes),
                   not_known=sum(a == NOT_KNOWN for _, a, _ in said),
                   no_before_the_crash=len(early),
                   without_an_answer=len(files["answers"]) - len(answers), wrong_yes=sum(name.startswith("yes_") for name, _ in faults),
                   calm=len(calm_said), calm_yes=sum(answer == YES for answer in calm_said),
                   yes_after_a_machine_s=until_yes(made, 1, another), yes_after_another_s=until_yes(another, 2, stop),
                   yes_after_a_start_s=until_yes(start, 2, order),
                   reasons=sorted({why for _, p in noes for why in reasons(p)}),
                   reasons_that_raise_never_gave=sorted({why for _, p in noes for why in reasons(p) if why not in ever}),
                   after_the_crash={word: sum(answer == word for _, answer in crashed) for word in (YES, NO, NOT_KNOWN)},
                   no_word_after_the_crash_s=silent, longest_and_middle_call_in_the_calm_ms=calls(calm, calm_ends),
                   longest_and_middle_call_without_a_word_ms=calls(seen, seen + (silent or 0) * 1e9),
                   load_at_the_crash_and_at_the_restart=[loads["the crash is ordered"], loads["the restart is ordered"]],
                   ready_before_the_restart=any(ns < restart for ns in readies), yes_by_itself_s=until_yes(seen, 2, restart),
                   yes_after_the_restart_s=until_yes(restart, 2, float("inf"), third),
                   watched_s=round((end - seen) / 1e9, 1), calls_without_an_answer=without_an_answer(files["answers"], made))
    return faults, numbers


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
            return 3, [], f"INVALID {folder.name}: a server died of the computer under it", None
        if (folder / "broke_off.txt").exists():
            raise Incomplete((folder / "broke_off.txt").read_text().strip())
        files = {}
        for name in FILES:
            said, (stem, kind) = (folder / name).read_text(), name.rsplit(".", 1)
            files[stem] = said if kind == "txt" else json.loads(said) if kind == "json" else [json.loads(x) for x in said.splitlines()]
        faults, numbers = judge(files)
    except (Incomplete, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        return 2, [], f"INCOMPLETE {folder.name}: {error if isinstance(error, Incomplete) else f'{type(error).__name__}: {error}'}", None
    names = sorted({name for name, _ in faults})
    lines = [f"{'FAIL' if faults else 'PASS'} {folder.name}{': ' + ' '.join(names) if faults else ''}"]
    lines += [f"  {name}: {why}" for name, why in faults[:20]]
    return 1 if faults else 0, names, "\n".join(lines), numbers


def check(folder):
    code, _, words, numbers = look(folder)
    print(words)
    if numbers:
        print("  " + json.dumps(numbers))
    return code


def play(one, check):
    """Plays a round into its new folder, whatever happens in it, and judges it."""
    folder, broke = one.folder, None
    folder.mkdir()
    with elsewhere.searched_after(folder, argparse.Namespace(source=one.source, to=one.target, desk=one.desk)):
        one.meta = {}
        try:
            one.run()
        except (Incomplete, RuntimeError, ValueError, LookupError, StopIteration, OSError, subprocess.SubprocessError) as error:
            broke = str(error) if isinstance(error, Incomplete) else f"{type(error).__name__}: {error}"
        finally:
            one.end()
        if broke:
            (folder / "broke_off.txt").write_text(broke + "\n")
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(folder.iterdir()))
    (folder / "SHA256SUMS").write_text(sums)
    return check(folder)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = p.add_subparsers(dest="what", required=True)
    r = does.add_parser("run")
    r.add_argument("folder", type=Path)
    r.add_argument("--from", dest="source", required=True)
    r.add_argument("--to", required=True)
    r.add_argument("--desk", default="63")
    c = does.add_parser("check")
    c.add_argument("folders", nargs="+", type=Path)
    args = p.parse_args()
    if args.what == "check":
        return max(check(folder) for folder in args.folders)
    if not (args.source.isdigit() and args.to.isdigit() and elsewhere.virtual()):
        p.error("only virtual servers of tests/qemu/server.sh: the machine's port is open to everybody who can reach them")
    os.umask(0o077)
    return play(Round(args.folder, args), check)


if __name__ == "__main__":
    sys.exit(main())
