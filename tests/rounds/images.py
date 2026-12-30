# SPDX-License-Identifier: Apache-2.0
"""Crash a server under six well-known container images at work: nginx, MySQL, memcached, Vault, Node.js and a Java service. The
images are those of their makers, unchanged and named by their digest. Node.js and Java are no services by themselves, so
these two run a few lines of ours, which count in their memory. The outside witness runs beside the six.

Each image has a machine and one client here, with one TCP connection that is never opened again. The clients go on asking
through the crash. Before it each program was given a value that it keeps in its memory alone, but for nginx, which keeps none.
MySQL has a transaction open too, with a row in it that is not committed.

With --takeover the server holds a second Linux of ours, and all of it has to go on. Without it every connection has to be gone.
Without --crash nothing is planted: that is how this program itself is tried, and it counts for nothing.

This only writes down what was asked and answered. images_judge.py reads that and gives a verdict for each image."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, nullcontext, suppress
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import threading
import time
import traceback

import disks
from disks_judge import searched
from dozens import only_left_behind
from faults import catalog, new_seeds, schedule
from images_judge import expected, lines, report
from run import counted, locked_server
from session import ROUND
from stock import KEY, SMALL, Book, let_in, region
from stock_judge import TIMES
from virtax import Rig, Told, recovery, session, startup
from witness import RECOVERY, clock, save

LOST = OSError, RuntimeError, ValueError, subprocess.SubprocessError
PAUSE = 0.1  # seconds between an answer and the next question of a client
AFTER = 8  # seconds in which the clients go on asking when the round of the witness is over
BEGINS = 150  # seconds until a program has to answer for the first time. MySQL makes its database first.

# A line `add` counts one more. Each answer is the number and a random word that the program chose when it started.
NODE = """const life = require("crypto").randomBytes(16).toString("hex"); let n = 0
require("net").createServer(c => { let b = ""; c.on("error", () => {}); c.on("data", d => { b += d; let at
  while ((at = b.indexOf("\\n")) >= 0) { if (b.slice(0, at) === "add") n++; b = b.slice(at + 1); c.write(n + " " + life + "\\n") } })
}).listen(8080)"""
JAVA = """import java.io.*; import java.net.*; import java.security.*; import java.util.*;
public class Counter {
  static int n;
  static synchronized int next(boolean add) { return add ? ++n : n; }
  public static void main(String[] none) throws Exception {
    byte[] some = new byte[16]; new SecureRandom().nextBytes(some); String life = HexFormat.of().formatHex(some);
    try (ServerSocket all = new ServerSocket(8080)) { while (true) { Socket c = all.accept(); new Thread(() -> {
      try (c; var in = new BufferedReader(new InputStreamReader(c.getInputStream())); var out = c.getOutputStream()) {
        String word; while ((word = in.readLine()) != null) out.write((next(word.equals("add")) + " " + life + "\\n").getBytes());
      } catch (IOException e) { } }).start(); } }
  }
}
"""


class Wire:
    """One TCP connection with a time for each answer."""

    def __init__(self, target, timeout=5):
        self.sock, self.buffer = socket.create_connection(target, timeout=timeout), b""

    def send(self, data, timeout):
        self.end = time.monotonic() + timeout
        self.sock.settimeout(timeout)
        self.sock.sendall(data)

    def more(self):
        left = self.end - time.monotonic()
        if left <= 0:
            raise TimeoutError("no answer")
        self.sock.settimeout(left)
        if not (data := self.sock.recv(65536)):
            raise ConnectionError("the other end closed it")
        self.buffer += data

    def line(self):
        while b"\n" not in self.buffer:
            self.more()
        line, self.buffer = self.buffer.split(b"\n", 1)
        return line.decode().rstrip("\r")

    def take(self, size):
        while len(self.buffer) < size:
            self.more()
        data, self.buffer = self.buffer[:size], self.buffer[size:]
        return data

    def http(self, how, path, timeout, body=None, **headers):
        body = b"" if body is None else json.dumps(body).encode()
        head = "".join(f"{name.replace('_', '-')}: {value}\r\n" for name, value in dict(headers, Content_Length=len(body)).items())
        self.send(f"{how} {path} HTTP/1.1\r\nHost: service\r\n{head}\r\n".encode() + body, timeout)
        status, size = self.line().split()[1], None
        while line := self.line():
            name, value = line.split(":", 1)
            if name.lower() == "content-length":
                size = int(value)
        if status not in ("200", "204") or size is None and status == "200":
            raise RuntimeError(f"HTTP {status}")
        return self.take(size or 0)

    def about(self):
        """What this computer's Linux says of it. No address goes into a file."""
        inode = os.fstat(self.sock.fileno()).st_ino
        table = [line.split() for line in Path("/proc/net/tcp").read_text().splitlines()[1:]]
        return [dict(socket=int(row[9]), port=int(row[1].split(":")[1], 16), to_port=int(row[2].split(":")[1], 16),
                     state=int(row[3], 16)) for row in table if int(row[9]) == inode]


class Service:
    """A machine with one of the images, and its client. `ask` is what the client goes on asking: its answer has a `value`, which
    has to stay as it is, and for a program that counts `n`, which has to grow by one with each question."""
    memory, flags, command, port, program = "256M", (), (), 8080, None

    def __init__(self, name, image, target=None):
        self.name, self.image, self.target, self.machine = name, image, target, None
        self.over, self.busy, self.lost, self.wire = threading.Event(), None, False, None

    def create(self, rig, owner):
        callers = rig.callers()
        disk = rig.make(owner, "disk", "from-image", self.image)["id"]
        rig.vx("disk", "wait", disk, timeout=300)
        net = rig.make(owner, "network", "create")["id"]
        self.machine = rig.make(owner, "machine", "create", disk, "--name", f"{owner.run}-{self.name}", "--cpus", "1", "--memory",
                                self.memory, "--net", "eth0=" + net, "--wait", *self.flags,
                                command=("--", *self.command) if self.command else ())["id"]
        address, port = let_in(rig, owner, self.machine, self.port, callers)
        self.target = address, int(port)

    def open(self, wire):
        pass

    def begin(self, wire):
        """Gives the program the value that it keeps in its memory."""

    def connect(self):
        wire = Wire(self.target)
        self.open(wire)
        return wire

    def ready(self):
        """Until a program answers. Every try is a connection of its own, and none of them is the one that counts."""
        end = time.monotonic() + BEGINS
        while True:
            try:
                wire = self.connect()
                try:
                    return self.look(wire)
                finally:
                    wire.sock.close()
            except LOST:
                if time.monotonic() > end:
                    raise
                time.sleep(0.5)

    def look(self, wire):
        return self.ask(wire, 5)

    def told(self, book, what, answer):
        """One question of the client whose connection counts, with its answer. After one without an answer it asks nothing more."""
        if self.lost:
            raise ConnectionError("this client was given up")
        try:
            return book.ask(self.name, what, what, answer)
        except LOST:
            self.lost = True
            raise

    def start(self, book):
        self.wire = self.connect()
        self.told(book, "begin", lambda: self.begin(self.wire))
        book.write(client=self.name, what="connection", when="before", found=self.wire.about(), t_ns=clock())

        def work():
            with suppress(*LOST):  # The book has it.
                while not self.over.wait(PAUSE):
                    self.told(book, "ask", lambda: self.ask(self.wire, RECOVERY))
        self.busy = threading.Thread(target=work, daemon=True)
        self.busy.start()

    def rest(self, book):
        self.over.set()
        self.busy.join(timeout=RECOVERY + 5)
        book.write(client=self.name, what="connection", when="after", found=self.wire.about(), t_ns=clock())
        with suppress(*LOST):
            self.finish(book)

    def finish(self, book):
        pass

    def close(self):
        self.over.set()
        if self.wire:
            self.wire.sock.close()
        if self.busy:
            self.busy.join(timeout=5)


class Nginx(Service):
    port, program = 80, "nginx"

    def ask(self, wire, timeout):
        return dict(value=sha256(wire.http("GET", "/", timeout)).hexdigest())


class Memcached(Service):
    port, program = 11211, "memcached"

    def begin(self, wire):
        self.value = secrets.token_hex(16)
        for key, value in ("kept", self.value), ("count", "0"):
            wire.send(f"set {key} 0 0 {len(value)}\r\n{value}\r\n".encode(), 5)
            if wire.line() != "STORED":
                raise RuntimeError("not stored")
        return dict(value=self.value)

    def ask(self, wire, timeout):
        wire.send(b"incr count 1\r\nget kept\r\n", timeout)
        count, head, value, end = (wire.line() for _ in range(4))
        if not count.isdecimal() or not head.startswith("VALUE kept ") or end != "END":
            raise ValueError("not what was asked")
        return dict(n=int(count), value=value)

    def look(self, wire):
        wire.send(b"version\r\n", 5)
        return wire.line()


class Vault(Service):
    """In its dev mode it keeps everything in its memory. The token is made for this run and stands in no file."""
    memory, port, program = "512M", 8200, "vault"

    def __init__(self, *args, **kind):
        super().__init__(*args, **kind)
        self.token = secrets.token_hex(16)
        self.flags = ("--env", "VAULT_DEV_ROOT_TOKEN_ID=" + self.token, "--env", "VAULT_DEV_LISTEN_ADDRESS=0.0.0.0:8200",
                      "--env", "SKIP_SETCAP=1")

    def begin(self, wire):
        value = secrets.token_hex(16)
        wire.http("POST", "/v1/secret/data/kept", 5, dict(data=dict(value=value)), X_Vault_Token=self.token)
        return dict(value=value)

    def ask(self, wire, timeout):
        said = json.loads(wire.http("GET", "/v1/secret/data/kept", timeout, X_Vault_Token=self.token))
        return dict(value=said["data"]["data"]["value"])

    def look(self, wire):
        return wire.http("GET", "/v1/sys/health", 5)


class Counter(Service):
    """Our few lines in an image that is no service by itself."""

    def begin(self, wire):
        return self.look(wire)

    def ask(self, wire, timeout, word="add"):
        wire.send(word.encode() + b"\n", timeout)
        n, life = wire.line().split()
        return dict(n=int(n), value=life)

    def look(self, wire):
        return self.ask(wire, 5, "look")


class Node(Counter):
    program, command = "node", ("node", "-e", NODE)


class Java(Counter):
    memory, program = "512M", "java"
    command = "sh", "-c", 'printf %s "$1" > /tmp/Counter.java && exec java /tmp/Counter.java', "counter", JAVA


class Mysql(Service):
    """As much of MySQL's protocol as an empty password and plain questions need. The value is a variable of the session, so it is in
    the memory of the server's program and belongs to this connection alone."""
    memory, port, program = "1024M", 3306, "mysqld"
    flags = "--env", "MYSQL_ALLOW_EMPTY_PASSWORD=yes"

    @staticmethod
    def packet(wire):
        head = wire.take(4)
        return head[3], wire.take(int.from_bytes(head[:3], "little"))

    @staticmethod
    def put(wire, number, data, timeout):
        wire.send(len(data).to_bytes(3, "little") + bytes([number]) + data, timeout)

    def open(self, wire):
        wire.end = time.monotonic() + 5
        number, hello = self.packet(wire)
        if hello[0] != 10:
            raise ConnectionError("no greeting")
        name = b"caching_sha2_password\0"
        self.put(wire, number + 1, (0x88201).to_bytes(4, "little") + (1 << 24).to_bytes(4, "little") + b"\x2d" + bytes(23)
                 + b"root\0" + b"\0" + name, 5)
        while (said := self.packet(wire))[1][0] != 0:
            if said[1][0] == 0xFE:  # Another way to log in is asked for: with an empty password its answer is empty too.
                self.put(wire, said[0] + 1, b"", 5)
            elif said[1][0] != 1:
                raise ConnectionError("no login")

    def sql(self, wire, text, timeout=5):
        self.put(wire, 0, b"\x03" + text.encode(), timeout)
        first = self.packet(wire)[1]
        if first[0] == 0xFF:
            raise RuntimeError("MySQL error " + str(int.from_bytes(first[1:3], "little")))
        if first[0] == 0:
            return []
        rows, ends = [], 0
        while ends < 2:
            data = self.packet(wire)[1]
            if data[0] == 0xFF:
                raise RuntimeError("MySQL error")
            if data[0] == 0xFE and len(data) < 9:
                ends += 1
            elif ends:
                row = []
                while data:
                    size = 0 if data[0] == 0xFB else data[0]
                    if size > 250:
                        raise ValueError("a longer answer than any of ours")
                    row.append(None if data[0] == 0xFB else data[1:1 + size].decode())
                    data = data[1 + size:]
                rows.append(row)
        return rows

    def begin(self, wire):
        value = secrets.token_hex(16)
        for text in ("CREATE DATABASE IF NOT EXISTS kept", "CREATE TABLE kept.writes (n INT PRIMARY KEY)",
                     "INSERT INTO kept.writes VALUES (1), (2), (3)", f"SET @kept = '{value}', @count = 0", "START TRANSACTION",
                     "INSERT INTO kept.writes VALUES (4)"):
            self.sql(wire, text, 20)
        return dict(value=value)

    def ask(self, wire, timeout):
        (count, value), = self.sql(wire, "SELECT @count := @count + 1, @kept", timeout)
        return dict(n=int(count), value=value)

    def look(self, wire):
        return self.sql(wire, "SELECT 1")

    def finish(self, book):
        """The row was not committed before the crash. The same session has it, another one does not, and after COMMIT it does."""
        rows = "SELECT GROUP_CONCAT(n ORDER BY n) FROM kept.writes"

        def other():
            wire = self.connect()
            try:
                return self.sql(wire, rows)
            finally:
                wire.sock.close()
        self.told(book, "rows", lambda: self.sql(self.wire, rows))
        book.ask("another mysql", "hidden", "rows", other)
        self.told(book, "commit", lambda: self.sql(self.wire, "COMMIT", 20))
        book.ask("another mysql", "there", "rows", other)


IMAGES = {
    "nginx": (Nginx, "docker.io/library/nginx:1.29-alpine@sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de"),
    "mysql": (Mysql, "docker.io/library/mysql:8.4@sha256:40cbe63f35f4ebcf8261d4bf3eceabce8a7d0043fef38b36315206a0c91a60ea"),
    "memcached": (Memcached, "docker.io/library/memcached:1.6-alpine@sha256:6cddaa7796e9322de7ca2778b48ed7878c51b6514acaa68773f3282a75c76f32"),
    "vault": (Vault, "docker.io/hashicorp/vault:1.21@sha256:4e33b126a59c0c333b76fb4e894722462659a6bec7c48c9ee8cea56fccfd2569"),
    "node": (Node, "docker.io/library/node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f"),
    "java": (Java, "docker.io/library/eclipse-temurin:21-jdk-alpine@sha256:c07bb82e004a166b5d3d63b84ad70e2e822f228505e2e0c0b8dfdc2890d22f13"),
}
# Each process of the machine: its number, when it started in ticks of that Linux, and its program.
PROCESSES = r"""cat /proc/sys/kernel/random/boot_id; for p in /proc/[0-9]*; do
echo "$(sed 's/^\([0-9]*\) (.*) /\1 /' $p/stat 2> /dev/null | cut -d' ' -f1,21) $(readlink $p/exe 2> /dev/null)"; done"""


def processes(rig, services, when):
    """Which start of which machine and of which program is there now? Asked of the machine's own Linux by virtax."""
    def one(service):
        try:
            boot, *rows = rig.again(rig.vx, "machine", "exec", service.machine, "--no-terminal", "--", "sh", "-c", PROCESSES,
                                    timeout=30).splitlines()
        except LOST as e:
            return dict(client=service.name, when=when, error=type(e).__name__)
        rows = [row.split() for row in rows]
        return dict(client=service.name, when=when, boot=boot,
                    programs=sorted([int(row[0]), int(row[1])] for row in rows if len(row) == 3 and Path(row[2]).name == service.program))
    return [one(service) for service in services]


def protected(root, rig, services):
    """Would all of them outlive a crash now, as virtax and `raise` say it? If not, none is ordered: the reason is the result."""
    disks.keep(root, "status.txt", lambda: rig.call("ssh", "/usr/lib/raise/raise status 2>&1; true", timeout=60))
    for ident in (rig.machine, *(service.machine for service in services)):
        if why := json.loads(rig.again(rig.vx, "machine", "get", ident, "--json")).get("waiting"):
            raise Told("a machine is not protected, so no crash was ordered: " + why)
    read = region(rig)
    save(root / "region.json", read, "x")
    if read["keeps"] and TIMES * sum(read["machines"]) > read["pages"]:
        raise Told("the kept region is too small for these machines, so no crash was ordered")


def play(root, args, stack, rig, services, bound):
    trials = [t for t in schedule(catalog(), new_seeds(1), args.takeover) if t["case"] == "live"]
    trials += [t for t in schedule(catalog(), new_seeds(1), args.takeover) if t["case"] == "panic"] if args.crash else []
    save(root / "cases.json", trials, "x")
    save(root / "images.json", {service.name: service.image for service in services}, "x")
    keys = stack.enter_context(rig.keys(bound[0]))
    stack.callback(disks.search, keys, root)  # After all that is entered from here on, so that nothing is written behind it.
    # Each machine has a session of its own, because a session has 30 s to take its things away again.
    owners = [stack.enter_context(session(f"images-{root.name}-{name}")) for name in ("witness", *(service.name for service in services))]
    rig.takeover = args.takeover
    book = Book(root / "clients.jsonl")
    with startup():
        rig.create(owners[0])
        for service, owner in zip(services, owners[1:]):
            service.create(rig, owner)
        with ThreadPoolExecutor(len(services)) as all_at_once:
            list(all_at_once.map(lambda service: service.ready(), services))
        for service in services:
            stack.callback(service.close)
            service.start(book)
        for row in processes(rig, services, "before"):
            save(root / "processes.jsonl", row)

    def one(trial):
        row, error = counted(rig, bound, trial, root / f"{trial['round']}-{trial['case']}", keys, nullcontext)
        if error:
            print(trial["round"], trial["case"], "broke off:", type(error).__name__, error, flush=True)
        save(root / "rounds.jsonl", row)
        return row["verdict"] == "PASS"
    with recovery(ROUND + RECOVERY):
        if not one(trials[0]) or any(service.lost for service in services):
            raise Told("the machines were not well before the crash, so none was ordered")
        if args.takeover:
            protected(root, rig, services)
        if args.crash:
            one(trials[1])
        time.sleep(AFTER)
    with recovery(2 * RECOVERY + ROUND):
        for service in services:
            service.rest(book)
        for row in processes(rig, services, "after"):
            save(root / "processes.jsonl", row)
        if args.takeover and args.crash:
            disks.keep(root, "steps.txt", lambda: rig.call("ssh", "cat /run/raise/steps.txt", timeout=60))


def played(root, args):
    try:
        with ExitStack() as stack:
            rig = Rig(args.server, os.getenv("AYW_SERVER"), "qemu")
            rig.orders = rig.orders.with_name("orders-images.jsonl")
            services = [kind(name, image) for name, (kind, image) in IMAGES.items()]
            play(root, args, stack, rig, services, stack.enter_context(locked_server(rig)))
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
