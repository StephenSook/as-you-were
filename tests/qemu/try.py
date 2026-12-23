#!/usr/bin/env python3
"""./try [--yes] [--mem <MiB>]   a server with virtax as its makers publish it panics for real; an outside caller watches a
                             machine on it. This is the control: with plain virtax the machine starts from zero
./try doctor                 only says what this computer lacks, all at once, with one line that repairs it
./try check <folder>...      counts again what the raw files of a round show
./try forget                 takes the server and its disk away

--yes   runs the line that repairs this computer without asking first
--mem   memory of the server in MiB (4096)

It needs an x86-64 Linux computer with KVM. Exit code: 0 as it has to be, 1 not, 2 it could not be tried, 3 the round is
invalid. The scripts under it take more options: tests/qemu/server.sh, tests/rounds/plain.sh.
"""
import datetime
import errno
import fcntl
import ipaddress
import json
import os
import pathlib
import queue
import re
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import doctor  # noqa: E402
import free  # noqa: E402

ROUND = HERE.parent / "rounds" / "plain.sh"
SERVER = HERE / "server.sh"
MEMORY = 4096


def place(name, standard, below):
    return pathlib.Path(os.environ.get(name) or pathlib.Path(os.environ.get(standard) or pathlib.Path.home() / below) / "as-you-were").absolute()


STATE = place("AYW_STATE", "XDG_STATE_HOME", ".local/state")
CACHE = place("AYW_CACHE", "XDG_CACHE_HOME", ".cache")
# Addresses for tests of networks (RFC 2544): no home has them. 192.168.88.0/24, the scripts' own, is that of some routers.
RANGE = os.environ.get("AYW_RANGE", "198.18")
BRIDGE = "aywt" if RANGE == "198.18" else "ayw"
MARK = "as-you-were"

# What happens, the line that says it has begun, and what it is for.
STEPS = [
    ("look", "looking over what is here already", None,
     ["what was loaded before is checked against its hash again"]),
    ("ubuntu", "loading Ubuntu 24.04 from its makers", r"image: downloading ubuntu",
     ["the server is a virtual computer, so that its Linux can really crash while yours stays up"]),
    ("disk", "making the server's disk, with Linux 7.0", r"image: making the disk",
     ["virtax wants Linux 7.0, so that goes onto Ubuntu's disk now",
      "every package comes from Ubuntu as it was on one fixed day: you get the disk that we tested",
      "this is the longest step, and it is done once"]),
    ("virtax", "loading virtax v0.1.18 from its makers", r"image: downloading SHA256SUMS",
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
     ["a new caller got an answer. What does the first one hear?"]),
    ("end", "reading the server's side of it", r"round: the old connection",
     ["its console, its boot id, and whether anything else went wrong"]),
]
# How long each took on a boxd machine with 8 processors, written there by this program. It is what is said until this
# computer has times of its own.
ELSEWHERE = HERE / "times.json"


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
    try:
        return pathlib.Path(f"/sys/class/net/{interface}/ifalias").read_text().strip()
    except OSError:
        return None  # there is none of that name


class Server:
    """The one that ./try makes: number 1 in a network that nobody else on this computer has."""

    def __init__(self, network):
        self.network = str(network)
        self.name = f"{BRIDGE}{network}-1"
        self.folder = STATE / self.name
        self.sign = STATE / f"{self.name}.try"  # it was made by ./try, and not by hand with server.sh
        self.environment = {**os.environ, "AYW_RANGE": RANGE, "AYW_NET": self.network}
        self.lock = None

    @staticmethod
    def made():
        """Those that are here already."""
        if "AYW_NET" in os.environ:
            return [Server(os.environ["AYW_NET"])]
        found = STATE.glob(f"{BRIDGE}[0-9]*-1.try") if STATE.is_dir() else []
        return [Server(x.name[len(BRIDGE):-len("-1.try")]) for x in sorted(found)]

    @staticmethod
    def pick():
        """The one of last time, or the next whose addresses are free."""
        made = Server.made()
        if "AYW_NET" in os.environ or not shutil.which("ip"):
            return made[0] if made else Server(88)
        other = "Start it with others: AYW_RANGE=192.168 ./try" if RANGE == "198.18" else "Name a free number: AYW_NET=<n> ./try"
        if RANGE == "198.18" and made_up():
            stop(f"a VPN or proxy on this computer answers names with addresses in {free.FOR_TESTS}, where ./try wants to have its server. {other}")
        ways, who = free.ways(), "other servers have them all"
        for server in [*made, *map(Server, (*range(88, 256), *range(88)))]:
            bridge = f"{BRIDGE}{server.network}"
            if alias(bridge) not in (None, MARK) or alias(server.name) not in (None, f"{MARK} {server.folder}"):
                continue
            if server.folder.exists() and not server.sign.exists():
                continue  # somebody's own, made with server.sh
            who = free.taken(f"{RANGE}.{server.network}.0/24", ways, bridge if alias(bridge) else "")
            if not who:
                return server
        stop(f"no addresses in {RANGE}.0.0/16 are free on this computer ({who}). {other}")

    def take(self):
        """Nobody else can use it until this program ends, see session in server.sh."""
        if self.lock:
            return
        path = STATE / f"{self.name}.session"
        self.lock = open(path, "a+")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            stop(f"{self.name} is in use ({path.read_text().strip() or 'a command of server.sh'}): wait until that ends, or stop it. Nothing was changed")
        self.lock.truncate(0)
        self.lock.write(f"./try, process {os.getpid()}, since {datetime.datetime.now(datetime.timezone.utc):%H:%M:%S} UTC")
        self.lock.flush()
        self.sign.touch()
        self.environment["AYW_SESSION"] = str(self.folder)

    def run(self, *words):
        return subprocess.run(["bash", str(SERVER), *words], env=self.environment, stdin=subprocess.DEVNULL)

    def there(self):
        """Which parts of it are made already: base, virtax, installed. And why that could not be seen, if so."""
        said = subprocess.run(["bash", str(SERVER), "there", "1"], env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        return {line.split()[0] for line in said.stdout.splitlines() if line}, said.stderr.strip()[-300:] if said.returncode else ""

    def left(self):
        """What of it is on this computer now, for a person."""
        found = [f"its cable {self.name}"] if alias(self.name) is not None else []
        for process in pathlib.Path("/proc").glob("[0-9]*/cmdline"):
            try:
                words = process.read_bytes().split(b"\0")
            except OSError:
                continue  # it has just ended
            if b"-name" in words and words[words.index(b"-name") + 1] == self.name.encode():
                found.append(f"its process {process.parent.name}")
        return found

    def say_where_it_is(self):
        left = self.left()
        if left:
            print(f"\nNot all of the server is down. Still there: {', '.join(left)}. ./try forget takes it away.")
        else:
            print("\nThe server is down.", end=" ")
        return not left


class Times:
    def __init__(self, own):
        self.path = own
        self.there = json.loads(ELSEWHERE.read_text()) if ELSEWHERE.exists() else {}
        try:
            self.here = json.loads(own.read_text())
        except (OSError, ValueError):
            self.here = {}

    def of(self, key):
        return self.here.get(key, self.there.get(key, 0))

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
            detail = "much longer than it should take. If nothing comes, it gives up by itself"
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


CLEANING = 90  # seconds: longer than server.sh waits for a server that does not want to go down


def follow(command, log, screen, react, detail, environment=None):
    """Runs it, keeps all it says in the log, hands each line to react. Ctrl+C reaches all of it, and it may clean up.
    Gives back its exit code and why it was stopped, if it was: "Ctrl+C", or what is wrong with the log."""
    said, keep, stopped, until = queue.Queue(), open(log, "x", buffering=1), None, None
    # A group of its own in the same terminal session: there sudo still knows that the password was given.
    run = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                           errors="replace", process_group=0, env=environment)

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
                line = said.get(timeout=0.12)
                if line is None:
                    return run.wait(), stopped
                if isinstance(line, OSError):
                    halt(f"The disk is full: {log} could not be written" if line.errno == errno.ENOSPC else f"{log} could not be written: {line.strerror}")
                elif not stopped:
                    react(line)
            except queue.Empty:
                if until and time.monotonic() > until:
                    send(signal.SIGKILL)
                    until = None
                screen.move(detail())
            except KeyboardInterrupt:
                halt("Ctrl+C")
    finally:
        if run.poll() is None:
            send(signal.SIGINT)
        try:
            keep.close()
        except OSError:
            pass  # the disk is full, and that was said


def look(memory, server):
    # Measured on a new boxd machine and rounded up: 3.5 GB of files in the cache, 0.1 GB of that virtax, 0.6 GB of the server's own.
    there, broken = server.there()
    disk = [(0 if "base" in there else 5e9) + (0 if "virtax" in there else 1e9), 1e9 if "installed" in there else 2e9]
    report = doctor.look([CACHE, STATE], disk, (memory + 512) * 2**20)
    if broken and not report.missing:  # else it may be for want of what is named already
        report.lacks(f"what is here from the last time could not be looked at: {broken}", by_hand=True)
    return report


def prepare(yes, memory):
    """The computer is fit when this returns, and the server that comes back is ours until the end. All questions are asked
    here, before anything is made."""
    asks = sys.stdin.isatty()
    own_folder(STATE)
    server = Server.pick()
    server.take()
    report = look(memory, server)
    doctor.show(report)
    commands = report.repair()
    if report.missing:
        if not commands or not (yes or asks):
            sys.exit(2)
        if not yes and input("Shall I run it now? [Y/n] ").strip().lower() not in ("", "y", "yes"):
            sys.exit(2)
    if doctor.password():
        if not asks:
            stop("sudo wants a password here: start this in a terminal")
        print("\nroot is needed for the server's network cable, and for the line above if there is one. It is asked for once.")
        if subprocess.run(["sudo", "-v"]).returncode:
            sys.exit(2)
    if report.missing:
        screen, last, times = Screen(), [""], Times(STATE / "times.json")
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
        if again.network != server.network:
            server = again
            server.take()
        report = look(memory, server)
        if report.missing:
            doctor.show(report)
            stop("the line ran, and this is still missing")
    if report.join:
        # The group was given after this login began. sg starts this once more as a member, so no new login is needed.
        if "AYW_JOINED" in os.environ:
            stop(f"started again as a member of the group {doctor.GROUP}, and /dev/kvm still does not open: log out and in, then try again")
        os.environ["AYW_JOINED"] = "1"
        words = [sys.executable, "-I", str(HERE / "try.py"), *sys.argv[1:]]
        sys.stdout.flush()
        os.execvp("sg", ["sg", doctor.GROUP, "-c", shlex.join(words)])
    return server


def awake():
    """sudo forgets the password after a quarter of an hour."""
    while subprocess.run(["sudo", "-n", "-v"], stdin=subprocess.DEVNULL, capture_output=True).returncode == 0:
        time.sleep(60)


def control(memory, server):
    times, screen = Times(STATE / "times.json"), Screen()
    out = STATE / f"try-{datetime.datetime.now(datetime.timezone.utc):%Y%m%dT%H%M%SZ}"
    log = out.with_suffix(".log")
    there, _ = server.there()
    here = {"ubuntu": "base" in there, "disk": "base" in there, "virtax": "virtax" in there, "install": "installed" in there}
    about = max(1, round(sum(times.of(step[0]) for step in STEPS if not here.get(step[0])) / 60))
    print(f"\nA server with virtax v0.1.18 as its makers publish it is going to crash. This takes about {about} min."
          f"{'' if here['disk'] else ' Most of that, and 1 GB to load, is to make the server: the next time it is there already.'}\n")
    at, result = 0, []

    def begin():
        screen.begin(STEPS[at][1], times.said(STEPS[at][0]), STEPS[at][3], times.of(STEPS[at][0]))

    def react(line):
        nonlocal at
        for i in range(at + 1, len(STEPS)):
            if re.match(STEPS[i][2], line):
                times.keep(STEPS[at][0], screen.end())
                if STEPS[i][0] == "crash":
                    screen.say(f"               {line.removeprefix('round: ')}")
                at = i
                begin()
                return
        if result or re.match("CONTROL|INCOMPLETE|INVALID", line):
            result.append(line)

    def detail():
        return caller(out) if STEPS[at][0] in ("talk", "crash", "old") else ""

    begin()
    code, stopped = follow(["bash", str(ROUND), "run", "1", str(out)], log, screen, react, detail,
                           {**server.environment, "AYW_MEM": str(memory)})
    if stopped:
        screen.end("off")
        if stopped != "Ctrl+C":
            print(f"\n{stopped}")
        server.say_where_it_is()
        print("What was loaded and made so far stays, the next start goes on from there.")
        return 2
    if not result or "broke off" in result[0]:
        screen.end("off")
        print(f"\nIt broke off. The last lines of {log}:\n")
        print("".join(f"  {x}\n" for x in log.read_text(errors="replace").splitlines()[-8:]), end="")
        server.say_where_it_is()
        print()
        return code or 2
    times.keep(STEPS[at][0], screen.end())
    print("\n" + "\n".join(result))
    if code == 0:
        print("\nThis is what a crash does to a machine on virtax today: its connection is gone, and so is all it had in memory."
              "\nThat it goes on instead is what this repository is about. That part is not in this command yet.")
    print(f"\nThe raw files of this round:  {out}\nCount them again:             ./try check {out}")
    if server.say_where_it_is():
        print(f"Its disk is in {STATE}, what it was made from in {CACHE}.\n./try forget takes the server and its disk away.")
    return code


def forget():
    if STATE.exists():
        own_folder(STATE)
    if not STATE.is_dir() or not Server.made():
        print(f"There is no server of ./try in {STATE}.")
        return 0
    worst = 0
    for server in Server.made():
        server.take()
        code = server.run("forget", "1").returncode
        if server.left():
            print(f"Still there: {', '.join(server.left())}")
            code = code or 1
        worst = max(worst, code)
        if not code:
            server.sign.unlink(missing_ok=True)
            print(f"{server.name} and its disk are gone. What it was made from is still in {CACHE}.")
    return worst


def main(words):
    yes, memory = False, MEMORY
    if words == ["doctor"]:
        report = look(memory, Server.pick())
        doctor.show(report)
        return 2 if report.missing else 0
    if words[:1] == ["check"] and len(words) > 1:
        return subprocess.run(["bash", str(ROUND), *words]).returncode
    if words == ["forget"]:
        return forget()
    while words:
        if words[0] == "--yes":
            yes, words = True, words[1:]
        elif words[0] == "--mem" and len(words) > 1 and words[1].isdigit():
            memory, words = int(words[1]), words[2:]
        else:
            print(__doc__, file=sys.stderr)
            return 0 if words[0] in ("help", "--help", "-h") else 2
    server = prepare(yes, memory)
    if os.getuid():
        threading.Thread(target=awake, daemon=True).start()
    return control(memory, server)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
    except OSError as error:
        stop(f"{'The disk is full: ' if error.errno == errno.ENOSPC else ''}{error.filename or ''} {error.strerror}".strip())
