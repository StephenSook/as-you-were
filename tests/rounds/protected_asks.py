# SPDX-License-Identifier: Apache-2.0
# What protected.py runs inside of the servers. It is sent there each time and not left there.
#   part asks <worker> <address of a control node>...   at the desk: what vx says of the worker, by each of the control nodes, and
#                                                       how long that took. Each is asked by a thread of its own: one that is down
#                                                       holds up no question to the others
#   part status    in the server that crashes: what `raise status` says there, every two seconds
#   once           the same a single time
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time


def read(done):
    """The answer of vx, or as `error` all that can be told of it. One that vx calls good and that does not read keeps its text."""
    if done.returncode:
        return dict(error=(done.stderr or done.stdout).strip()[-200:] or f"exit code {done.returncode} without a word")
    try:
        said = json.loads(done.stdout)
        said.get("protection")
        return said
    except (ValueError, AttributeError):
        return dict(error=f"unread: {done.stdout.strip()[:500]!r}")


def asks(worker, *controls):
    one_line = threading.Lock()

    def ask(number, control):
        while True:
            begun = time.monotonic()
            try:
                done = subprocess.run(["vx", "node", "get", worker, "--json"], capture_output=True, text=True, timeout=10,
                                      env=dict(os.environ, VIRTAX_API=control))
                said = read(done)
            except subprocess.TimeoutExpired as error:
                said = dict(error=type(error).__name__)
            with one_line:
                print(json.dumps(dict(control=number, of=len(controls), took=time.monotonic() - begun, error=said.get("error"),
                                      protection=said.get("protection"))), flush=True)
            time.sleep(0.3)

    asking = [threading.Thread(target=ask, args=one, daemon=True) for one in enumerate(controls)]
    for one in asking:
        one.start()
    for one in asking:
        one.join()


def once():
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    program = next((at for at in ("/usr/lib/raise/raise", "/root/raise/programs/raise") if os.access(at, os.X_OK)), None)
    if program is None:
        return dict(boot=boot, code=None, said=["there is no raise here"])
    done = subprocess.run([program, "status"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
    return dict(boot=boot, code=done.returncode, said=done.stdout.splitlines())


def status():
    while True:
        print(json.dumps(once()), flush=True)
        time.sleep(2)


if sys.argv[1] == "once":
    print(json.dumps(once()))
else:
    dict(asks=asks, status=status)[sys.argv[2]](*sys.argv[3:])
