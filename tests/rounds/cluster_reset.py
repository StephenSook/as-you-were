"""Time a planted cluster reset and require the same storage helper and new server boots."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import time

from faults import boot, crash_lines
from virtax import Rig
from witness import clock, save

CLUSTER = Path(__file__).resolve().parents[1] / "qemu/cluster.sh"


def wait_for(probe, deadline):
    for _ in range(360):
        if time.monotonic() >= deadline:
            break
        try:
            result = probe()
            if result:
                return clock(), result
        except (RuntimeError, subprocess.TimeoutExpired):
            pass
        time.sleep(.4)
    raise TimeoutError(probe.__name__)


def rebooted(row, deadline):
    rig = Rig(59 + row["server"])

    def login():
        current = boot(rig)
        return current if current != row["boot_before"] else None

    ssh, after = wait_for(login, deadline)
    row.update(ssh_ns=ssh, boot_after=after)
    if row["server"] != 1:
        def unit():
            return rig.call("ssh", "systemctl is-active virtax-worker", timeout=6).strip() == "active"

        row["worker_ns"] = wait_for(unit, deadline)[0]
    log = rig.call("console", "--from", row["console_from"])
    if crash_lines(log) != [row["panic"]]:
        raise ValueError("wrong panic")
    return row


def leadership(deadline):
    rig = Rig(63)

    def listed():
        nodes = json.loads(rig.vx("node", "list", "--json", timeout=2))
        if nodes.get("leader") in ("ctl-1", "ctl-2", "ctl-3"):
            return nodes

    lead, nodes = wait_for(listed, deadline)

    def both():
        current = listed()
        return current and {m["name"] for m in current["members"]
                            if m["kind"] == "worker" and m["health"] == "alive"
                            and m["membership"] == "serving"} == {"worker-2", "worker-3"}

    return dict(leader_ns=lead, leader=nodes["leader"], listed_ns=wait_for(both, deadline)[0])


def measured(root, guests):
    helper = boot(Rig(63))
    load = os.getloadavg()
    result = subprocess.run([CLUSTER, "crash", "1", "2", "3"], text=True,
                            stdout=subprocess.PIPE, timeout=90)
    (root / "panic.jsonl").write_text(result.stdout)
    result.check_returncode()
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    window = rows.pop()
    start = min(r["reset_ns"] for r in rows)
    deadline = time.monotonic() + 120
    # The old kernel can still answer briefly after printing the panic line.
    safe = max(r["panic_seen_ns"] for r in rows) + 2_000_000_000
    time.sleep(max(0, safe - clock()) / 1e9)
    with ThreadPoolExecutor(max_workers=5) as pool:
        answers = pool.submit(guests, deadline) if guests else None
        election = pool.submit(leadership, deadline)
        jobs = [pool.submit(rebooted, row, deadline) for row in rows]
        servers = [job.result() for job in jobs]
        timing = dict(start_ns=start, servers=servers, load_before=load, **window, **election.result())
        timing["workers_ns"] = max(timing["listed_ns"], *(r.get("worker_ns", 0) for r in servers))

        def healthy():
            return subprocess.run([CLUSTER, "check"], timeout=30).returncode == 0

        timing["check_ns"] = wait_for(healthy, deadline)[0]
        if answers:
            timing.update(answers.result())
    if boot(Rig(63)) != helper:
        raise ValueError("storage helper rebooted")
    timing["load_after"] = os.getloadavg()
    save(root / "timing.json", timing, "x")
    print("timing", json.dumps(timing), flush=True)
    return timing


def reset(root, guests=None):
    try:
        return measured(root, guests)
    finally:
        checks = [subprocess.run([CLUSTER.with_name("server.sh"), "faults", str(n)],
                                 stdout=subprocess.DEVNULL).returncode for n in range(60, 64)]
        if any(checks):
            status = "INVALID" if 3 in checks else "INCOMPLETE"
            save(root / "faults.json", dict(status=status, checks=checks), "x")
            raise RuntimeError(status + " server fault check")
