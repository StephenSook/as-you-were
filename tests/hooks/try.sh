#!/usr/bin/env bash
# The two hooks that are built (docs/HOOKS.md, 6 and 2), tried on a real virtax 0.1.19 on one server.
#
#   try.sh <n> <folder> <file>     on server n of tests/qemu/server.sh, whose disk starts anew. The folder holds two programs,
#                                  each built from virtax 0.1.19 and one patch of docs/hooks: virtax-worker with the one of
#                                  hook 6, virtax-vmm with the one of hook 2. What was seen goes into the file.
#
# Exit code: 0 all is as it has to be, 1 it is not.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 3 ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
server() { bash "$here/../qemu/server.sh" "$@"; }
n=$1 programs=$2 out=$3
trap 'server down "$n"' EXIT
server up "$n" --fresh --virtax "$programs"
tar -C "$here" -c processors.c inside.sh | server ssh "$n" 'mkdir -p /root/hooks && tar -C /root/hooks -x'
code=0
server ssh "$n" 'cd /root/hooks && bash inside.sh' < /dev/null > "$out" 2>&1 || code=$?
grep -E 'WRONG|over,' "$out" || true # ignored: the file holds all of it
exit "$code"
