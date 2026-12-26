# SPDX-License-Identifier: Apache-2.0
"""Runs on a server: what its kept region has for the memory of machines, and how much memory each machine there has. The
first is keep_status of our kernel module (virtax/worker/kernel/zig/Keep.zig), which virtax's own does not know. With the word
"alone" it leaves out the machines: a worker of a cluster has no key to ask virtax for them."""
import fcntl
import json
import struct
import subprocess
import sys

STATUS = struct.Struct("<5Q2I")
try:
    with open("/dev/virtax-control", "rb", buffering=0) as control:
        said = fcntl.ioctl(control, 3 << 30 | STATUS.size << 16 | ord("x") << 8 | 17, bytes(STATUS.size))
    size, free, _, _, pages, keeps, _ = STATUS.unpack(said)
    found = dict(keeps=bool(keeps), size=size, pages=pages, free=free)
    if sys.argv[1:] != ["alone"]:
        listed = subprocess.run(["vx", "machine", "list", "--json"], stdout=subprocess.PIPE, check=True, timeout=30).stdout
        found["machines"] = [machine["shape"]["memory"] for machine in json.loads(listed)["machines"]]
    print(json.dumps(found))
except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
    print(json.dumps(dict(keeps=False, error=f"{type(error).__name__}: {error}")))
