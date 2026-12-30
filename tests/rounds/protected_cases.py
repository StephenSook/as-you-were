#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What `vx node get` says at the line "Protected" in ten cases, at each of the three control nodes, held against a plan from before.

The plan is protected_cases.json: for each case what is done, the whole sentence that vx has to show, whether there may be a yes
at all, and what counts as red. A round takes a copy of it along, and the judge refuses a round with another plan than the one here.

  protected_cases.py run <folder> --from <server> --to <server> [--desk <server>]
        Plays all of them once, with the raw output in the new folder. A server is a number of tests/qemu/server.sh. Machines come and
        go on `--to`, which crashes once. From `--from` our second Linux is taken off at the end: the servers are of no use afterwards.
        When the control node that leads is on `--to`, the two are named the other way round. `--desk` is where vx is (63).
  protected_cases.py check <folder>...
        What the raw output shows, counted again from the files.

Meanwhile a program at the desk asks about both servers all the time, by each control node (answers-*.jsonl), and one on each server
asks `raise status` every two seconds (status-*.jsonl). Each time that it is asked raise looks anew, so what the worker reads of it is
never old here. cases.jsonl has a line for each case: when it was ordered and when it was
taken back, what the servers said of it themselves (`state`), and what `vx node get` showed, each time that it was asked.

It says PASS, or FAIL with the name of each fault, or INCOMPLETE when a case did not come about: then it shows nothing, neither good
nor bad. Exit code: 0, 1 or 2, and 3 when a server died of the computer under it. It is 4 when a file may hold a key of a server
(key_search.py): then nobody else may see the folder.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]

import cluster  # noqa: E402
import elsewhere  # noqa: E402
import protected  # noqa: E402
from elsewhere import Incomplete, Listens, now, on, part  # noqa: E402

PLAN = HERE / "protected_cases.json"
NEVER, SINCE = "never", "asked after the order"
SWITCH = "/etc/raise/grow"
OFF = f"raise grow is switched off here ({SWITCH} says off)"
UNITS = "raise-arm.service raise-watch.service raise-watch.timer"
FIND_RAISE = "for at in /usr/lib/raise/raise /root/raise/programs/raise; do [ ! -x $at ] || break; done; $at"
# What a server says of itself: one word or number for each question.
STATE = """python3 -I - <<'EOF'
import json, os, pathlib, subprocess
def text(at):
    try: return pathlib.Path(at).read_text().strip()
    except OSError: return None
def shell(line): return subprocess.run(line, shell=True, capture_output=True, text=True).stdout.strip()
print(json.dumps(dict(boot=text("/proc/sys/kernel/random/boot_id"), after_a_crash=os.path.exists("/proc/vmcore"),
    loaded=text("/sys/kernel/kexec_crash_loaded"), told=text("/run/raise/server.json"), switch=text("/etc/raise/grow"),
    worker=shell("systemctl show --property ActiveState --value virtax-worker"), raise_is_there=os.path.exists("/usr/lib/raise"),
    monitors=shell("pgrep -c virtax-vmm"))))
EOF"""
FILES = ("meta.json", "cases.jsonl", "answers-to.jsonl", "answers-from.jsonl", "status-to.jsonl", "status-from.jsonl", "faults.txt")


# ---- The round, from outside of the servers.

class Cases(protected.Round):
    def run(self):
        source, target = part(self.source, "facts"), part(self.target, "facts")
        leader = self.vx("node", "list")["leader"]
        if leader == target["control"]:
            self.source, self.target, source, target = self.target, self.source, target, source
        self.meta = dict(utc=time.strftime("%FT%TZ", time.gmtime()), to=target, by=source, leader=leader, tree=elsewhere.tree(),
                         virtax=on(self.desk, "vx version").strip(), plan=hashlib.sha256(PLAN.read_bytes()).hexdigest())
        for one in (source, target):
            if one["second"] != "1" or not one["keeps"]:
                raise Incomplete(f"the server of {one['worker']} has no second Linux of ours that brings machines back")
        if there := self.vx("machine", "list")["machines"]:
            raise Incomplete(f"there are machines that are not of this round: {' '.join(one['id'] for one in there)}")
        self.workers = {self.target: target["worker"], self.source: source["worker"]}
        self.plan = {one["name"]: one for one in json.loads(PLAN.read_text())["cases"]}
        code = protected.ASKS.read_text()
        for server, name in ((self.target, "to"), (self.source, "from")):
            self.listening.append(Listens(self.desk, "asks", self.workers[server], *map(cluster.address, (1, 2, 3)),
                                          path=self.folder / f"answers-{name}.jsonl", code=code))
            self.look(server, name, 0)
        self.on_the_target(self.target)
        self.on_the_other(self.source)

    def look(self, server, name, number):
        """Has raise asked on a server, in the Linux that runs there now."""
        path = self.folder / f"status-{name}.{number}.jsonl"
        self.listening.append(Listens(server, "status", path=path, code=protected.ASKS.read_text()))

    def words(self, worker):
        """What vx shows a person of a worker, at each control node: its exit code and all of its text."""
        said = []
        for number in (1, 2, 3):
            line = f"VIRTAX_API={cluster.address(number)} timeout 10 vx node get {worker} 2>&1; echo \"code $?\""
            shown, _, code = on(self.desk, line, 30).rstrip().rpartition("code ")
            said.append(dict(ns=now(), control=number, code=int(code), text=shown))
        return said

    def case(self, name, server, ordered, **more):
        """Asks until all three say what the plan has, or its time is over. All that they said is kept. What stands in `more` is asked
        at the end, when it is something that can be asked."""
        plan, shown, given = self.plan[name], [], now()
        self.step(f"case {name}")
        end = time.monotonic() + plan["within"]
        while True:
            shown.append(self.words(self.workers[server]))
            if all(fits(plan["says"], one) for one in shown[-1]) or time.monotonic() > end:
                break
            time.sleep(1)
        time.sleep(5)  # And a moment later still, so that it was no word in passing.
        shown.append(self.words(self.workers[server]))
        over, state = now(), json.loads(on(server, STATE, 60))
        state.update({key: value() if callable(value) else value for key, value in more.items()})
        self.save("cases.jsonl", dict(case=name, server="to" if server == self.target else "from", ordered=ordered, given=given, over=over,
                                      state=state, shown=shown))

    def machine_there(self, server, name, *words):
        """One more machine of this name, without waiting for it."""
        made = self.vx("machine", "create", *words, "--name", name, "--on", self.workers[server], seconds=120)["id"]
        self.made.append(("machine", "remove", made))
        return made

    def disk(self, name, *words):
        made = self.vx("disk", *words, "--name", name)["id"]
        self.made.append(("disk", "remove", made))
        self.until(f"the disk {name} is ready", lambda: self.vx("disk", "get", made)["ready"], 200)
        return made

    def gone(self, machine):
        """Takes a machine away before the round is over."""
        self.made.remove(("machine", "remove", machine))
        self.vx("machine", "stop", machine, "--force", fails=True)
        self.until("the machine is removed", lambda: self.vx("machine", "remove", machine, fails=True)[0] == 0, 60)

    def phase(self, machine, word="phase"):
        return lambda: self.vx("machine", "get", machine).get(word)

    def yes_of_one(self, server, seconds):
        """Waits until each control node says yes, for the one machine that is there."""
        says, worker = self.plan["ready"]["says"], self.workers[server]
        self.until("a yes by each control node", lambda: all(fits(says, one) for one in self.words(worker)), seconds)

    def on_the_target(self, server):
        python = on(self.desk, "cat python.disk").strip()
        disk = self.disk("web", "copy", python)
        ordered = now()
        web = self.machine = self.vx("machine", "create", disk, "--name", "web", "--cpus", "1", "--memory", "512M",
                                     "--on", self.workers[server], "--", "sleep", "1000000", seconds=120)["id"]
        self.made.append(("machine", "remove", web))
        self.case("ready", server, ordered, web=self.phase(web))

        # Its disk is to be mounted under a file, and its init ends at that without a word to the worker.
        data, disk = self.disk("silent-data", "create", "1G"), self.disk("silent", "copy", python)
        silent = self.machine_there(server, "silent", disk, "--cpus", "1", "--memory", "512M", "--block",
                                    f"data={data}:/etc/passwd/data")
        self.case("silent", server, now(), silent=self.phase(silent), wanted=self.phase(silent, "wanted"))
        self.gone(silent)

        disk = self.disk("firmware", "create", "1G")
        firmware = self.machine_there(server, "firmware", disk, "--kind", "efi", "--cpus", "1", "--memory", "512M")
        self.case("firmware", server, now(), firmware=self.phase(firmware))
        self.gone(firmware)

        more = self.disk("more", "create", "1G")
        self.yes_of_one(server, 60)
        ordered = now()
        self.vx("machine", "plug", web, "block", "more", more)
        self.case("plugged", server, ordered, disks=lambda: json.dumps(self.vx("machine", "get", web)).count(more))

        on(server, "systemctl stop virtax-worker", 60)
        self.case("worker_gone", server, now(), web=self.phase(web))
        on(server, "systemctl start virtax-worker", 60)
        self.yes_of_one(server, 120)

        # What is not on the disk when Linux crashes is gone after it, and the word has to stand there then.
        on(server, f"install -d /etc/raise && echo off > {SWITCH} && sync {SWITCH} /etc/raise /etc", 60)
        before = self.boot()
        self.step("the crash is ordered")
        self.save("crash.json", self.crash())
        crashed = now()
        second = self.until("another Linux on the server", lambda: (at := self.boot()) not in ("", before) and at, 300)
        self.look(server, "to", 1)
        self.case("switched_off", server, crashed, web=self.phase(web), before=before)

        ordered = now()
        grown = on(server, f"rm {SWITCH}; {FIND_RAISE} grow 2>&1; echo \"code $?\"", 200)
        self.case("switched_on", server, ordered, web=self.phase(web), grown=grown, before=second)

    def restarted(self, server, number=None):
        """Starts a server again as usual and waits until its worker is there. With a number raise is asked there from then on."""
        before = self.boot_of(server)
        try:
            on(server, "systemctl reboot", 30)
        except (RuntimeError, subprocess.TimeoutExpired):
            pass  # The connection ends with the server.
        self.until("another Linux on the server", lambda: self.boot_of(server) not in ("", before), 300)
        came = now()
        if number:
            self.look(server, "from", number)
        self.until("the cluster hears the worker", lambda: self.health(self.workers[server]) == "alive", 120)
        return came, before

    @staticmethod
    def boot_of(server):
        try:
            return on(server, "cat /proc/sys/kernel/random/boot_id", 10).strip()
        except (RuntimeError, subprocess.TimeoutExpired):
            return ""

    def on_the_other(self, server):
        on(server, f"systemctl mask {UNITS} 2>&1", 60)
        # Not asked there yet: whoever asks raise has it look.
        came, before = self.restarted(server)
        self.case("not_looked", server, came, before=before)
        on(server, f"systemctl unmask {UNITS} 2>&1; systemctl daemon-reload", 60)
        ordered = now()
        on(server, "systemctl start raise-arm.service raise-watch.timer", 400)
        self.look(server, "from", 1)
        self.case("looked", server, ordered)
        removed = on(server, "bash /root/raise/tree/raise/install/remove.sh 2>&1; echo \"code $?\"", 400)
        ordered = now()
        _, before = self.restarted(server, 2)
        self.case("without", server, ordered, before=before, removed=removed[-300:])

    def end(self):
        elsewhere.Round.end(self)
        for name in ("to", "from"):
            with (self.folder / f"status-{name}.jsonl").open("w") as file:
                for piece in sorted(self.folder.glob(f"status-{name}.*.jsonl")):
                    file.write(piece.read_text())
                    piece.unlink()
        (self.folder / PLAN.name).write_bytes(PLAN.read_bytes())


# ---- What the output shows.

def line_of(text):
    """What vx shows at "Protected", or none when it shows no such line."""
    found = re.findall(r"^ *Protected: (.*?) *$", text, re.MULTILINE)
    if len(found) > 1:
        raise ValueError(f"vx shows that line {len(found)} times")
    return found[0] if found else None


def fits(says, shown):
    """Whether this is what the plan has: the same sentence with some number of seconds, or no such line, and exit code 0."""
    line = line_of(shown["text"])
    if shown["code"] or says is None or line is None:
        return shown["code"] == 0 and says is None and line is None and "Name:" in shown["text"]
    return re.fullmatch(re.escape(says).replace(re.escape("{s}"), r"\d+"), line) is not None


# What the servers have to have said themselves, or the case did not come about.
CAME_ABOUT = {
    "ready": lambda s: s["web"] == "running" and s["loaded"] == "1",
    "silent": lambda s: s["silent"] != "running" and s["wanted"] == "running",
    "firmware": lambda s: s["firmware"] == "running",
    "plugged": lambda s: s["disks"] > 0,
    "worker_gone": lambda s: s["worker"] not in ("active", "activating") and int(s["monitors"]) >= 1,
    "switched_off": lambda s: (s["after_a_crash"] and s["boot"] != s["before"] and s["switch"] == "off" and s["loaded"] == "0"
                               and s["web"] == "running"),
    "switched_on": lambda s: (s["after_a_crash"] and s["boot"] == s["before"] and s["switch"] is None and s["loaded"] == "1"
                              and s["web"] == "running"),
    "not_looked": lambda s: s["boot"] != s["before"] and s["told"] is None and s["raise_is_there"],
    "looked": lambda s: s["told"] is not None and s["loaded"] == "1",
    "without": lambda s: s["boot"] != s["before"] and not s["raise_is_there"] and s["loaded"] == "0",
}


def judge(files, plan):
    """The faults, each with a name and what shows it, and the numbers. Raises Incomplete."""
    cases, faults = {one["case"]: one for one in files["cases"]}, []
    wanted = [one["name"] for one in plan["cases"]]
    if [one["case"] for one in files["cases"]] != wanted:
        raise Incomplete(f"not the cases of the plan, each of them once: {[one['case'] for one in files['cases']]}")
    for name, one in cases.items():
        if not CAME_ABOUT[name](one["state"]):
            raise Incomplete(f"the case {name} did not come about: {json.dumps(one['state'])}")
    table, numbers = {}, {}
    for case in plan["cases"]:
        name, one = case["name"], cases[case["name"]]
        last = one["shown"][-1]
        if [shown["control"] for shown in last] != [1, 2, 3]:
            raise Incomplete(f"in the case {name} not every control node was asked")
        for shown in last:
            if not fits(case["says"], shown):
                faults.append(("another_sentence", f"{name}, by control node {shown['control']}, exit code {shown['code']}: "
                               f"{line_of(shown['text'])!r} and not {case['says']!r}"))
        table[name] = [line_of(shown["text"]) for shown in last]
        if case["yes"] == NEVER:
            for shown in (shown for all_three in one["shown"] for shown in all_three):
                if (line_of(shown["text"]) or "").startswith("yes"):
                    faults.append(("wrong_yes", f"{name}, by control node {shown['control']}: {line_of(shown['text'])}"))
        # A call that was on its way when a machine was ordered may still be right without it. After the end of something none is.
        since = one["ordered" if case["yes"] == NEVER else "given"]
        rows = [row for row in files[f"answers-{one['server']}"] if since < row["ns"] - row["took"] * 1e9 and row["ns"] < one["over"]]
        said = [row for row in rows if row["protection"]]
        for row in said:
            if row["protection"]["answer"] != protected.YES:
                continue
            asked, machines = protected.asked_at(row), row["protection"].get("machines", 0)
            if case["yes"] == NEVER or asked is None or asked < one["ordered"] or machines != case["machines"]:
                faults.append(("wrong_yes", f"{name}, by control node {row['control'] + 1}: {json.dumps(row['protection'])}"))
        if len({row["control"] for row in rows}) != 3:
            raise Incomplete(f"in the case {name} not every control node was asked all the time")
        raised = [row for row in files[f"status-{one['server']}"] if one["ordered"] < row["ns"] < one["over"]]
        if not raised and name != "not_looked":  # Whoever asks raise has it look, so there it is not asked.
            raise Incomplete(f"in the case {name} raise was not asked on the server")
        if name == "switched_off" and not any(OFF in line for line in raised[-1]["said"]):
            raise Incomplete(f"in the case {name} raise did not say that it is switched off: {raised[-1]['said']}")
        if case["says"] is not None and not said:
            raise Incomplete(f"in the case {name} no answer said anything of it")
        answered = [row["protection"]["answer"] for row in said]
        words = {word: answered.count(word) for word in (protected.YES, protected.NO, protected.NOT_KNOWN)}
        numbers[name] = dict(answers=len(rows), **words, no_line_or_no_answer=len(rows) - len(said))
    silent_calls = []
    for where in ("to", "from"):
        status = files[f"status-{where}"]
        for row in files[f"answers-{where}"]:
            if row["error"]:
                silent_calls.append(row)
            elif row["protection"] and row["protection"]["answer"] == protected.YES:
                before, after = ([one for one in status if (one["ns"] <= row["ns"]) is earlier] for earlier in (True, False))
                near = [one for one in before[-1:] + after[:1] if abs(one["ns"] - row["ns"]) < protected.NEAR]
                if len(near) == 2 and all(one["code"] != 0 for one in near):
                    faults.append(("yes_while_raise_says_no",
                                   f"of the server --{where}: {json.dumps(row['protection'])}, raise: {near[0]['said']}"))
    faults += [("unread", f"by control node {row['control'] + 1}: {row['error']}") for row in silent_calls
               if row["error"].startswith(protected.UNREAD)]
    begun = min(one["ordered"] for one in files["cases"])
    numbers["calls_without_an_answer"] = protected.without_an_answer(silent_calls, begun)
    return faults, dict(numbers, shown=table)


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
        digest = hashlib.sha256(PLAN.read_bytes()).hexdigest()
        if files["meta"]["plan"] != digest or hashlib.sha256((folder / PLAN.name).read_bytes()).hexdigest() != digest:
            raise Incomplete("it was played by another plan than the one here")
        faults, numbers = judge(files, json.loads(PLAN.read_text()))
    except (Incomplete, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        return 2, [], f"INCOMPLETE {folder.name}: {error if isinstance(error, Incomplete) else f'{type(error).__name__}: {error}'}", None
    names = sorted({name for name, _ in faults})
    lines = [f"{'FAIL' if faults else 'PASS'} {folder.name}{': ' + ' '.join(names) if faults else ''}"]
    lines += [f"  {name}: {why}" for name, why in faults[:20]]
    return 1 if faults else 0, names, "\n".join(lines), numbers


def check(folder):
    code, _, words, numbers = look(folder)
    print(words)
    for name, shown in (numbers or {}).pop("shown", {}).items():
        print(f"  {name}: {shown[0] if len(set(shown)) == 1 else shown}")
    if numbers:
        print("  " + json.dumps(numbers))
    return code


def main():
    os.umask(0o077)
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
        p.error("only virtual servers of tests/qemu/server.sh: one of them is left without its second Linux")
    return protected.play(Cases(args.folder, args), check)


if __name__ == "__main__":
    sys.exit(main())
