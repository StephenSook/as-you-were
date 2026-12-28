"""Crash a server under a Postgres and a Redis that work: the official container images, as they come, and the programs that
their users use, unchanged: psql, redis-cli and curl. The outside witness runs beside them and says whether the crash was one.

psql has a transaction open, with a row in it that is not committed. redis-cli counts, and curl holds a connection to Redis.
All three go on asking through the crash. After it psql commits. With --takeover the server holds a second Linux of ours, and
all of it has to go on. Without it the sessions have to be gone.

This only writes down what was asked and what was answered. stock_judge.py reads that and gives the verdict, and the bars are
in stock.json."""
import argparse
from contextlib import ExitStack, suppress
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import select
import shlex
import subprocess
import threading
import time
import traceback

from faults import catalog, new_seeds, schedule
from judge import totals
from run import key_scan, locked_server, run_trial
from session import ROUND
import stock_judge
from virtax import Rig, recovery, session, startup
from witness import RECOVERY, clock, save

IMAGES = {
    "redis": "docker.io/library/redis:7.4-alpine@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe",
    "postgres": "docker.io/library/postgres:16-alpine@sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93",
}
N = stock_judge.BARS["writes"]["value"]
LOST = OSError, RuntimeError, subprocess.SubprocessError  # What a client that has ended or gives no answer raises.
KEY = 3  # How this ends when a file holds a key of the server: whoever makes a series has to stop it there.
SMALL = 5  # How this ends when the machines do not fit the kept region. Then no crash was ordered.
PAUSE = 0.1  # seconds between an answer and the next question of a client
THERE = "SELECT coalesce(string_agg(n::text, ',' ORDER BY n), 'none') FROM {}.{}"
WHO = "SELECT pg_backend_pid(), pg_current_xact_id(), pg_postmaster_start_time(), clock_timestamp();"
# keep_status of our kernel module (virtax/worker/kernel/zig/Keep.zig), asked on the server. virtax's own does not know it.
REGION = """import fcntl, json, struct
STATUS = struct.Struct("<5Q2I")
try:
    with open("/dev/virtax-control", "rb", buffering=0) as control:
        said = fcntl.ioctl(control, 3 << 30 | STATUS.size << 16 | ord("x") << 8 | 17, bytes(STATUS.size))
    size, free, _, _, pages, keeps, _ = STATUS.unpack(said)
    print(json.dumps(dict(keeps=bool(keeps), size=size, pages=pages, free=free)))
except OSError as e:
    print(json.dumps(dict(keeps=False, error=e.strerror)))
"""


class TooSmall(Exception):
    """The machines could ask the kept region for more than it has. That is known before the crash, so none is ordered."""


def region(rig):
    """What the kept region has, and the memory of every machine on this server, that of the witness too. A reading that
    fails stops no round: else a build of ours whose module gives no answer would never have a crash that counts."""
    try:
        said = json.loads(rig.again(rig.desk, "python3 -I -c " + shlex.quote(REGION), timeout=10))
        found = json.loads(rig.again(rig.vx, "machine", "list", "--json", timeout=10))["machines"]
        return dict(said, machines=[machine["shape"]["memory"] for machine in found])
    except (*LOST, ValueError, KeyError, TypeError) as e:
        return dict(keeps=False, error=type(e).__name__)


def invoke(args, script=None, timeout=30):
    result = subprocess.run(args, input=script, capture_output=True, text=True, timeout=timeout)
    if result.returncode or not result.stdout.strip():
        raise RuntimeError(f"{args[0]} exited {result.returncode} or gave no answer")
    return result.stdout.strip()


def let_in(rig, owner, machine, port, callers):
    """A public port that leads to this one of the machine, for whoever asks here and for nobody else. A port of virtax that is made
    without --from is open to every address, whatever the server's firewall says. No program of these rounds keeps others out by
    itself, so on a real server only the computer that asks may reach them. `callers` is what Rig.callers says, asked before
    anything is made: when it cannot say who that is, no machine is there that nobody guards."""
    allocation = rig.make(owner, "port", "allocate", "ports", "tcp", "--to", f"{machine}:eth0:{port}",
                          *(word for block in callers for word in ("--from", block)))
    # virtax says itself who is let in. Without callers it is everybody, and then the address has to be a private one.
    if (allocation.get("from") or []) != callers or not callers and ip_address(allocation["address"]).is_global:
        raise ValueError("the port is open to others")
    return [str(allocation["address"]), str(allocation["port"])]


def service(rig, owner, name, port, *flags, command=()):
    callers = rig.callers()
    disk = rig.make(owner, "disk", "from-image", IMAGES[name])["id"]
    rig.vx("disk", "wait", disk, timeout=300)
    net = rig.make(owner, "network", "create")["id"]
    machine = rig.make(owner, "machine", "create", disk, "--name", owner.run + "-" + name,
                       "--cpus", "1", "--memory", "512M", "--net", "eth0=" + net, "--wait",
                       *flags, command=command)["id"]
    return machine, let_in(rig, owner, machine, port, callers)


class Databases:
    def __init__(self, rig, owner):
        self.machines = {}
        # Without a file on the disk, so what Redis has is in its memory alone.
        self.machines["redis"], self.redis = service(
            rig, owner, "redis", 6379, command=("--", "redis-server", "--save", "", "--appendonly", "no"))
        self.machines["postgres"], self.postgres = service(
            rig, owner, "postgres", 5432, "--env", "POSTGRES_HOST_AUTH_METHOD=trust")
        self.ready()
        if self.cli("CONFIG", "GET", "appendonly").splitlines() != ["appendonly", "no"]:
            raise ValueError("appendonly")
        if self.cli("CONFIG", "GET", "save") != "save":
            raise ValueError("save")
        if self.sql("show fsync") != "on" or self.sql("show synchronous_commit") != "on":
            raise ValueError("postgres durability")

    def command(self, tool):
        if tool in ("redis-cli", "redis-benchmark"):
            host, port = self.redis
            return [tool, "-h", host, "-p", port] + (["--raw", "-e"] if tool == "redis-cli" else [])
        host, port = self.postgres
        return [tool, "-h", host, "-p", port, "-U", "postgres", "-d", "postgres"] + (
            ["-Xw", "-v", "ON_ERROR_STOP=1"] if tool == "psql" else ["-n"])

    def cli(self, *args):
        return invoke(self.command("redis-cli") + list(args), timeout=5)

    def sql(self, text):
        return invoke(self.command("psql") + ["-qAtc", text], timeout=5)

    def ready(self, seconds=45):
        deadline = time.monotonic() + seconds
        while True:
            try:
                if self.cli("PING") == "PONG" and self.sql("SELECT 1") == "1":
                    return
            except (RuntimeError, subprocess.TimeoutExpired):
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError("database startup")
            time.sleep(.5)


class Book:
    """Each question with its answer, as they came: clients.jsonl."""

    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()

    def write(self, **line):
        with self.lock:
            save(self.path, line)

    def ask(self, client, what, asked, answer):
        """`answer` gets it. What went wrong is written down too, and then this client has ended."""
        sent = clock()
        try:
            said = answer()
        except LOST as e:
            self.write(client=client, what=what, asked=asked, ended=type(e).__name__, sent_ns=sent, t_ns=clock())
            raise
        self.write(client=client, what=what, asked=asked, said=said, sent_ns=sent, t_ns=clock())
        return said


class Client:
    """A program that somebody would have open in a terminal: one process, one connection, all the time."""

    def __init__(self, stack, book, name, args):
        self.name, self.book, self.buffer = name, book, b""
        self.child = stack.enter_context(subprocess.Popen(
            ["stdbuf", "-oL", *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, bufsize=0))
        stack.callback(self.stop)
        self.over, self.busy, self.lost = threading.Event(), None, False

    def stop(self):
        self.over.set()
        if self.child.poll() is None:
            self.child.terminate()
            try:
                self.child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait(timeout=2)
        if self.busy:
            self.busy.join(timeout=5)

    def lines(self, asked, whole, timeout):
        """Send this and read lines until `whole` says that they are the answer."""
        self.child.stdin.write((asked + "\r\n").encode())
        deadline, said = time.monotonic() + timeout, []
        while not whole(said):
            while b"\n" not in self.buffer:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([self.child.stdout], [], [], remaining)[0]:
                    raise TimeoutError("client reply")
                data = os.read(self.child.stdout.fileno(), 4096)
                if not data or len(self.buffer) > 65536:
                    raise ConnectionError("client ended")
                self.buffer += data
            line, self.buffer = self.buffer.split(b"\n", 1)
            said.append(line.decode().rstrip("\r"))
        return said

    def answer(self, asked, timeout):
        raise NotImplementedError

    def ask(self, what, asked, timeout=RECOVERY):
        if self.lost:  # What it says now can be the answer to an earlier question.
            raise ConnectionError("this client was given up")
        try:
            return self.book.ask(self.name, what, asked, lambda: self.answer(asked, timeout))
        except LOST:
            self.lost = True
            raise

    def keep_asking(self, what, question):
        """Again and again in the background, until `rest`. A crash finds a question on its way or meets the next one."""
        def work():
            n = 0
            try:
                while not self.over.wait(PAUSE):
                    n += 1
                    self.ask(what, question(n))
            except LOST:
                pass  # The book has it.
        self.busy = threading.Thread(target=work, daemon=True)
        self.busy.start()

    def rest(self):
        self.over.set()
        self.busy.join(timeout=RECOVERY + 5)
        if self.busy.is_alive():
            raise TimeoutError("a client of the round does not end")

    def connection(self, when):
        """What this computer's Linux says of the one connection of this program. An address goes into no file."""
        folder, sockets = Path("/proc") / str(self.child.pid), set()
        try:
            for fd in (folder / "fd").iterdir():
                sockets.add(os.readlink(fd))
            table = [line.split() for line in (folder / "net/tcp").read_text().splitlines()[1:]]
        except OSError:
            table = []  # The program is gone.
        found = [dict(socket=int(row[9]), port=int(row[1].split(":")[1], 16), to_port=int(row[2].split(":")[1], 16),
                      state=int(row[3], 16)) for row in table if f"socket:[{row[9]}]" in sockets]
        self.book.write(client=self.name, what="connection", when=when, found=found, t_ns=clock())


class Psql(Client):
    MARK = "-- that was all of it"

    def answer(self, asked, timeout):
        # psql says nothing at the end of an answer, so it is told to print this line after it.
        said = self.lines(f"{asked}\n\\echo '{self.MARK}'", lambda said: self.MARK in said, timeout)
        return [line for line in said if line and line != self.MARK]


class Redis(Client):
    def answer(self, asked, timeout):
        return self.lines(asked, lambda said: len(said) == 1, timeout)


class Curl(Client):
    """It sends the words of Redis's protocol as they are, and prints what comes back."""

    def answer(self, asked, timeout):
        return self.lines(asked, lambda said: said and len(said) == 1 + said[0].startswith("$"), timeout)


class Clients:
    def __init__(self, stack, db, book, case):
        self.db, self.book, self.case = db, book, case
        self.psql = Psql(stack, book, "psql", db.command("psql"))
        self.redis = Redis(stack, book, "redis-cli", db.command("redis-cli"))
        # With `-T .` curl also reads what comes while it has nothing to send. Else, and with --max-time too, it shows an
        # answer that took longer than 0.1 s only after the next line that somebody types.
        self.curl = Curl(stack, book, "curl", [
            "curl", "-q", "--no-buffer", "--silent", "-T", ".", "--noproxy", "*", "telnet://" + ":".join(db.redis)])
        self.all = self.psql, self.redis, self.curl

    def other(self, tool, what, asked, name="another "):
        """The same kind of question to a new process of that program, with a connection of its own."""
        def answer():
            words = ["-qAtc", asked] if tool == "psql" else asked.split()
            result = subprocess.run(self.db.command(tool) + words, capture_output=True, text=True, timeout=30)
            if result.returncode:
                raise RuntimeError(f"{tool} exited {result.returncode}")
            return result.stdout.splitlines()
        return self.book.ask(name + tool, what, asked, answer)

    def before(self):
        psql, redis, curl, case = *self.all, self.case
        redis.ask("called", "CLIENT SETNAME " + case)
        for sql in (f"CREATE SCHEMA {case};", f"CREATE TABLE {case}.writes (n int PRIMARY KEY);",
                    f"CREATE TABLE {case}.bench (n int PRIMARY KEY);"):
            psql.ask("table", sql)
        for n in range(1, N + 1):
            redis.ask("write", f"SET {case}-{n} {n}")
            psql.ask("write", f"INSERT INTO {case}.writes VALUES ({n});")
        # The programs with which their makers measure them write too, each over connections of its own.
        self.book.ask("redis-benchmark", "write", f"INCR {case}-bench", lambda: self.bench(
            ["redis-benchmark"], ["-c", "1", "-n", str(N), "INCR", case + "-bench"], None, f"{N} requests completed"))
        self.book.ask("pgbench", "write", f"INSERT INTO {case}.bench", lambda: self.bench(
            ["pgbench"], ["-t", str(N), "-c", "1", "-D", "seq=0", "-f", "-"],
            f"\\set seq :seq + 1\nINSERT INTO {case}.bench VALUES (:seq);\n",
            f"number of transactions actually processed: {N}/{N}"))
        self.who("before")
        psql.ask("begin", "BEGIN;")
        psql.ask("row", f"INSERT INTO {case}.writes VALUES (0);")
        psql.ask("who", WHO)
        psql.keep_asking("who", lambda n: WHO)
        redis.keep_asking("count", lambda n: f"INCR {case}-count")
        curl.keep_asking("ping", lambda n: f"PING {n}")

    def bench(self, tool, args, script, wanted):
        said = invoke(self.db.command(*tool) + args, script)
        if wanted not in said:
            raise RuntimeError("not all of its writes were confirmed")
        return [wanted]

    def who(self, when, *allowed):
        """Which connections these are, for this computer and for Redis, and which process of Redis has them."""
        for client in self.all:
            client.connection(when)
        for client, what, asked in ((self.redis, "id", "CLIENT ID"), (self.redis, "name", "CLIENT GETNAME"),
                                    (self.curl, "id", "CLIENT ID")):
            with suppress(*allowed):
                client.ask(what, asked)
        self.book.ask("another redis-cli", "server", "INFO server", lambda: [
            line for line in self.db.cli("INFO", "server").splitlines() if re.match("(run_id|process_id):", line)])

    def after(self):
        """Each question to an old session is one that a new one could not answer in the same way."""
        psql, case = self.psql, self.case
        for client in self.all:
            client.rest()
        # New connections. They cannot make up for an old one, and they come after a server that began anew is up.
        self.db.ready(RECOVERY)
        self.who("after", *LOST)
        with suppress(*LOST):  # The book has it, and the new clients are asked all the same.
            psql.ask("who", WHO)
            psql.ask("rows", f"SELECT string_agg(n::text, ',' ORDER BY n) FROM {case}.writes;")
            self.other("psql", "hidden", f"SELECT count(*) FROM {case}.writes WHERE n = 0")
            psql.ask("commit", "COMMIT;")
            psql.ask("checkpoint", "CHECKPOINT;")  # By itself it comes every five minutes, and its lines are in postgres.log.
            for sql in "BEGIN;", f"INSERT INTO {case}.writes VALUES ({N + 1});", "COMMIT;":
                psql.ask("later", sql)
        for table in "writes", "bench":
            present = self.other("psql", "table", f"SELECT to_regclass('{case}.{table}') IS NOT NULL")
            if present == ["t"]:
                self.other("psql", table, THERE.format(case, table))
        for key in "count", "bench":
            self.other("redis-cli", key, f"GET {case}-{key}")
        self.other("redis-cli", "writes", "MGET " + " ".join(f"{case}-{n}" for n in range(1, N + 1)))


    def start_again(self, rig, out):
        """A clean stop of Postgres on the disk that came back, and a start with the same one. All sessions are at an end
        then, so it comes last. virtax keeps what a machine wrote only until it is stopped."""
        def ask(what):
            rig.vx("machine", what, self.db.machines["postgres"], "--wait")
            if what == "start":
                self.db.ready()
            return ["done"]
        logs(rig, self.db, out)
        with suppress(*LOST):
            for what in "stop", "start":
                self.book.ask("vx", what, f"vx machine {what} --wait", lambda: ask(what))
            for table in "writes", "bench":
                self.other("psql", table, THERE.format(self.case, table), "a later ")
        logs(rig, self.db, out, "postgres", "-again")


def logs(rig, db, out, only="", more=""):
    """What both programs wrote about it themselves, whatever it is. Postgres writes to its standard error, and vx does too."""
    for name, machine in db.machines.items():
        if only not in name or (out / f"{name}{more}.log").exists():
            continue
        try:
            said = rig.again(rig.desk, "if test -r ./env; then . ./env; fi; exec timeout 60 vx machine logs "
                             + shlex.quote(machine) + " 2>&1")
        except LOST as e:
            said = f"virtax gave no log: {type(e).__name__}\n"
        with (out / f"{name}{more}.log").open("x") as f:
            f.write(said)


def exercise(rig, bound, db, run, trial, keys, leaks):
    """One round. Did it end as it had to? `leaks` gets the run when a file of it holds a key. Nothing may come after that."""
    out, seen = stock_judge.places(run, trial["case"])
    out.mkdir()
    offset = -1
    try:
        offset = int(rig.call("console", "--size", timeout=5))
        with ExitStack() as stack, recovery(ROUND + RECOVERY):
            clients = Clients(stack, db, Book(out / "clients.jsonl"), trial["case"])
            clients.before()
            if trial["case"] == "panic":
                read = region(rig)
                save(out / "region.json", read, "x")
                if stock_judge.region(run, trial) == stock_judge.TOO_SMALL:
                    seen.mkdir()  # What the console of the server said is searched all the same.
                    raise TooSmall(f"its machines have {sum(read['machines']) >> 20} MiB, and the kept region has "
                                   f"{read['pages'] >> 20} MiB for them and not {stock_judge.TIMES} times as much")
            run_trial(rig, bound, trial, seen)
            clients.after()
            if trial["case"] == "panic" and trial["takeover"]:
                clients.start_again(rig, out)
    finally:
        try:
            logs(rig, db, out)
            rig.scan(seen, offset)
            (out / "psql.txt").write_text(stock_judge.terminal(run, trial["case"]))
        finally:  # Whatever went wrong before: what is there now is searched, all of the run.
            try:
                secret = key_scan(keys, run)
            except (OSError, subprocess.SubprocessError):
                secret = "unchecked"
            if secret == "FOUND":
                leaks.append(run)
                print(run, "holds a key of its server. Keep this folder private.", flush=True)
            save(out / "trial.json", dict(trial, run=run.name, key_scan=secret), "x")
            said = stock_judge.report(run, trial["case"])
            save(out / "verdict.json", said, "x")
            save(run / "rounds.jsonl", dict(case=trial["case"], key_scan=secret, **said))
            print(trial["case"], json.dumps(said), flush=True)
    return stock_judge.expected(trial, said)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", required=True)
    p.add_argument("--server", type=int, required=True)
    p.add_argument("--takeover", action="store_true", help="the server holds a second Linux of ours")
    args = p.parse_args()
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,20}", args.run):
        p.error("run id")
    root = Path("results") / args.run
    root.mkdir(parents=True)
    rig = Rig(args.server, os.getenv("AYW_SERVER"))
    rig.takeover = args.takeover
    trials = [t for t in schedule(catalog(), new_seeds(1), args.takeover) if t["case"] in ("live", "panic")]
    save(root / "cases.json", trials, "x")
    save(root / "images.json", IMAGES, "x")
    good, leaks, small = True, [], False
    try:
        with locked_server(rig) as bound, session("stock-" + args.run) as owner, rig.keys(bound[0]) as keys:
            with startup():
                rig.create(owner)
                db = Databases(rig, owner)
            for trial in trials:
                good &= exercise(rig, bound, db, root, trial, keys, leaks)
                if leaks:
                    break
    except TooSmall as e:
        small = True
        print(f"{args.run}: no crash was ordered, because {e}. The other round of this pair does not count then: make the "
              "server with a larger REGION and play a new pair", flush=True)
    except BaseException:  # A key in the files says more than any other error, also than one while all is taken down.
        if not leaks:
            raise
        traceback.print_exc()
    finally:
        reports = root / "rounds.jsonl"
        if reports.exists():
            save(root / "totals.json", totals(json.loads(r)["verdict"] for r in reports.read_text().splitlines()), "x")
    return KEY if leaks else SMALL if small else 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
