#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# The only module calls are inside the guests. This is a live card test, not a crash round.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
: "${AYW_STATE:?private rig state}" "${AYW_CACHE:?private rig cache}" "${AYW_NET:?private rig network}"
rig() { bash tests/qemu/server.sh "$@"; }
fail() { echo "card: $*" >&2; exit 1; }
mkdir -p "$AYW_STATE"
[ ! -L "$AYW_STATE" ] && [ "$(stat -c %u:%a "$AYW_STATE")" = "$(id -u):700" ] || fail "unsafe state"
exec 8>"$AYW_STATE/card.lock"
flock -n 8 || fail "test already running"
work=$(mktemp -d "$AYW_STATE/card.XXXXXX")
for n in 64 65; do
    info=$(rig show "$n")
    grep -qx 'pid=' <<< "$info" || fail "guest already running"
    addr[n]=$(sed -n 's/^address=//p' <<< "$info")
    [ -n "${addr[$n]}" ] || fail "guest network"
done
cargo build --locked --manifest-path door2/Cargo.toml --features verbs --bin door2-keeper --message-format=json > "$work/bin"
cargo test --locked --manifest-path door2/Cargo.toml --features rig --test card --no-run --message-format=json > "$work/test"
artifact() {
    python3 -I -c 'import json,sys
items = [json.loads(s) for s in open(sys.argv[1])]
[path] = [x["executable"] for x in items if x.get("executable") and x["target"]["name"]==sys.argv[2]]
print(path)' "$1" "$2"
}
keeper=$(artifact "$work/bin" door2-keeper)
test_bin=$(artifact "$work/test" card)
active=()
down() {
    local n rc=0
    for n in "${active[@]}"; do
        rig down "$n" >/dev/null 2>&1 || rc=1
    done
    [ "$rc" = 0 ] || fail "guest shutdown"
    active=()
}
trap down EXIT
for mode in pt translated; do
    echo "card: requested $mode"
    args='intel_iommu=on iommu=pt'
    if [ "$mode" = translated ]; then args='intel_iommu=on iommu.passthrough=0'; fi
    openssl rand -hex 32 > "$work/$mode"
    for n in 64 65; do
        overlay="$work/$mode-$n"
        base="$overlay/opt/door2"
        mkdir -p "$base"
        install -m 700 "$keeper" "$base/keeper"
        install -m 700 "$test_bin" "$base/contract"
        {
            printf 'local="%s"\nstorage="%s:5507"\n' "${addr[$n]}" "${addr[64]}"
            echo 'machine=1'
            echo 'generation=3'
            echo 'lanes=[{writer=1,boot=7},{writer=2,boot=8}]'
            printf 'state="/var/lib/door2/%s-%s"\n' "${work##*/}" "$mode"
            echo 'lengths=[4096,4096,4096,4096,4096]'
            echo 'files=["/run/door2/ram","/run/door2/disk","/run/door2/votes","/run/door2/log","/run/door2/saves"]'
            echo '[common]'
            echo 'controls=[]'
            printf 'node_key="%s"\n' "$(<"$work/$mode")"
        } > "$base/config.toml"
        chmod 600 "$base/config.toml"
        active+=("$n")
        echo "card: boot guest $n"
        rig up "$n" --virtax none --cpus 2 --mem 2048 --add "rdma-core ibverbs-providers libibverbs1 iproute2" \
            --files "$overlay" --qemu "-device intel-iommu,caching-mode=on" --append "$args" >/dev/null 2>&1 || fail "guest boot $n"
        rig ssh "$n" "bash -se -- $mode" <<'GUEST'
set -eu
trap 'echo "card: guest setup failed at line $LINENO"' ERR
[ "$(systemd-detect-virt)" = kvm ]
[ -f /opt/door2/config.toml ]
umask 077
ulimit -l unlimited
mkdir -m 700 /run/door2
state=$(python3 -I -c 'import tomllib; print(tomllib.load(open("/opt/door2/config.toml","rb"))["state"])')
mkdir -p "$state"
for f in ram disk votes log saves; do
    printf kept > "/run/door2/$f"
    truncate -s 4096 "/run/door2/$f"
done
dev=$(python3 -I -c 'import subprocess,json,tomllib
cfg=tomllib.load(open("/opt/door2/config.toml","rb"))
[name]=[a["ifname"] for a in json.loads(subprocess.check_output(["ip","-j","address"])) if any(b.get("local")==cfg["local"] for b in a["addr_info"])]
print(name)')
dmesg > /run/door2/boot
if [ "$1" = pt ]; then
    grep -qi 'Default domain type: Passthrough' /run/door2/boot
else
    grep -qi 'Default domain type: Translated' /run/door2/boot
fi
# The IOMMU group is on the PCI function that contains the virtio device.
group=/sys/class/net/$dev/device/iommu_group
if [ ! -d "$group" ]; then
    group=/sys/class/net/$dev/device/../iommu_group
    echo "card: checking virtio PCI parent"
fi
[ -d "$group" ]
if [ "$1" = pt ]; then
    grep -x identity "$group/type"
else
    grep -Ex 'DMA|DMA-FQ' "$group/type"
fi
echo "card: observed IOMMU $1"
modprobe rdma_rxe
modprobe ib_uverbs
rdma link add rxe0 type rxe netdev "$dev"
test -d /sys/class/infiniband/rxe0
GUEST
    done
    rig ssh 64 'bash -se' <<'GUEST'
set -eu
cd /opt/door2
systemd-run --quiet --unit=door2-keeper --property=LimitMEMLOCK=infinity --setenv=DOOR2_CONFIG=/opt/door2/config.toml /opt/door2/keeper serve
sleep 1
if ! systemctl is-active --quiet door2-keeper; then
    journalctl -u door2-keeper -o cat --no-pager | grep '^keeper refused:' || :
    exit 1
fi
GUEST
    rig ssh 65 'bash -se' <<'GUEST'
set -eu
ulimit -l unlimited
cd /opt/door2
export DOOR2_CONFIG=/opt/door2/config.toml
./keeper prepare
# A fresh reader uses the synced spares after the preparing process has exited.
mkfifo -m 600 /run/door2/{ready,continue}
systemd-run --unit=door2-reader --quiet --property=RuntimeMaxSec=90 --property=LimitMEMLOCK=infinity \
    --setenv=DOOR2_CONFIG=/opt/door2/config.toml --property=StandardOutput=file:/run/door2/result \
    --property=StandardError=inherit /opt/door2/contract --ignored --exact verbs_contract --nocapture
timeout 20 grep -Fx armed /run/door2/ready
GUEST
    # Stop only our keeper process. Linux still serves the software card.
    rig ssh 64 'bash -se' <<'GUEST'
set -eu
pid=$(systemctl show --value -p MainPID door2-keeper)
[ "$pid" -gt 1 ] && [ "$(readlink "/proc/$pid/exe")" = /opt/door2/keeper ] || exit 1
kill -STOP "$pid"
printf bad! > /run/door2/page
dd if=/run/door2/page of=/run/door2/ram conv=notrunc status=none
GUEST
    rig ssh 65 'bash -se' <<'GUEST'
timeout 10 bash -c 'echo changed > /run/door2/continue'
timeout 20 grep -Fx observed /run/door2/ready
GUEST
    rig ssh 64 'bash -se' <<'GUEST'
set -eu
pid=$(systemctl show --value -p MainPID door2-keeper)
[ "$pid" -gt 1 ] && [ "$(readlink "/proc/$pid/exe")" = /opt/door2/keeper ] || exit 1
kill -CONT "$pid"
systemctl stop door2-keeper
rdma link delete rxe0
[ ! -e /sys/class/infiniband/rxe0 ]
GUEST
    rig ssh 65 'bash -se' <<'GUEST'
timeout 10 bash -c 'echo reset > /run/door2/continue'
timeout 20 grep -Fx retired /run/door2/ready
sleep 1
grep -Fx 'test verbs_contract ... ok' /run/door2/result
grep -E '^test result: ok\. 1 passed; 0 failed' /run/door2/result
GUEST
    for n in 64 65; do rig faults "$n" >/dev/null; done
    down
    echo "card: $mode complete, guests down"
done
