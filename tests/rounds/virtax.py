"""Run the outside controls through a dedicated QEMU server's SSH interface."""
import argparse
from contextlib import contextmanager
from functools import partial
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
SERVER = HERE.parent / "qemu/server.sh"
# The release of virtax that the test servers load today. The judges know the earlier ones too.
TODAY = re.search(r"(?m)^version (\S+)$", (SERVER.parent / "virtax.txt").read_text())[1]
DRIVERS = {"qemu": SERVER, "metal": HERE.parent / "metal/server.sh"}
if __package__:
    from .judge import KERNEL, SCHEMA, platform_faults, release, totals
    from .witness import BOOT, Witness, inspect, save, tell
    from ..qemu.session import ROUND as VIRTUAL, recovery, session, startup
else:
    sys.path.append(str(SERVER.parent))  # Last: both folders have a record.py, and here the one beside this file is meant.
    from session import ROUND as VIRTUAL, recovery, session, startup
    from judge import KERNEL, SCHEMA, platform_faults, release, totals
    from witness import BOOT, Witness, inspect, save, tell

# To reach the guest's serial port at a busy server. The guest repeats its line for longer.
ATTACH = 20  # seconds
# For so long a server is asked again when it gives no answer. One that has just crashed is busy, and a lost answer
# says nothing about its machine. An answer is taken as it is.
ASK = 60  # seconds
# How long a crashed server may take to come back. Its driver gives up by itself before this: 180 s for the login and
# 120 s for virtax, and with a real one, which can need its watchdog and its firmware, 300 s more than the watchdog has.
WAIT = {"qemu": 330, "metal": int(os.getenv("WATCHDOG", "600")) + 330}
# A whole round, with the crash, one reply that takes the whole recovery time, and what is asked again.
ROUND = {"qemu": VIRTUAL, "metal": WAIT["metal"] + VIRTUAL - WAIT["qemu"]}


def our_build():
    """The commit of our build of virtax, from the list that tests/qemu/release.sh wrote with it.
    AYW_BUILD names another such list. None: there is no build of ours."""
    named, path = os.getenv("AYW_BUILD"), SERVER.parent / "release.txt"
    if not named and not path.exists():
        return None
    found = re.search(r"(?m)^commit ([0-9a-f]{40})$", Path(named or path).read_text())
    if not found:
        raise ValueError("the list of our build names no commit")
    return found[1]


# What lies only on the server where vx is, and must be in no file that others get: what virtax keeps for itself there, and the key
# with which this server logs in to the others.
SECRETS = (*(f"/root/cluster/.virtax-state/{name}" for name in ("api-key", "kek", "node-key", "ca-key.pem")), "/root/.ssh/id_ed25519")


class Ear:
    """The host's end of the guest's serial port. What was printed before is lost to it."""

    def __init__(self, command):
        self.child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, start_new_session=True)
        self.heard, self.news = set(), threading.Condition()
        self.thread = threading.Thread(target=self.listen, daemon=True)
        self.thread.start()

    def listen(self):
        for raw in self.child.stdout:
            with self.news:
                self.heard.add(raw.decode(errors="replace").strip("\r\n"))
                self.news.notify()

    def hears(self, line, seconds):
        with self.news:
            return self.news.wait_for(lambda: line in self.heard, seconds)

    def close(self):
        try:
            os.killpg(self.child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.child.wait(timeout=5)
        self.thread.join(timeout=5)


def halt(process, seconds=5):
    """Stop a process and wait until all of it stands still. If it does not, let it go again."""
    return (f"kill -STOP {process} || exit 1; n=0; "
            f"while grep -L '^State:.T' /proc/{process}/task/*/status | grep -q .; do "
            f"n=$((n+1)); [ $n -le {seconds * 10} ] || {{ kill -CONT {process}; exit 1; }}; sleep 0.1; done")


class Told(RuntimeError):
    """An error of ours. The text says what is wrong and holds no address, so it may be shown and kept."""


class NoImage(Told):
    """There is no disk to start the guest from. The text says what to do."""


# The programs that lie on the server and that run there, by their hash. `release` is the list of what was made together,
# and `second` what the kernel holds for a crash, as it was written down when it was loaded. The module is known by what it
# was made from, if the one that runs is the one on the drive. `node` is the name that virtax has for this server. Its file
# holds keys too, and nothing else is taken from it.
PROGRAMS = """
import glob, hashlib, json, os, subprocess, tomllib
root = os.environ.get("AYW_ROOT", "")
known = {}
def digest(path):
    there = os.stat(path)
    if (there.st_dev, there.st_ino) not in known:
        with open(path, "rb") as f:
            known[there.st_dev, there.st_ino] = hashlib.file_digest(f, "sha256").hexdigest()
    return known[there.st_dev, there.st_ino]
def read(path):
    try:
        with open(root + path) as f:
            return f.read().strip()
    except FileNotFoundError:
        return None
load = json.loads(read("/run/raise/load.json") or "null")
places = ["/usr/local/bin/virtax-*", "/usr/lib/raise/*", "/usr/lib/raise/units/*",
          "/root/raise/server.sh", "/root/raise/programs/*"]
found = [p for place in places for p in glob.glob(root + place)]
if load:
    found.append(root + load["initramfs"]["path"])
running = {}
for exe in glob.glob(root + "/proc/[0-9]*/exe"):
    try:
        name = os.path.basename(os.readlink(exe).removesuffix(" (deleted)"))
        if name.startswith("virtax-"):
            running.setdefault(name, set()).add(digest(exe))
    except OSError:
        pass  # A thread of the kernel, or one that has just ended.
def of(what):
    said = subprocess.run(["modinfo", "-F", what, "virtax_host"], capture_output=True, text=True)
    return said.stdout.strip()
loaded = read("/sys/module/virtax_host/srcversion")
if loaded and of("srcversion") == loaded and of("virtax_source"):
    running["virtax_host"] = {of("virtax_source")}
release = read("/usr/lib/raise/release")
own = read("/etc/virtax/worker.toml")
print(json.dumps(dict(
    node=own and tomllib.loads(own)["own"]["name"],
    programs={p[len(root):]: digest(p) for p in found if os.path.isfile(p)},
    running={name: sorted(all) for name, all in running.items()},
    release=release and {name: value for value, name in map(str.split, release.splitlines())},
    second=load and dict(boot=load["boot"], kernel=load["kernel"]["sha256"], image=load["initramfs"]["path"],
                         loaded=load["initramfs"]["sha256"]))))
"""


class Rig:
    patience = ASK
    # Never written down: see run.target. One for all, since the rounds of a run have several of these for one server.
    salt = secrets.token_hex(16)
    image = ("docker.io/library/python:3.12-alpine@sha256:"
             "3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc")

    def __init__(self, number, script=None, kind=None):
        """`kind`: a virtual server on this computer (qemu), or a real one that this computer listens to (metal). Without
        the word it is what AYW_RIG says, or a virtual one."""
        kind = kind or os.getenv("AYW_RIG", "qemu")
        if type(number) is not int or number < 1:
            raise ValueError("server number")
        self.number, self.kind, self.wait = str(number), kind, WAIT[kind]
        self.script = str(script or DRIVERS[kind])
        self.build = our_build()
        self.cpus = 2
        self.takeover = False  # Does this server hold a second Linux of ours?
        self.new_worker = False  # Is virtax's worker started again before each crash?
        self.orders = Path(os.getenv("AYW_ORDERS", "results/orders.jsonl"))  # Each order to crash that it was given.
        self.word = secrets.token_hex(16)
        self.session = None  # The newest one: a later look asks for its numbers.
        self.deadline = None

    def call(self, action, *args, timeout=120):
        if self.deadline:
            timeout = min(timeout, self.deadline - time.monotonic())
            if timeout <= 0:
                raise TimeoutError("shutdown")
        result = subprocess.run(["bash", self.script, action, self.number, *args],
                                capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        if result.returncode:
            # A failed CLI command can include the private endpoint in stderr.
            raise RuntimeError(f"{action} failed ({result.returncode})")
        return result.stdout.decode(errors="replace" if action == "console" else "strict")

    def again(self, ask, *args, **kind):
        """Ask until there is an answer, for ASK seconds."""
        end = time.monotonic() + self.patience
        while True:
            try:
                return ask(*args, **kind)
            except (RuntimeError, OSError, subprocess.SubprocessError):
                if self.deadline or time.monotonic() >= end:
                    raise
            time.sleep(0.5)

    def programs(self):
        said = json.loads(self.call("ssh", shlex.join(["python3", "-I", "-c", PROGRAMS]), timeout=30))
        value, _ = self.desk('sha256sum "$AYW_ROOT/usr/local/bin/vx"', timeout=10).split()
        said["programs"]["/usr/local/bin/vx"] = value
        return said

    def desk(self, command, timeout=120):
        """Runs this where vx is. In a cluster that is another server than the one with the machine."""
        return self.call("ssh", command, timeout=timeout)

    def key_files(self, folder):
        """The private keys of this server that this computer holds."""
        if self.kind == "qemu":
            return [folder.parent / "key", folder / "ssh_host_ed25519_key"]
        info = dict(line.split("=", 1) for line in self.call("show", timeout=30).splitlines())
        return [Path(info["login_file"])]

    def servers(self):
        """Each of them has keys of its own that say who it is. In a cluster there are more."""
        return [self]

    def only_there(self):
        """What only the servers themselves can say. One that is missing would be searched for in vain, and nothing would tell that."""
        asked = [(path, self.desk) for path in SECRETS]
        asked += [("/etc/ssh/ssh_host_*_key", partial(rig.call, "ssh")) for rig in self.servers()]
        for path, ask in asked:
            said = ask(f"cat {path}", timeout=10)
            if not any(len(line) >= 20 for line in said.splitlines()):  # tests/ci/keys.sh looks for no shorter one.
                raise ValueError(f"a server says no key that could be searched for: {path}")
            yield said.rstrip("\n") + "\n"

    @contextmanager
    def keys(self, folder):
        """Files with all the keys of this server, or of all servers of a cluster: those that lie here, and one with all the others."""
        with tempfile.TemporaryDirectory(dir=folder) as d:
            own = Path(d) / "own"
            own.touch(0o600)
            own.write_text("".join(self.only_there()))
            yield [*self.key_files(folder), own]

    def scan(self, path, offset):
        path.mkdir(parents=True, exist_ok=True)
        try:
            console = self.again(self.call, "console", "--from", str(offset), timeout=10)
            end = int(self.again(self.call, "console", "--size", timeout=5))
            if offset < 0 or end < offset or (end > offset and not console):
                raise ValueError("console changed during scan")
            hits = platform_faults(console)
            status = "INVALID" if hits else "checked"
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            status, hits = "unchecked", []
        with (path / "console-scan.log").open("x") as f:
            f.write(f"{status} from {offset}\n")
            for hit in hits:
                # Keep the error code, never the fault address.
                f.write(re.sub(r"segfault at .* error ", "segfault at redacted error ", hit) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return status

    def vx(self, *args, timeout=60):
        cmd = shlex.join(["timeout", str(timeout), "vx", *args])
        try:
            return self.desk("set -e; if test -r ./env; then . ./env; fi; " + cmd, timeout=timeout + 5)
        except RuntimeError as exc:
            raise RuntimeError("vx " + " ".join(args[:2])) from exc

    def labeled(self, kind, label):
        page = json.loads(self.vx(kind, "list", "--label", "witness=" + label, "--json"))
        if page.keys() != {kind + "s"}:
            raise ValueError("unexpected list fields")
        return page[kind + "s"]

    def remove(self, kind, row, end):
        ident = row["id"]
        if kind == "machine" and row["phase"] != "stopped":
            self.vx("machine", "stop", ident, "--wait", "--force")
        self.vx(kind, "release" if kind == "port" else "remove", ident)

    def make(self, owner, kind, *args, command=()):
        owner.provider = self

        def send(label):
            return json.loads(self.vx(kind, *args, "--label", "witness=" + label,
                                      "--json", *command))
        return owner.provision(kind, send)

    def disk(self, owner):
        """A copy of the disk that was prepared on the server, or a new one from the image. A server
        without a network needs the prepared one: ~/python.disk holds the ID of a disk that virtax
        made of exactly this image. The hash in its name says so, from whatever place it was fetched."""
        base = self.desk('if test -s "$HOME/python.disk"; then cat "$HOME/python.disk"; fi').strip()
        if base:
            row = json.loads(self.vx("disk", "get", base, "--json"))
            same = str(row["says"]["image"]).endswith("@" + self.image.split("@")[1])
            if not same or row["ready"] is not True:
                raise NoImage("the disk that ~/python.disk names is not a ready one of " + self.image)
            disk = self.make(owner, "disk", "copy", base)["id"]
        else:
            disk = self.make(owner, "disk", "from-image", self.image)["id"]
        try:
            self.vx("disk", "wait", disk, timeout=120)
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            if base:
                raise
            raise NoImage("virtax did not get the guest's image within 120 s. With no network there, make "
                          "a disk of it before and write its ID into ~/python.disk: vx disk from-image "
                          + self.image) from exc
        return disk

    def callers(self):
        """Who may reach the guest's port. A real server stands in the open internet, and virtax takes a
        public port off the network card before the server's own filter sees the packet. So there only the
        computer that asks is let in, which is the one that listens. A virtual one has a network of its own."""
        if self.kind == "qemu":
            return []
        info = dict(line.split("=", 1) for line in self.call("show", timeout=30).splitlines())
        address = ipaddress.ip_address(info["listener_address"].strip())
        if address.is_unspecified:
            raise ValueError("listener address")
        return [str(ipaddress.ip_network(address))]

    def create(self, owner):
        def make(kind, *args, command=()):
            return self.make(owner, kind, *args, command=command)

        callers = self.callers()
        disk = self.disk(owner)
        net = make("network", "create")["id"]
        machine = make(
            "machine", "create", disk, "--name", owner.run, "--cpus", str(self.cpus), "--memory", "512M",
            "--net", "eth0=" + net, "--wait", command=("--", "python", "-I", "-c",
            (HERE / "work.py").read_text(), "8080", (HERE / "guest.sh").read_text(), "/dev/console"))["id"]
        port = make("port", "allocate", "ports", "tcp", "--to", machine + ":eth0:8080",
                    *(word for block in callers for word in ("--from", block)))
        # virtax says itself who is let in. Without callers it is everybody, and then the address has to be a private one.
        if (port.get("from") or []) != callers or not callers and ipaddress.ip_address(port["address"]).is_global:
            raise ValueError("the port is open to others")
        self.machine = machine
        self.version = self.desk("if test -r ./env; then . ./env; fi; vx version").strip()
        self.right_release()
        self.target = f"{port['address']}:{port['port']}"
        self.inspection()

    def right_release(self):
        if release(self.version, self.takeover, self.build) != TODAY:
            raise ValueError("unexpected virtax build")

    def ear(self):
        """A program that writes what comes out of the guest's serial port. It ends by itself."""
        cmd = shlex.join(["timeout", "60", "vx", "machine", "console", self.machine])
        return ["bash", self.script, "ssh", self.number,
                "if test -r ./env; then . ./env; fi; exec " + cmd]

    def console(self, line):
        """Did the host's end of the serial port show this line? None: there was no way to listen."""
        end = time.monotonic() + ATTACH
        ear = None
        try:
            while time.monotonic() < end:
                if ear is None or ear.child.poll() is not None:
                    if ear:
                        ear.close()
                        time.sleep(0.2)
                    ear = Ear(self.ear())
                if ear.hears(line, 0.2):
                    return True
            # Before the guest gets the blame: is the machine there for virtax, and was somebody
            # listening for one more second?
            there = self.phase()["phase"] == "running"
            if ear.hears(line, 1):
                return True
            return False if there and ear.child.poll() is None else None
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            return None
        finally:
            if ear:
                ear.close()

    def inspection(self, timeout=15):
        data = inspect(self.target, timeout, self.word, self.session)
        data["printed"] = self.console(data["devices"]["console"])
        return data

    def witness(self, path, first):
        # Before the round, so that a guest that is new in the middle of one cannot know the word.
        tell(self.target, self.word)
        w = Witness.open(self.target, path, first=first, timeout=5, cpus=self.cpus,
                         console=self.console, word=self.word)
        self.session = w.session
        if not KERNEL.fullmatch(w.probes[0]["kernel"]):
            w.close()
            raise ValueError("unexpected guest kernel")
        return w

    def guests(self):
        """The processes on this server that run a guest now. virtax keeps some more, for the next ones."""
        return self.call("ssh", "for d in /proc/[0-9]*; do test \"$(cat $d/comm 2> /dev/null)\" = virtax-vmm "
                         "&& ls -l $d/fd | grep -q kvm-vcpu && echo ${d#/proc/}; done; true", timeout=10).split()

    def only_guest(self):
        """The one process on this server with processors of a guest."""
        found = self.guests()
        if len(found) > 1:
            raise Told("another machine runs on this server, and only one of them may be stopped")
        if not found or not found[0].isdecimal():
            raise Told("no process on this server runs the machine")
        return found[0]

    def stop_guest(self):
        """All processors of the guest stand still, from outside: the process that runs it is stopped."""
        process = self.only_guest()
        self.call("ssh", halt(process), timeout=15)
        return process

    def go_on(self, process):
        self.call("ssh", f"kill -CONT {process}", timeout=10)

    def restart_worker(self):
        """virtax's worker is started again, as an update of virtax does it, and the machine runs on. Before the crash the
        new worker has to have found the machine: it says so, with the machine's name, in its own part of the journal."""
        which = "systemctl show -P InvocationID virtax-worker"
        before, after = self.call("ssh", f"set -e; {which}; systemctl restart virtax-worker; {which}", timeout=60).split()
        end = time.monotonic() + self.patience
        look = (f"journalctl --no-pager -o cat _SYSTEMD_INVOCATION_ID={after}"
                # ignored: grep ends with 1 as long as the line is not there, and the loop looks for the line itself
                " | grep -a 'found a machine running' || true")
        while self.machine not in self.again(self.call, "ssh", look, timeout=30):
            if self.deadline or time.monotonic() >= end:
                raise RuntimeError("the new worker did not find the machine")
            time.sleep(0.5)
        return dict(before=before, after=after)

    def second(self):
        """Which Linux runs there, if a crash started it: only such a one has the crash's memory."""
        lines = self.call("ssh", "test -e /proc/vmcore || exit 0; uname -r; uname -v; "
                          "cat /proc/sys/kernel/random/boot_id /proc/uptime", timeout=10).splitlines()
        if not lines:
            return None
        release, build, start, up = lines
        if not BOOT.fullmatch(start):
            raise ValueError("server boot ID")
        return dict(release=release, build=build, boot=start, up_ms=int(float(up.split()[0]) * 1000))

    def phase(self):
        """What virtax says of the machine at this moment."""
        row = json.loads(self.vx("machine", "get", self.machine, "--json"))
        if row["id"] != self.machine:
            raise ValueError("wrong machine")
        if row["phase"] != "running" or not re.fullmatch(r"[\w-]+", row["on"]):
            return {k: row[k] for k in ("id", "phase")}
        return dict({k: row[k] for k in ("id", "phase", "on", "made")}, cpus=row["shape"]["cpus"])

    def state(self, after=False):
        """A guest that is down after a crash is a result. Before one it stops the run. After it virtax can need a
        moment itself: it is asked until it says that the machine runs, and in the end its last word counts."""
        end = time.monotonic() + self.patience
        while True:
            try:
                said = self.phase()
            except (RuntimeError, subprocess.TimeoutExpired):
                if not after:
                    raise
                said = {"id": self.machine, "phase": "unknown"}
            if "on" in said:
                return said
            if not after:
                raise ValueError("machine not running")
            if self.deadline or time.monotonic() >= end:
                return said
            time.sleep(0.5)

    def revive(self):
        """A guest that was lost in one round has to run again for the next."""
        try:
            self.vx("machine", "stop", self.machine, "--force", "--wait")
        except RuntimeError:
            pass  # One that is down already needs no stop. The start below has to work.
        self.vx("machine", "start", self.machine, "--wait")
        self.inspection()

    def restart(self):
        self.vx("machine", "stop", self.machine, "--force", "--wait")
        self.vx("machine", "start", self.machine, "--wait")
        return self.inspection()


def control(rig, path, case, first):
    before = rig.state()
    w = rig.witness(path, first)
    try:
        w.mark("boundary", {"case": case})
        if case == "restart":
            diagnostic = rig.restart()
        elif case == "live":
            time.sleep(0.05)
            diagnostic = None
        else:
            raise ValueError("case")
        result = w.check(diagnostic=diagnostic)
        save(path / "meta.json", dict(case=case, first=first, virtax=rig.version, schema=SCHEMA,
             before=before, after=rig.state(),
             disk_survived=(diagnostic or result).get("disk") == w.before["disk"]), "x")
        return result
    finally:
        w.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=int, required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--rounds", type=int, required=True)
    args = parser.parse_args()
    if not re.fullmatch("[a-z][a-z0-9-]{0,39}", args.run) or args.rounds < 1:
        parser.error("run or rounds")
    root = Path("results") / args.run
    root.mkdir(parents=True)
    rig = Rig(args.server, os.getenv("AYW_SERVER"))
    with session(args.run) as owner:
        with startup():
            rig.create(owner)
        return controls(args, rig, root)


def controls(args, rig, root):
    good = True
    answers = []
    for i in range(args.rounds):
        first = ("guest", "caller")[i % 2]
        for case, expected in (("live", "continuous"), ("restart", "guest_restarted")):
            out = root / f"{i+1}-{case}"
            offset = int(rig.call("console", "--size", timeout=5))
            try:
                result = control(rig, out, case, first)
            finally:
                scan = rig.scan(out, offset)
            if scan != "checked":
                result = dict(verdict="INVALID" if scan == "INVALID" else "INCOMPLETE", reason=scan)
            answers.append(result["verdict"])
            print(i+1, case, first, result["verdict"], result["reason"], flush=True)
            good &= result["reason"] == expected and result["verdict"] == (
                "PASS" if case == "live" else "FAIL")
    save(root / "totals.json", totals(answers), "x")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
