"""Measure plain virtax through an installed cluster. The storage box stays up."""
import argparse
import json
import time
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import secrets
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from virtax import Rig, session, startup
from witness import inspect, progress, save
from cluster_reset import reset, wait_for

CLUSTER = HERE.parent / "qemu/cluster.sh"


class Machine(Rig):
    def __init__(self, worker):
        super().__init__(63)  # vx and its state live on the pool helper.
        self.worker = worker
        self.stopping = None

    def make(self, owner, kind, *args, command=()):
        if kind == "machine":
            args = (*args, "--on", self.worker)
        return super().make(owner, kind, *args, command=command)

    def stop_owned(self, owner):
        # After reset, a region on one machine's record can still be in use by another.
        # Ask all of them to stop before waiting for any one to release its regions.
        entry, = (e for e in owner.entries if e["name"] == "machine")
        row = owner._match(entry)
        if owner.provider is not self or row["id"] != self.machine:
            raise ValueError("stop ownership")
        self.vx("machine", "stop", self.machine, "--force", timeout=10)
        self.stopping = self.machine

    def remove(self, kind, row, end):
        # A stop can finish while its event stream still waits. Read the phase by ID.
        if kind == "machine" and row["phase"] != "stopped":
            if self.stopping != row["id"]:
                self.vx("machine", "stop", row["id"], "--force")
            for _ in range(60):
                current = json.loads(self.vx("machine", "get", row["id"], "--json"))
                if current["id"] == row["id"] and current["phase"] == "stopped":
                    row = current
                    break
                if time.monotonic() >= end:
                    raise TimeoutError("stop")
                time.sleep(.25)
            else:
                raise TimeoutError("stop")
        super().remove(kind, row, end)

    def placement(self, worker):
        state = self.state()
        if state["on"] != worker:
            raise RuntimeError(f"expected {worker}, saw {state['on']}")
        row = json.loads(self.vx("machine", "get", self.machine, "--json"))
        disks = [d["disk"] for d in row["shape"]["devices"] if d["kind"] == "block"]
        if (len(disks) != 1 or not disks[0] or row["id"] != self.machine
                or row.get("on") != worker or row["phase"] != "running"):
            raise ValueError("boot disk or placement")
        return dict(state, disk=disks[0])


def prepare():
    """Leave one never-booted disk for offline copies on the private bridge."""
    rig = Rig(63)
    rig.call("ssh", f"""set -euo pipefail
umask 077
if [ ! -s python.disk ]; then
  id=$(vx disk from-image {rig.image} --name python --json | jq -er .id)
  timeout 200 vx disk wait "$id" >/dev/null
  echo "$id" > python.disk
fi
vx disk get "$(cat python.disk)" --json | jq -e --arg source '{rig.image}' '
    .says.image == $source and .ready == true' >/dev/null
""", timeout=220)
    print("PASS prepared Python boot disk")


def move(root, stack):
    rig = Machine("worker-2")
    owner = stack.enter_context(session(root.name))
    with startup():
        rig.create(owner)
    before = rig.placement("worker-2")
    w = rig.witness(root / "move", "caller")
    stack.callback(w.close)
    w.mark("boundary", {"case": "move"})
    for worker in ("worker-3", "worker-2"):
        # A move can land while the CLI's event stream is still waiting.
        rig.vx("machine", "move", rig.machine, "--to", worker)
        end = time.monotonic() + 60
        for _ in range(120):
            row = json.loads(rig.vx("machine", "get", rig.machine, "--json", timeout=5))
            if (row.get("on") == worker and row["phase"] == "running"
                    and not row.get("arriving") and not row.get("moving")):
                break
            if time.monotonic() >= end:
                raise TimeoutError(f"move to {worker}")
            time.sleep(.5)
        else:
            raise TimeoutError("move")
        state = rig.placement(worker)
        if (state["made"], state["disk"]) != (before["made"], before["disk"]):
            raise RuntimeError("machine was replaced")
        w.exchange("work")
        w.mark("arrived", state)
        print(f"{worker} count={w.count}", flush=True)
    verdict = w.check()
    save(root / "move/meta.json", dict(before=before, after=state, virtax=rig.version), "x")
    if verdict["verdict"] != "PASS" or verdict["reason"] != "continuous":
        raise RuntimeError(verdict["reason"])
    print("PASS move out and back on both original streams", verdict["last_count"])


def disconnected(sock):
    # A silent peer is inconclusive. Require EOF or a TCP error on each old socket.
    with sock:
        sock.settimeout(4)
        try:
            sock.sendall(b"\n")
            return "eof" if not sock.recv(1) else "data"
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError) as exc:
            return type(exc).__name__
        except OSError:
            return "unknown"


def plain(root, stack):
    rigs = [Machine(f"worker-{2 + i % 2}") for i in range(8)]
    owners = [stack.enter_context(session(f"{root.name}-{i}")) for i in range(8)]

    def create(i):
        rig = rigs[i]
        rig.create(owners[i])
        state = rig.placement(rig.worker)
        print("ready", i, state["on"], flush=True)
        return state

    with startup(), ThreadPoolExecutor(max_workers=4) as pool:
        before = list(pool.map(create, range(8)))
    if len({row["id"] for row in before}) != 8:
        raise ValueError("duplicate machine")
    streams = []
    for i, rig in enumerate(rigs):
        w = rig.witness(root / str(i), "caller")
        stack.callback(w.close)
        streams.append(w)
    for rig, w in zip(rigs, streams, strict=True):
        if rig.console(w.probes[0]["console"]) is not True:
            raise RuntimeError("missing pre-crash console")
        w.exchange("work")
        w.mark("boundary", {"case": "panic"})

    def answers(deadline):
        def reply(i):
            rig = rigs[i]

            def probe():
                try:
                    return inspect(rig.target, timeout=2)
                except OSError:
                    return None

            at, data = wait_for(probe, deadline)
            save(root / str(i) / "reply.json", data, "x")
            return at

        with ThreadPoolExecutor(max_workers=8) as pool:
            times = list(pool.map(reply, range(8)))
        return dict(replies_ns=times, first_ns=min(times), last_ns=max(times))

    timing = reset(root, answers)

    def compare(i):
        rig, w = rigs[i], streams[i]
        fresh = json.loads((w.path / "reply.json").read_text())
        with w.original.dup() as incoming, w.peer.dup() as outgoing:
            verdict = w.check(diagnostic=fresh, recovery=True)
            old = [disconnected(incoming), disconnected(outgoing)]
        after = rig.placement(rig.worker)
        progress(fresh["devices"], fresh["challenge"], cpus=2)
        printed = rig.console(fresh["devices"]["console"]) is True
        same = before[i] == after
        disk = fresh["disk"] == w.before["disk"]
        changed = {k: fresh[k] != w.before[k] for k in ("boot", "shell_hash", "ram_hash")}
        # A new session proves the restarted machine runs. It cannot rescue the original.
        live = rig.witness(w.path / "fresh", "guest" if i % 2 else "caller")
        try:
            live.mark("boundary", {"case": "live"})
            result = live.check()
        finally:
            live.close()
        record = dict(i=i, before=before[i], after=after, virtax=rig.version, changed=changed,
                      marker="PASS" if disk else "FAIL", old_sockets=old,
                      printed=printed, reply_ns=timing["replies_ns"][i],
                      original=verdict, fresh=result["verdict"])
        save(w.path / "meta.json", record, "x")
        # A persistent disk ID does not imply that its most recent write survived.
        expected = (same and printed and all(changed.values())
                    and verdict == {"verdict": "FAIL", "reason": "guest_restarted"}
                    and all(status not in ("data", "unknown") for status in old)
                    and all(result.get(k) == fresh[k] for k in ("boot", "disk", "shell_hash", "ram_hash"))
                    and result["verdict"] == "PASS")
        record["expected"] = expected
        print("control", i, verdict["reason"], old, "marker", record["marker"], "complete", expected, flush=True)
        return record

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(compare, range(8)))
    for record in results:
        save(root / "rounds.jsonl", record)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(Machine.stop_owned, rigs, owners))
    if not all(row["expected"] for row in results):
        raise RuntimeError("plain control missing evidence or unexpected result")
    print("control: eight named continuity failures, disk marker failures",
          sum(row["marker"] == "FAIL" for row in results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=["prepare", "move", "reset", "plain"])
    args = parser.parse_args()
    os.environ.setdefault("AYW_NET", "160")
    os.umask(0o077)
    prepare()
    if args.case == "prepare":
        return
    root = Path(".lab") / "results" / ("cluster-" + args.case + "-" + secrets.token_hex(5))
    root.mkdir(parents=True)
    print(root, flush=True)
    subprocess.run([CLUSTER, "check"], check=True)
    if args.case == "reset":
        reset(root)
        return
    with ExitStack() as stack:
        if args.case == "plain":
            plain(root, stack)
        else:
            move(root, stack)


if __name__ == "__main__":
    main()
