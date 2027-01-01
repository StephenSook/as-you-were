#!/usr/bin/env python3
"""./try [<how>]               a server with virtax panics for real, and an outside caller watches a machine on it. First with
                             virtax as its makers publish it, where the machine starts from zero. Then with our build, where
                             it has to go on. At the end both stand side by side
./try plain [<how>]          only the first half, the control
./try ours [<how>]           only the second half
./try doctor                 only says what this computer lacks, all at once, with one line that repairs it
./try check [<folder>...]    counts the named rounds again from their raw files. Without a folder it checks results/plain-*,
                             try-*, ours-*, github-ours/job-?, vx and the 8 real-server crashes in docs/EARLIER-BUILDS.md.
                             It also runs counted.py of rented-11, rented-12, rented-13 and rented-15, which asks one of their
                             three counters again of the raw files, and compares each output with its counted.txt.
                             It says which counts it skips. The two judges for vx need Linux, Python 3.12 and Go
./try forget                 takes the server and its disk away

How:
--yes   runs the line that repairs this computer without asking first
--step  waits for Enter before each part and says what comes, for whoever shows it to others
--mem   memory of the server with plain virtax in MiB (4096). The one with our build takes 8448
--build <folder>  our build from this folder, unpacked, and not the one that is published
--ask <seconds>   with our build the first caller goes on asking until so long after the crash (up to 3600), and not only for
                  some seconds. The round takes so much longer

It needs an x86-64 Linux computer with KVM. Not every processor will do for the second half, and it says so before anything is
loaded. Exit code: 0 as it has to be, 1 not, 2 it could not be tried, or something of the server is still there, 3 the round is
invalid. The scripts under it take more options: tests/qemu/server.sh, tests/rounds/plain.sh.
"""
import collections
import contextlib
import datetime
import errno
import fcntl
import ipaddress
import json
import os
import pathlib
import queue
import re
import select
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import termios
import threading
import time


def unexpected(kind, error, trace):
    """Python ends with 1 when nobody expected an error. Here that would mean that the control failed, and nothing was found."""
    sys.__excepthook__(kind, error, trace)
    print("./try broke off, and that says nothing about virtax.", file=sys.stderr)
    sys.exit(2)


if __name__ == "__main__":
    sys.excepthook = unexpected

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import alive  # noqa: E402
import doctor  # noqa: E402
import free  # noqa: E402

ROUND = HERE.parent / "rounds" / "plain.sh"
ARMS = HERE.parent / "rounds" / "arms.py"
SERVER = HERE / "server.sh"
MEMORY = 4096
OURS_MEMORY = 8448  # as tests/rounds/next.sh gives it
BUILD = HERE / "release.txt"  # which build of ours is published, and where
VIRTAX = re.search(r"(?m)^version (\S+)$", (HERE / "virtax.txt").read_text())[1]
MAKING = 4096  # what image.sh gives to the virtual computer that makes the disk


def place(name, standard, below):
    return pathlib.Path(os.environ.get(name) or pathlib.Path(os.environ.get(standard) or pathlib.Path.home() / below) / "as-you-were").absolute()


STATE = place("AYW_STATE", "XDG_STATE_HOME", ".local/state")
CACHE = place("AYW_CACHE", "XDG_CACHE_HOME", ".cache")
# The default is a range for tests of networks (RFC 2544), which a home is less likely to have: 192.168.88.0/24, the scripts'
# own, is that of some routers. Somebody may use it all the same, so pick() looks.
RANGE = os.environ.get("AYW_RANGE", "198.18")
BRIDGE = "aywt" if RANGE == "198.18" else "ayw"
MARK = "as-you-were"

# What happens, the line that says it has begun, and what it is for.
STEPS = [
    ("look", "looking over what is here already", None,
     ["what was loaded before is checked against its hash again"]),
    ("ubuntu", "loading Ubuntu 24.04 from its makers", r"image: downloading ubuntu",
     ["the server is a virtual computer, so that its Linux can really crash while yours stays up"]),
    ("packages", "loading Linux 7.0 and what goes with it, from Ubuntu", r"image: downloading \d+ packages",
     ["virtax wants Linux 7.0, and Ubuntu's disk comes with an older one",
      "each package is checked against the hash that we wrote down: you get the disk that we tested"]),
    ("disk", "making the server's disk, with Linux 7.0", r"image: making the disk",
     ["Ubuntu's own tools put it onto the disk now, and nothing is loaded for it any more",
      "this is done once"]),
    ("virtax", f"loading virtax v{VIRTAX} from its makers", r"image: downloading virtax",
     ["unchanged, and each file is checked against the hash that we wrote down"]),
    ("install", "installing virtax on the server", r"server \d+: installing",
     ["virtax's own installer does it, as on any real server",
      "it builds virtax's memory module for this Linux, then starts the control part and the worker",
      "a small Python image is fetched for the machine, so that the round needs no internet"]),
    ("start", "starting the server and waiting for virtax", r"server \d+: starting",
     ["both of its nodes have to say that they are alive, and KVM has to run a processor in it"]),
    ("machine", "starting a virtax machine on it", r"server \d+: it is up",
     ["a small program that counts, and answers whoever asks over TCP"]),
    ("talk", "a caller outside talks to the machine", r"round: the caller is connected",
     ["one connection, a question every 50 ms, and a value that is only in the machine's memory"]),
    ("crash", "the server's Linux has crashed, the caller waits", r"round: planted crash",
     ["we asked its kernel to panic, and nothing helps it up but its own restart"]),
    ("old", "waiting for word on the old connection", r"round: a new connection",
     ["a new caller got an answer. What does the first one hear? If it is nothing, this takes two minutes"]),
    ("end", "reading the server's side of it", r"round: the old connection",
     ["each processor of the machine is asked for a minute whether it goes on, and then the server",
      "its console, its boot id, and whether anything else went wrong"]),
]
LOADED = ("ubuntu", "packages", "disk", "virtax")
# The same for our build. Only what is another thing there has other words.
SAME = {step[0]: step for step in STEPS}
OURS = [
    SAME["look"],
    ("build", "loading our build of virtax", r"image: downloading as-you-were",
     ["its hash stands in this repository, and so does its source"]),
    *(SAME[key] for key in ("ubuntu", "packages", "disk", "virtax")),
    ("install", "installing our build on a server of its own", r"server \d+: installing",
     ["the same installer of virtax does it, and all but our parts is virtax's own release"]),
    SAME["start"],
    ("keep", "setting memory aside on it, for machines and for a second Linux", r"server \d+: it is up",
     ["the machines' memory gets a place that the next Linux leaves alone"]),
    ("again", "starting it again, so that this counts", r"Restart this server now", []),
    # An older build, given with --build, is helped with this, and then that is where the step begins.
    ("second", "putting the second Linux into its place", r"\S+ the server gets its second Linux ready by itself|\S+/net: \d+ bytes",
     ["the server does it by itself at every start. It lies ready in memory and does nothing until the first one crashes"]),
    ("machine", "starting a virtax machine on it", r"\S+ server \d+ is ready and keeps ", SAME["machine"][3]),
    SAME["talk"],
    ("crash", "the server's Linux has crashed, the second one takes over", r"round: planted crash",
     ["it finds the machine in memory, and gives it its processors, its network and its disk again"]),
    ("old", "the first caller goes on asking", r"round: a new connection",
     ["we ask the server which Linux it runs now, and whether the old connection goes on through it"]),
    SAME["end"],
]
# How long each took in one run on a boxd machine, as this program kept it there, and what ran. It is what is said until this
# computer has times of its own.
ELSEWHERE = HERE / "times.json"


def timed(step, build):
    """The name under which the time of a step is kept. What is loaded is the same for both halves. The rest is not."""
    return step if not build or step in LOADED else f"ours-{step}"


def minutes(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


def stop(why):
    print(why, file=sys.stderr)
    sys.exit(2)


def own_folder(folder):
    """The folder is there, and it is ours alone: whoever else could write into it could put a link where a file will be."""
    folder.parent.mkdir(parents=True, exist_ok=True)
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        pass
    what = folder.lstat()
    if stat.S_ISLNK(what.st_mode):
        stop(f"{folder} is a link: name the folder itself")
    if not stat.S_ISDIR(what.st_mode):
        stop(f"{folder} is not a folder")
    if what.st_uid != os.getuid():
        stop(f"{folder} belongs to user {what.st_uid}, not to you: name another folder with AYW_STATE")
    if stat.S_IMODE(what.st_mode) != 0o700:
        stop(f"{folder} is open to others: look at what lies in it, then chmod 700 it")


def made_up(ask=lambda: socket.gethostbyname("github.com")):
    """Whether names are answered with addresses out of the range that ./try takes. A VPN or proxy does that for programs that
    it wants to catch, and no address and no route of this computer has to show it."""
    said = []

    def look():
        try:
            said.append(ask())
        except OSError:
            pass  # no internet: then nothing is made up either

    looking = threading.Thread(target=look, daemon=True)
    looking.start()
    looking.join(3)
    return bool(said) and ipaddress.ip_address(said[0]) in free.FOR_TESTS


def alias(interface):
    """The mark on a network card, None if there is no card of that name. One that is there and cannot be read is an error."""
    at = pathlib.Path(f"/sys/class/net/{interface}")
    try:
        return (at / "ifalias").read_text().strip()
    except OSError:
        if at.exists():
            raise
        return None


class Server:
    """One that ./try makes, in a network that nobody else on this computer has: number 1 with plain virtax, 2 with our build."""

    def __init__(self, network, number=1):
        self.network, self.number = str(network), str(number)
        self.name = f"{BRIDGE}{network}-{number}"
        self.folder = STATE / self.name
        # It was made by ./try, and not by hand with server.sh. The word lies in the folder, so it goes for no later one.
        self.sign = self.folder / "made-by-try"
        # The folders as they are called here: "./state" is the same one for a person, and another word for the scripts.
        self.environment = {**os.environ, "AYW_STATE": str(STATE), "AYW_CACHE": str(CACHE), "AYW_RANGE": RANGE, "AYW_NET": self.network}
        self.lock = None

    @staticmethod
    def made():
        """Those that ./try has made and that are here still."""
        found = STATE.glob(f"{BRIDGE}[0-9]*-[12]/made-by-try") if STATE.is_dir() else []
        made = [Server(*x.parent.name[len(BRIDGE):].split("-")) for x in sorted(found)]
        return [x for x in made if x.network == os.environ.get("AYW_NET", x.network)]

    @staticmethod
    def pick():
        """Number 1 in the network of last time, or in the next whose addresses are free."""
        made = [Server(network) for network in dict.fromkeys(x.network for x in Server.made())]
        if "AYW_NET" in os.environ or not shutil.which("ip"):
            return made[0] if made else Server(os.environ.get("AYW_NET", 88))
        other = "Start it with others: AYW_RANGE=192.168 ./try" if RANGE == "198.18" else "Name a free number: AYW_NET=<n> ./try"
        if RANGE == "198.18" and made_up():
            stop(f"a VPN or proxy on this computer answers names with addresses in {free.FOR_TESTS}, where ./try wants to have its server. {other}")
        ways, who = free.ways(), "other servers have them all"
        for server in [*made, *map(Server, (*range(88, 256), *range(88)))]:
            bridge = f"{BRIDGE}{server.network}"
            both = server, Server(server.network, 2)
            if alias(bridge) not in (None, MARK) or any(alias(x.name) not in (None, f"{MARK} {x.folder}") for x in both):
                continue
            if any(x.folder.exists() and not x.sign.exists() for x in both):
                continue  # somebody's own, made with server.sh
            who = free.taken(f"{RANGE}.{server.network}.0/24", ways, bridge if alias(bridge) else "")
            if not who:
                return server
        stop(f"no addresses in {RANGE}.0.0/16 are free on this computer ({who}). {other}")

    def take(self):
        """Nobody else can use it until this program and all that it has started for it end, see session in server.sh."""
        if self.lock:
            return
        path = STATE / f"{self.name}.session"
        self.lock = open(path, "a+", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW))
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            who = path.read_text().strip() or "a command of server.sh"
            by = re.search(r"process (\d+)", who)
            gone = " That process is gone, what it started is not." if by and not os.path.exists(f"/proc/{by[1]}") else ""
            stop(f"{self.name} is in use ({who}): wait until that ends, or stop it.{gone} Nothing was changed")
        if self.folder.exists() and not self.sign.exists():
            stop(f"{self.folder} was made with server.sh and not by ./try, so ./try leaves it alone: take another number")
        self.lock.truncate(0)
        self.lock.write(f"./try, process {os.getpid()}, since {datetime.datetime.now(datetime.timezone.utc):%H:%M:%S} UTC")
        self.lock.flush()
        self.environment["AYW_SESSION"] = str(self.folder)

    def make(self):
        """Its folder, which says from its first moment on who made it. Only a server that is taken is made."""
        if not self.folder.exists():
            new = pathlib.Path(tempfile.mkdtemp(prefix="new-", dir=STATE))
            (new / self.sign.name).touch()
            new.rename(self.folder)

    def held(self, *command):
        """The command as one that has the lock too, as number 6, where server.sh looks for it. So the lock is held as long as
        anything of it still runs, also when this program here is killed."""
        lock = self.lock.fileno()
        return {"args": ["bash", "-c", f'exec 6<&{lock} {lock}<&-; exec "$@"', "held", *map(str, command)] if lock != 6 else [*map(str, command)],
                "env": self.environment, "pass_fds": [lock]}

    def run(self, *words):
        return subprocess.run(**self.held("bash", SERVER, *words), stdin=subprocess.DEVNULL)

    def there(self):
        """Which parts of it are made already: base, virtax, installed. And why that could not be seen, if so."""
        said = subprocess.run(["bash", str(SERVER), "there", self.number], env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        # Each script on the way says that it stopped. The reason is what the first program said, or else the first of these.
        words = said.stderr.split("\n") if said.stderr.strip() else [f"the look ended with {said.returncode} and without a word"]
        why = " ".join([x for x in words if x and not x.startswith("STOPPED at ")] or words[:1])[-300:]
        return {line.split()[0] for line in said.stdout.splitlines() if line}, why if said.returncode else ""

    def left(self):
        """What of it is on this computer now, for a person. What cannot be looked at counts as left."""
        try:
            return self.seen()
        except OSError as error:
            return [f"perhaps all of it, because {error.filename} cannot be read ({error.strerror})"]

    def seen(self):
        bridge = f"{BRIDGE}{self.network}"
        found = [f"its cable {self.name}"] if alias(self.name) == f"{MARK} {self.folder}" else []
        half = self.folder / "half-made"  # see card in server.sh
        if half.exists() and alias(half.read_text().strip()) is not None:
            found.append(f"its network card {half.read_text().strip()}, half made")
        # With the cable of another server on it, the bridge is that one's too.
        if alias(bridge) == MARK and set(os.listdir(f"/sys/class/net/{bridge}/brif")) <= {self.name}:
            found.append(f"its bridge {bridge}")
        return found + [f"its process {process}" for process in alive.told(self.folder / "qemu.pid")]

    def say_where_it_is(self):
        left = self.left()
        if left:
            print(f"\nNot all of the server is down. Still there: {', '.join(left)}. ./try forget takes it away.")
        else:
            print("\nThe server is down.")
        return not left


class Times:
    def __init__(self, own):
        self.path = own
        self.there = json.loads(ELSEWHERE.read_text())["seconds"] if ELSEWHERE.exists() else {}
        try:
            self.here = json.loads(own.read_text())
        except (OSError, ValueError):
            self.here = {}

    def of(self, key):
        return self.here.get(key, self.there.get(key, 0))

    def known(self, key):
        return key in self.here or key in self.there

    def said(self, key):
        if key in self.here:
            return f"{minutes(self.here[key])} last time"
        return f"{minutes(self.there[key])} on a boxd machine" if key in self.there else "not timed yet"

    def keep(self, key, seconds):
        self.here[key] = round(seconds, 1)
        try:
            self.path.write_text(json.dumps(self.here, indent=1) + "\n")
        except OSError:
            pass  # only the display uses them


class Screen:
    """One line that moves. Without a terminal: a line at each beginning and end, and a sign of life every 20 seconds."""

    def __init__(self, out=sys.stdout):
        self.out, self.moves = out, out.isatty()
        self.clear = "\r\x1b[K" if self.moves else ""

    def begin(self, label, said, purpose=(), usual=0):
        self.label, self.said, self.purpose, self.usual = label, said, purpose, usual
        self.began = self.told = time.monotonic()
        if not self.moves:
            self.say(f"  now          {label} ({said}){''.join(f'{chr(10)}               {x}' for x in purpose)}")

    def move(self, detail=""):
        took = time.monotonic() - self.began
        if self.usual and took > 3 * self.usual + 60:
            detail = f"{detail + '. ' if detail else ''}Much longer than it should take. If nothing comes, it gives up by itself"
        if self.moves:
            more = detail or (self.purpose[int(took / 9) % len(self.purpose)] if self.purpose else "")
            line = f"  {'|/-+'[int(took * 8) % 4]}    {minutes(took):>5}   {self.label} ({self.said}): {more}"
            print(self.clear + line[:shutil.get_terminal_size().columns - 1], end="", file=self.out, flush=True)
        elif time.monotonic() - self.told >= 20:
            self.told = time.monotonic()
            self.say(f"       {minutes(took):>5}   {detail or 'still at it'}")

    def end(self, word="done"):
        took = time.monotonic() - self.began
        self.say(f"  {word:<4} {minutes(took):>5}   {self.label}")
        return took

    def say(self, line):
        print(self.clear + line, file=self.out, flush=True)


def caller(folder):
    """What the caller outside knows at this moment, from its own file."""
    try:
        with open(folder / "caller.jsonl", "rb") as file:
            file.seek(max(0, file.seek(0, 2) - 4000))
            lines = [json.loads(x) for x in file.read().split(b"\n")[1:-1]]
        last = next(x for x in reversed(lines) if "answer" in x)
    except (OSError, ValueError, StopIteration):
        return ""
    if "end" in lines[-1]:
        return lines[-1]["end"]
    silent = (time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - last["ns"]) / 1e9
    return f"the machine counts {last['answer']['count']}" + (f", no answer for {silent:.0f} s" if silent > 1 else "")


def size(files):
    """How many bytes are really there of these: some may not have begun, or have just got their final name."""
    total = 0
    for file in files:
        with contextlib.suppress(OSError):
            total += file.stat().st_blocks * 512
    return total


class Growing:
    """What a step has brought so far, from the files themselves. When too little comes, it says so at that moment."""
    LONG, SLOW = 90, 100_000  # seconds, and bytes in each of them
    STILL = 180  # seconds: when a disk is made, there is work for a minute in which nothing is written

    def __init__(self, step, line, screen):
        self.step, self.screen, self.seen, self.told = step, screen, collections.deque(), False
        self.all = re.search(r", (\d+ MB)$", line)

    def files(self):
        if self.step == "ubuntu":
            return CACHE.glob("ubuntu-24.04-*.part")
        if self.step == "packages":
            names = [x.split("/")[-1] for x in (HERE / "packages.txt").read_text().splitlines() if x[:1] != "#"]
            return [CACHE / "packages" / f"{x}{end}" for x in names for end in ("", ".part")]
        if self.step == "build":
            return CACHE.glob("as-you-were-*")
        return CACHE.glob("making.*/disk.qcow2" if self.step == "disk" else f"virtax-{VIRTAX}/releases/{VIRTAX}/*")

    def said(self):
        now, here = time.monotonic(), size(self.files())
        if not self.seen or now - self.seen[-1][0] >= 1:
            self.seen.append((now, here))
        window = self.STILL if self.step == "disk" else self.LONG
        while len(self.seen) > 1 and now - self.seen[1][0] >= window:
            self.seen.popleft()
        began, was = self.seen[0]
        if now - began >= window and not self.told:
            rate = (here - was) / (now - began)
            if self.step == "disk" and here <= was:
                self.warn(f"nothing was written to the disk for {now - began:.0f} s")
            elif self.step != "disk" and rate < self.SLOW:
                self.warn(f"only {max(0, rate) / 1000:.0f} kB came in each second for {now - began:.0f} s, from all addresses together")
        if not here:
            return ""  # it has not begun, or has just ended
        if self.step == "disk":
            return f"{here / 1e9:.2f} GB written so far"
        return f"{here / 1e6:.0f} MB{' of ' + self.all[1] if self.all else ''} are here"

    def warn(self, what):
        self.told = True
        self.screen.say(f"  slow         {what}.\n               It goes on. If you stop it with Ctrl+C, what is here stays, and the next start goes on from there")


LONGEST = 25 * 60  # seconds for one step of a round: every wait in its scripts that names a limit ends before that
CLEANING = 90  # seconds: longer than server.sh waits for a server that does not want to go down


def running(group):
    """What of a process group still runs. One that has ended and that nothing has asked about yet does not."""
    found = []
    for stat in pathlib.Path("/proc").glob("[0-9]*/stat"):
        try:
            state, _, its = stat.read_text().rpartition(")")[2].split()[:3]
        except (OSError, ValueError):
            continue  # it has ended meanwhile
        if int(its) == group and state not in "ZX":
            found.append(int(stat.parent.name))
    return found


def clear(group):
    """Ends what a script has left in the background: it holds the server, too, and the next step would find it in use. The
    server itself is not in the group, it has a session of its own."""
    for what in (signal.SIGTERM, signal.SIGKILL):
        until = time.monotonic() + 5
        while left := running(group):
            if time.monotonic() > until:
                break
            for process in left:
                try:
                    os.kill(process, what)
                except (ProcessLookupError, PermissionError):
                    pass  # it has ended meanwhile, or it is root's and has to end by itself
            time.sleep(0.1)


def follow(command, log, screen, react, detail, late=lambda: None, **more):
    """Runs it, keeps all it says in the log, hands each line to react. Ctrl+C reaches all of it, and it may clean up.
    Gives back its exit code and why it was stopped, if it was: "Ctrl+C", what is wrong with the log, or what late says: that
    is asked again and again, and when it gives a reason, that ends it."""
    said, keep, stopped, until, silent = queue.Queue(), open(log, "x", buffering=1), None, None, None
    # A group of its own in the same terminal session: there sudo still knows that the password was given.
    run = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                           errors="replace", preexec_fn=os.setpgrp, **more)  # process_group is not known to Python 3.10

    def read():
        broken = False
        try:
            for line in run.stdout:
                # Without a log it is still read to its end: or it would stand still in the middle of cleaning up.
                try:
                    if not broken:
                        keep.write(line)
                except OSError as error:
                    broken = True
                    said.put(error)
                said.put(line.rstrip("\n"))
        finally:
            said.put(None)

    def send(what):
        try:
            os.killpg(run.pid, what)
        except ProcessLookupError:
            pass  # it has ended meanwhile

    def halt(why):
        nonlocal stopped, until
        if not stopped:
            stopped, until = why, time.monotonic() + CLEANING
            screen.say("  stopping, and taking down what was put up")
            send(signal.SIGINT)

    threading.Thread(target=read, daemon=True).start()
    try:
        while True:
            try:
                if until and time.monotonic() > until:
                    send(signal.SIGKILL)
                    until = None
                if why := not stopped and run.poll() is None and late():
                    halt(why)
                # It has ended when its process has, and all that it said was read. Something that it left behind may keep the
                # pipe open for ever, and it may close the pipe and run on: neither is waited for without an end.
                if run.poll() is not None and silent and time.monotonic() > silent:
                    clear(run.pid)
                    return run.returncode, stopped
                try:
                    line = said.get(timeout=0.12)
                except queue.Empty:
                    if run.poll() is not None and not silent:
                        silent = time.monotonic() + 2
                    screen.move(detail())
                    continue
                if line is None:
                    silent = 1
                elif isinstance(line, OSError):
                    halt(f"The disk is full: {log} could not be written" if line.errno == errno.ENOSPC else f"{log} could not be written: {line.strerror}")
                elif not stopped:
                    react(line)
            except KeyboardInterrupt:
                halt("Ctrl+C")
    finally:
        if run.poll() is None:
            send(signal.SIGINT)
        try:
            keep.close()
        except OSError:
            pass  # the disk is full, and that was said


class Steps:
    """The round waits at each "round: next: ..." until Enter is pressed here. Without --step it never does."""

    def __init__(self, wanted, screen):
        self.wanted, self.screen, self.waits, self.pipe = wanted, screen, False, os.pipe() if wanted else ()

    def give(self, held):
        """Lets a command have the end that it reads from."""
        if self.wanted:
            held["env"] = {**held["env"], "AYW_STEP": str(self.pipe[0])}
            held["pass_fds"] = [*held["pass_fds"], self.pipe[0]]
        return held

    def says(self, line):
        """Whether this line of the round is one that waits."""
        found = re.match("round: next: (.*)", line)
        if found:
            termios.tcflush(sys.stdin, termios.TCIFLUSH)  # a key that was pressed before does not count
            self.screen.say(f"\n  next         {found[1]}.\n               Press Enter")
            self.waits = True
        return bool(found)

    def go_on(self):
        if self.waits and select.select([sys.stdin], [], [], 0)[0]:
            if not sys.stdin.readline():
                raise KeyboardInterrupt  # the terminal is gone
            self.waits = False
            os.write(self.pipe[1], b"\n")


def report(folder, said, disk):
    """One file that says what ran, what came out, and how somebody else counts it again."""
    def lines(path):
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else ["(not here)"]

    meta, theirs = json.loads((folder / "meta.json").read_text()), CACHE / f"virtax-{VIRTAX}/releases/{VIRTAX}"
    commit = subprocess.run(["bash", str(HERE.parent / "rounds/which-tree.sh"), "--commit"], capture_output=True, text=True).stdout.strip()
    ours = meta.get("ours")
    chain = subprocess.run(["qemu-img", "info", "--backing-chain", "--output=json", str(disk)],
                           capture_output=True, text=True).stdout
    base = next((pathlib.Path(x["filename"]) for x in json.loads(chain or "[]") if "/base-" in x["filename"]), CACHE / "base-unknown")
    build = [f"{ours['manifest_sha256']}  manifest.json of our build, commit {ours['commit']}: it names every file with its hash"] if ours else []
    disks = [f"{lines(base.with_name(base.name + '.sha256'))[0]}  {base.name}: Ubuntu 24.04 with Linux 7.0"]
    parts = [
        ("What ran", [f"at             {meta['utc']}", f"as-you-were    commit {commit or 'unknown'}, tree {meta['tree']}",
                      f"virtax         {meta['virtax']}", f"server         Linux {meta['kernel']}, processor {meta['processor']}"]),
        ("What it was made from (SHA-256)", [*disks, *build, *(x for x in lines(theirs / "SHA256SUMS") if (theirs / x.split()[-1]).exists())]),
        ("What came out", said),
        ("What was counted (SHA-256)", lines(folder / "SHA256SUMS")),
        ("How to count it again, on any computer with Python", [f"./try check {folder}"]),
    ]
    text = "\n\n".join("\n".join([title, *(f"  {line}" for line in body)]) for title, body in parts)
    (folder / "report.txt").write_text(f"One round of ./try\n\n{text}\n", encoding="utf-8")


def repaired(report=None):
    """What ./try has installed here so far, and whom it put into the group: ./try forget says how to take that back. With a
    report, what this one lacks is added, before it is installed."""
    note = STATE / "repaired.json"
    packages, member = [], None
    try:
        packages, member = json.loads(note.read_text())
    except (OSError, ValueError, TypeError):
        pass  # nothing was installed yet, or nothing says so
    if report:
        packages, member = sorted({*packages, *report.packages}), report.member or member
        # A start that is stopped here must not leave half a note: then the way back would be forgotten.
        new = note.with_name(f"{note.name}.{os.getpid()}")
        new.write_text(json.dumps([packages, member]))
        new.replace(note)
    return packages, member


def look(memory, servers):
    # Estimates, rounded up from the size of the files after a run: the most that is there at once was not measured.
    # The servers run one after the other, so the memory of the larger one is enough. Their disks are there at the same time.
    there, broken = servers[0].there()
    disk = [(0 if "base" in there else 5e9) + (0 if "virtax" in there else 1e9), 0]
    for server in servers:
        disk[0] += 5e8 if server.number == "2" else 0
        disk[1] += 1e9 if server.number == "1" and "installed" in there else 2e9
    memory = max(memory if servers[0].number == "1" else 0, OURS_MEMORY if servers[-1].number == "2" else 0, 0 if "base" in there else MAKING)
    report = doctor.look([CACHE, STATE], disk, (memory + 512) * 2**20)
    if broken and not report.missing:  # else it may be for want of what is named already
        report.lacks(f"what is here from the last time could not be looked at: {broken}", by_hand=True)
    if len(servers) == 2:
        report.missing = [f"{x}. The first half alone, ./try plain, needs {doctor.size((MEMORY + 512) * 2**20)}" if "of memory are needed" in x else x
                          for x in report.missing]
    return report


def take(numbers, server=None):
    """The servers with these numbers, in one network and ours until the end."""
    server = server or Server.pick()
    servers = [Server(server.network, number) for number in numbers]
    for server in servers:
        server.take()
    return servers


asked_sudo = False


def prepare(yes, memory, numbers):
    """The computer is fit when this returns, and the servers that come back are ours until the end. All questions are asked
    here, before anything is made."""
    global asked_sudo
    asks = sys.stdin.isatty()
    own_folder(STATE)
    servers = take(numbers)
    report = look(memory, servers)
    doctor.show(report)
    commands = report.repair()
    if report.missing:
        if not commands or not (yes or asks):
            sys.exit(2)
        try:
            if not yes and input("Shall I run it now? [Y/n] ").strip().lower() not in ("", "y", "yes"):
                sys.exit(2)
        except EOFError:  # Ctrl+D
            print()
            sys.exit(2)
    if doctor.password():
        if not asks:
            stop("sudo wants a password here: start this in a terminal")
        print("\nroot is needed for the server's network cable, and for the line above if there is one. It is asked for once.")
        if subprocess.run(["sudo", "-v"]).returncode:
            sys.exit(2)
        asked_sudo = True
        now = doctor.Report()
        doctor.cable(now, asked=True)
        if now.missing:
            stop(now.missing[0])
    if report.missing:
        screen, last, times = Screen(), [""], Times(STATE / "times.json")
        repaired(report)
        screen.begin("running that line", times.said("repair"))

        def react(said):
            last[0] = said

        for number, command in enumerate(commands, 1):
            log = STATE / f"repair-{os.getpid()}-{number}.log"
            code, stopped = follow(command, log, screen, react, lambda: last[0][:60])
            if code or stopped:
                screen.end("off")
                stop(stopped or f"{shlex.join(command)} ended with {code}, see {log}")
        times.keep("repair", screen.end())
        again = Server.pick()  # the program ip, which knows whose addresses are free, may have been missing before
        if again.network != servers[0].network:
            servers = take(numbers, again)
        report = look(memory, servers)
        if report.missing:
            doctor.show(report)
            stop("the line ran, and this is still missing")
    if report.join:
        # The group was given after this login began. sg starts this once more as a member, so no new login is needed.
        if "AYW_JOINED" in os.environ:
            stop(f"started again as a member of the group {doctor.GROUP}, and /dev/kvm still does not open: log out and in, then try again")
        # The new process must end the same sudo session.
        os.environ["AYW_JOINED"] = "sudo" if asked_sudo else "1"
        words = [sys.executable, "-I", str(HERE / "try.py"), *sys.argv[1:]]
        sys.stdout.flush()
        os.execvp("sg", ["sg", doctor.GROUP, "-c", shlex.join(words)])
    return servers


def awake(done):
    """sudo forgets the password after a quarter of an hour."""
    while subprocess.run(["sudo", "-n", "-v"], stdin=subprocess.DEVNULL, capture_output=True).returncode == 0:
        if done.wait(60):
            break


def alone_took(folder):
    """What the control needed for what the other half was not given time enough for: how long a computer needs is its own."""
    ran, said = json.loads((folder / "meta.json").read_text())["up_seconds"], (folder / "start.jsonl").read_text().splitlines()
    first, last = (json.loads(said[x])["ns"] for x in (0, -1))
    return f"On this computer the machine of virtax alone ran after {ran:.0f} s, and its program answered {(last - first) / 1e9:.0f} s later."


def to_do(there, build):
    """The steps that a half still has before it when these parts of its server are there, each by the name of its time."""
    here = {"ubuntu": "base" in there, "packages": "base" in there, "disk": "base" in there, "virtax": "virtax" in there,
            "install": "installed" in there and not build, "build": build != "release"}
    return [timed(part[0], build) for part in (OURS if build else STEPS) if not here.get(part[0])]


def about(times, keys, ask=0):
    """How long these steps take together, to half a minute. ask: how long the first caller of our build is asked for."""
    unknown = [x for x in keys if not times.known(x)]
    if unknown not in ([], ["ours-build"]):
        return "some minutes"
    # The processors of the machine are asked for a minute in any case, and that goes on while the first caller asks.
    more = max(0, ask - 60) if "ours-old" in keys else 0
    return f"about {max(1, round((sum(map(times.of, keys)) + more) / 30)) / 2:g} min" + (" and the time to load our build" if unknown else "")


def heading(there, build, times, after=None, second=False, ask=0):
    """What is going to happen in a half, and how long it takes. after: the build of the half that comes after this one."""
    return (f"A server with {'our build of ' if build else ''}virtax v{VIRTAX}{'' if build else ' as its makers publish it'} is going to crash. "
            f"This{' half' if after or second else ''} takes {about(times, to_do(there, build), ask)}."
            # Our build is not loaded again either, as if it came from a folder.
            + ("" if "base" in there else " It loads 1 GB, and only this once: the next time it takes "
               f"{about(times, to_do({'base', 'virtax', 'installed'}, build and 'loaded'), ask)}.")
            + (f" The other half, with our build, comes after it and takes {about(times, to_do({'base', 'virtax'}, after), ask)}." if after else ""))


def half(memory, server, step=False, build=None, alone=None, after=None, ask=0):
    """One round: the control on server 1, or the same with our build on server 2, with the folder of the control if there was one.
    after: the build of the half that comes after this one. ask: how long after the crash the first caller of our build is asked for.
    Gives back its exit code and its folder."""
    times, screen = Times(STATE / "times.json"), Screen()
    steps, plan = Steps(step, screen), OURS if build else STEPS
    out = STATE / f"{'ours' if build else 'try'}-{datetime.datetime.now(datetime.timezone.utc):%Y%m%dT%H%M%SZ}"
    log = out.with_suffix(".log")

    def key(i):
        return timed(plan[i][0], build)

    print(f"\n{heading(server.there()[0], build, times, after, bool(alone), ask)}\n")
    ask = ask if build else 0

    def usual(i):
        return times.of(key(i)) + (ask if plan[i][0] == "old" else 0)

    at, result, growing = 0, [], None

    def begin():
        screen.begin(plan[at][1], f"for {ask} s" if ask and plan[at][0] == "old" else times.said(key(at)), plan[at][3], usual(at))

    def keep(seconds):
        # How long somebody talked meanwhile says nothing about the next time, nor how long the caller was told to ask.
        if not step and not (ask and plan[at][0] == "old"):
            times.keep(key(at), seconds)

    def react(line):
        nonlocal at, growing
        if steps.says(line):
            return
        lost = re.match(r"(?:image: )?(.* did not come from .*)", line)
        if lost:
            screen.say(f"               {lost[1]}")
            return
        for i in range(at + 1, len(plan)):
            if re.match(plan[i][2], line):
                keep(screen.end())
                if plan[i][0] == "crash":
                    screen.say(f"               {line.removeprefix('round: ')}")
                at = i
                growing = Growing(plan[i][0], line, screen) if plan[i][0] in ("build", *LOADED) else None
                begin()
                return
        if result or re.match("CONTROL|CARRIED ON|HALF DEAF|SILENT|WAS SILENT|STARTED ANEW|LOST|INCOMPLETE|INVALID", line):
            result.append(line)

    def late():
        # What is loaded says itself when too little comes. With --step somebody may be talking.
        longest = LONGEST + (ask if plan[at][0] == "old" else 0)
        if step or growing or time.monotonic() - screen.began < longest:
            return None
        return f"It gave up: '{plan[at][1]}' was not through after {longest // 60} minutes"

    def detail():
        steps.go_on()
        if growing:
            return growing.said()
        return caller(out) if plan[at][0] in ("talk", "crash", "old") else ""

    begin()
    server.make()
    if not build:
        server.environment["AYW_MEM"] = str(memory)
    server.environment["AYW_ASK_SECONDS"] = str(ask)
    held = steps.give(server.held("bash", ROUND, "run", server.number, out, *(["--ours", build] if build else [])))
    code, stopped = follow(held.pop("args"), log, screen, react, detail, late, **held)
    if stopped:
        screen.end("off")
        if stopped != "Ctrl+C":
            print(f"\n{stopped}.\n{doctor.computer()}")
        server.say_where_it_is()
        print("What was loaded and made so far stays, the next start goes on from there.")
        return 2, None
    if not result or "broke off" in result[0]:
        screen.end("off")
        print(f"\nIt broke off. The last lines of {log}:\n")
        print("".join(f"  {x}\n" for x in log.read_text(errors="replace").splitlines()[-12:]), end="")
        if alone and result and re.search(r"was not up after|gave no answer within", result[0]):
            print(f"\n{alone_took(alone)}")
        print(f"\n{doctor.computer()}")
        server.say_where_it_is()
        print()
        return 3 if code == 3 else 2, None  # 1 would say that the round is whole, and that nothing was lost in it
    keep(screen.end())
    print("\n" + "\n".join(result))
    if "broke_off" not in json.loads((out / "meta.json").read_text()):
        report(out, result, server.folder / "disk.qcow2")
        print(f"\nWhat ran, and what came out:  {out}/report.txt")
    print(f"Count it again:               ./try check {out}")
    if not server.say_where_it_is():
        code = code or 2
    return code, out


def rounds(memory, servers, step=False, build=None, ask=0):
    """Both halves, or one of them, and what came out side by side. The second one says nothing without the first."""
    worst, outs, took = 0, [], []
    for server in servers:
        began = time.monotonic()
        code, out = half(memory, server, step, build if server.number == "2" else None, outs[0] if outs else None,
                         build if server.number == "1" and len(servers) == 2 else None, ask)
        worst = max(worst, code)
        if out and code in (0, 1):
            outs.append(out)
            took.append(f"{minutes(time.monotonic() - began)} with {'our build' if server.number == '2' else 'virtax alone'}")
        if code:
            break
    if outs:
        both = subprocess.run([sys.executable, "-I", str(ARMS), "show", *map(str, outs)], capture_output=True, text=True)
        print(f"\n{(both.stdout or both.stderr).strip()}\n\nMinutes that it took: {', '.join(took)}.")
    print(f"The servers' disks are in {STATE}, what they were made from in {CACHE}.\n./try forget takes the servers and their disks away.")
    return worst


def forget():
    if STATE.exists():
        own_folder(STATE)
    servers, stays = Server.made(), doctor.leaves(*repaired())
    if not servers:
        print(f"There is no server of ./try in {STATE}.")
    # All of them first: or the first is gone when it turns out that the second is in use.
    for server in servers:
        server.take()
    worst = 0
    for server in servers:
        code = server.run("forget", server.number).returncode
        left = server.left() + ([f"its folder {server.folder}"] if server.folder.exists() else [])
        if code or left:
            worst = 2
            print(f"{server.name}: taking it away ended with {code}. Still there: {', '.join(left) or 'nothing'}")
        if not left:
            print(f"{server.name} and its disk are gone. What it was made from is still in {CACHE}.")
    # Server.made() sees only the chosen network. The keys serve all of them.
    files = sorted(STATE.iterdir()) if STATE.exists() else []
    if not worst and not any(re.fullmatch(r"aywt?[0-9]+-[0-9]+", path.name) and stat.S_ISDIR(path.lstat().st_mode) for path in files):
        kept = []
        for path in files:
            if (path.name in ("key", "key.pub") or path.name.endswith(".session")) and stat.S_ISREG(path.lstat().st_mode):
                path.unlink()
            else:
                kept.append(path.name)
        print(f"Still in {STATE}: {', '.join(kept) or 'nothing'}.")
        print("To remove the rest and the cache:")
        print("  " + shlex.join(["rm", "-rf", "--", str(STATE), str(CACHE)]))
    if stays:
        print("./try also changed this computer so that it could run. To take that back too, if nothing else needs it by now:")
        print(*(f"  {shlex.join(command)}" for command in stays), sep="\n")
    return worst


def main(words):
    global asked_sudo
    asked_sudo = os.environ.get("AYW_JOINED") == "sudo"
    try:
        return run(words)
    finally:
        if asked_sudo:
            asked_sudo = False
            subprocess.run(["sudo", "-k"])


def run(words):
    yes, step, memory, build, ask = False, False, MEMORY, "release" if BUILD.exists() else None, 0
    if words == ["doctor"]:
        why = build and doctor.not_kept()
        report = look(memory, [Server(Server.pick().network, number) for number in ((1, 2) if build and not why else (1,))])
        if why:
            report.later.append(f"the second half of ./try, with our build: {why}")
        doctor.show(report)
        return 2 if report.missing else 0
    if words == ["forget"]:
        return forget()
    wanted = words[0] if words and words[0] in ("plain", "ours") else None
    words = words[1:] if wanted else words
    while words:
        if words[0] == "--yes":
            yes, words = True, words[1:]
        elif words[0] == "--step":
            step, words = True, words[1:]
        elif words[0] == "--mem" and len(words) > 1 and re.fullmatch("[1-9][0-9]*", words[1]):
            memory, words = int(words[1]), words[2:]
        elif words[0] == "--build" and len(words) > 1 and (pathlib.Path(words[1]) / "manifest.json").is_file():
            build, words = str(pathlib.Path(words[1]).absolute()), words[2:]
        elif words[0] == "--ask" and len(words) > 1 and re.fullmatch("[1-9][0-9]{0,3}", words[1]) and int(words[1]) <= 3600 and wanted != "plain":
            ask, words = int(words[1]), words[2:]
        else:
            print(__doc__, file=sys.stderr)
            return 2
    if step and not (sys.stdin.isatty() and sys.stdout.isatty()):
        stop("--step waits for Enter: start it in a terminal")
    # The half without our build runs wherever it can.
    why = wanted != "plain" and doctor.not_kept()
    if why and not build:
        why += ". And our build is not published yet"
    if wanted == "ours" and why:
        stop(f"./try ours does not run here: {why}. ./try plain does")
    if wanted == "ours" and not build:
        stop("our build is not published yet. One that you have made is taken with --build <folder>, see tests/qemu/release.sh")
    # Started anew by itself after the repair (prepare), it has said this already.
    if wanted or "AYW_JOINED" in os.environ:
        pass
    elif why:
        print(f"Only the half with virtax alone runs here. For the one with our build: {why}.\n")
    elif not build:
        print("Only the half with virtax alone runs now. The other one, in which a machine goes on, needs our build, and that is not published yet. "
              "tests/qemu/release.sh makes it from this source. Unpack it, and ./try --build <folder> runs both.\n")
    numbers = {"plain": (1,), "ours": (2,)}.get(wanted, (1, 2) if build and not why else (1,))
    name, virtual = doctor.kind()
    virtual = virtual and 2 in numbers
    slow = virtual and "EPYC 7763" in name
    if slow and "AYW_JOINED" not in os.environ:
        print("./try plain is the one for this computer. It is a virtual one with an AMD EPYC 7763, and on GitHub's public computers with that "
              "processor a machine of our build was mostly not in time: it gets 5 minutes to start, and 5 more for its answer (docs/LIMITS.md). "
              "What you asked for runs all the same. If the machine is too late, ./try says so and takes its servers down.\n")
    servers = prepare(yes, memory, numbers)
    if virtual and not slow:
        print(f"This computer is a virtual one itself ({name}). On GitHub's public computers, which are virtual too, a machine of our build "
              "took two to three times as long to its first answer as one of virtax alone, and with an AMD EPYC 7763 it was mostly not in time "
              "(docs/LIMITS.md). On boxd machines it was in time in each of our practice starts. If it is not here, ./try says so and takes its servers "
              "down. ./try plain runs the half with virtax alone.")
    with contextlib.ExitStack() as cleanup:
        if os.getuid():
            done = threading.Event()
            thread = threading.Thread(target=awake, args=(done,), daemon=True)
            thread.start()
            cleanup.callback(thread.join)
            cleanup.callback(done.set)
        code = rounds(memory, servers, step, build, ask)
    if not wanted and len(numbers) == 1:
        print(f"This was the control alone: {why or 'our build, on which a machine goes on, is not published yet'}.")
    return code


if __name__ == "__main__":
    for end in (signal.SIGTERM, signal.SIGHUP):  # a terminal that is closed says SIGHUP
        if signal.getsignal(end) != signal.SIG_IGN:
            signal.signal(end, signal.default_int_handler)
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
    except OSError as error:
        stop(f"{'The disk is full: ' if error.errno == errno.ENOSPC else ''}{error.filename or ''} {error.strerror}".strip())
