"""Paired plain virtax control. Keep setup, warmups and failed trials visible."""
import argparse
from contextlib import ExitStack
import csv
from hashlib import sha256
import io
import json
import math
import os
from pathlib import Path
import re
import select
import shlex
import socket
from statistics import mean, median
import subprocess
import tempfile

from faults import boot
from judge import read, totals
from run import locked_server, provenance, target
from stock import Databases, IMAGES, invoke
from virtax import Rig, session, startup
from witness import clock, save

HERE = Path(__file__).resolve().parent
RULE_FILE = HERE / "bench-rules.json"
RULES = json.loads(RULE_FILE.read_bytes())
FIELDS = ("repeat", "phase", "row", "arm")


REPLICA_FILE = HERE / "bench-replica.json"
REPLICA = json.loads(REPLICA_FILE.read_bytes())


def spec(trial):
    row = trial["row"]
    work = RULES["rows"][row].copy()
    if "batch" in trial:
        work["count"] = REPLICA["per_batch"][row]
    return work


def plan(replica=False):
    names = list(RULES["rows"])
    for i in range(RULES["repeats"]+1):
        offset = i % len(names)
        for row in names[offset:] + names[:offset]:
            for batch in range(REPLICA["batches"][row] if replica else 1):
                for arm in RULES["control"][::1 if (i+batch) % 2 else -1]:
                    item = dict(repeat=i, phase="warm" if i else "warmup", row=row, arm=arm)
                    yield dict(item, batch=batch) if replica else item


def validate(rows, replica=False):
    fields = (*FIELDS, "batch") if replica else FIELDS
    return (RULES["repeats"] >= 5 and len(RULES["control"]) == 2
            and [{k: r.get(k) for k in fields} for r in rows] == list(plan(replica)))


def stats(values):
    ordered = sorted(values)
    return dict(samples=len(values), mean_ns=round(mean(values), 3) if values else None,
                median_ns=median(values) if values else None,
                p99_ns=ordered[math.ceil(.99*len(ordered))-1] if values else None,
                worst_ns=ordered[-1] if values else None)


def rate(r):
    if "tps" in r:
        return r["tps"]
    return 1e9*len(r["samples"])/r["elapsed_ns"]


def summarize(rows):
    warm = [r for r in rows if r["phase"] == "warm" and r["verdict"] == "PASS"]
    return dict(attempts=len(rows), counts=totals(r["verdict"] for r in rows),
                repeats=len({r.get("repeat") for r in warm}), ops_s=round(median(map(rate, warm)), 2) if warm else None,
                **stats([x for r in warm for x in r["samples"]]))


def redis(db, spec):
    host, port = db.redis
    payloads = [f"SET k{i:05} v{i:05}\r\n".encode() for i in range(spec["count"])]
    with ExitStack() as stack:
        streams = {}
        for _ in range(spec["clients"]):
            s = stack.enter_context(socket.create_connection((host, int(port)), timeout=3))
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            stream = stack.enter_context(s.makefile("rb"))
            s.sendall(b"PING\r\n")
            if stream.readline(32) != b"+PONG\r\n":
                raise ValueError("redis readiness")
            streams[s] = stream

        samples = []
        if len(streams) == 1:
            depth = spec["depth"]
            batches = [b"".join(payloads[i:i+depth]) for i in range(0, len(payloads), depth)]
            start = clock()
            for batch in batches:
                sent = clock()
                s.sendall(batch)
                for _ in range(depth):
                    if stream.readline(32) != b"+OK\r\n":
                        raise ValueError("redis SET")
                    samples.append(clock()-sent)
        else:
            # One command on each established connection, no reply read until all sends.
            sent = {}
            start = clock()
            for s, data in zip(streams, payloads, strict=True):
                sent[s] = clock()
                s.sendall(data)
            for _ in range(len(streams)):
                ready, _, _ = select.select(list(sent), [], [], 3)
                if not ready:
                    raise TimeoutError("redis clients")
                for s in ready:
                    if streams[s].readline(32) != b"+OK\r\n":
                        raise ValueError("redis client SET")
                    samples.append(clock()-sent.pop(s))
                if not sent:
                    break
        return dict(samples=samples, elapsed_ns=clock()-start)


def pg(db, spec):
    with tempfile.TemporaryDirectory() as tmp:
        args = db.command("pgbench") + ["--random-seed", str(RULES["seed"]), "-c", "1",
                "-t", str(spec["count"]), "-l", "--log-prefix", tmp + "/txn"]
        start = clock()
        output = invoke(args)
        elapsed = clock()-start
        tps = re.search(r"^tps = ([0-9.]+)", output, re.M)
        count = spec["count"]
        if not tps or f"number of transactions actually processed: {count}/{count}" not in output:
            raise ValueError("pgbench transactions")
        log, = Path(tmp).glob("txn.*")
        samples = [int(line.split()[2])*1000 for line in log.read_text().splitlines()]
        return dict(samples=samples, elapsed_ns=elapsed, tps=float(tps[1]))


def install_probe(rig):
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "write-test"
        subprocess.run(["gcc", "-O2", "-static", "-s", "-Wall", "-Wextra", "-Werror",
                        HERE / "bench_guest.c", "-o", binary], check=True, timeout=30)
        data = binary.read_bytes()
    digest = sha256(data).hexdigest()
    cmd = shlex.join(["vx", "machine", "exec", rig.machine, "--input", "--", "sh", "-ec",
                      "umask 077; cat > /bench-fsync; chmod 700 /bench-fsync; sha256sum /bench-fsync"])
    result = subprocess.run(["bash", rig.script, "ssh", rig.number, cmd], input=data,
                            capture_output=True, timeout=30)
    if result.returncode or result.stdout.split()[:1] != [digest.encode()]:
        raise ValueError("guest program transfer")
    return digest


def fsync(rig, spec, digest):
    output = rig.vx("machine", "exec", rig.machine, "--", "sh", "-ec",
                    f"echo '{digest}  /bench-fsync' | sha256sum -c - >/dev/null; "
                    f"exec /bench-fsync {spec['count']}", timeout=30)
    elapsed, *samples = map(int, output.splitlines())
    return dict(samples=samples, elapsed_ns=elapsed)


def check_sample(r):
    if (len(r["samples"]) != spec(r)["count"] or r.get("scan", "checked") != "checked"
            or any(type(n) is not int or n <= 0 for n in r["samples"])
            or r["elapsed_ns"] < max(r["samples"])
            or not math.isfinite(rate(r)) or rate(r) <= 0):
        raise ValueError("measurement")


def table(rows, replica=False):
    if not validate(rows, replica):
        raise ValueError("missing, duplicated or out-of-order arm")
    report = {}
    for row in RULES["rows"]:
        arms = {arm: summarize([r for r in rows if r["row"] == row and r["arm"] == arm])
                for arm in RULES["control"]}
        a, b = arms.values()
        complete = all(s["repeats"] == RULES["repeats"] and s["counts"]["PASS"] == s["attempts"]
                       for s in arms.values())
        diff = (b["median_ns"]/a["median_ns"]-1)*100 if complete else None
        report[row] = dict(arms=arms, median_change_pct=round(diff, 3) if complete else None,
                           within_target=complete and abs(diff) <= RULES["control_tolerance_percent"])
    return report


def render(root, verify=False):
    rows, ok = read(root / "raw.jsonl")
    if not ok:
        raise ValueError("missing measurements")
    meta = json.loads((root / "meta.json").read_bytes())
    if meta["rules_sha256"] != sha256(RULE_FILE.read_bytes()).hexdigest():
        raise ValueError("measurement rules changed")
    replica = "replica_sha256" in meta
    if replica and meta["replica_sha256"] != sha256(REPLICA_FILE.read_bytes()).hexdigest():
        raise ValueError("replication rules changed")
    fields = (*FIELDS, "batch") if replica else FIELDS
    summary = table(rows, replica)
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow([*fields, "verdict", "samples", "mean_ns", "median_ns", "p99_ns", "worst_ns", "ops_s"])
    for r in rows:
        good = r["verdict"] == "PASS"
        if good:
            check_sample(r)
        writer.writerow([*(r[k] for k in fields), r["verdict"],
                         *stats(r["samples"] if good else []).values(), round(rate(r), 3) if good else None])
    files = {"bench.csv": stream.getvalue(), "summary.json": json.dumps(summary, indent=2)+"\n",
             "pause.csv": "arm,crash,pause_ms,rearm_ms\n" + "".join(
                 f"{arm},not_attempted,,\n" for arm in RULES["control"])}
    for name, text in files.items():
        if verify:
            if (root / name).read_bytes() != text.encode():
                raise ValueError("stale " + name)
        else:
            (root / name).write_bytes(text.encode())
    print({name: s["median_change_pct"] for name, s in summary.items()})
    return all(r["verdict"] == "PASS" for r in rows)


def measure(root, rig, bound, db, digest, replica):
    start_boot = boot(rig)
    meta = provenance(rig)
    if replica:
        caller = os.sched_getaffinity(0)
        server = os.sched_getaffinity(bound[1]["qemu_pid"])
        cores = {Path(f"/sys/devices/system/cpu/cpu{i}/topology/thread_siblings_list").read_text()
                 for i in caller | server}
        if len(caller) != 1 or len(server) != 4 or len(cores) != 5:
            raise ValueError("pin caller and QEMU to separate physical cores")
        meta["replica_sha256"] = sha256(REPLICA_FILE.read_bytes()).hexdigest()
    if meta["release_sha256"] != "3ad2b516eaa32556e7787b1bed29a3c2bec85940b0f56f31a5312abf27cd2f87":
        raise ValueError("plain control requires the stock release")
    save(root / "meta.json", dict(**meta, version=rig.version, rig="qemu", images=IMAGES,
         probe_sha256=digest, rules_sha256=sha256(RULE_FILE.read_bytes()).hexdigest(),
         caller_cpus=sorted(os.sched_getaffinity(0)), server_cpus=sorted(os.sched_getaffinity(bound[1]["qemu_pid"])),
         pgbench=invoke(["pgbench", "--version"])), "x")
    subprocess.run(["pgbench", *db.command("pgbench")[1:-1], "-i", "-s", "1"],
                   capture_output=True, check=True, timeout=90)
    for trial in plan(replica):
        work = spec(trial)
        sample = dict(trial, start_ns=clock())
        offset = int(rig.call("console", "--size", timeout=5))
        try:
            if trial["row"] == "pgbench":
                sample.update(pg(db, work))
            elif trial["row"] == "fsync":
                sample.update(fsync(rig, work, digest))
            else:
                sample.update(redis(db, work))
            check_sample(sample)
            sample["verdict"] = "PASS"
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            sample.update(verdict="FAIL", error=type(exc).__name__)
        finally:
            folder = root / f"scan-{trial['repeat']}-{trial['row']}-{trial['arm']}-{trial.get('batch', 0)}"
            scan = rig.scan(folder, offset)
            sample["scan"] = scan
            sample.setdefault("verdict", "INCOMPLETE")
            if scan != "checked":
                sample["verdict"] = "INVALID" if scan == "INVALID" else "INCOMPLETE"
            save(root / "raw.jsonl", sample)
        if sample["verdict"] != "PASS":
            print(trial, sample["verdict"], sample.get("error"), flush=True)
    if target(rig) != bound or start_boot != boot(rig):
        raise ValueError("server changed")
    return render(root)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", required=True)
    p.add_argument("--rig", choices=["qemu", "metal"], default="qemu")
    p.add_argument("--server", type=int, default=os.getenv("AYW_SERVER_NUMBER"))
    p.add_argument("--replica", action="store_true")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    if not re.fullmatch("[a-z][a-z0-9-]{0,26}", args.run):
        p.error("run id")
    root = Path("results") / args.run
    if args.check:
        return 0 if render(root, True) else 1
    if args.rig != "qemu" or not args.server:
        p.error("the stock control requires an isolated QEMU server")
    root.mkdir(parents=True)
    rig = Rig(args.server, os.getenv("AYW_SERVER"))
    with locked_server(rig) as bound, session(args.run) as owner:
        with startup():
            rig.create(owner)
            db = Databases(rig, owner)
            digest = install_probe(rig)
        return 0 if measure(root, rig, bound, db, digest, args.replica) else 1


if __name__ == "__main__":
    raise SystemExit(main())
