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
import json
import os
import pathlib
import queue
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import doctor  # noqa: E402

ROUND = HERE.parent / "rounds" / "plain.sh"
SERVER = HERE / "server.sh"
MEMORY = 4096


def place(name, standard, below):
    return pathlib.Path(os.environ.get(name) or pathlib.Path(os.environ.get(standard) or pathlib.Path.home() / below) / "as-you-were").absolute()


STATE = place("AYW_STATE", "XDG_STATE_HOME", ".local/state")
CACHE = place("AYW_CACHE", "XDG_CACHE_HOME", ".cache")
OURS = STATE / f"ayw{os.environ.get('AYW_NET', '88')}-1"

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


def files(folder, pattern):
    return any(folder.glob(pattern)) if folder.is_dir() else False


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
        self.path.write_text(json.dumps(self.here, indent=1) + "\n")


class Screen:
    """One line that moves. Without a terminal: a line at each beginning and end, and a sign of life every 20 seconds."""

    def __init__(self, out=sys.stdout):
        self.out, self.moves = out, out.isatty()
        self.clear = "\r\x1b[K" if self.moves else ""

    def begin(self, label, said, purpose=()):
        self.label, self.said, self.purpose = label, said, purpose
        self.began = self.told = time.monotonic()
        if not self.moves:
            self.say(f"  now          {label} ({said}){''.join(f'{chr(10)}               {x}' for x in purpose)}")

    def move(self, detail=""):
        took = time.monotonic() - self.began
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


def follow(command, log, screen, react, detail, environment=None):
    """Runs it, keeps all it says in the log, hands each line to react. Ctrl+C reaches all of it, and it may clean up."""
    said = queue.Queue()
    with open(log, "x", buffering=1) as keep:
        # A group of its own in the same terminal session: there sudo still knows that the password was given.
        run = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               errors="replace", process_group=0, env={**os.environ, **(environment or {})})

        def read():
            for line in run.stdout:
                keep.write(line)
                said.put(line.rstrip("\n"))
            said.put(None)

        threading.Thread(target=read, daemon=True).start()
        stopped = False
        while True:
            try:
                line = said.get(timeout=0.12)
                if line is None:
                    return run.wait(), stopped
                react(line)
            except queue.Empty:
                screen.move(detail())
            except KeyboardInterrupt:
                if not stopped:
                    stopped = True
                    screen.say("  stopping, and taking down what was put up")
                    os.killpg(run.pid, signal.SIGINT)


def look(memory):
    # Measured on a new boxd machine and rounded up: 3.5 GB of files in the cache, 0.6 GB of the server's own.
    disk = [0 if files(CACHE, "base-*.qcow2") else 5e9, 1e9 if files(OURS, "installed-*.qcow2") else 2e9]
    return doctor.look([CACHE, STATE], disk, (memory + 512) * 2**20)


def prepare(yes, memory):
    """The computer is fit when this returns. All questions are asked here, before anything is made."""
    asks = sys.stdin.isatty()
    own_folder(STATE)
    report = look(memory)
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
                stop(f"{shlex.join(command)} ended with {code}, see {log}")
        times.keep("repair", screen.end())
        report = look(memory)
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


def awake():
    """sudo forgets the password after a quarter of an hour."""
    while subprocess.run(["sudo", "-n", "-v"], stdin=subprocess.DEVNULL, capture_output=True).returncode == 0:
        time.sleep(60)


def control(memory):
    times, screen = Times(STATE / "times.json"), Screen()
    out = STATE / f"try-{datetime.datetime.now(datetime.timezone.utc):%Y%m%dT%H%M%SZ}"
    log = out.with_suffix(".log")
    here = {"ubuntu": files(CACHE, "base-*.qcow2"), "virtax": files(CACHE, "virtax-0.1.18"), "install": files(OURS, "installed-*.qcow2")}
    here["disk"] = here["ubuntu"]
    about = max(1, round(sum(times.of(step[0]) for step in STEPS if not here.get(step[0])) / 60))
    print(f"\nA server with virtax v0.1.18 as its makers publish it is going to crash. This takes about {about} min."
          f"{'' if here['disk'] else ' Most of that, and 1 GB to load, is to make the server: the next time it is there already.'}\n")
    at, result = 0, []

    def begin():
        screen.begin(STEPS[at][1], times.said(STEPS[at][0]), STEPS[at][3])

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
    code, stopped = follow(["bash", str(ROUND), "run", "1", str(out)], log, screen, react, detail, {"AYW_MEM": str(memory)})
    if stopped:
        screen.end("off")
        print("\nThe server is down. What was loaded and made so far stays, the next start goes on from there.")
        return 2
    if not result or "broke off" in result[0]:
        screen.end("off")
        print(f"\nIt broke off. The last lines of {log}:\n")
        print("".join(f"  {x}\n" for x in log.read_text(errors="replace").splitlines()[-8:]))
        return code or 2
    times.keep(STEPS[at][0], screen.end())
    print("\n" + "\n".join(result))
    if code == 0:
        print("\nThis is what a crash does to a machine on virtax today: its connection is gone, and so is all it had in memory."
              "\nThat it goes on instead is what this repository is about. That part is not in this command yet.")
    print(f"\nThe raw files of this round:  {out}\nCount them again:             ./try check {out}"
          f"\nThe server is down. Its disk is in {STATE}, what it was made from in {CACHE}."
          "\n./try forget takes the server and its disk away.")
    return code


def main(words):
    yes, memory = False, MEMORY
    if words == ["doctor"]:
        report = look(memory)
        doctor.show(report)
        return 2 if report.missing else 0
    if words[:1] == ["check"] and len(words) > 1:
        return subprocess.run(["bash", str(ROUND), *words]).returncode
    if words == ["forget"]:
        return subprocess.run(["bash", str(SERVER), "forget", "1"]).returncode
    while words:
        if words[0] == "--yes":
            yes, words = True, words[1:]
        elif words[0] == "--mem" and len(words) > 1 and words[1].isdigit():
            memory, words = int(words[1]), words[2:]
        else:
            print(__doc__, file=sys.stderr)
            return 0 if words[0] in ("help", "--help", "-h") else 2
    prepare(yes, memory)
    if os.getuid():
        threading.Thread(target=awake, daemon=True).start()
    return control(memory)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
