#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One take for the film, on the server that asks. A real psql in a terminal of its own, and this program types into it.

  take.py session <folder> crash|dry   opens a transaction, orders the crash while it is open (dry: orders nothing), types COMMIT one second
                                       after the order and asks the same question again. It prints what psql prints, and nothing of its own
  take.py console <folder> <file>      the five kinds of lines of the crashing server's console that WANTED names, until the session is over
  take.py check <folder>               whether the two answers are the same in all that has to be the same, whether this server's two clocks went
                                       side by side, and whether both recordings are whole. Ends with 0 when all is so

<folder> has `where` (address and port of the machine, never shown), and gets events.jsonl with the clock of this server for each step.
Nothing connects anew by itself: psql says so when it has to, and then the take has not held its connection."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import pty
import re
import select
import subprocess
import sys
import time

QUESTION = ("SELECT line, xmin, pid, connected, inet_client_port() AS port, "
            "pg_postmaster_start_time()::time(0) AS postgres_since FROM note, me;")
SETUP = ("CREATE TABLE note (line text); "
         "CREATE VIEW me AS SELECT pid, backend_start::time(0) AS connected FROM pg_stat_activity WHERE pid = pg_backend_pid();")
CRASH = "taskset -c 1 sh -c 'echo c > /proc/sysrq-trigger'"
OPEN, IDLE = b"postgres=*# ", b"postgres=# "
WANTED = re.compile(r"Kernel panic|processors of the dead Linux stopped|the network is there|goes on$|went on in a second Linux")


class Session:
    def __init__(self, folder):
        self.folder, self.seen = folder, b""
        host, port = (folder / "where").read_text().split()
        env = dict(os.environ, PGHOST=host, PGPORT=port, PGUSER="postgres", PAGER="cat", PSQL_HISTORY="/dev/null", TERM="dumb")
        self.child, self.at = pty.fork()
        if not self.child:
            os.execvpe("psql", ["psql", "-Xwn"], env)  # -n: no line editor, which would push a long line sideways
        subprocess.run(["stty", "cols", "83", "rows", "10"], stdin=self.at, check=True)

    def mark(self, what, **more):
        with (self.folder / "events.jsonl").open("a") as file:
            file.write(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(), monotonic=time.monotonic(), what=what, **more)) + "\n")

    def read(self, seconds):
        """Shows what psql says for so long."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            if select.select([self.at], [], [], left)[0]:
                try:
                    said = os.read(self.at, 65536)
                except OSError:
                    raise SystemExit("psql has ended") from None
                self.seen += said
                sys.stdout.buffer.write(said)
                sys.stdout.buffer.flush()

    def type(self, words):
        for one in words:
            os.write(self.at, one.encode())
            self.read(0.012)
        self.mark("typed", words=words)
        self.seen = b""
        os.write(self.at, b"\n")

    def answer(self, *prompts, most):
        """Waits for one of these prompts at the end of what psql said since the last line was sent."""
        end = time.monotonic() + most
        while not self.seen.endswith(prompts):
            if time.monotonic() > end:
                self.mark("no answer", most=most)
                raise SystemExit(f"no answer within {most} s")
            self.read(0.02)
        self.mark("answered", text=self.seen.decode(errors="replace"))


def session(folder, kind):
    env = dict(os.environ)
    host, port = (folder / "where").read_text().split()
    subprocess.run(["psql", "-Xqw", "-h", host, "-p", port, "-U", "postgres", "-c", SETUP], check=True, stdout=subprocess.DEVNULL, env=env)
    it = Session(folder)
    it.answer(IDLE, most=20)
    it.read(1.5)
    for words in ("BEGIN;", "INSERT INTO note VALUES ('before the crash');", QUESTION):
        it.type(words)
        it.answer(OPEN, most=20)
        it.read(0.6)
    it.read(2)
    order = None
    if kind == "crash":
        at = Path(env["AYW_STATE"]) / "metal-2"
        order = subprocess.Popen(["timeout", "30", "ssh", "-F", str(at / "ssh.conf"), "-o", f"UserKnownHostsFile={at / 'known_hosts'}", "-o", "BatchMode=yes", "server", CRASH],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    it.mark("ordered" if order else "dry, nothing is ordered")
    it.read(1)
    it.type("COMMIT;")
    it.answer(IDLE, most=150)
    it.read(1)
    it.type(QUESTION)
    it.answer(IDLE, most=60)
    it.read(12)
    it.mark("over", crash=kind == "crash")
    if order:
        order.terminate()
        order.wait()


def console(folder, path):
    end, rest = time.monotonic() + 400, b""
    with path.open("rb") as file:
        file.seek(0, 2)
        while time.monotonic() < end:
            *whole, rest = (rest + file.read()).split(b"\n")
            for line in whole:
                text = line.decode(errors="replace").replace("\0", "").rstrip("\r")
                if WANTED.search(text):
                    print(text, flush=True)
            if '"what": "over"' in ((folder / "events.jsonl").read_text() if (folder / "events.jsonl").exists() else ""):
                return
            time.sleep(0.01)


def rows(folder):
    """The two answers to the question, each as a dict."""
    found = []
    for event in map(json.loads, (folder / "events.jsonl").read_text().splitlines()):
        lines = event.get("text", "").replace("\r", "").splitlines()
        for number, line in enumerate(lines):
            if re.match(r" *line +\| +xmin", line) and number + 2 < len(lines):
                found.append(dict(zip([one.strip() for one in line.split("|")], [one.strip() for one in lines[number + 2].split("|")])))
    return found


def check(folder):
    events = [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]
    said, both = "".join(event.get("text", "") for event in events), rows(folder)
    committed = any(event["what"] == "answered" and event["text"].replace("\r", "").lstrip("\n").startswith("COMMIT") for event in events)
    wrong = [] if len(both) == 2 else [f"{len(both)} answers to the question, and there have to be two"]
    if len(both) == 2:
        wrong += [f"{name} was {both[0][name]} and is {both[1][name]}" for name in both[0] if both[0][name] != both[1].get(name)]
    # Two answers that are the same show nothing when no server crashed between them.
    shown, crash = (folder / "console.out").read_text(errors="replace"), next((event["crash"] for event in events if "crash" in event), True)
    panics, on = shown.count("Kernel panic - not syncing"), re.findall(r"it went on in a second Linux with (\d+) of (\d+) machines", shown)
    if crash and (panics != 1 or on != [("1", "1")]):
        wrong.append(f"THE SERVER DID NOT CRASH AND GO ON: {panics} lines of a panic on its console, and it went on with {on or 'nothing'}")
    if not crash and (panics or on):
        wrong.append("the server crashed in a take without a crash")
    if not committed:
        wrong.append("COMMIT did not answer with COMMIT")
    if re.search(r"server closed|connection to server was lost|could not|reset|FATAL|ERROR|WARNING", said, re.I):
        wrong.append("psql said something of a lost connection or an error")
    apart = [datetime.fromisoformat(event["utc"]).timestamp() - event["monotonic"] for event in events if "utc" in event]
    if max(apart) - min(apart) > 0.05:
        wrong.append(f"the server's two clocks moved apart by {max(apart) - min(apart):.3f} s")
    wrong += [f"{name} is not whole" for name in ("psql.out", "console.out") if "Script done on " not in (folder / name).read_text(errors="replace")]
    print("; ".join(wrong) or f"THE SAME CONNECTION, THE SAME TRANSACTION: {both[1]}")
    return bool(wrong)


if __name__ == "__main__":
    what, at = sys.argv[1], Path(sys.argv[2])
    if what == "check":
        sys.exit(check(at))
    session(at, sys.argv[3]) if what == "session" else console(at, Path(sys.argv[3]))
