#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Does a strict machine go on with another server when its own does not come back? Three virtual servers: a machine runs
# on the first one, and is saved into the memory of the other two. Then the first one is gone, and the second one asks
# for the vote and goes on with the machine. The caller on this computer keeps its address and its connection.
#
#   run.sh <parts> <source> <neighbour> <third> [<kind>...]     three unused numbers of tests/qemu/server.sh
#
#   take-over   the source stands still, comes back after the takeover, and is refused
#   off         the source's power is cut, and it does not come back
#   alone       the control: the neighbour does not get a second voice, and must not start the machine
#   changed     the control: one bit of the memory changes after the vote, and the machine must not start
#   early       the control of the check on every answer: one leaves without an agreed save, and must be found
#
# <parts> holds virtax-vmm (a monitor with a gate), virtax_host.ko (made for the servers' kernel), door-live (this
# folder, cargo build --release) and, as virtax publishes them, virtax-worker (for its storage server) and bzImage.
# No worker of virtax runs here: door-live starts the monitors by hand, the one on the neighbour only with the vote.
# Exit code: 0 all as it has to be, 1 it is not, 3 a server had faults of the rig, so the run says nothing.
set -euo pipefail
umask 077
: "${AYW_CACHE:?}" "${AYW_STATE:?}" "${AYW_NET:?}"
[ $# -ge 4 ] || { sed -n '3,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
parts=$1 servers=("$2" "$3" "$4") kinds=("${@:5}")
[ "${#kinds[@]}" -gt 0 ] || kinds=(early alone changed take-over off)
cd "$(dirname "${BASH_SOURCE[0]}")/../../.."
ulimit -n "$(ulimit -Hn)"
rig() { bash tests/qemu/server.sh "$@"; }
work=$(mktemp -d)
active=()
# shellcheck disable=SC2329 # the trap calls it
finish() {
  local code=$? n
  for n in "${active[@]}"; do
    rig down "$n" --hard > /dev/null 2>&1 || code=1
    rig faults "$n" || code=3
  done
  rm -r -- "$work"
  exit "$code"
}
trap finish EXIT

mkdir -p "$work/door/root/init" "$work/door/root/"{services,proc,sys}
for part in virtax-vmm virtax-worker virtax_host.ko door-live bzImage; do cp "$parts/$part" "$work/door/"; done
cp door2/tests/live/live.py "$work/door/"
"${CC:-cc}" -O2 -Wall -Wextra -Werror -static -o "$work/door/root/init/root" door2/tests/live/src/guest.c
chmod -R u=rwX,go=rX "$work/door"
chmod 755 "$work/door/"{virtax-vmm,virtax-worker,door-live,root/init/root}
(cd "$work/door" && sha256sum virtax-vmm virtax-worker virtax_host.ko door-live bzImage root/init/root)

up() { # up <n> <MiB>
  active+=("$1")
  rig up "$1" --fresh --virtax none --mem "$2" --cpus 2
  tar -C "$work" -c door | rig ssh "$1" 'tar -x -C /opt'
  rig ssh "$1" 'uname -r; modprobe -a kvm_amd tun vhost_net && insmod /opt/door/virtax_host.ko &&
    truncate -s 40G /root/pool.img && mkfs.ext4 -q /root/pool.img && losetup /dev/loop0 /root/pool.img'
}
clean() { # clean <n>: the server as it was before a trial
  # shellcheck disable=SC2016 # the server expands it
  rig ssh "$1" 'systemctl stop door-live 2> /dev/null; pkill -x virtax-vmm; pkill -x virtax-worker
    for _ in $(seq 50); do pgrep -x "virtax-vmm|virtax-worker|door-live" > /dev/null || break; sleep 0.1; done
    ! mountpoint -q /run/door-live/disk || umount /run/door-live/disk || exit 1
    ip link delete cpu0 2> /dev/null; rm -rf /run/door-live /run/door2-pool /var/lib/door-live /root/live.txt
    rmmod virtax_host && insmod /opt/door/virtax_host.ko && mkfs.ext4 -q -F /dev/loop0'
}
up "${servers[0]}" 1536
up "${servers[1]}" 2560
up "${servers[2]}" 1024

code=0
for kind in "${kinds[@]}"; do
  echo "== $kind, $(date -u +%FT%TZ), load $(cut -d' ' -f1-3 /proc/loadavg)"
  if ! timeout 900 python3 -I door2/tests/live/live.py "$kind" "${servers[@]}"; then
    code=1
    echo "FAILED $kind"
    rig ssh "${servers[0]}" 'grep -v " INFO " /root/live.txt | tail -20' || true # ignored: with its power cut it says nothing
  fi
  [ "$kind" != off ] || break # the source is off now, so it is the last one
  clean "${servers[0]}"
  clean "${servers[1]}"
done
exit "$code"
