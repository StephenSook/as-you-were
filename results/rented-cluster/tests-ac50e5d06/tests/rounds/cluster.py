"""Crash three servers of one virtax cluster at once, with eight machines on two of them.

Each machine has a caller of its own (witness.py), and its round is one of run.py with the same files. Here is what they
have in common: the crash, the control plane before and after it, and how each server came back. cluster_judge.py decides.

  cluster.py prepare        the machines' disk, made once while there is a network
  cluster.py run <folder>   one crash. --takeover: the servers hold a second Linux of ours, and all has to go on.
                            --only N: server N alone crashes, and the machines of the others have to answer all the time
                            --spread 2@0,1@1.5,3@20: each server crashes at a time of its own, in seconds after the first one
                            --stays 1: server 1, which has no machine, does not crash, and the two workers crash at once
                            --new worker-2: after the crash one more machine is made there, and it has to answer"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, nullcontext, suppress
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import traceback

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "qemu")]
from cluster_crash import planned
import cluster_judge
from faults import boot, catalog, new_seeds, schedule
from judge import totals
from key_search import searched_after
from owned import Refused
from run import counted, locked_server
from virtax import DRIVERS, Rig, session, startup
from witness import Missing, clock, inspect, save

CLUSTER = HERE.parent / "qemu/cluster.sh"
RIG = os.getenv("AYW_RIG", "qemu")  # metal: rented servers, see tests/metal/cluster.sh
DESK = 63  # vx and the shared pool. It stays up.
SERVERS = (60, 61, 62)
WORKERS = {"worker-2": 61, "worker-3": 62}
MACHINES = 8
MOVED = (0,)  # With --moved: a machine that was made on the other worker.
NO_ROOM = "ssh failed (5)"  # The way in which vx ends when no worker has room for a machine.
POINT = (5,)  # With --point: a machine that begins in the middle of another one's life, from a point of it.
FIELDS = {"node": ("name", "kind", "health", "membership", "placement"),
          "machine": ("id", "made", "name", "on", "phase", "wanted", "shape"),
          "disk": ("id", "made", "ready", "size", "frozen"), "network": ("id", "made", "name"),
          "port": ("id", "made", "port", "protocol", "to")}
# virtax gives up a server after 30 s and may then start its machines on another one. A copy like that has to show.
GIVEN_UP = 40
LOOKS = (10, 60)  # s after the last server came back: then `vx machine get` is kept of each machine


class Crash:
    """The one crash of all three servers, or of one. It waits until the requests of every machine are on their way:
    of those that die with their server, and of those beside them that only see it."""

    def __init__(self, root, machines, servers=(1, 2, 3), beside=0, spread=None):
        self.root, self.servers, self.rows, self.over = root, servers, [], threading.Event()
        self.spread, self.begun = spread, threading.Event()  # When each server crashes, if not all at once.
        self.beside = threading.Barrier(beside + 1)
        self.all = threading.Barrier(max(machines, 1), self.strike)

    def give_up(self):
        """The run is over. Nobody waits any more for a crash that does not come, and none comes later."""
        self.all.abort()
        self.beside.abort()
        self.over.set()

    def past(self):
        """Is it so long ago that virtax would have given up a server by now?"""
        return self.over.is_set() and (
            not self.rows or clock() > max(r["panic_seen_ns"] for r in self.rows) + GIVEN_UP * 10**9)

    def strike(self):
        try:
            self.beside.wait(timeout=60)
            self.begun.set()
            which = [f"{n}@{after}" for n, after in self.spread.items()] if self.spread else map(str, self.servers)
            done = subprocess.run([CLUSTER, "crash", *which], text=True, stdout=subprocess.PIPE,
                                  timeout=180 if RIG == "qemu" else 1800)
            (self.root / "crash.jsonl").write_text(done.stdout)
            self.rows = [r for r in map(json.loads, done.stdout.splitlines()) if "server" in r]
            done.check_returncode()
        finally:
            self.over.set()

    def of(self, number):
        """What server.sh would have answered for this one. With --spread nobody hears it before the last crash, so that the
        requests of each machine run through all three."""
        try:
            self.all.wait(timeout=240)
            row, = (r for r in self.rows if r["server"] == int(number) - 59)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError("the crash has no answer") from exc
        told = {k: row[k] for k in ("planted", "asked_ns", "console_from", "boot_before", "panic")}
        return "".join(f"{k}={v}\n" for k, v in dict(told, seen_ns=row["panic_seen_ns"]).items())


def through(rig, w, crash, asked):
    """The caller of a machine whose own server stays up. While another one dies and comes back it asks on new
    connections, each with a time of its own (asked), and the old ones are checked after that as in any round without an
    event."""
    check = w.check

    def look():
        start = clock()
        try:
            found = inspect(rig.target, 5, rig.word, rig.session)
        except (OSError, ValueError, Missing):
            found = {}
        save(asked, dict(at_ns=start, took_ms=(clock() - start) // 1_000_000, boot=found.get("boot"),
                         disk=found.get("disk")))

    def later(**kind):
        look()
        crash.beside.wait(timeout=240)
        while not crash.past():
            look()
            time.sleep(.2)
        look()  # One that surely began after that time, however long the last one took.
        return check(**kind)

    w.check = later
    return w


class Machine(Rig):
    """A machine on one of the workers. Its server is that worker's, and vx is on the desk."""

    def __init__(self, i, moved=False, point=False):
        self.worker = ("worker-2", "worker-3")[i // 2 % 2]  # Who speaks first changes with every single one.
        self.made_on = next(name for name in WORKERS if name != self.worker) if moved else self.worker
        super().__init__(WORKERS[self.worker])
        self.point = point
        self.orders = self.orders.with_name("orders-cluster.jsonl")  # One crash there is many rounds.
        self.helper, self.crash, self.stopping, self.beside = Rig(DESK), None, False, False
        self.machine = None  # Until its making is over.

    def call(self, action, *args, **limits):
        return self.crash.of(self.number) if action == "crash" else super().call(action, *args, **limits)

    def witness(self, out, first):
        w = super().witness(out, first)
        return through(self, w, self.crash, out.with_suffix(".jsonl")) if self.crash and self.beside else w

    def desk(self, command, timeout=120):
        self.helper.deadline = self.deadline
        return self.helper.call("ssh", command, timeout=timeout)

    def servers(self):
        return [Rig(n) for n in (*SERVERS, DESK)]

    def key_files(self, folder):
        """All servers of the cluster have one key for the login, and each has one of its own. Of a rented server only the
        key for the login is here."""
        if self.kind == "metal":
            return sorted({key for rig in self.servers() for key in rig.key_files(folder)})
        return [folder.parent / "key", *sorted(folder.parent.glob("ayw*/ssh_host_ed25519_key"))]

    def ear(self):
        self.helper.machine = self.machine
        return self.helper.ear()

    def make(self, owner, kind, *args, command=()):
        if kind != "machine":
            return super().make(owner, kind, *args, command=command)
        row = self.placed(owner, *args, command=command)
        return self.from_point(owner, row["id"], args[args.index("--net") + 1]) if self.point else row

    def placed(self, owner, *args, command=()):
        words = [*(a for a in args if a != "--wait"), "--on", self.made_on]
        row = super().make(owner, "machine", *words, command=command)
        if "--wait" in args:
            self.until("machine", row["id"], lambda now: now["phase"] == "running")
        return row

    def from_point(self, owner, first, net):
        """virtax writes down the memory and the disk of the machine that runs, and makes another one that goes on from
        there. The one that it was taken of is stopped."""
        time.sleep(5)  # Its program runs by then.
        point = owner.provision("point", lambda label: json.loads(
            self.vx("machine", "capture", first, "--label", "witness=" + label, "--json")))["id"]
        self.vx("point", "wait", point, timeout=100)
        boot, = (d["disk"] for d in json.loads(self.vx("point", "get", point, "--json"))["disks"] if d["name"] == "boot")
        disk = super().make(owner, "disk", "copy", boot)["id"]
        self.vx("disk", "wait", disk)
        self.vx("machine", "stop", first, "--force", timeout=10)
        self.until("machine", first, lambda now: now["phase"] == "stopped")
        return self.placed(owner, "create", disk, "--point", point, "--net", net, "--wait")

    def arrive(self):
        """virtax moves the machine to the worker that it is tested on, while it runs."""
        if self.made_on != self.worker:
            self.vx("machine", "move", self.machine, "--to", self.worker)
            self.until("machine", self.machine, lambda now: (now["on"], now["phase"]) == (self.worker, "running"))
            self.inspection()

    def vx(self, *args, timeout=60):
        if args[:2] == ("disk", "wait"):
            return self.until("disk", args[2], lambda now: now["ready"] is True, timeout)
        end = time.monotonic() + timeout
        while True:
            try:
                return super().vx(*args, timeout=timeout)
            except RuntimeError as exc:
                # A worker that is alive takes a machine only when its way to the others is open as well, which is some
                # seconds after its start. Until then virtax refuses, and has made nothing.
                if args[:2] != ("machine", "create") or str(exc.__cause__) != NO_ROOM:
                    raise
                if time.monotonic() > end:
                    raise Refused(f"virtax had no room for it on {self.made_on} for {timeout} s") from exc
            time.sleep(1)

    def room(self):
        """What virtax has of the worker: its memory in bytes, and its processors. A new machine needs that much free there, and
        it is not put on a worker that has fewer processors than the machine."""
        rows = json.loads(super().vx("node", "list", "--json", timeout=10))["members"]
        row, = (row for row in rows if row["name"] == self.made_on)
        names = "health", "placement", "cpus", "memoryTotal", "memoryInUse", "memoryGiven", "overcommit"
        return {name: row.get(name) for name in names}

    def until(self, kind, ident, there, timeout=60):
        """Asks again and again, and has an end of its own, so that the age of a machine at the crash is right."""
        end = time.monotonic() + timeout
        while not there(json.loads(super().vx(kind, "get", ident, "--json", timeout=10))):
            if time.monotonic() > end:
                raise TimeoutError(f"{kind} {ident}")
            time.sleep(.3)

    def state(self, after=False):
        """The control nodes crashed as well. Until they have a leader again nobody can say anything."""
        end = time.monotonic() + (60 if after else 0)
        while (found := super().state(after))["phase"] != "running" and time.monotonic() < end:
            time.sleep(.5)
        return found

    def console(self, line):
        if self.crash and self.crash.over.is_set():
            self.state(after=True)  # The way to the serial port goes over the leader.
        return super().console(line)

    def stop(self, ident=None):
        self.vx("machine", "stop", ident or self.machine, "--force", timeout=10)
        self.stopping = True

    def remove(self, kind, row, end):
        if kind == "machine" and row["phase"] != "stopped":
            if not self.stopping:
                self.stop(row["id"])  # The journal knows a machine whose making broke off before it had a port.
            # A stop can be over while the command that waits for it still waits.
            while (row := json.loads(self.vx("machine", "get", row["id"], "--json")))["phase"] != "stopped":
                if time.monotonic() >= end:
                    raise TimeoutError("stop")
                time.sleep(.25)
        super().remove(kind, row, end)


def address(control):
    """Where this control node listens."""
    if RIG == "qemu":
        return f"192.168.{os.environ['AYW_NET']}.{119 + control}"
    lines = (Path(os.environ["AYW_STATE"]) / "cluster.txt").read_text().splitlines()
    return next(words[2] for words in map(str.split, lines) if words and words[0] == str(59 + control))


def told(control):
    """What this control node says about the cluster. Its addresses are left out."""
    api = address(control)
    lines = Rig(DESK).call("ssh", f"set -e -o pipefail; export VIRTAX_API={api}; for kind in {' '.join(FIELDS)}; do "
                           "timeout 5 vx $kind list --json | jq -c .; done", timeout=40).splitlines()
    pages = dict(zip(FIELDS, map(json.loads, lines), strict=True))
    found = dict(leader=pages["node"].get("leader"))
    for kind, fields in FIELDS.items():
        rows = pages[kind]["members" if kind == "node" else kind + "s"]
        found[kind] = sorted(({k: row.get(k) for k in fields} for row in rows), key=str)
    return found


def control_plane(root, when, seconds=60):
    """Every control node is asked by itself. It is written down when all have come together, or as it is at the end
    of the time."""
    end = time.monotonic() + seconds
    while True:
        said = {}
        for i in (1, 2, 3):
            try:
                said[f"ctl-{i}"] = told(i)
            except (RuntimeError, ValueError, subprocess.SubprocessError):
                said[f"ctl-{i}"] = None
        if cluster_judge.together(said) or time.monotonic() >= end:
            break
        time.sleep(1)
    guests = {name: len(Rig(n).guests()) for name, n in WORKERS.items()}
    save(root / "control.jsonl", dict(when=when, at_ns=clock(), said=said, guests=guests))


def wait_for(probe, end):
    while time.monotonic() < end:
        try:
            if found := probe():
                return clock(), found
        except (RuntimeError, ValueError, subprocess.SubprocessError):
            pass
        time.sleep(.4)
    return None, None


def times(root, crash):
    """When the parts of the cluster were there again, each as it was seen from outside. Null: not within two minutes."""
    load, end = os.getloadavg(), None

    def server(row):
        rig = Rig(59 + row["server"])
        unit = "virtax-ingress" if row["server"] == 1 else "virtax-worker"
        login, _ = wait_for(lambda: boot(rig) != row["boot_before"], end)
        active, _ = wait_for(
            # ignored: the word is read, not the exit code, and the wait asks again
            lambda: rig.call("ssh", f"systemctl is-active {unit} || true", timeout=6).strip() == "active", end)
        return dict(server=row["server"], login_ns=login, unit_ns=active)

    def listed():
        return json.loads(Rig(DESK).call("ssh", "timeout 2 vx node list --json", timeout=6))

    def health():
        """What virtax said of each member after the crash, one row for each change. A server that it gives up shows."""
        rows = []
        while not crash.past():
            try:
                said = {n["name"]: n["health"] for n in listed()["members"]}
                if not rows or rows[-1]["said"] != said:
                    rows.append(dict(at_ns=clock(), said=said))
            except (RuntimeError, ValueError, KeyError, subprocess.SubprocessError):
                pass  # Nobody leads right now. The next look is half a second later.
            time.sleep(.5)
        return rows

    with ThreadPoolExecutor(5) as pool:
        # Of crashes one after the other virtax is asked from the first one on. The other times are of the last one.
        seen = pool.submit(health) if crash.spread and crash.begun.wait(300) else None
        if not crash.over.wait(300) or len(crash.rows) != len(crash.servers):
            return
        end = time.monotonic() + 120
        led, seen = pool.submit(wait_for, lambda: listed().get("leader"), end), seen or pool.submit(health)
        servers = list(pool.map(server, crash.rows))
        save(root / "times.json", dict(asked_ns=min(int(r["asked_ns"]) for r in crash.rows),
             leader_ns=led.result()[0], servers=servers, health=seen.result(), load_before=load, load_after=os.getloadavg()), "x")


def look_up(root, crash, rigs, all_went_on):
    """What a user sees who asks virtax for a machine after the crash. When all went on there is no second look."""
    if not crash.over.wait(300) or len(crash.rows) != len(crash.servers):
        return
    back = max(int(row["back_ns"]) for row in crash.rows)
    for seconds in LOOKS:
        if all_went_on.wait(max(0, back + seconds * 10**9 - clock()) / 10**9):
            return
        for rig in rigs:
            ask = f"timeout 5 vx machine get {rig.machine}"
            try:
                raw, text = (Rig(DESK).call("ssh", f"{ask}{how} 2>&1; true", timeout=10) for how in (" --json", ""))
            except (RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                raw, text = None, f"nobody could be asked: {type(exc).__name__}"
            save(root / "looked-up.jsonl", dict(id=rig.machine, after_s=seconds, at_ns=clock(), json=raw, text=text))


def prepare():
    """A disk with the machines' image that never ran. Each machine gets a copy of it, also without a network."""
    rig = Rig(DESK)
    rig.call("ssh", f"""set -euo pipefail
umask 077
if [ ! -s python.disk ]; then
  id=$(vx disk from-image {rig.image} --name python --json | jq -er .id)
  timeout 200 vx disk wait "$id" >/dev/null
  echo "$id" > python.disk
fi
vx disk get "$(cat python.disk)" --json | jq -e --arg source '{rig.image}' '
    .says.image == $source and .ready == true' >/dev/null
""", timeout=220)
    print("the machines' disk is there", flush=True)


def up_for(seconds):
    """Waits until every one of the servers that crash runs for so long."""
    while (least := min(float(Rig(n).call("ssh", "cat /proc/uptime").split()[0]) for n in SERVERS)) < seconds:
        time.sleep(min(seconds - least, 5))


def gateways():
    """Can the machines of each worker get out? They send all that leaves the cluster to the hardware address of their
    gateway. virtax gives it to `virtax-net0` a moment after it made that, and udev sometimes puts its own one there. Then
    Linux drops what they send without a word, and their callers wait for them until the round breaks off. Nothing is put
    right here: that would be another server than the one that virtax made."""
    for n in WORKERS.values():
        device = json.loads(Rig(n).call("ssh", "ip -j address show dev virtax-net0", timeout=10))[0]
        own = next(row["local"] for row in device["addr_info"] if row["family"] == "inet")
        wanted = "02:00:" + ":".join(f"{int(part):02x}" for part in own.split("."))
        if device["address"] != wanted:
            raise ValueError(f"server {n - 59}: virtax-net0 has the hardware address {device['address']}, and its machines send "
                             f"to {wanted}. None of them can open a connection to its caller, so no round begins")


def crashing(args):
    """The servers that crash: all three, the one of --only, or the two workers when server 1 stays up (--stays 1)."""
    return [args.only] if args.only else [n for n in (1, 2, 3) if n != getattr(args, "stays", None)]


def second_linux_wanted(args, n):
    """Whether server n has to have a second Linux before the crash. Server 1 has none when it stays up."""
    return args.takeover and n - 59 not in (args.normal, args.stays)


def ready(root, args):
    """Is a second Linux ready on each server? `--normal N` takes the one of server N away before the crash: that is a
    server whose second Linux does not come up. A server that stays up (--stays 1) has none."""
    for n in SERVERS:
        rig, normal, crashes = Rig(n), n - 59 == args.normal, n - 59 in crashing(args)
        if normal:
            rig.call("ssh", "kexec -p -u", timeout=20)
        loaded, uptime, _, expire, writeback, _, memory, _ = rig.call(
            "ssh", "cat /sys/kernel/kexec_crash_loaded /proc/uptime; sysctl -n vm.dirty_expire_centisecs "
            "vm.dirty_writeback_centisecs; grep ^MemTotal: /proc/meminfo", timeout=10).split()
        if (loaded == "1") != second_linux_wanted(args, n):
            raise ValueError(f"server {n - 59} says of a second Linux: {loaded}")
        save(root / "servers.jsonl", dict(server=n - 59, crash=crashes, second_linux=loaded == "1", uptime_s=float(uptime),
             dirty_expire_cs=int(expire), dirty_writeback_cs=int(writeback), memory_kib=int(memory),
             line=rig.call("ssh", "cat /proc/cmdline", timeout=10).strip()))


def stop_all(rigs, pool):
    """What one machine held can still be in use by another one after a crash, so all are told to stop before anybody
    waits for the end of one. Also when the round broke off: then some may not have been made yet."""
    def stop(rig):
        try:
            if rig.machine:
                rig.stop()
        except (RuntimeError, subprocess.SubprocessError) as exc:
            print("the stop is asked for once more later:", exc, flush=True)

    list(pool.map(stop, rigs))


def plan(rigs, takeover):
    """Two rounds for each machine: one before the crash, and one with it. For a machine beside the crash the second one
    has no event of its own, and gets a number of its own."""
    def rounds(case, start=1):
        return [t for t in schedule(catalog(), new_seeds(len(rigs)), takeover, start=start) if t["case"] == case]

    panics, beside = rounds("panic"), rounds("live", len(rigs) + 1)
    return rounds("live"), [b if rig.beside else p for rig, p, b in zip(rigs, panics, beside, strict=True)]


def after_all(takeover):
    """The round of the machine that is made after the crash. It is planned with the others, before any of them."""
    return next(t for t in schedule(catalog(), new_seeds(1), takeover, start=2 * MACHINES + 1) if t["case"] == "live")


def one_more(root, args, trial, rigs, bounds, keys, stack):
    """After the crash somebody makes one more machine, and it has to answer as the others did before. What became of the
    order is written down, also when virtax makes none."""
    rig = Machine(MACHINES + 2 * list(WORKERS).index(args.new))
    owner = stack.enter_context(session(f"{root.name}-{trial['round']}"))
    row = dict(on=args.new, asked_ns=clock(), id=None, error=None)
    rigs.append(rig)  # So it is stopped with them.
    # One processor of a server sleeps after a panic on another one than it started with (docs/LIMITS.md). These servers have
    # two. So a machine with two would be refused there until the restart, and that is no matter of the cluster.
    rig.cpus = 1
    rig.takeover = args.takeover
    try:
        row.update(room=rig.room(), asked_ns=clock())
        rig.create(owner)
        rig.arrive()
        row.update(id=rig.machine, ready_ns=clock())
    except (Refused, RuntimeError, ValueError, KeyError, TimeoutError, OSError, subprocess.SubprocessError) as exc:
        row.update(error=f"{type(exc).__name__}: {exc}"[:300])
        with suppress(RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError):
            row.update(room_after=rig.room())
    save(root / "new.jsonl", row)
    if row["error"]:
        print("no new machine:", row["error"], flush=True)
        return None
    found, error = counted(rig, bounds[int(rig.number)], trial, root / f"{trial['round']}-live", keys, nullcontext)
    if error:
        print("the new machine's round broke off:", type(error).__name__, error, flush=True)
    return found


def locked(args):
    """The servers that a run binds itself to. A real server is known by another one that hears it. A rented desk stays up
    and has nobody who listens to it, and nor has a rented server 1 that stays up (--stays 1): it is the desk then."""
    return tuple(n for n in SERVERS if not (RIG == "metal" and n - 59 == getattr(args, "stays", None))) + (
        () if RIG == "metal" else (DESK,))


def crash_all(root, args, stack):
    rigs = [Machine(i, args.moved and i in MOVED, args.point and i in POINT) for i in range(MACHINES)]
    for rig in rigs:
        rig.beside = args.only not in (None, int(rig.number) - 59)
    live, then = plan(rigs, args.takeover)
    more = [after_all(args.takeover)] if args.new else []
    save(root / "cases.json", live + then + more, "x")
    if args.spread:
        save(root / "spread.json", {str(n): after for n, after in args.spread.items()}, "x")
    if args.stays:
        save(root / "stays.json", {"stays": args.stays}, "x")
    if args.new:
        save(root / "new.jsonl", dict(planned=args.new))
    bounds = {n: stack.enter_context(locked_server(Rig(n))) for n in locked(args)}
    keys = stack.enter_context(rigs[0].keys(bounds[DESK][0] if DESK in bounds else Path(os.environ["AYW_STATE"]) / f"metal-{DESK}"))
    if args.write_out:
        for n in WORKERS.values():
            Rig(n).call("ssh", "sysctl -qw vm.dirty_expire_centisecs=100 vm.dirty_writeback_centisecs=100")
    beside = sum(rig.beside for rig in rigs)
    crash = Crash(root, MACHINES - beside, crashing(args), beside, args.spread)
    owners = [stack.enter_context(session(f"{root.name}-{i + 1}")) for i in range(MACHINES)]
    pool = stack.enter_context(ThreadPoolExecutor(MACHINES))
    stack.callback(stop_all, rigs, pool)
    up_for(args.create_at)
    gateways()

    def create(rig, owner):
        rig.takeover = args.takeover
        rig.create(owner)
        rig.arrive()
        return dict(id=rig.machine, on=rig.worker, made_on=rig.made_on, from_point=rig.point, ready_ns=clock())

    with startup(), ThreadPoolExecutor(4) as some:
        for row in list(some.map(create, rigs, owners)):
            save(root / "machines.jsonl", row)
    print("eight machines run", flush=True)
    time.sleep(args.wait)
    up_for(args.crash_at)
    ready(root, args)
    control_plane(root, "before")

    def one(rig, trial):
        out = root / f"{trial['round']}-{trial['case']}"
        row, error = counted(rig, bounds[int(rig.number)], trial, out, keys, nullcontext)
        if error:
            crash.all.abort()  # Nobody waits for one that does not come any more.
            crash.beside.abort()
            where = [step.name for step in traceback.extract_tb(error.__traceback__)]
            print(out.name, "broke off:", type(error).__name__, error, "in", " > ".join(where), flush=True)
        return row

    rows = list(pool.map(one, rigs, live))
    if all(row["verdict"] == "PASS" for row in rows):
        what = (f"server {args.only} crashes" if args.only else "servers 2 and 3 crash, and server 1 stays up" if args.stays
                else "the three servers crash")
        print(f"all of them answer, and now {what}", flush=True)
        for rig in rigs:
            rig.crash = crash
        all_went_on = threading.Event()
        others = [threading.Thread(target=times, args=(root, crash)),
                  threading.Thread(target=look_up, args=(root, crash, rigs, all_went_on))]
        if beside == MACHINES:  # No machine dies with this server, so none of them gives the order.
            others.append(threading.Thread(target=crash.all.wait))

        def end():  # They write files, too. When the run breaks off, nobody else waits for them.
            crash.give_up()
            all_went_on.set()
            for thread in others:
                if thread.ident:  # It was started.
                    thread.join()
        stack.callback(end)
        for thread in others:
            thread.start()
        rows += pool.map(one, rigs, then)
        if all(row["verdict"] == "PASS" for row in rows):
            all_went_on.set()
        for thread in others:
            thread.join()
        if crash.rows:
            back = max(int(r["panic_seen_ns"]) for r in crash.rows) + GIVEN_UP * 10**9
            time.sleep(max(0, back - clock()) / 10**9)
        control_plane(root, "after")
        if more and crash.rows and (row := one_more(root, args, *more, rigs, bounds, keys, stack)):
            rows.append(row)
    for row in rows:
        save(root / "rounds.jsonl", row)
    save(root / "totals.json", totals(row["verdict"] for row in rows), "x")
    save(root / "faults.json", {n - 59: subprocess.run(
        [DRIVERS[RIG], "faults", str(n)], stdout=subprocess.DEVNULL).returncode
        for n in (*SERVERS, DESK)}, "x")  # Nobody hears a rented desk: see server.sh there.


def parse(words=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("case", choices=["prepare", "run"])
    p.add_argument("folder", type=Path, nargs="?")
    p.add_argument("--takeover", action="store_true")
    p.add_argument("--normal", type=int, choices=[1, 2, 3], help="this server starts again in the normal way")
    p.add_argument("--moved", action="store_true",
                   help="one of the machines was made on the other worker, and virtax moved it before the crash")
    p.add_argument("--point", action="store_true",
                   help="one of the machines goes on from a point, which virtax took of another one while that ran")
    p.add_argument("--only", type=int, choices=[1, 2, 3], help="this server crashes, and the other two do not")
    p.add_argument("--stays", type=int, choices=[1], help="this server, which has no machine and no second Linux, does not "
                   "crash, and the other two crash at once. With AYW_RIG=metal it may be the desk as well")
    p.add_argument("--spread", type=lambda words: planned(words.split(",")), metavar="2@0,1@1.5,3@20",
                   help="each server crashes at a time of its own, in seconds after the first one")
    p.add_argument("--new", choices=list(WORKERS), help="after the crash one more machine is made on this worker")
    p.add_argument("--wait", type=float, default=45, help="seconds in which the machines only run, before their rounds")
    p.add_argument("--create-at", type=float, default=0, help="no machine before the servers are up for so many seconds")
    p.add_argument("--crash-at", type=float, default=0, help="no round before the servers are up for so many seconds")
    p.add_argument("--write-out", action="store_true",
                   help="Linux on the workers writes changed files out after 1 s, not after 30 s")
    args = p.parse_args(words)
    if (args.normal and (not args.takeover or args.only not in (None, args.normal) or args.normal == args.stays)
            or not args.folder and args.case != "prepare"):
        p.error("--normal needs --takeover and a server that crashes, and a round needs a folder")
    if args.spread and (args.normal or args.only or args.stays or RIG != "qemu"):
        p.error("--spread is for all three servers, virtual ones, each ready for its crash or none")
    if args.stays and args.only:
        p.error("--stays leaves two servers that crash, and --only one")
    return args


def main():
    args = parse()
    os.environ.setdefault("AYW_NET", "160")
    os.umask(0o077)
    if args.case == "prepare":
        prepare()
        return 0
    args.folder.mkdir(parents=True)
    with searched_after(args.folder):
        with ExitStack() as stack:
            crash_all(args.folder, args, stack)
        found = cluster_judge.judge(args.folder)
        save(args.folder / "verdict.json", found, "x")
    print(cluster_judge.words(found))
    return 0 if cluster_judge.expected(found) else 1


if __name__ == "__main__":
    raise SystemExit(main())
