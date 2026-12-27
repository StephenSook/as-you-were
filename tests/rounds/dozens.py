# SPDX-License-Identifier: Apache-2.0
"""Crash one server under dozens of small machines. Each machine has the outside witness of run.py for itself: two connections of
its own, numbers that it writes to its disk before it confirms them, and what it holds in its memory. First each has a round
without a crash, then all have one round about the same crash. What memory is used stands in memory.jsonl.

With --takeover the server holds a second Linux of ours, and every machine has to go on. Without it all of them are gone.
Without --crash nothing is planted: that is how this program itself is tried, and it counts for nothing.

The callers all run on the computer under the server, as one program. So the times are those of a virtual server that shares its
processors with its callers, and they say nothing about a real one.

This only writes down what was asked and answered. dozens_judge.py reads that and gives the verdict."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, nullcontext
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import threading
import time
import traceback

import disks
from dozens_judge import expected, lines, report
from disks_judge import searched
from faults import catalog, new_seeds, schedule
from run import counted, locked_server
from session import ROUND
from stock import KEY, SMALL, region
from virtax import Rig, Told, recovery, session, startup
from witness import RECOVERY, Missing, clock, save

AT_ONCE = 6  # So many logins to the server at a time. Its sshd turns some away when ten have begun and are not finished.
LATER = 60  # seconds after the last round until all machines are asked once more, and the memory is read again
MEMORY = """import json, os
said = dict(line.split(":") for line in open("/proc/meminfo"))
machines = []
for pid in filter(str.isdecimal, os.listdir("/proc")):
    try:
        if open(f"/proc/{pid}/comm").read() == "virtax-vmm\\n":
            machines.append(int(dict(line.split(":") for line in open(f"/proc/{pid}/smaps_rollup") if line.count(":") == 1)["Pss"].split()[0]))
    except OSError:
        pass  # It has ended since the list was made.
print(json.dumps(dict({name: int(said[name].split()[0]) for name in ("MemTotal", "MemAvailable")}, monitors=len(machines),
                      monitors_pss=sum(machines))))
"""


class Crash(disks.Crash):
    """One order for all rounds. It goes out when a request of every caller is on its way."""

    def __init__(self, order, machines):
        super().__init__(order)
        self.both = threading.Barrier(machines, self.strike)


class Gated(Rig):
    """Of all that is asked of the server, only so much at once. The callers' own connections are not among it."""
    asks, ears = threading.Semaphore(AT_ONCE), threading.Semaphore(AT_ONCE // 2)

    def call(self, action, *args, timeout=120):
        with self.asks:
            return super().call(action, *args, timeout=timeout)

    def console(self, line):
        with self.ears:
            return super().console(line)


class Small(disks.Shared, Gated):
    """A machine with one processor, one disk and little memory."""

    def __init__(self, number, memory):
        super().__init__(number, os.getenv("AYW_SERVER"), "qemu")
        self.cpus, self.memory = 1, f"{memory}M"
        self.orders = self.orders.with_name("orders-dozens.jsonl")  # One crash there is many rounds.

    def make(self, owner, kind, *args, command=()):
        if kind == "machine":
            args = [self.memory if args[at - 1:at] == ("--memory",) else word for at, word in enumerate(args)]
        return super().make(owner, kind, *args, command=command)

    def described(self):
        """What virtax says of it. `waiting` has the reason when it would not outlive a crash now."""
        row = json.loads(self.again(self.vx, "machine", "get", self.machine, "--json"))
        return dict(id=row["id"], phase=row["phase"], waiting=row.get("waiting"), memory=row["shape"]["memory"], cpus=row["shape"]["cpus"])


def plan(takeover, crash, machines):
    """Two rounds for each machine, one before the crash and one through it."""
    def rounds(case, start):
        return [t for t in schedule(catalog(), new_seeds(machines), takeover, start=start) if t["case"] == case]
    return rounds("live", 1) + (rounds("panic", 1) if crash else rounds("live", machines + 1))


def used(root, rig, bound, when):
    """The server's memory in KiB as its Linux says it, the kept region in bytes as our module says it, and what the server's
    QEMU has of the memory of the computer under it. No answer is written down as that and ends nothing."""
    row = dict(when=when, at_ms=clock() // 1_000_000)
    try:
        row["server"] = json.loads(rig.again(rig.call, "ssh", shlex.join(["python3", "-I", "-c", MEMORY]), timeout=30))
        row["region"] = {name: value for name, value in region(rig).items() if name != "machines"}
        status = Path(f"/proc/{bound[1]['qemu_pid']}/status").read_text()
        row["qemu_kib"] = int(re.search(r"(?m)^VmRSS:\s+(\d+) kB$", status)[1])
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
        row["error"] = type(e).__name__
    save(root / "memory.jsonl", row)


def once_more(root, rigs, trials, pool):
    """A machine can come back and stop later, for example when the pool has no room for what it writes. So each one is asked again on
    a new connection. For its answer it reads its disk and writes to it."""
    def one(rig, trial):
        try:
            found = rig.inspection()
            said = dict(boot=found["boot"], word_ok=found["word_ok"])
        except (OSError, RuntimeError, ValueError, KeyError, Missing, subprocess.SubprocessError) as e:
            said = dict(error=type(e).__name__)
        try:
            said["waiting"] = rig.described()["waiting"]
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as e:
            said["waiting"] = f"no answer: {type(e).__name__}"
        return dict(round=trial["round"], **said)
    for row in pool.map(one, rigs, trials):
        save(root / "later.jsonl", row)


def protected(root, rigs, pool):
    """Would all of them outlive a crash now, as virtax and `raise` say it? If not, none is ordered: the reason is the result."""
    disks.keep(root, "status.txt", lambda: rigs[0].call("ssh", "/usr/lib/raise/raise status 2>&1; true", timeout=60))
    said = list(pool.map(lambda rig: rig.described(), rigs))
    save(root / "machines.json", said, "x")
    if why := [row["waiting"] for row in said if row["waiting"]]:
        raise Told(f"{len(why)} of {len(said)} machines are not protected, so no crash was ordered: {why[0]}")


def play(root, args, stack, rigs, bound):
    trials = plan(args.takeover, args.crash, len(rigs))
    save(root / "cases.json", trials, "x")
    save(root / "plan.json", dict(later_s=LATER), "x")
    keys = stack.enter_context(rigs[0].keys(bound[0]))
    stack.callback(disks.search, keys, root)  # After all that is entered from here on, so that nothing is written behind it.
    owners = [stack.enter_context(session(f"dozens-{root.name}-{number}")) for number in range(1, len(rigs) + 1)]
    pool = stack.enter_context(ThreadPoolExecutor(len(rigs)))
    used(root, rigs[0], bound, "empty")
    with startup():
        for rig in rigs:
            rig.takeover = args.takeover
        with ThreadPoolExecutor(AT_ONCE // 2) as few:
            list(few.map(lambda pair: pair[0].create(pair[1]), zip(rigs, owners)))

    def all_of(part):
        def one(rig, trial):
            row, error = counted(rig, bound, trial, root / f"{trial['round']}-{trial['case']}", keys, nullcontext)
            if error:
                crash.both.abort()  # Nobody waits for one that does not come any more.
                print(trial["round"], trial["case"], "broke off:", type(error).__name__, error, flush=True)
            return row
        rows = list(pool.map(one, rigs, part))
        for row in rows:
            save(root / "rounds.jsonl", row)
        return all(row["verdict"] == "PASS" for row in rows)

    crash = Crash(rigs[0].strike, len(rigs))
    for rig in rigs:
        rig.crash = crash
    before, through = trials[:len(rigs)], trials[len(rigs):]
    with recovery(ROUND + RECOVERY):
        if not all_of(before):
            raise Told("the machines were not well before the crash, so none was ordered")
        if args.takeover:
            protected(root, rigs, pool)
        used(root, rigs[0], bound, "before")
        all_of(through)
        used(root, rigs[0], bound, "after")
    with recovery(LATER + ROUND):
        time.sleep(LATER if args.crash else 0)
        once_more(root, rigs, through, pool)
        used(root, rigs[0], bound, "later")
        if args.takeover and args.crash:
            disks.keep(root, "steps.txt", lambda: rigs[0].call("ssh", "cat /run/raise/steps.txt", timeout=60))
            disks.keep(root, "status-later.txt", lambda: rigs[0].call("ssh", "/usr/lib/raise/raise status 2>&1; true", timeout=60))


def only_left_behind(error):
    """Did nothing go wrong but that the server did not take all machines away in time? A session has 30 s for that, and a server that
    has just crashed can need longer. It is thrown away after the round. An error of the round itself is in the same chain and counts."""
    while error:
        if type(error) is not RuntimeError or not str(error).startswith("cleanup incomplete: "):
            return False
        error = error.__context__
    return True


def played(root, args):
    try:
        with ExitStack() as stack:
            rigs = [Small(args.server, args.memory) for _ in range(args.machines)]
            play(root, args, stack, rigs, stack.enter_context(locked_server(rigs[0])))
    except Told as e:
        save(root / "interrupted.json", dict(status="INCOMPLETE", why=str(e)), "x")
        print("INCOMPLETE", e, flush=True)
        return SMALL
    except RuntimeError as e:
        if not only_left_behind(e):
            raise
        print("left on the server, which is thrown away:", e, flush=True)
    said = report(root)
    save(root / "verdict.json", said, "x")
    print(args.run, said["verdict"], *said["reasons"], f"{said['went_on']} of {said['machines']} machines went on", flush=True)
    print(*lines(said), sep="\n", flush=True)
    return 0 if expected(root, said) else 1


def ended(root, args):
    """How this ends. That a file may hold a key comes before all else, however the run itself ended."""
    try:
        code = played(root, args)
    except Exception:
        traceback.print_exc()
        code = 1
    if (scan := searched(root)) != "checked":
        print(f"{root}: the search for keys of its server says {scan}. Keep this folder private.", flush=True)
        return KEY
    return code


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", required=True)
    p.add_argument("--server", type=int, required=True)
    p.add_argument("--machines", type=int, default=32)
    p.add_argument("--memory", type=int, default=128, help="MiB of each machine")
    p.add_argument("--takeover", action="store_true", help="the server holds a second Linux of ours")
    p.add_argument("--crash", action="store_true", help="crash the server. Without it the round is only tried")
    args = p.parse_args()
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,20}", args.run) or not 2 <= args.machines <= 64 or args.memory < 64:
        p.error("run id, machines or memory")
    root = Path("results") / args.run
    root.mkdir(parents=True)
    return ended(root, args)


if __name__ == "__main__":
    raise SystemExit(main())
