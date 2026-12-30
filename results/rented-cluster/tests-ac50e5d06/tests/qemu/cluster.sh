#!/usr/bin/env bash
# Three servers on a private bridge. The storage box stays up during a crash.
#   cluster.sh up 3 [options]   install the release and read the same change on all controls
#       --virtax release|<dir>      virtax as its makers publish it, or our build: see image.sh for what <dir> holds
#       --worker-mem <MiB>          memory of a server with a worker (5120)
#       --control-mem <MiB>         memory of server 1, which has none (2048)
#       --overcommit <ratio>        how much virtax may promise the machines of a worker, for each byte that its Linux has.
#                                   Without it virtax decides
#   cluster.sh check      show local services, pool, leader and each member
#   cluster.sh crash 1 2 3   plant three panics and record how each server comes back. Or one: crash 2. Or two, when
#                            server 1 stays up: crash 2 3. Or each at a time of its own, in seconds after the first one:
#                            crash 2@0 1@1.5 3@20
#   cluster.sh down       stop all four computers, keeping their disks for the next run
# Use a private AYW_STATE and an unused AYW_NET. Numbers 60 to 63 belong to this cluster.
# AYW_RIG=metal   the same on four rented servers: tests/metal/cluster.sh says what is another there, and what it needs
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
server=$here/server.sh
say() { echo "cluster: $*" >&2; }
# shellcheck source=/dev/null
. "$here/common.sh"
export AYW_NET=${AYW_NET:-160}
export AYW_STATE=${AYW_STATE:-${XDG_STATE_HOME:-$HOME/.local/state}/as-you-were}
[[ $AYW_NET =~ ^[1-9][0-9]{0,2}$ ]] || die 'bad network number'
(( AYW_NET <= 255 )) || die 'bad network number'
own_folder "$AYW_STATE"
work=$(whole "$AYW_STATE")/cluster-$AYW_NET
own_folder "$work"
exec 6>"$work/lock"
flock -n 6 || die 'another cluster command is busy'
subnet=192.168.$AYW_NET
pool=nqn.2026-12.test.ayw:pool
nguid=ab109dc8-2c73-48cc-ac10-04ee257ef320

# Do not pass the cluster lock to a daemon.
srv() { "$server" "$@" 6>&-; }
at() { echo "$subnet.$(($1 + 10))"; }         # at <server>: its address in the cluster
control() { echo "$subnet.$(($1 + 119))"; }   # control <1 to 3>: the address of that control node, on the same server
way_in() { at 60; }                           # where the callers reach the machines' ports: server 1
there() { srv show "$1" | grep -E '^pid=[0-9]+$' > /dev/null; }
helper() { srv ssh 63 "$@"; }
parallel() {
  local job=$1 tasks=() pid rc=0
  shift
  for n in "$@"; do "$job" "$n" < /dev/null & tasks+=("$!"); done
  for pid in "${tasks[@]}"; do wait "$pid" || rc=$?; done
  return "$rc"
}

# server.sh makes the bridge with the word that all test servers use, and each cable with the folder of its server. So the
# word alone does not say whose a bridge is, but the cables on it do: between a `down` and the next `up` somebody else can
# have taken the number.
bridge=ayw$AYW_NET
nets=/sys/class/net
made_for() { cat "$nets/$1/ifalias" 2> /dev/null || true; } # ignored: a card that is not there has no name
only_ours() { # stops at anything on this number that is not from this folder
  local path name cables=0
  for name in "$bridge"-6{0,1,2,3}; do
    [ ! -e "$nets/$name" ] || [ "$(made_for "$name")" = "as-you-were $(whole "$AYW_STATE")/$name" ] ||
      die "$name belongs to somebody else ($(made_for "$name")): take another AYW_NET"
  done
  for path in "$nets/$bridge/brif"/*; do
    name=${path##*/}
    [ -e "$path" ] || continue
    [[ $name =~ ^$bridge-6[0-3]$ ]] || die "the cable $name of somebody else is on $bridge"
    cables=$((cables + 1))
  done
  [ ! -e "$nets/$bridge" ] || { [ "$cables" != 0 ] && [ "$(made_for "$bridge")" = as-you-were ]; } ||
    die "$bridge belongs to somebody else ($(made_for "$bridge")): take another AYW_NET"
}

stop_one() {
  # server.sh takes the bridge away with the last cable, also an empty one of somebody else. So it is asked only for a
  # server that is there.
  if [ -e "$nets/$bridge-$1" ] || there "$1"; then srv down "$1"; fi
}
down() {
  [ -f "$work/owner" ] || return 0
  local rc=0
  parallel stop_one 60 61 62 || rc=1
  stop_one 63 || rc=1
  return "$rc"
}
web='' starting='' port=''
tidy() {
  if [ -n "$web" ]; then kill "$web" 2>/dev/null || true; wait "$web" || true; fi # ignored: the web server may have ended by itself
  if [ -n "$starting" ]; then down; fi
}
trap tidy EXIT

# Before the servers are made: none of them is there yet, and the pool gets its drive.
fresh() {
  local n
  for n in 60 61 62 63; do
    [ ! -e "$AYW_STATE/ayw$AYW_NET-$n" ] || die "server $n is already there"
  done
  truncate -s 192G "$work/pool.img"
}

boot() {
  local n=$1 mem=$worker_mem tree=$work/files-$1
  if [ "$n" = 63 ]; then
    [ "$(stat -c %s "$work/pool.img")" = "$((192<<30))" ] || die 'wrong pool size'
    srv up 63 --virtax none --mem 1536 --cpus 2 --qemu "-drive file=$work/pool.img,if=virtio,format=raw,discard=unmap"
    return
  fi
  if [ "$n" = 60 ]; then mem=$control_mem; fi
  mkdir -p "$tree/etc/netplan" "$tree/etc/sysctl.d"
  # The main address carries the overlay. Each control listens on its own second address.
  cat > "$tree/etc/netplan/60-cluster.yaml" <<NET
network:
  version: 2
  ethernets:
    outside:
      addresses: [$(control $((n-59)))/24]
NET
  echo 'net.ipv4.conf.all.rp_filter = 2' > "$tree/etc/sysctl.d/90-virtax.conf"
  srv up "$n" --virtax none --mem "$mem" --cpus 2 --files "$tree"
}

# The two earlier virtio disks are Ubuntu and its settings. Refuse any other layout.
pool_device() {
  # shellcheck disable=SC2016 # read by the helper
  helper 'device=/dev/vdc; test -b $device && test "$(blockdev --getsize64 $device)" = "$((192<<30))" &&
    ! findmnt -rn -S $device >&2 && echo $device'
}

storage() {
  local device
  device=$(pool_device) || die 'the storage box has no drive for the pool as this expects it'
  helper "bash -s -- $(at 63) $pool $nguid $device" <<'SHELL'
set -euo pipefail
umask 077
device=$4
if ! modinfo nvmet-tcp > /dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get -qq update
  apt-get -qq install --no-install-recommends "linux-modules-extra-$(uname -r)" > /dev/null
fi
modprobe nvmet-tcp
cd /sys/kernel/config/nvmet
ns=subsystems/$2/namespaces/1
if [ ! -L "ports/1/subsystems/$2" ]; then
  mkdir -p "$ns" ports/1
  echo 1 > "subsystems/$2/attr_allow_any_host"
  echo -n "$device" > "$ns/device_path"
  echo "$3" > "$ns/device_nguid"
  echo 1 > "$ns/enable"
  echo tcp > ports/1/addr_trtype
  echo ipv4 > ports/1/addr_adrfam
  echo "$1" > ports/1/addr_traddr
  echo 4420 > ports/1/addr_trsvcid
  ln -s "$PWD/subsystems/$2" "ports/1/subsystems/$2"
fi
test "$(cat "$ns/enable")" = 1
ss -Hltn | grep -F "$1:4420 "
SHELL
}

spec() {
  local i card way way_card
  # Only this card leads back to a caller on the lab computer.
  card=$(srv ssh 60 "ip -o -4 address show to $(at 60)/32" | awk '{print $2}')
  [[ $card =~ ^[a-z0-9]+$ ]] || die 'no outside card'
  # The way in is server 1, or on rented servers another address of it (tests/metal/cluster.sh): then the ingress puts its
  # program on the card that has that address, and each worker sends its machines' traffic out of its card toward the callers.
  way=$(way_in) way_card=$card
  if [ "$way" != "$(at 60)" ]; then
    way_card=$(srv ssh 60 "ip -o -4 address show to $way/32" | awk '{print $2}')
    [[ $way_card =~ ^[a-z0-9]+$ ]] || die 'server 1 has no card with the address of the way in'
  fi
  cat <<TOML
[release]
url = "http://$release_at:$port"
version = "$version"
[cluster]
name_servers = ["1.1.1.1"]
[[cluster.ranges]]
name = "ports"
use = "ports"
blocks = ["$way/32"]
only = [{ from = 10000, to = 32000 }]
[cluster.worker]
$([ "$way" != "$(at 60)" ] || echo "outside = \"$card\"")
${overcommit:+overcommit = $overcommit}
[cluster.worker.storage]
local = "/var/lib/virtax/storage"
[cluster.worker.storage.target]
paths = ["$(at 63):4420"]
subsystem = "$pool"
[cluster.worker.storage.pools.shared]
nguid = "$nguid"
TOML
  for i in 1 2 3; do
    cat <<TOML
[[control]]
name = "ctl-$i"
ssh = "root@$(at $((59+i)))"
at = "$(control "$i")"
TOML
  done
  for i in 2 3; do
    cat <<TOML
[[worker]]
name = "worker-$i"
ssh = "root@$(at $((59+i)))"
at = "$(at $((59+i)))"
$([ "$way" = "$(at 60)" ] || echo "outside = \"$(outside_of $((59+i)))\"")
[worker.storage.target]
host_nqn = "nqn.2026-12.test.ayw:worker-$i"
host_id = "7df855ad-03b3-4869-b16a-c504ca41161$i"
TOML
  done
  cat <<TOML
[[ingress]]
name = "ingress-1"
ssh = "root@$(at 60)"
at = "$(at 60)"
addresses = ["$way"]
edge = ["$way_card"]
TOML
}

install_cluster() {
  local release=$1 n pub
  # This key belongs to the helper only. The lab's login key never enters a guest.
  pub=$(helper 'set -e; umask 077; mkdir -p cluster; test -f .ssh/id_ed25519 || ssh-keygen -q -N "" -t ed25519 -f .ssh/id_ed25519; cat .ssh/id_ed25519.pub')
  for n in 60 61 62; do
    # shellcheck disable=SC2016 # read by the guest
    srv ssh "$n" 'read -r pub; grep -qxF "$pub" .ssh/authorized_keys || echo "$pub" >> .ssh/authorized_keys' <<< "$pub"
  done
  known_hosts | helper 'umask 077; cat > .ssh/known_hosts'
  # The list of the release, checked here, goes to the helper by ssh: it checks what it fetches over HTTP against that alone.
  (cd "$release/releases/$version" && sha256sum --check --quiet --strict SHA256SUMS && cat SHA256SUMS) |
    helper 'umask 077; mkdir -p cluster; cat > cluster/SHA256SUMS.ssh' || die 'the verified release is not as its list says'
  serve_release "$release"
  spec | helper 'umask 077; cat > cluster/cluster.toml'
  { cat "$here/fetch.sh"; cat <<'SHELL'
set -euo pipefail
umask 077
cd cluster
url=$1/releases/$3
fetch_checked "$url" SHA256SUMS.ssh manifest.json virtax-install-linux-x86_64 vx-linux-x86_64.tar.gz
chmod 700 virtax-install-linux-x86_64
tar xzf vx-linux-x86_64.tar.gz vx
cat > /usr/local/bin/vx <<VX
#!/bin/bash
export VIRTAX_API=\${VIRTAX_API:-$2}
VIRTAX_API_KEY=\$(cat /root/cluster/.virtax-state/api-key) exec /root/cluster/vx "\$@"
VX
chmod 700 /usr/local/bin/vx
./vx version
./virtax-install-linux-x86_64 up cluster.toml >install.txt 2>&1 || {
  grep -Ei 'failed|refused|error:|missing|requires|cannot|not found' install.txt | cut -c1-240 >&2
  exit 1
}
grep -E 'running preflight|already up to date|connected to control plane' install.txt
SHELL
  } | helper "bash -s -- http://$release_at:$port $(control 1) $version"
  unserve_release
}
serve_release() { serve "$1" "$work/http.log" "$served_at" 6>&- || die 'cannot serve the verified release'; } # here, on loopback
unserve_release() { :; }

proof() {
  helper "bash -s -- $(control 1) $(control 2) $(control 3)" <<'SHELL'
set -euo pipefail
umask 077
cd cluster
if [ ! -s proof ]; then
  vx network create --name proof --json | jq -er .id > proof
fi
id=$(cat proof)
for i in 1 2 3; do
  end=$((SECONDS+60))
  until VIRTAX_API=${!i} timeout 5 vx network get "$id" --json | jq -e --arg id "$id" '.id == $id' >/dev/null; do
    (( SECONDS < end )) || exit 1
    sleep 1
  done
  echo "control $i applied $id"
done
# A node that was never heard counts as alive for 30 s and as dead from then on (found in control/bin/src/health.rs). Only its own
# report brings the build it runs.
end=$((SECONDS+120))
until timeout 5 vx node list --json > nodes && jq -e '
  [.members[] | select(.health=="alive" and .membership=="serving" and (.build // "") != "") | .name] |
  sort == ["ingress-1","worker-2","worker-3"]' nodes >/dev/null; do
  (( SECONDS < end )) || { cat nodes; exit 1; }
  sleep 1
done
vx node list
SHELL
}

known_hosts() { cat "$AYW_STATE"/ayw"$AYW_NET"-6[012]/known_hosts; }

worker_mem=5120 control_mem=2048 overcommit=''
# The test servers reach this computer's loopback at an address of their own.
release_at=10.0.2.2 served_at=127.0.0.1
up() {
  local release path virtax=release version
  while [ $# -gt 0 ]; do
    [ $# -ge 2 ] || die "what follows after $1?"
    case $1 in
      --virtax) virtax=$2 ;;
      --worker-mem) worker_mem=$2 ;;
      --control-mem) control_mem=$2 ;;
      --overcommit) overcommit=$2 ;;
      *) die "up 3 has no $1" ;;
    esac
    shift 2
  done
  only_ours
  # Written only when this up ends well: on rented servers down restarts nothing without it (tests/metal/cluster.sh).
  rm -f "$work/up-ended"
  if [ ! -f "$work/owner" ]; then
    fresh
    touch "$work/owner"
  fi
  local cache=${AYW_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/as-you-were} made
  made=$(of_virtax version)
  for path in "$cache" "$cache/virtax-$made" "$cache/virtax-$made/releases" "$cache/virtax-$made/releases/$made"; do
    own_folder "$path"
  done
  release=$("$here/image.sh" virtax "$virtax")
  version=$(ls "$release/releases")
  starting=yes
  # Installed workers open the shared pool before they accept logins.
  boot 63
  # Was somebody else faster with this number?
  only_ours
  storage
  parallel boot 60 61 62
  for n in 61 62; do
    srv ssh "$n" 'if test -f /etc/virtax/storage.toml; then systemctl is-active virtax-storage || journalctl -b -u virtax-storage --no-pager --grep "ERROR" -n 2; fi'
  done
  install_cluster "$release"
  proof
  starting=''
  : > "$work/up-ended"
}

# Keep the service observation separate from the last heartbeat stored by control.
report() {
  if "$@" >/dev/null 2>&1; then echo "OK   $item"; else echo "RED  $item"; bad=1; fi
}

inspect_server() {
  local i=$1 n=$((59+$1)) role=worker unit data='' bad=0 item
  if [ "$i" = 1 ]; then role=ingress; fi
  if [ -f "$work/owner" ] && there "$n"; then
    data=$(srv ssh "$n" 'cat /proc/sys/kernel/random/boot_id; systemctl list-units --state=running --type=service --no-legend --plain "virtax-*.service"' 2>/dev/null) || data=''
  fi
  item="server $i ssh"
  report test -n "$data"
  item="server $i virtax-control.service ctl-$i"
  report grep -q "^virtax-control.service " <<< "$data"
  item="server $i ctl-$i applied proof and sees the leader"
  report grep -qx "control $i $leader" "$work/status"
  local units=("$role" console)
  if [ "$role" = worker ]; then units+=(storage); fi
  for unit in "${units[@]}"; do
    item="server $i virtax-$unit.service"
    report grep -q "^virtax-$unit.service " <<< "$data"
  done
  item="server $i $role-$i alive"
  report grep -qx "$role-$i" "$work/status"
  return "$bad"
}

check() {
  local leader bad=0 item
  : > "$work/status"
  if [ -f "$work/owner" ] && there 63; then
    helper "bash -s -- $(at 63) $pool $(control 1) $(control 2) $(control 3)" > "$work/status" <<'SHELL' || bad=1
set -euo pipefail
echo ssh
cd cluster
if [ "$(cat "/sys/kernel/config/nvmet/subsystems/$2/namespaces/1/enable")" = 1 ] &&
    ss -Hltn | grep -F "$1:4420 " >/dev/null; then echo pool; fi
id=$(cat proof)
shift 2
for i in 1 2 3; do
  export VIRTAX_API=${!i}
  if nodes=$(timeout 4 vx node list --json 2>/dev/null) &&
     lead=$(jq -er '.leader | select(test("^ctl-[123]$"))' <<< "$nodes") &&
     timeout 4 vx network get "$id" --json | jq -e --arg id "$id" '.id == $id' >/dev/null; then
    echo "control $i $lead"
    if [ "$lead" = "ctl-$i" ]; then
      echo "leader $lead"
      jq -r '.members[] | select(.health=="alive" and .membership=="serving") | .name' <<< "$nodes"
    fi
  fi
done
SHELL
  fi
  item='helper ssh'
  report grep -qx ssh "$work/status"
  item='helper NVMe/TCP pool'
  report grep -qx pool "$work/status"
  leader=$(awk '$1=="leader" {print $2}' "$work/status")
  if [[ ! $leader =~ ^ctl-[123]$ ]]; then leader=''; fi
  item="leader ${leader:-unknown}"
  report test -n "$leader"
  parallel inspect_server 1 2 3 || bad=1
  return "$bad"
}

if [ "${AYW_RIG:-qemu}" = metal ]; then
  # shellcheck source=tests/metal/cluster.sh
  . "$here/../metal/cluster.sh"
fi
case "$*" in
  'up 3' | 'up 3 '*) up "${@:3}" ;;
  check) check ;;
  'crash 1 2 3' | 'crash '[123] | 'crash '[123]' '[123] | 'crash '[123]@*' '[123]@*' '[123]@*)
    check >&2
    python3 -I "$here/cluster_crash.py" "${@:2}"
    ;;
  down) down ;;
  *) die 'use up 3, check, crash 1 2 3, crash 1, 2 or 3, crash 2 3, crash 2@0 1@1.5 3@20, or down' ;;
esac
