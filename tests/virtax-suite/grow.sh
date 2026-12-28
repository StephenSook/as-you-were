#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# The drive of server <n>, which runs, gets 80 GiB in place of 40, and its file system all of it. virtax's storage server keeps 20 GiB of the
# drive free, and on these servers virtax's pool lies on the same one. With 40 the writes of virtax's worker tests had to wait for ever.
#
#   grow.sh <n>
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
usage() { sed -n '3,/^set -/s/^# \{0,1\}//p' "$here/grow.sh" >&2; exit 2; }
[[ $# = 1 && $1 =~ ^[0-9]+$ ]] || usage
console=$(bash "$here/../qemu/server.sh" show "$1" | sed -n 's/^console=//p')
python3 -I - "$(dirname "$console")/qmp" << 'PY'
import json
import socket
import sys

s = socket.socket(socket.AF_UNIX)
s.settimeout(10)
s.connect(sys.argv[1])
f = s.makefile("rw")
f.readline()
for ask in ({"execute": "qmp_capabilities"}, {"execute": "block_resize", "arguments": {"device": "virtio0", "size": 80 << 30}}):
    f.write(json.dumps(ask) + "\n")
    f.flush()
    while "return" not in (said := json.loads(f.readline())):
        if "error" in said:
            sys.exit(f"qemu: {said['error']}")
PY
bash "$here/../qemu/server.sh" ssh "$1" 'growpart /dev/vda 1 && resize2fs /dev/vda1 && df -m /' < /dev/null
