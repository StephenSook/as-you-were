#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One database, and the answer to COMMIT crashes the server under it. Again and again, each time with one row more.

  commit_loop.py ours|early|plain <new folder> --server <n> [--rounds <n>] [--seed <n>] [--skip <n>]

The machine has the official image of Postgres, as it comes. One psql writes a row and asks for COMMIT. This program watches the
network card. When it sees the server's answer to that COMMIT pass, it has QEMU send the server an interrupt that no driver knows,
and the server's Linux panics. A second psql has a transaction open all the time.

Then two things are asked, and each has an answer of its own:

  the same connection   With our build the second Linux goes on with the machine. The psql that got the answer asks for its row,
                        from the same process of Postgres. The second one commits what it had begun. They ask when the next
                        Linux has begun, and not before: after the order to crash the first one still answers for some ms.
                        In our trial with virtax alone it did so for 23 ms, and the round looked as if all had gone on.
  the drive alone       Right after the panic, before the next Linux begins, QEMU puts a new file over the server's drive.
                        All that is written from then on goes there. So the old file is the drive as it was at the crash. When the
                        first answer is written down, QEMU is ended, with all the memory of the server, and the server starts from
                        the old file. A Postgres that never saw this crash reads its disk. The row has to be there, and all
                        before it.

The next round goes on from there. So the database lives through a crash and a start from its disk in each round.

Before the first round the machine and the server write out what they have in memory (sync). The image of Postgres writes at its
first start who may log in (pg_hba.conf), and leaves it to Linux when that gets to the disk. A crash in the first half minute can
take that line away, and then nobody can ask that Postgres anything. In our trial it did. That sync is over before the first row is
written, no round has one, and times.json of each round has its time: the judge looks that it was before the row.

  ours    the server holds a second Linux of ours: tests/rounds/next.sh ready <n> <build>
  early   the same, and a control: that session tells Postgres to answer COMMIT before the row is on its disk
          (synchronous_commit = off). The same connection has the row then, and the drive has not. A test that is content with the
          first sees nothing
  plain   virtax alone: tests/qemu/server.sh up <n> --fresh --virtax release. Its makers say that a confirmed write can still be
          in the server's memory alone, so the newest row is expected to be gone. docs/LIMITS.md has their words

It crashes Linux and does not cut the power: what the server had handed to its drive counts as written, also what the drive had
not yet put away for good. commit_judge.py says what came out, from the files. A series of ours ends at the first round that does
not end as expected. The two others go on. The seed gives how long the transaction is open before each COMMIT. --skip leaves out
the first so many of these times: a planned series can be played in two parts that way. It has to be root, because it reads
packets, and the server has to be its own.

After each round, also one that breaks off, its files are searched for the keys of the server, by key_scan of tests/rounds/run.py.
key-scan.json in the round has what came out. The series ends there if a key was found or the search was not done.
Exit code: 0 all rounds ended as expected, 1 one did not, 2 it was broken off."""
import argparse
from contextlib import ExitStack, suppress
import gzip
import json
import os
from pathlib import Path
import random
import secrets
import shlex
import socket
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "rounds"), str(HERE.parent / "qemu"), str(HERE)]
from commit_keys import SCAN  # noqa: E402
from commit_judge import ASKED, EXPECTED, NEXT, PANIC, RESTART, Round  # noqa: E402
from packets import card, way  # noqa: E402
from run import key_scan  # noqa: E402
import stock  # noqa: E402
from stock import LOST, WHO, Book, Psql  # noqa: E402
from virtax import Rig, session, startup  # noqa: E402
from witness import clock, save  # noqa: E402

ANSWER = b"C\0\0\0\x0bCOMMIT\0"  # "Command complete", its length, and the command: so Postgres answers a COMMIT that it has done.
PAUSE = (0.2, 5.0)  # s that a transaction is open before its COMMIT
COMEBACK, START = 120, 400  # s: until the same connection has answered, and for a start of the server until it is ready
ROWS = "SELECT coalesce(string_agg(n || ' ' || word, ',' ORDER BY n), 'none') FROM {}"
STARTED = "SELECT pg_postmaster_start_time()"
BOOT = "cat /proc/sys/kernel/random/boot_id"


class Qemu:
    """One connection to QEMU for orders, open before it is needed."""

    def __init__(self, path):
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.settimeout(20)
        self.socket.connect(str(path))
        self.file = self.socket.makefile("rw")
        self.file.readline()
        self.tell("qmp_capabilities")

    def tell(self, order, **words):
        self.file.write(json.dumps(dict(execute=order, arguments=words)) + "\n")
        self.file.flush()
        while "return" not in (said := json.loads(self.file.readline() or '{"error": "QEMU has ended"}')):
            if "error" in said:
                raise RuntimeError(f"{order}: {said['error']}")
        return said["return"]

    def close(self):
        self.file.close()
        self.socket.close()


def carried(packet, port, own):
    """What this packet, from the head of IP on, carried from the server's port to that one of ours. Nothing, if it is another."""
    if len(packet) < 40 or packet[0] >> 4 != 4 or packet[9] != 6:
        return b""
    head = (packet[0] & 15) * 4
    if [int.from_bytes(packet[head + at:head + at + 2], "big") for at in (0, 2)] != [port, own]:
        return b""
    return packet[head + (packet[head + 12] >> 4) * 4:int.from_bytes(packet[2:4], "big")]


class Trigger(threading.Thread):
    """Waits for the answer on the wire, crashes the server, and keeps its drive as it is then."""

    def __init__(self, packets, qemu, port, own, later):
        super().__init__(daemon=True)
        self.packets, self.qemu, self.port, self.own, self.later = packets, qemu, port, own, later
        self.found, self.failed, self.over = {}, None, threading.Event()

    def run(self):
        self.packets.settimeout(0.2)
        try:
            while not self.over.is_set():
                try:
                    said = carried(self.packets.recv(65535), self.port, self.own)
                except TimeoutError:
                    continue
                if ANSWER in said:
                    self.found["answer_ns"] = clock()
                    self.qemu.tell("inject-nmi")
                    self.found["ordered_ns"] = clock()
                    self.qemu.tell("blockdev-snapshot-sync", **{
                        "device": "virtio0", "snapshot-file": str(self.later), "format": "qcow2"})
                    self.found["kept_ns"] = clock()
                    self.found["answer"] = said.hex()
                    return
        except (OSError, RuntimeError, ValueError) as error:
            self.failed = f"{type(error).__name__}: {error}"


class Console(threading.Thread):
    """When the panic stood on the server's console, and when the next Linux began. For each the look that found it is written down,
    and the beginning of the last one that did not. A Linux says its version before it looks for drives."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path, self.begun, self.over, self.next = path, path.stat().st_size, threading.Event(), threading.Event()
        self.found, self.text = {}, b""

    def look(self):
        at = clock()
        with self.path.open("rb") as f:
            f.seek(self.begun + len(self.text))
            self.text += f.read()
        text, after = self.text.decode(errors="replace"), 0
        for name, words in (("panic", PANIC), ("next", NEXT)):
            seen = words.search(text, after) if after is not None else None
            after = seen.end() if seen else None
            if name + "_ns" not in self.found:
                self.found[name + ("_ns" if seen else "_not_yet_ns")] = clock() if seen else at
        if after is not None:
            self.next.set()

    def run(self):
        while not self.over.wait(0.01):
            self.look()


def listen(target):
    """All IP packets of the network card that leads there."""
    wire = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(0x0800))
    wire.bind((card(way(":".join(target))[0]), 0x0800))
    return wire


def own_port(process, to):
    """The port of this computer that the one connection of this program has."""
    sockets = {os.readlink(fd) for fd in Path(f"/proc/{process}/fd").iterdir()}
    table = [line.split() for line in Path(f"/proc/{process}/net/tcp").read_text().splitlines()[1:]]
    port, = (int(row[1].split(":")[1], 16) for row in table
             if f"socket:[{row[9]}]" in sockets and int(row[2].split(":")[1], 16) == to)
    return port


def options(text):
    """How the server was started, for a start with the disk that it has. What does not stand here is not done half."""
    words = text.split()
    known = {"--virtax", "--mem", "--cpus"}
    kept = [word for word in words if word != "--fresh"]
    if len(kept) % 2 or not set(kept[::2]) <= known:
        raise ValueError("the server was started with other options than those of next.sh ready")
    return kept


class Loop:
    def __init__(self, args, rig, owner, place, keys):
        self.args, self.rig, self.place, self.keys = args, rig, place, keys
        self.options, self.rows = options((self.place / "options").read_text()), []
        self.machine, self.at = stock.service(rig, owner, "postgres", 5432, "--env", "POSTGRES_HOST_AUTH_METHOD=trust")
        self.psql = ["psql", "-h", self.at[0], "-p", self.at[1], "-U", "postgres", "-d", "postgres", "-XwAt",
                     "-v", "ON_ERROR_STOP=1"]
        self.there()
        if [self.ask(f"SHOW {name}") for name in ("fsync", "synchronous_commit", "full_page_writes")] != [["on"]] * 3:
            raise ValueError("this Postgres does not wait for its disk")
        self.ask("COPY (SELECT 1) TO PROGRAM 'sync'")
        rig.call("ssh", "sync", timeout=60)
        self.synced = clock()

    def ask(self, question):
        """By a psql of its own. Rows that were put into one line come back as a list."""
        done = subprocess.run([*self.psql, "-c", question], capture_output=True, text=True, timeout=20)
        if done.returncode:
            raise RuntimeError(f"psql ended with {done.returncode}: {done.stderr.strip()[-200:]}")
        return done.stdout.strip().split(",")

    def there(self, seconds=START):
        end = time.monotonic() + seconds
        while True:
            with suppress(*LOST):
                if self.ask("SELECT 1") == ["1"]:
                    return
            if time.monotonic() > end:
                raise TimeoutError("Postgres does not answer")
            time.sleep(0.2)

    def protected(self):
        """Ours: a second Linux waits. Without room for one the server is started again until there is, and the answer says how
        often. virtax alone has none, and starts by itself some time after a panic."""
        if self.args.kind == "plain":
            self.rig.call("ssh", f"sysctl -qw kernel.panic={RESTART}; test $(cat /sys/kernel/kexec_crash_loaded) = 0", timeout=20)
            return [f"kernel.panic={RESTART}"]
        done = subprocess.run(["bash", str(HERE.parent / "rounds/next.sh"), "placed", self.rig.number], text=True,
                              capture_output=True, timeout=3 * START, stdin=subprocess.DEVNULL,
                              env={**os.environ, "SERVER": self.rig.script})
        if done.returncode:
            raise RuntimeError(f"next.sh placed ended with {done.returncode}")
        return done.stdout.splitlines()

    def boot(self):
        return self.rig.again(self.rig.call, "ssh", BOOT, timeout=10).strip()

    def second(self):
        return self.rig.again(self.rig.second)

    def from_the_drive(self, book, folder):
        """The server's memory goes, and it starts from the drive that was kept at the crash."""
        self.rig.call("down", "--hard", timeout=60)
        self.rig.call("up", *self.options, timeout=START)
        with suppress(*LOST):  # Then the questions below have no answer, and that is one too.
            self.there()
        for what, question in (("confirmed", ROWS.format("confirmed")), ("opened", ROWS.format("opened")),
                               ("started", STARTED)):
            with suppress(*LOST):
                book.ask("the drive", what, question, lambda: self.ask(question))
        book.ask("the drive", "boot", BOOT, self.boot)
        book.ask("the drive", "second", "is this a second Linux?", self.second)
        said = self.rig.again(self.rig.desk, f"exec timeout 60 vx machine logs {shlex.quote(self.machine)} 2>&1")
        (folder / "postgres.txt.gz").write_bytes(gzip.compress(said.encode()))

    def search(self, folder):
        """Is a key of the server in a file of this round? What the search says is written down, and no answer is one too."""
        said = "no answer"
        try:
            said = key_scan(self.keys, folder)
        except (OSError, subprocess.SubprocessError) as error:
            said = type(error).__name__  # Its text can name the file of a key.
        finally:
            save(folder / SCAN, dict(key_scan=said), "x")
        if said == "FOUND":
            print(f"round {folder.name} holds a key of its server. Keep this folder private.", flush=True)
        return said

    def round(self, n, pause):
        folder = self.args.folder / str(n)
        folder.mkdir()
        try:
            self.play(n, pause, folder)
        finally:  # Whatever went wrong before: what is there now is searched.
            said = self.search(folder)
        if said != "checked":
            raise ValueError(f"the search for keys of this server in the files of round {n}: {said}. Keep them private")
        judged = Round(folder, self.args.kind, self.rows)
        answers, at, self.rows = judged.answers(), judged.times, judged.left()
        print(f"round {n}: " + ", ".join(f"{name}: {'yes' if so else 'NO'}" for name, so in answers.items())
              + f". Ordered {(at['ordered_ns'] - at['answer_ns']) / 1e6:.1f} ms after the answer, the drive kept "
              + f"{(at['kept_ns'] - at['answer_ns']) / 1e6:.0f} ms after it. {len(self.rows)} rows, load {at['load']:.0f}", flush=True)
        return tuple(answers[name] for name in ASKED) == EXPECTED[self.args.kind]

    def play(self, n, pause, folder):
        """One crash and one start from the drive. All files of the round are written when it ends."""
        book, word, held = Book(folder / "clients.jsonl"), secrets.token_hex(8), secrets.token_hex(8)
        book.ask("the server", "protected", "does a second Linux wait?", self.protected)
        self.there()
        book.ask("the server", "boot", BOOT, self.boot)
        for table in ("confirmed", "opened"):  # virtax alone can have lost the table itself.
            self.ask(f"CREATE TABLE IF NOT EXISTS {table} (n int PRIMARY KEY, word text NOT NULL)")
        for what, question in (("started", STARTED), ("rows before", ROWS.format("confirmed"))):
            book.ask("a new one", what, question, lambda: self.ask(question))
        load = os.getloadavg()[0]
        with ExitStack() as stack:
            one, two = (Psql(stack, book, name, self.psql) for name in ("one", "two"))
            if self.args.kind == "early":
                one.ask("early", "SET synchronous_commit = off;")
            for client, table, its in ((two, "opened", held), (one, "confirmed", word)):
                client.ask("begin", "BEGIN;")
                client.ask("row", f"INSERT INTO {table} VALUES ({n}, '{its}');")
                client.ask("who before", WHO)
            wire, qemu, port = stack.enter_context(listen(self.at)), Qemu(self.place / "qmp"), int(self.at[1])
            stack.callback(qemu.close)
            trigger = Trigger(wire, qemu, port, own_port(one.child.pid, port), self.place / "later.qcow2")
            console = Console(self.place / "console.txt")
            for thread in (trigger, console):
                stack.callback(thread.join, 10)
                stack.callback(thread.over.set)
                thread.start()
            time.sleep(pause)
            with suppress(*LOST):
                one.ask("commit", "COMMIT;", 20)
            trigger.join(20)
            if trigger.failed or "kept_ns" not in trigger.found:
                raise RuntimeError(f"the crash did not go as it should: {trigger.failed or sorted(trigger.found)}")
            console.next.wait(COMEBACK)  # ignored: when none has begun by then, the judge sees that in the times
            with suppress(*LOST):
                one.ask("row after", f"SELECT n || ' ' || word FROM confirmed WHERE n = {n};", COMEBACK)
                one.ask("who after", WHO)
            with suppress(*LOST):
                two.ask("who after", WHO, COMEBACK if not one.lost else 20)
                two.ask("commit", "COMMIT;")
            with suppress(*LOST):
                self.there()
            for table in ("confirmed", "opened"):
                with suppress(*LOST):
                    book.ask("a new one", table, ROWS.format(table), lambda: self.ask(ROWS.format(table)))
            book.ask("the server", "boot after", BOOT, self.boot)
            book.ask("the server", "second", "is this a second Linux?", self.second)
        (folder / "console.txt.gz").write_bytes(gzip.compress(console.text))
        self.from_the_drive(book, folder)
        save(folder / "times.json", dict(trigger.found, **console.found, synced_ns=self.synced, pause_s=round(pause, 3),
                                         load=load), "x")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("kind", choices=sorted(EXPECTED))
    p.add_argument("folder", type=Path)
    p.add_argument("--server", type=int, required=True)
    p.add_argument("--rounds", type=int, default=1)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--skip", type=int, default=0)
    args = p.parse_args()
    os.umask(0o077)
    args.folder.mkdir(parents=True)
    rig, draw = Rig(args.server, os.getenv("AYW_SERVER")), random.Random(args.seed)
    rig.takeover = args.kind != "plain"
    save(args.folder / "series.json", dict(kind=args.kind, rounds=args.rounds, seed=args.seed, skip=args.skip,
                                           image=stock.IMAGES["postgres"], build=rig.build if rig.takeover else None), "x")
    good, pauses = 0, [draw.uniform(*PAUSE) for _ in range(args.skip + args.rounds)][args.skip:]
    place = Path(dict(line.split("=", 1) for line in rig.call("show", timeout=30).splitlines())["folder"])
    with session("commit-" + secrets.token_hex(3)) as owner, rig.keys(place) as keys:
        with startup():
            loop = Loop(args, rig, owner, place, keys)
        for n, pause in enumerate(pauses, 1):
            good += (so := loop.round(n, pause))
            if not so and args.kind == "ours":
                break
    print(f"{good} of {args.rounds} rounds ended as expected")
    return 0 if good == args.rounds else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f"broken off: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(2) from error
