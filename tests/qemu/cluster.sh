#!/usr/bin/env bash
# Three servers on a private bridge. The storage box stays up during a crash.
#   cluster.sh up 3 [options]   install the release and read the same change on all controls
#       --virtax release|<dir>      virtax as its makers publish it, or our build: see image.sh for what <dir> holds
#       --worker-mem <MiB>          memory of a server with a worker (5120)
#       --control-mem <MiB>         memory of server 1, which has none (2048)
#   cluster.sh check      show local services, pool, leader and each member
#   cluster.sh crash 1 2 3   plant three panics and record how each server comes back. Or one: crash 2
#   cluster.sh down       stop all four computers, keeping their disks for the next run
# Use a private AYW_STATE and an unused AYW_NET. Numbers 60 to 63 belong to this cluster.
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
helper() { srv ssh 63 "$@"; }
parallel() {
  local job=$1 tasks=() pid rc=0
  shift
  for n in "$@"; do "$job" "$n" < /dev/null & tasks+=("$!"); done
  for pid in "${tasks[@]}"; do wait "$pid" || rc=$?; done
  return "$rc"
}

# The bridge and the four cables name the folder that they were made for. A number alone, or the word that all test
# servers use, does not say whose they are: between a `down` and the next `up` somebody else can have taken the number.
bridge=ayw$AYW_NET
nets=/sys/class/net
admin() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi; }
made_for() { cat "$nets/$1/ifalias" 2> /dev/null || true; }
is_ours() { # is_ours <bridge or cable>
  local want="as-you-were $work"
  if [ "$1" != "$bridge" ]; then want="as-you-were $(whole "$AYW_STATE")/$1"; fi
  [ "$(made_for "$1")" = "$want" ]
}
only_ours() { # stops at anything on this number that is not from this folder
  local path name
  for name in "$bridge" "$bridge"-6{0,1,2,3}; do
    [ ! -e "$nets/$name" ] || is_ours "$name" ||
      die "$name belongs to somebody else ($(made_for "$name")): take another AYW_NET"
  done
  for path in "$nets/$bridge/brif"/*; do
    name=${path##*/}
    [ ! -e "$path" ] || [[ $name =~ ^$bridge-6[0-3]$ ]] || die "the cable $name of somebody else is on $bridge"
  done
}
lay_bridge() {
  if [ ! -e "$nets/$bridge" ]; then
    # This stops when somebody else was faster.
    admin ip link add "$bridge" type bridge
    admin ip link set "$bridge" alias "as-you-were $work"
  fi
  admin ip address replace "$subnet.1/24" dev "$bridge"
  admin ip link set "$bridge" up
}

stop_one() {
  # server.sh takes away a bridge that carries the word of all test servers. So it is asked only for a server that is there.
  if [ -e "$nets/$bridge-$1" ] || srv show "$1" | grep -E '^pid=[0-9]+$' > /dev/null; then srv down "$1"; fi
}
down() {
  [ -f "$work/owner" ] || return 0
  local rc=0
  parallel stop_one 60 61 62 || rc=1
  stop_one 63 || rc=1
  if [ -e "$nets/$bridge" ] && is_ours "$bridge"; then
    if [ -z "$(ls "$nets/$bridge/brif")" ]; then admin ip link delete "$bridge"; else say "$bridge still has cables"; rc=1; fi
  fi
  return "$rc"
}
web='' starting='' port=''
tidy() {
  if [ -n "$web" ]; then kill "$web" 2>/dev/null || true; wait "$web" || true; fi
  if [ -n "$starting" ]; then down; fi
}
trap tidy EXIT

boot() {
  local n=$1 mem=$worker_mem tree=$work/files-$1
  if [ "$n" = 63 ]; then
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
      addresses: [$subnet.$((n+60))/24]
NET
  echo 'net.ipv4.conf.all.rp_filter = 2' > "$tree/etc/sysctl.d/90-virtax.conf"
  srv up "$n" --virtax none --mem "$mem" --cpus 2 --files "$tree"
}

storage() {
  helper "bash -s -- $subnet.73 $pool $nguid" <<'SHELL'
set -euo pipefail
umask 077
# The two earlier virtio disks are Ubuntu and its settings. Refuse any other layout.
device=/dev/vdc
test -b "$device"
test "$(blockdev --getsize64 "$device")" = "$((192<<30))" || exit 1
if findmnt -rn -S "$device"; then exit 1; fi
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
  local i card
  # Only this bridge leads back to a caller on the lab computer.
  card=$(srv ssh 60 "ip -o -4 address show to $subnet.70/32" | awk '{print $2}')
  [[ $card =~ ^[a-z0-9]+$ ]] || die 'no outside card'
  cat <<TOML
[release]
url = "http://10.0.2.2:$port"
version = "$version"
[cluster]
name_servers = ["1.1.1.1"]
[[cluster.ranges]]
name = "ports"
use = "ports"
blocks = ["$subnet.70/32"]
only = [{ from = 10000, to = 32000 }]
[cluster.worker]
outside = "$card"
[cluster.worker.storage]
local = "/var/lib/virtax/storage"
[cluster.worker.storage.target]
paths = ["$subnet.73:4420"]
subsystem = "$pool"
[cluster.worker.storage.pools.shared]
nguid = "$nguid"
TOML
  for i in 1 2 3; do
    cat <<TOML
[[control]]
name = "ctl-$i"
ssh = "root@$subnet.$((69+i))"
at = "$subnet.$((119+i))"
TOML
  done
  for i in 2 3; do
    cat <<TOML
[[worker]]
name = "worker-$i"
ssh = "root@$subnet.$((69+i))"
at = "$subnet.$((69+i))"
[worker.storage.target]
host_nqn = "nqn.2026-12.test.ayw:worker-$i"
host_id = "7df855ad-03b3-4869-b16a-c504ca41161$i"
TOML
  done
  cat <<TOML
[[ingress]]
name = "ingress-1"
ssh = "root@$subnet.70"
at = "$subnet.70"
addresses = ["$subnet.70"]
edge = ["$card"]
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
  cat "$AYW_STATE"/ayw"$AYW_NET"-6[012]/known_hosts | helper 'umask 077; cat > .ssh/known_hosts'
  serve "$release" "$work/http.log" 6>&- || die 'cannot serve the verified release'
  spec | helper 'umask 077; cat > cluster/cluster.toml'
  helper "bash -s -- http://10.0.2.2:$port $subnet.120 $version" <<'SHELL'
set -euo pipefail
umask 077
cd cluster
url=$1/releases/$3
curl -fsS -o SHA256SUMS "$url/SHA256SUMS"
for f in virtax-install-linux-x86_64 vx-linux-x86_64.tar.gz; do
  curl -fsS -o "$f" "$url/$f"
  grep " $f$" SHA256SUMS | sha256sum --check --quiet
done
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
}

proof() {
  helper "bash -s -- $subnet" <<'SHELL'
set -euo pipefail
umask 077
cd cluster
if [ ! -s proof ]; then
  vx network create --name proof --json | jq -er .id > proof
fi
id=$(cat proof)
for j in 120 121 122; do
  end=$((SECONDS+60))
  until VIRTAX_API=$1.$j timeout 5 vx network get "$id" --json | jq -e --arg id "$id" '.id == $id' >/dev/null; do
    (( SECONDS < end )) || exit 1
    sleep 1
  done
  echo "control $((j-119)) applied $id"
done
end=$((SECONDS+120))
until timeout 5 vx node list --json > nodes && jq -e '
  [.members[] | select(.health=="alive" and .membership=="serving") | .name] |
  sort == ["ingress-1","worker-2","worker-3"]' nodes >/dev/null; do
  (( SECONDS < end )) || { cat nodes; exit 1; }
  sleep 1
done
vx node list
SHELL
}

worker_mem=5120 control_mem=2048
up() {
  local release path virtax=release version
  while [ $# -gt 0 ]; do
    [ $# -ge 2 ] || die "what follows after $1?"
    case $1 in
      --virtax) virtax=$2 ;;
      --worker-mem) worker_mem=$2 ;;
      --control-mem) control_mem=$2 ;;
      *) die "up 3 has no $1" ;;
    esac
    shift 2
  done
  only_ours
  if [ ! -f "$work/owner" ]; then
    for n in 60 61 62 63; do
      [ ! -e "$AYW_STATE/ayw$AYW_NET-$n" ] || die "server $n is already there"
    done
    truncate -s 192G "$work/pool.img"
    touch "$work/owner"
  fi
  [ "$(stat -c %s "$work/pool.img")" = "$((192<<30))" ] || die 'wrong pool size'
  local cache=${AYW_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/as-you-were} made
  made=$(of_virtax version)
  for path in "$cache" "$cache/virtax-$made" "$cache/virtax-$made/releases" "$cache/virtax-$made/releases/$made"; do
    own_folder "$path"
  done
  release=$("$here/image.sh" virtax "$virtax")
  version=$(ls "$release/releases")
  starting=yes
  lay_bridge
  # Installed workers open the shared pool before they accept logins.
  boot 63
  storage
  parallel boot 60 61 62
  for n in 61 62; do
    srv ssh "$n" 'if test -f /etc/virtax/storage.toml; then systemctl is-active virtax-storage || journalctl -b -u virtax-storage --no-pager --grep "ERROR" -n 2; fi'
  done
  install_cluster "$release"
  proof
  starting=''
}

# Keep the service observation separate from the last heartbeat stored by control.
report() {
  if "$@" >/dev/null 2>&1; then echo "OK   $item"; else echo "RED  $item"; bad=1; fi
}

inspect_server() {
  local i=$1 n=$((59+$1)) role=worker unit data='' bad=0 item
  if [ "$i" = 1 ]; then role=ingress; fi
  if [ -f "$work/owner" ] && srv show "$n" | grep -E '^pid=[0-9]+$' >/dev/null; then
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
  if [ -f "$work/owner" ] && srv show 63 | grep -E '^pid=[0-9]+$' >/dev/null; then
    helper "bash -s -- $subnet $pool" > "$work/status" <<'SHELL' || bad=1
set -euo pipefail
echo ssh
cd cluster
if [ "$(cat "/sys/kernel/config/nvmet/subsystems/$2/namespaces/1/enable")" = 1 ] &&
    ss -Hltn | grep -F "$1.73:4420 " >/dev/null; then echo pool; fi
id=$(cat proof)
for i in 1 2 3; do
  export VIRTAX_API=$1.$((119+i))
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

case "$*" in
  'up 3' | 'up 3 '*) up "${@:3}" ;;
  check) check ;;
  'crash 1 2 3' | 'crash '[123])
    check >&2
    python3 -I "$here/cluster_crash.py" "${@:2}"
    ;;
  down) down ;;
  *) die 'use up 3, check, crash 1 2 3, crash 1, 2 or 3, or down' ;;
esac
