"""Measure plain virtax through an installed cluster. The storage box stays up."""
import argparse
import json
import time
from contextlib import ExitStack
import os
from pathlib import Path
import secrets
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from virtax import Rig, session, startup
from witness import save
from cluster_reset import reset

CLUSTER = HERE.parent / "qemu/cluster.sh"


class Machine(Rig):
    def __init__(self, worker):
        super().__init__(63)  # vx and its state live on the pool helper.
        self.worker = worker

    def make(self, owner, kind, *args, command=()):
        if kind == "machine":
            args = (*args, "--on", self.worker)
        return super().make(owner, kind, *args, command=command)

    def placement(self, worker):
        state = self.state()
        if state["on"] != worker:
            raise RuntimeError(f"expected {worker}, saw {state['on']}")
        return state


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
        if state["made"] != before["made"]:
            raise RuntimeError("machine was replaced")
        w.exchange("work")
        w.mark("arrived", state)
        print(f"{worker} count={w.count}", flush=True)
    verdict = w.check()
    save(root / "move/meta.json", dict(before=before, after=state, virtax=rig.version), "x")
    if verdict["verdict"] != "PASS" or verdict["reason"] != "continuous":
        raise RuntimeError(verdict["reason"])
    print("PASS move out and back on both original streams", verdict["last_count"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=["prepare", "move", "reset"])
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
        move(root, stack)


if __name__ == "__main__":
    main()
