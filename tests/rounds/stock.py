"""Run unmodified database clients beside the outside witness in isolated QEMU."""
import argparse
import json
from contextlib import ExitStack
import os
from pathlib import Path
import re
import select
import subprocess
import time

from faults import catalog, new_seeds, schedule
from judge import judge, totals
from run import key_scan, locked_server, observed, run_trial
from virtax import Rig, recovery, session, startup
from session import ROUND, STARTUP
from witness import clock, save

IMAGES = {
    "redis": "docker.io/library/redis:7.4-alpine@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe",
    "postgres": "docker.io/library/postgres:16-alpine@sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93",
}
N = 16


def assess(readings, n):
    if n < 1:
        return "INCOMPLETE"
    numbers = list(range(1, n+1))
    wanted = dict(redis=numbers, postgres=numbers, pgbench=numbers, redis_benchmark=n,
                  curl=2, transaction=True, redis_session=True, postgres_session=True)
    if any(readings[k] != wanted[k] for k in wanted.keys() & readings.keys()):
        return "FAIL"
    return "PASS" if wanted.keys() <= readings.keys() else "INCOMPLETE"


def invoke(args, script=None, timeout=30):
    result = subprocess.run(args, input=script, capture_output=True, text=True, timeout=timeout)
    if result.returncode or not result.stdout.strip():
        raise RuntimeError(f"{args[0]} exited {result.returncode} or gave no answer")
    return result.stdout.strip()


def service(rig, owner, name, port, *flags, command=()):
    disk = rig.make(owner, "disk", "from-image", IMAGES[name])["id"]
    rig.vx("disk", "wait", disk, timeout=300)
    net = rig.make(owner, "network", "create")["id"]
    machine = rig.make(owner, "machine", "create", disk, "--name", owner.run + "-" + name,
                       "--cpus", "1", "--memory", "512M", "--net", "eth0=" + net, "--wait",
                       *flags, command=command)["id"]
    allocation = rig.make(owner, "port", "allocate", "ports", "tcp", "--to",
                          f"{machine}:eth0:{port}")
    return [str(allocation["address"]), str(allocation["port"])]


class Databases:
    def __init__(self, rig, owner):
        # Both ports are on the disposable server's private bridge.
        self.redis = service(rig, owner, "redis", 6379,
                             command=("--", "redis-server", "--save", "", "--appendonly", "no"))
        self.postgres = service(rig, owner, "postgres", 5432, "--env", "POSTGRES_HOST_AUTH_METHOD=trust")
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
            ["-XqAtw", "-v", "ON_ERROR_STOP=1"] if tool == "psql" else ["-n"])

    def cli(self, *args):
        return invoke(self.command("redis-cli") + list(args), timeout=5)

    def sql(self, text):
        return invoke(self.command("psql") + ["-c", text], timeout=5)

    def ready(self):
        deadline = time.monotonic() + 45
        for _ in range(90):
            try:
                if self.cli("PING") == "PONG" and self.sql("SELECT 1") == "1":
                    return
            except (RuntimeError, subprocess.TimeoutExpired):
                pass
            if time.monotonic() >= deadline:
                break
            time.sleep(.5)
        raise TimeoutError("database startup")


class Stream:
    def __init__(self, stack, args):
        self.child = stack.enter_context(subprocess.Popen(
            ["stdbuf", "-oL", *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, bufsize=0))
        stack.callback(self.stop)
        self.buffer = b""

    def stop(self):
        if self.child.poll() is None:
            self.child.terminate()
            try:
                self.child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait(timeout=2)

    def ask(self, cmd, lines=1):
        self.child.stdin.write((cmd + "\r\n").encode())
        deadline = time.monotonic() + 4
        while self.buffer.count(b"\n") < lines:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.child.stdout], [], [], remaining)[0]:
                raise TimeoutError("client reply")
            data = os.read(self.child.stdout.fileno(), 4096)
            if not data or len(self.buffer) > 65536:
                raise ConnectionError("client ended")
            self.buffer += data
        *reply, self.buffer = self.buffer.split(b"\n", lines)
        return [s.decode().rstrip("\r") for s in reply]


def pg_numbers(db, count, name):
    sql = "\\set seq :seq + 1\nINSERT INTO bench_" + name + " VALUES (:seq);\n"
    raw = invoke(db.command("pgbench") + ["-t", str(count), "-c", "1", "-D", "seq=0", "-f", "-"], sql)
    if f"number of transactions actually processed: {count}/{count}" not in raw:
        raise ValueError("partial pgbench")
    return list(range(1, count + 1))


def before(db, stack, path, name):
    redis = Stream(stack, db.command("redis-cli"))
    pg = Stream(stack, db.command("psql"))
    curl = Stream(stack, ["curl", "-q", "--no-buffer", "--silent",
                          "--max-time", str(STARTUP + ROUND), "--noproxy", "*", "telnet://" + ":".join(db.redis)])
    if curl.ask("PING 1", 2) != ["$1", "1"]:
        raise ValueError("curl start")
    if redis.ask("CLIENT SETNAME " + name) != ["OK"]:
        raise ValueError("redis session")
    if pg.ask(f"CREATE TABLE writes_{name} (n int PRIMARY KEY); "
              f"CREATE TABLE bench_{name} (n int PRIMARY KEY); SELECT 1;") != ["1"]:
        raise ValueError("tables")
    key = "batch-" + name
    for n in range(1, N+1):
        if redis.ask(f"SET {name}-{n} {n}") != ["OK"]:
            raise ValueError("redis write")
        save(path, dict(client="redis-cli", confirmed=n, t_ns=clock()))
        if pg.ask(f"INSERT INTO writes_{name} VALUES ({n}); "
                  f"SELECT n FROM writes_{name} WHERE n={n};") != [str(n)]:
            raise ValueError("postgres write")
        save(path, dict(client="psql", confirmed=n, t_ns=clock()))
    raw = invoke(db.command("redis-benchmark") + ["-c", "1", "-n", str(N), "INCR", key])
    if f"{N} requests completed" not in raw or int(db.cli("GET", key)) != N:
        raise ValueError("partial redis-benchmark")
    save(path, dict(client="redis-benchmark", confirmed_through=N, t_ns=clock()))
    save(path, dict(client="pgbench", confirmed=pg_numbers(db, N, name), t_ns=clock()))
    txn, = pg.ask(f"BEGIN; INSERT INTO writes_{name} VALUES (0); SELECT pg_backend_pid(),pg_current_xact_id();")
    if not re.fullmatch(r"\d+\|\d+", txn):
        raise ValueError("open transaction")
    save(path, dict(client="psql", transaction=txn, curl=1, t_ns=clock()))
    return redis, pg, curl, txn


def after(db, streams, name, readings):
    redis, pg, curl, txn = streams
    try:
        readings["curl"] = 2 if curl.ask("PING 2", 2) == ["$1", "2"] else 0
    except OSError:
        readings["curl"] = 0
    keys = [f"{name}-{n}" for n in range(1, N+1)]
    try:
        readings["redis_session"] = redis.ask("CLIENT GETNAME") == [name]
        if readings["redis_session"]:
            readings["redis_session"] = redis.ask("MGET " + " ".join(keys), N) == [
                str(i) for i in range(1, N+1)]
    except OSError:
        readings["redis_session"] = False
    try:
        identity, = pg.ask("SELECT pg_backend_pid(),pg_current_xact_id();")
        readings["postgres_session"] = identity == txn
        readings["transaction"] = pg.ask(f"SELECT string_agg(n::text,',' ORDER BY n) FROM writes_{name};") == [
            ",".join(map(str, range(N+1)))]
        pg.ask("ROLLBACK; SELECT 1;")
    except OSError:
        readings.update(postgres_session=False, transaction=False)
    # A new connection is diagnostic only. It cannot make a broken stream pass.
    db.ready()
    readings["redis"] = (list(map(int, db.cli("MGET", *keys).split()))
                         if db.cli("EXISTS", *keys) != "0" else [])
    batch = "batch-" + name
    readings["redis_benchmark"] = int(db.cli("GET", batch)) if db.cli("EXISTS", batch) == "1" else 0
    for client, table in (("postgres", "writes"), ("pgbench", "bench")):
        table += "_" + name
        present = db.sql(f"SELECT to_regclass('public.{table}') IS NOT NULL")
        if present not in ("t", "f"):
            raise ValueError("unknown table status")
        readings[table] = present == "t"
        if present == "f":
            readings[client] = []
            continue
        answer = db.sql(f"SELECT coalesce(string_agg(n::text,',' ORDER BY n),'-') FROM {table}")
        readings[client] = [] if answer == "-" else list(map(int, answer.split(",")))


def exercise(rig, bound, db, out, trial, keys):
    name = trial["case"]
    out.mkdir()
    raw = out / "witness"
    offset = int(rig.call("console", "--size", timeout=5))
    readings = {}
    try:
        with ExitStack() as stack, recovery():
            streams = before(db, stack, out / "receipts.jsonl", name)
            run_trial(rig, bound, trial, raw)
            after(db, streams, name, readings)
    finally:
        scan, secret = rig.scan(raw, offset), key_scan(keys, out)
        status = assess(readings, N)
        witness = judge(raw)
        if scan == "INVALID" or witness == "INVALID":
            verdict = "INVALID"
        elif not scan == secret == "checked" or not observed(raw, trial) or status == "PASS" and len(readings) != 10:
            verdict = "INCOMPLETE"
        else:
            verdict = status
        result = dict(case=name, verdict=verdict, witness=witness, scan=scan, key_scan=secret,
                      clients=status, readings=readings, expected=trial["expected"])
        save(out / "clients.json", result, "x")
        save(out.parent / "rounds.jsonl", result)
        print(json.dumps(result), flush=True)
    return verdict == trial["expected"] and witness == verdict


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", required=True)
    p.add_argument("--server", type=int, required=True)
    args = p.parse_args()
    if not re.fullmatch("[a-z][a-z0-9-]{0,26}", args.run):
        p.error("run id")
    root = Path("results") / args.run
    root.mkdir(parents=True)
    rig = Rig(args.server, os.getenv("AYW_SERVER"))
    try:
        with locked_server(rig) as bound, session(args.run) as owner, rig.keys(bound[0]) as keys:
            with startup():
                rig.create(owner)
                db = Databases(rig, owner)
            save(root / "images.json", IMAGES, "x")
            ok = True
            for trial in schedule(catalog(), new_seeds(1)):
                if trial["case"] in ("live", "panic"):
                    ok &= exercise(rig, bound, db, root / trial["case"], trial, keys)
            return 0 if ok else 1
    finally:
        reports = root / "rounds.jsonl"
        if reports.exists():
            save(root / "totals.json", totals(json.loads(r)["verdict"]
                 for r in reports.read_text().splitlines()), "x")


if __name__ == "__main__":
    raise SystemExit(main())
