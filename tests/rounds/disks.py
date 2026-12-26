"""Crash a server under a machine with three disks, and under one with a single disk beside it: its boot disk, one that it was
made with, and one that virtax attached while it ran. On each disk writers have line after line flushed and then say its number
to this computer (disks_guest.py). The outside witness of run.py has a round of its own with each of the two machines, and both
rounds are about the same crash. Afterwards the machine is stopped, and another one reads all three disks to the end.

With --takeover the server holds a second Linux of ours, and all of it has to go on. Without it both machines are gone. Without
--crash nothing is planted: that is how the round itself is tried, and it counts for nothing.

This only writes down what was asked and answered. disks_judge.py reads that and gives the verdict."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, nullcontext
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import threading
import time
import traceback

from disks_judge import DISKS, SCAN, WRITERS, expected, numbers, report, searched
from faults import catalog, new_seeds, schedule
from run import counted, key_scan, locked_server
from session import ROUND
from stock import KEY, SMALL, region
from stock_judge import TIMES
from virtax import Rig, Told, recovery, session, startup
from witness import RECOVERY, Missing, clock, save

HERE = Path(__file__).resolve().parent
DOOR = 8081  # Where the writers listen in the machine.
SIZE = "1G"
AFTER = 5  # seconds in which the writers go on when both rounds are over
# The machine's own program is that of every round, unchanged. The writers are a second one beside it.
BESIDE = """import os, sys
if not os.fork():
    os.execvp("python", ["python", "-I", "-c", *sys.argv[1:4]])
os.execvp("python", ["python", "-I", "-c", *sys.argv[4:]])
"""


class Crash:
    """One order to crash for both rounds. It goes out when the requests of both callers are on their way."""

    def __init__(self, order):
        self.order, self.said, self.both = order, None, threading.Barrier(2, self.strike)

    def strike(self):
        self.said = self.order()

    def wait(self):
        try:
            self.both.wait(timeout=240)
        except threading.BrokenBarrierError as exc:
            raise RuntimeError("the crash has no answer") from exc
        return self.said


class Shared:
    """A machine on a server that another one is on too, so its round does not crash that by itself."""
    crash = None

    def call(self, action, *args, timeout=120):
        return self.crash.wait() if action == "crash" else super().call(action, *args, timeout=timeout)

    def strike(self):
        return super().call("crash", "--restart", "2", timeout=30)


class One(Shared, Rig):
    """A machine with one disk, as in every other round."""

    def __init__(self, number):
        super().__init__(number, os.getenv("AYW_SERVER"), "qemu")
        self.orders = self.orders.with_name("orders-disks.jsonl")  # One crash there is two rounds.

    def described(self):
        """What virtax says of it. `waiting` has the reason when it would not outlive a crash now."""
        row = json.loads(self.again(self.vx, "machine", "get", self.machine, "--json"))
        return dict(id=row["id"], phase=row["phase"], waiting=row.get("waiting"), devices=row["shape"]["devices"])


class Three(One):
    """Beside its boot disk one that it is made with and one that it gets while it runs."""

    def __init__(self, number):
        super().__init__(number)
        self.disks = {}

    def disk(self, owner):
        self.disks["boot"] = super().disk(owner)
        return self.disks["boot"]

    def create(self, owner):
        for name in "data", "more":
            self.disks[name] = Rig.make(self, owner, "disk", "create", SIZE)["id"]
            self.vx("disk", "wait", self.disks[name])
        super().create(owner)
        self.vx("machine", "plug", self.machine, "block", "more", self.disks["more"], "--mount", DISKS["more"]["place"])
        port = self.make(owner, "port", "allocate", "ports", "tcp", "--to", f"{self.machine}:eth0:{DOOR}")
        self.door = port["address"], port["port"]

    def make(self, owner, kind, *args, command=()):
        if kind == "machine":
            args = *args, "--block", f"data={self.disks['data']}:{DISKS['data']['place']}"
            command = ("--", "python", "-I", "-c", BESIDE, (HERE / "disks_guest.py").read_text(), str(DOOR), json.dumps(DISKS),
                       *command[command.index("-c") + 1:])
        return super().make(owner, kind, *args, command=command)

    def look(self, owner, run):
        """The machine is stopped, so its memory is gone. virtax gives a disk to one machine only, so the machine is removed
        too. Another one has its disks as blocks without mounting them, and what is in them goes through it to the server,
        where e2fsprogs is."""
        self.vx("machine", "stop", self.machine, "--wait", timeout=100)
        for port in [entry["resource"] for entry in owner.entries if entry["name"] == "port"]:
            self.vx("port", "release", port)
        self.vx("machine", "remove", self.machine)
        disk = Rig.disk(self, owner)
        blocks = [word for name, ident in self.disks.items() for word in ("--block", f"{name}-of-it={ident}")]
        net = Rig.make(self, owner, "network", "create")["id"]
        reader = Rig.make(self, owner, "machine", "create", disk, "--name", owner.run + "-look", "--cpus", "2", "--memory", "512M",
                          "--net", "eth0=" + net, *blocks, "--wait", command=("--", "sleep", "3600"))["id"]
        program = (HERE / "disks_look.py").read_text()
        for name in self.disks:
            reads = shlex.join(["timeout", "300", "vx", "machine", "exec", reader, "--no-terminal", "--", "python", "-I", "-c",
                                program, "read", f"{name}-of-it"])
            looks = shlex.join(["python3", "-I", "-c", program, "look", f"/root/{run}-{name}"])
            yield name, json.loads(self.desk(f"set -eo pipefail; if test -r ./env; then . ./env; fi; {reads} | {looks}", timeout=330))


class Heard(threading.Thread):
    """One connection to one writer, from its first line to its last. It is never opened again. The file has the time at which
    each word of the machine came, by the clock of the witness."""

    def __init__(self, door, disk, writer, path):
        super().__init__(daemon=True)
        self.talk, self.path = socket.create_connection(door, timeout=RECOVERY), path
        self.stream = self.talk.makefile("rb")
        self.talk.sendall(json.dumps(dict(disk=disk, writer=writer)).encode() + b"\n")
        first = self.stream.readline().decode()
        path.write_text(first)
        if json.loads(first)["disk"] != disk:
            raise ValueError("another disk answered")

    def run(self):
        end = "nothing more"
        with self.path.open("a", buffering=1) as f:
            try:
                self.talk.sendall(b"go\n")
                for line in self.stream:
                    f.write(f"{clock() // 1_000_000} {line.decode()}")
                    if not line[:1].isdigit():
                        return
            except OSError as e:
                end = type(e).__name__
            f.write(f"{clock() // 1_000_000} {end}\n")

    def rest(self):
        """The writer ends its line and says how many there are. One that says nothing is not waited for any longer."""
        try:
            self.talk.sendall(b"enough\n")
        except OSError:
            pass  # The connection is gone, and its file says since when.
        self.join(timeout=10)
        try:
            self.talk.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # The machine has closed it.
        self.join(timeout=10)
        self.talk.close()


def plan(takeover, crash):
    """Two rounds for each of the two machines, one before the crash and one through it."""
    def rounds(case, start):
        return [t for t in schedule(catalog(), new_seeds(2), takeover, start=start) if t["case"] == case]
    return rounds("live", 1) + (rounds("panic", 1) if crash else rounds("live", 3))


def keep(root, name, ask):
    """What this server says, as it says it. An answer that does not come is written down as that and ends nothing."""
    try:
        said = ask()
    except (OSError, RuntimeError, subprocess.SubprocessError) as e:
        said = f"no answer: {type(e).__name__}\n"
    (root / name).write_text(said)


def protected(root, rigs, takeover):
    """Would both outlive a crash now, as virtax and `raise` say it? If not, none is ordered: the reason is the result."""
    save(root / "machine-before.json", rigs[0].described(), "x")
    if not takeover:
        return
    keep(root, "status.txt", lambda: rigs[0].call("ssh", "/usr/lib/raise/raise status 2>&1; true", timeout=30))
    for rig in rigs:
        if why := rig.described()["waiting"]:
            raise Told("a machine is not protected, so no crash was ordered: " + why)
    read = region(rigs[0])
    save(root / "region.json", read, "x")
    if read["keeps"] and TIMES * sum(read["machines"]) > read["pages"]:
        raise Told("the kept region is too small for these machines, so no crash was ordered")


def search(keys, root):
    """Is a key of the server in a file of this run? What the search itself says is written down, and no answer is one too."""
    said = "no answer"
    try:
        said = key_scan(keys, root)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        said = type(e).__name__  # Its text can name the file of a key.
    finally:
        save(root / SCAN, dict(key_scan=said), "x")


def of_the_server(rig, folder):
    """For whoever looks for the reason of a loss. It names what lies on this server and is not for others, so it goes beside
    the server's own keys and never into the folder of the run."""
    folder.mkdir(mode=0o700)
    for name, command in (("steps.txt", "cat /run/raise/steps.txt"), ("kept.txt", "ls -lR /keep; free -m"),
                          ("journal.txt", "journalctl -b -o short-monotonic --no-hostname --no-pager")):
        keep(folder, name, lambda command=command: rig.call("ssh", command, timeout=60))


def play(root, args, stack, rigs, bound):
    trials = plan(args.takeover, args.crash)
    save(root / "cases.json", trials, "x")
    keys = stack.enter_context(rigs[0].keys(bound[0]))
    stack.callback(search, keys, root)  # After all that is entered from here on, so that nothing is written behind it.
    owners = [stack.enter_context(session(f"disks-{root.name}-{name}")) for name in "ab"]
    pool = stack.enter_context(ThreadPoolExecutor(2))
    try:
        with startup():
            for rig, owner in zip(rigs, owners):
                rig.takeover = args.takeover
                rig.create(owner)
        heard = [Heard(rigs[0].door, *one, root / "heard-{}-{}.txt".format(*one)) for one in WRITERS]
        for one in heard:
            stack.callback(one.rest)
            one.start()

        def both(part):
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

        crash = Crash(rigs[0].strike)
        for rig in rigs:
            rig.crash = crash
        with recovery(ROUND + RECOVERY):
            if not both(trials[:2]):
                raise Told("the machines were not well before the crash, so none was ordered")
            protected(root, rigs, args.takeover)
            if not both(trials[2:]):
                return
            time.sleep(AFTER)
        with recovery(ROUND):
            for one in heard:
                one.rest()
            save(root / "machine-after.json", rigs[0].described(), "x")
            for name, command in ("dmesg.txt", "dmesg"), ("mounts.txt", "cat /proc/mounts"):
                keep(root, name, lambda: rigs[0].vx("machine", "exec", rigs[0].machine, "--no-terminal", "--", *command.split()))
            for name, said in rigs[0].look(owners[0], root.name):
                save(root / f"disk-{name}.json", said, "x")
    finally:
        if args.takeover and (root / f"{trials[2]['round']}-{trials[2]['case']}").exists():
            of_the_server(rigs[0], bound[0] / f"after-{root.name}")


def played(root, args):
    try:
        with ExitStack() as stack:
            rigs = [Three(args.server), One(args.server)]
            play(root, args, stack, rigs, stack.enter_context(locked_server(rigs[0])))
    except Told as e:
        save(root / "interrupted.json", dict(status="INCOMPLETE", why=str(e)), "x")
        print("INCOMPLETE", e, flush=True)
        return SMALL
    said = report(root)
    save(root / "verdict.json", said, "x")
    print(args.run, said["verdict"], *said["reasons"], flush=True)
    if args.crash:
        try:
            print(*numbers(root), sep="\n", flush=True)
        except (Missing, OSError, ValueError, KeyError, IndexError):
            print("  no numbers of the disks: see the verdict", flush=True)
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
    p.add_argument("--takeover", action="store_true", help="the server holds a second Linux of ours")
    p.add_argument("--crash", action="store_true", help="crash the server. Without it the round is only tried")
    args = p.parse_args()
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,20}", args.run):
        p.error("run id")
    root = Path("results") / args.run
    root.mkdir(parents=True)
    return ended(root, args)


if __name__ == "__main__":
    raise SystemExit(main())
