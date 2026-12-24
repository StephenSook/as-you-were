#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# A component round. Run "build" before taking the rig.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
: "${AYW_STATE:?}" "${AYW_CACHE:?}" "${AYW_NET:?}" "${CARGO_TARGET_DIR:?}"
rig() { bash tests/qemu/server.sh "$@"; }
fail() { echo "round: $*" >&2; exit 1; }
tool=$CARGO_TARGET_DIR/debug/door2-keeper
if [ "${1:-}" = build ]; then
    cargo build --locked --manifest-path door2/Cargo.toml --features rig --bin door2-keeper
    "$tool" round check
    exit
fi
[ "${1:-}" = run ] || fail "expected build or run"
[ -x "$tool" ] || fail "build before starting"
while read -r src; do
    [ "$tool" -nt "$src" ] || fail "build older than $src"
done < <(find door2/src door2/c door2/build.rs door2/Cargo.* -type f)
[ ! -L "$AYW_STATE" ] && [ "$(stat -c %u:%a "$AYW_STATE")" = "$(id -u):700" ] || fail "unsafe state"
exec 8>"$AYW_STATE/card.lock"
flock -n 8 || fail "test already running"
work=$(mktemp -d "$AYW_STATE/round.XXXXXX")
echo "vote and receiver only, planted hard reset, no virtax guest"
seed=$(od -An -tu4 -N4 /dev/urandom)
printf 'seed=%s\n' "$seed" > "$work/seed"
cat "$work/seed"
uptime
for n in 64 65 66; do
    info=$(rig show "$n")
    grep -qx 'pid=' <<< "$info" || fail "guest in use"
    addr[n]=$(sed -n 's/^address=//p' <<< "$info")
    [ -n "${addr[$n]}" ] || fail "guest network"
done
active=()
down(){
    local n rc=0
    for n in "${active[@]}"; do
        rig down "$n" >/dev/null 2>&1 || rc=1
        info=$(rig show "$n")
        grep -qx 'pid=' <<< "$info" || rc=1
    done
    [ "$rc" = 0 ] || fail "shutdown"
    echo "guests down"
}
trap down EXIT
openssl rand -hex 32 > "$work/node"
hash=$(sha256sum < "$tool")
echo "program $hash"
for n in 66 65 64; do
    overlay="$work/$n"
    base="$overlay/opt/door2"
    mkdir -p "$base"
    install -m 700 "$tool" "$base/keeper"
    for peer in "$n" "$((n + 1))"; do
        [ "$peer" -le 66 ] && [ "$peer" -gt 64 ] || continue
        {
            printf 'local="%s"\nstorage="%s:5507"\n' "${addr[$n]}" "${addr[$peer]}"
            echo 'machine=1'
            echo 'generation=3'
            echo 'lanes=[{writer=1,boot=7},{writer=2,boot=8},{writer=3,boot=9}]'
            printf 'state="/run/door2/grants-%s"\n' "$peer"
            echo 'lengths=[4096,4096,4096,4096,4096]'
            echo 'files=["/run/door2/ram","/run/door2/disk","/run/door2/votes","/run/door2/log","/run/door2/saves"]'
            echo '[common]'
            echo 'controls=[]'
            printf 'node_key="%s"\n' "$(<"$work/node")"
        } > "$base/$peer.toml"
    done
    active+=("$n")
    echo "boot $n"
    rig up "$n" --virtax none --cpus 2 --mem 2048 --add "rdma-core ibverbs-providers libibverbs1 iproute2" \
        --files "$overlay" --qemu "-device intel-iommu,caching-mode=on" --append "intel_iommu=on iommu=pt" >/dev/null 2>&1 || fail "guest boot $n"
    actual=$(rig ssh "$n" 'sha256sum < /opt/door2/keeper')
    [ "$actual" = "$hash" ] || fail "program changed"
    rig ssh "$n" "bash -se -- $n" <<'GUEST'
set -eu
umask 077
[ "$(systemd-detect-virt)" = kvm ]
mkdir -m 700 /run/door2 /run/door2/grants-65 /run/door2/grants-66
for f in ram disk votes log saves; do truncate -s 4096 "/run/door2/$f"; done
dev=$(python3 -I -c 'import subprocess,json,tomllib,glob
cfg=tomllib.load(open(glob.glob("/opt/door2/*.toml")[0],"rb"))
[name]=[a["ifname"] for a in json.loads(subprocess.check_output(["ip","-j","address"])) if any(b.get("local")==cfg["local"] for b in a["addr_info"])]
print(name)')
modprobe rdma_rxe
modprobe ib_uverbs
rdma link add rxe0 type rxe netdev "$dev"
test -d /sys/class/infiniband/rxe0
if [ "$1" != 64 ]; then
    systemd-run --quiet --unit=door2-keeper --property=LimitMEMLOCK=infinity --setenv=DOOR2_CONFIG="/opt/door2/$1.toml" /opt/door2/keeper serve
    sleep 1
    systemctl is-active --quiet door2-keeper
fi
GUEST
    echo "program digest matched and software card ready $n"
done
timeout 150 "$tool" round host "$work/pool" "$seed"
for n in 64 65 66; do rig faults "$n" >/dev/null; done
echo "component observations complete"
