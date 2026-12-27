#!/usr/bin/env bash
# Does an ordinary machine of this server lose traps of a hardware breakpoint? It runs on the server itself, as root, with
# virtax started. It orders no crash and changes no setting: it makes one machine with a network, a disk copy and two
# processors, and takes these three away again. Needs vx and jq, and a disk with python in it.
#
#   traps.sh <disk> <folder> [<turns>]   the raw output into the new folder. 650 turns of each kind on each processor are
#                                        1,300 of each kind together (650).
#
# Whether it is more often than elsewhere takes at least five runs of each: `traps.py sum <ours>... -- <others>...`, each time
# with the traps.txt of the folder. Play them in turn, or what the computer does at the time is taken for a difference.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/traps.sh" >&2; exit 2; }
[ $# -ge 2 ] && [ $# -le 3 ] && [ ! -e "$2" ] || usage
from=$1 turns=${3:-650}
mkdir "$2"
out=$(cd "$2" && pwd)
machine='' disk='' net=''

away() {
  # ignored, all three: what was not made cannot be taken away, and the names of the others are said
  [ -z "$machine" ] || { vx machine stop "$machine" --wait && vx machine remove "$machine"; } > /dev/null 2>&1 || echo "left: machine $machine" >&2
  [ -z "$disk" ] || vx disk remove "$disk" > /dev/null 2>&1 || echo "left: disk $disk" >&2
  [ -z "$net" ] || vx network remove "$net" > /dev/null 2>&1 || echo "left: network $net" >&2
}
trap away EXIT

{
  uname -r
  sed -n 's/^model name.*: //p' /proc/cpuinfo | head -1
  echo "a hypervisor below this server: $(grep -c -m 1 '^flags.* hypervisor' /proc/cpuinfo || true)" # ignored: none is 0
  grep -H . /sys/module/kvm_*/parameters/* 2> /dev/null || true # ignored: one of the two is not there
  echo "virtax_host $(cat /sys/module/virtax_host/srcversion 2> /dev/null || echo none)"
  sha256sum "$(command -v virtax-worker)" "$(command -v virtax-vmm)"
} > "$out/where.txt"

net=$(vx network create --name traps --json | jq -r .id)
disk=$(vx disk copy "$from" --json | jq -r .id)
vx disk wait "$disk" > /dev/null
machine=$(vx machine create "$disk" --name traps --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
  -- python -I -c 'import time; time.sleep(1e9)' | jq -r .id)
# Whether a crash would find it kept: then our part of the module works while the turns are counted.
vx machine get "$machine" | tee "$out/machine.txt" >&2
vx machine exec "$machine" -- python -I -c "$(cat "$here/traps.py")" count "$turns" > "$out/traps.txt"
tail -n 4 "$out/traps.txt"
