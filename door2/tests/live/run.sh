#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Only in a private QEMU rig. Three unused server numbers, a monitor build
# folder, its two clients and the path of the neighbour executable.
set -euo pipefail
umask 077
: "${AYW_CACHE:?}" "${AYW_STATE:?}" "${AYW_NET:?}"
src=${1:?} dst=${2:?} peer=${3:?} build=${4:?} clients=${5:?} neighbour=${6:?}
[ "$src" != "$dst" ] && [ "$src" != "$peer" ] && [ "$dst" != "$peer" ] || exit 2
ulimit -n "$(ulimit -Hn)"
rig() { bash tests/qemu/server.sh "$@"; }
work=$(mktemp -d)
active=()
finish() {
    local rc=0 n
    for n in "${active[@]}"; do
        rig down "$n" --hard || rc=1
        rig faults "$n" || rc=$?
        rig show "$n" || rc=1
    done
    if [ "$rc" != 0 ]; then echo "INVALID or incomplete: server faults or cleanup" >&2; exit "$rc"; fi
}
trap finish EXIT
for n in "$src" "$dst" "$peer"; do
    info=$(rig show "$n")
    grep -qx 'pid=' <<< "$info"
    grep -qx 'disk_from=none' <<< "$info"
    mkdir -p "$work/$n/opt/check"
done
mkdir -p "$work/$src/etc/systemd/system/virtax-worker.service.d"
printf '[Service]\nEnvironment=VIRTAX_STRICT_OWNER=2\n' > "$work/$src/etc/systemd/system/virtax-worker.service.d/10-strict.conf"
install -m 700 "$clients/door-gate" "$clients/save-cost" "$work/$src/opt/check/"
install -m 700 "$neighbour" "$work/$dst/opt/check/"
install -m 600 door2/tests/live/live.py "$work/$peer/opt/check/"
check() {
    local expected got
    expected=$(sha256sum < "$2")
    got=$(rig ssh "$1" "sha256sum < '$3'")
    [ "$expected" = "$got" ] || exit 1
    echo "$1 $3 $got"
}
up() {
    active+=("$1")
    rig up "$1" --files "$work/$1" --mem "$2" --cpus 2 --virtax "$3"
}
up "$src" 6144 "$build"
check "$src" "$build/virtax-vmm" /usr/local/bin/virtax-vmm
check "$src" "$clients/door-gate" /opt/check/door-gate
check "$src" "$clients/save-cost" /opt/check/save-cost
addr=$(rig show "$src" | sed -n 's/^address=//p')
# shellcheck disable=SC2016
made=$(rig ssh "$src" 'set -eu -o pipefail
    program=$(cat)
    net=$(vx network create --name cuts --json | jq -er .id)
    id=$(timeout 120 vx machine create "$(cat /root/python.disk)" --name cuts --label recovery=strict --cpus 1 --memory 256M --net "eth0=$net" --wait --json -- python -I -c "$program" | jq -er .id)
    port=$(vx port allocate ports udp --to "$id:eth0:8081" --json | jq -er .port)
    monitor=$(/opt/check/save-cost busy /run/virtax/vmm/*.sock)
    echo "$id $port $monitor"' <<'PY'
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(("", 8081))
i = 0
for _ in range(100):
    data, who = s.recvfrom(1024)
    if data == b"warm":
        s.sendto(data, who)
    else:
        i += 1
        s.sendto(str(i).encode(), who)
PY
)
read -r id port monitor busy <<< "$made"
[ -n "$id" ] && [ "$busy" = "$id" ] || { echo "not the machine's monitor"; exit 1; }
up "$dst" 5120 none
up "$peer" 2048 none
check "$dst" "$neighbour" /opt/check/neighbour
check "$peer" door2/tests/live/live.py /opt/check/live.py
timeout 600 python3 -I door2/tests/live/live.py "$src" "$dst" "$peer" "$addr" "$port" "$id" "$monitor"
