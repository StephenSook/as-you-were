#!/usr/bin/env bash
# A test server that may die: a virtual computer with Ubuntu 24.04, Linux 7.0 and real virtax v0.1.18 on one node.
# It needs an x86-64 Linux computer with KVM. What runs on that computer is outside of the server: it sees the server
# only over the network and over its serial console, and it stays alive when the server's Linux crashes.
#
#   server.sh up <n> [options]        make it if it is new, start it, wait until virtax answers. One that runs already with
#                                     the same options is left alone; with others, or with --fresh, this stops with an error.
#       --mem <MiB>                   memory (6144)
#       --cpus <n>                    processors (4)
#       --virtax release|none|<dir>   the makers' own v0.1.18 (as is), no virtax, or our build: see image.sh for what <dir> holds
#       --append "<arguments>"        more kernel arguments, taken as they are: --append 'memmap=2G!4G crashkernel=512M'
#       --files <dir>                 lay this folder over / before the system starts (owner root); may be given again
#       --fresh                       throw the disk away and start from the state right after the installation
#       --cpu <model>                 processor for qemu (host,migratable=off,+invtsc)
#       --qemu "<arguments>"          more arguments for qemu
#   server.sh crash <n> [options]     a real panic of its Linux. What happens then is the server's own matter: nothing is
#                                     forced from outside. A loaded second Linux takes over; else it restarts or stays dead.
#       --by sysrq|nmi                through its own /proc/sysrq-trigger, or by an interrupt from outside, without a login
#       --restart <seconds>           set kernel.panic to this before (Linux' own default is 0: stay dead)
#   server.sh wait <n>                wait until it can be logged in to and, if virtax is on it, both nodes are alive
#   server.sh console <n>             the serial console from the start on; every Linux that ran on it is in there
#       --size                        only how many bytes there are now
#       --from <byte>                 only what came after this byte
#       --follow                      go on printing
#       --send "<text>"               type a line into it
#   server.sh ssh <n> [command]       as root; standard input and exit code go through. vx is ready to use there
#   server.sh show <n>                address, process, console file, versions: one name=value per line
#   server.sh down <n> [--hard]       shut it down, with --hard pull the plug. The disk stays.
#   server.sh forget <n>              the same, and the disk goes too
#
# To put one changed program into a running server: server.sh ssh 1 'cat > /usr/local/bin/x.new' < x, move it into place
# and restart its unit (virtax-worker, virtax-storage, virtax-control, virtax-ingress).
#
# AYW_STATE   disks, consoles and keys of the servers (default: ~/.local/state/as-you-were). Keep it out of any repository;
#             it has to be ours alone.
# AYW_CACHE   what they are made from, see image.sh
# AYW_NET     third part of their addresses (88): server n is 192.168.<net>.<10+n> on the bridge ayw<net>. Whoever
#             works beside others on one computer takes a number of their own; then nothing is shared.
# QEMU        another qemu-system-x86_64
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
state=${AYW_STATE:-${XDG_STATE_HOME:-$HOME/.local/state}/as-you-were}
net=${AYW_NET:-88}
qemu=${QEMU:-qemu-system-x86_64}

say() { printf 'server %s: %s\n' "${n:-}" "$*" >&2; }
# shellcheck source=/dev/null
. "$here/common.sh"
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/server.sh" >&2; exit 2; }
admin() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi; }
now() { python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))'; }

[ $# -ge 2 ] || usage
what=$1 n=$2
shift 2
[[ $n =~ ^[1-9][0-9]?$ ]] || { n=''; die 'the number of a server is 1 to 99'; }
[[ $net =~ ^[0-9]{1,3}$ ]] && [ "$net" -le 255 ] || die 'AYW_NET is a number up to 255'
bridge=ayw$net name=ayw$net-$n
address=192.168.$net.$((10 + n))
dir=$state/$name

running() { # is the process in our file still our server? A number alone can belong to another program by now.
  local pid
  pid=$(cat "$dir/qemu.pid" 2> /dev/null) || return 1
  [ -r "/proc/$pid/cmdline" ] || return 1
  [[ $(tr '\0' ' ' < "/proc/$pid/cmdline") == *" -name $name "* ]]
}

qmp() { # qmp <command> [arguments as JSON]
  python3 -I - "$dir/qmp" "$@" << 'PY'
import json, socket, sys
s = socket.socket(socket.AF_UNIX)
s.settimeout(10)
s.connect(sys.argv[1])
f = s.makefile("rw")
f.readline()
for ask in ({"execute": "qmp_capabilities"},
            {"execute": sys.argv[2], "arguments": json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}}):
    f.write(json.dumps(ask) + "\n")
    f.flush()
    while True:
        said = json.loads(f.readline() or '{"error": "the connection ended"}')
        if "error" in said:
            sys.exit(f"qemu: {said['error']}")
        if "return" in said:
            break
PY
}

login() { # login <seconds to wait for an answer> [command]
  local wait=$1
  shift
  ssh -i "$state/key" -o BatchMode=yes -o ConnectTimeout="$wait" -o ServerAliveInterval=5 -o ServerAliveCountMax=3 \
    -o UserKnownHostsFile="$dir/known_hosts" -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=yes \
    -o IdentitiesOnly=yes -o LogLevel=ERROR "root@$address" "$@"
}

ready() { # ready [bare]: wait until it answers; with virtax on its disk that means virtax too, unless this says bare
  local end=$((SECONDS + 180))
  until login 2 true 2> /dev/null; do
    running || die "it stopped running, see $dir/console.txt"
    [ "$SECONDS" -lt "$end" ] || die "no login after 180 s, see $dir/console.txt"
    sleep 0.5
  done
  [ -z "${1:-}" ] && [[ $(cat "$dir/disk.from") == */installed-* ]] || return 0
  # shellcheck disable=SC2016 # the server puts these in
  login 5 'end=$((SECONDS + 120))
    until [ "$(timeout 5 vx node list 2> /dev/null | grep -c alive)" -ge 2 ]; do [ "$SECONDS" -lt "$end" ] || exit 1; sleep 0.5; done' ||
    die "virtax did not get both nodes alive in 120 s, see $dir/console.txt"
}

network() { # the bridge and this server's cable, in the network that we stand in
  if ! ip link show "$bridge" > /dev/null 2>&1; then
    admin ip link add "$bridge" type bridge
    admin ip address add "192.168.$net.1/24" dev "$bridge"
  fi
  admin ip link set "$bridge" up
  ip link show "$name" > /dev/null 2>&1 || admin ip tuntap add dev "$name" mode tap user "$(id -un)"
  # Also when it was there before: a cable falls off a bridge that was removed in between.
  admin ip link set "$name" master "$bridge"
  admin ip link set "$name" up
}

unplug() {
  ! ip link show "$name" > /dev/null 2>&1 || admin ip link delete "$name"
  if [ -d "/sys/class/net/$bridge/brif" ] && [ -z "$(ls "/sys/class/net/$bridge/brif")" ]; then
    admin ip link delete "$bridge"
  fi
}

settings() { # settings <kernel arguments> <folder>...: the small disk that makes a plain image this one server
  local args=$1 tree=$dir/tree folder size
  shift
  [[ $args != *\'* && $args != *$'\n'* ]] || die 'a kernel argument with a quote or a new line in it does not work'
  [ ! -d "$tree" ] || rm -r -- "$tree"
  mkdir -p "$tree"/{etc/netplan,etc/ssh,root/.ssh,disk}
  cp "$dir"/ssh_host_ed25519_key "$dir"/ssh_host_ed25519_key.pub "$tree/etc/ssh/"
  cp "$state/key.pub" "$tree/root/.ssh/authorized_keys"
  echo "$name" > "$tree/etc/hostname"
  printf '127.0.0.1 localhost\n127.0.1.1 %s\n' "$name" > "$tree/etc/hosts"
  cat > "$tree/etc/netplan/50-ayw.yaml" << YAML
network:
  version: 2
  ethernets:
    outside: {match: {macaddress: "$(mac 0)"}, addresses: [$address/24]}
    internet: {match: {macaddress: "$(mac 1)"}, dhcp4: true}
YAML
  chmod 600 "$tree/etc/netplan/50-ayw.yaml" "$tree/etc/ssh/ssh_host_ed25519_key" "$tree/root/.ssh/authorized_keys"
  chmod 700 "$tree/root/.ssh"
  tar -C "$tree" --owner=0 --group=0 --numeric-owner --sort=name --mtime=@0 -cf "$tree/disk/files.tar" etc root
  for folder in "$@"; do
    # A tar file is a row of parts: what comes later lies over what came before.
    tar -C "$folder" --owner=0 --group=0 --numeric-owner --sort=name -rf "$tree/disk/files.tar" .
  done
  sha256sum < "$tree/disk/files.tar" > "$tree/disk/files.sha256"
  printf "set ayw_args='%s'\n" "$args" > "$tree/disk/args.cfg"
  size=$(($(du -sk "$tree/disk" | cut -f1) * 11 / 10 + 1024))
  [ ! -f "$dir/settings.img" ] || rm -- "$dir/settings.img"
  truncate -s "${size}K" "$dir/settings.img"
  mke2fs -q -t ext2 -L AYW -d "$tree/disk" "$dir/settings.img"
  rm -r -- "$tree"
}

mac() { printf '52:54:%02x:%02x:00:%02x' "$1" "$net" "$n"; }

start() { # start <disk>
  : > "$dir/qemu.txt"
  # logappend: what an earlier Linux said last stays in the file. The clock runs through a restart into a second Linux.
  # shellcheck disable=SC2086 # more_qemu is a list of words
  "$qemu" -name "$name" -machine q35,accel=kvm -cpu "$cpu" -smp "$cpus" -m "$mem" -nodefaults -display none \
    -daemonize -pidfile "$dir/qemu.pid" -D "$dir/qemu.txt" -qmp "unix:$dir/qmp,server=on,wait=off" \
    -chardev "socket,id=console,path=$dir/console,server=on,wait=off,logfile=$dir/console.txt,logappend=on" -serial chardev:console \
    -drive "file=$1,if=virtio,discard=unmap" -drive "file=$dir/settings.img,if=virtio,format=raw,readonly=on" \
    -netdev "tap,id=outside,ifname=$name,script=no,downscript=no" -device "virtio-net-pci,netdev=outside,mac=$(mac 0)" \
    -netdev user,id=internet -device "virtio-net-pci,netdev=internet,mac=$(mac 1)" $more_qemu 9>&-
}

stopped() { # stopped <seconds>: did it end by itself in this time?
  local end=$((SECONDS + $1))
  while running; do
    [ "$SECONDS" -lt "$end" ] || return 1
    sleep 0.2
  done
}

stop() { # stop [--hard]
  if running; then
    if [ "${1:-}" = --hard ] || ! qmp system_powerdown || ! stopped 40; then
      qmp quit || kill "$(cat "$dir/qemu.pid")"
      stopped 10 || die 'it does not stop'
    fi
  fi
  unplug
}

inside() { # what is done in the server to install virtax: https://docs.virtax.dev/setup/install/one-server
  cat << 'INSIDE'
set -euo pipefail
set_up() {
address=$1 version=$2 from=$3 guest=$4
card=$(ip -j address | jq -r --arg at "$address" '.[] | select(any(.addr_info[]; .local == $at)) | .ifname')
mkdir -m 700 /root/cluster
cd /root/cluster
# The installer runs here and logs in to this same server, as it would from an administrator's computer.
ssh-keygen -q -t ed25519 -N '' -f /root/.ssh/id_ed25519
cat /root/.ssh/id_ed25519.pub >> /root/.ssh/authorized_keys
ssh-keyscan -t ed25519 "$address" > /root/.ssh/known_hosts 2> /dev/null
echo 'net.ipv4.conf.all.rp_filter = 2' > /etc/sysctl.d/90-virtax.conf
sysctl -q --system > /dev/null
curl -fsS -o SHA256SUMS "$from/releases/$version/SHA256SUMS"
curl -fsS -o virtax-install-linux-x86_64 "$from/releases/$version/virtax-install-linux-x86_64"
grep ' virtax-install-linux-x86_64$' SHA256SUMS | sha256sum --check --quiet
mv virtax-install-linux-x86_64 virtax-install
chmod 755 virtax-install
./virtax-install init --example single-node > /dev/null
sed -i "s,^url = .*,url = \"$from\",; s/^version = .*/version = \"$version\"/; s/ubuntu@192\.0\.2\.10/root@$address/
  s/192\.0\.2\.10/$address/g; s/^outside = .*/outside = \"$card\"/; s/^size = \"64GiB\"/size = \"8GiB\"/" cluster.toml
./virtax-install up cluster.toml > install.txt 2>&1 || { tail -5 install.txt | cut -c1-300 >&2; exit 1; }
curl -fsS "$from/install-vx.sh" | VIRTAX_BASE_URL=$from VIRTAX_VERSION=$version VIRTAX_INSTALL_DIR=/usr/local/lib/vx sh > /dev/null
# The key of the cluster stays in this one folder of the server; the tool reads it when it is called.
cat > /usr/local/bin/vx << VX
#!/bin/sh
VIRTAX_API=$address VIRTAX_API_KEY=\$(cat /root/cluster/.virtax-state/api-key) exec /usr/local/lib/vx/vx "\$@"
VX
chmod 755 /usr/local/bin/vx
for _ in $(seq 120); do [ "$(vx node list 2> /dev/null | grep -c alive)" -lt 2 ] || break; sleep 0.5; done
disk=$(vx disk from-image "$guest" --name python --json | jq -r .id)
timeout 200 vx disk wait "$disk" > /dev/null
echo "$disk" > /root/python.disk
}
# Read as a whole before it runs, and without this text as its input: a program in it would eat the rest.
set_up "$@" < /dev/null
INSIDE
}

# The guest that the tests use. It is fetched while virtax is installed, so that a round needs no internet.
guest=docker.io/library/python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc

install_virtax() { # install_virtax <folder from image.sh> <disk to make>
  local version web port began=$SECONDS
  version=$(ls "$1/releases")
  serve "$1" "$dir/web.txt" || die "the release is not handed out, see $dir/web.txt"
  # shellcheck disable=SC2064 # this very process
  trap "kill $web 2> /dev/null || true" EXIT
  say 'installing virtax, a minute or two'
  start "$dir/new.qcow2"
  ready bare
  # 10.0.2.2 is this computer's own loopback as the server sees it, so nothing is open to a network.
  inside | login 5 "bash -s -- $address $version http://10.0.2.2:$port $guest" || die 'virtax was not installed'
  login 5 'systemctl poweroff' 2> /dev/null || true
  stopped 60 || die 'it does not shut down after the installation'
  kill "$web"
  trap - EXIT
  mv "$dir/new.qcow2" "$2"
  say "virtax is installed, after $((SECONDS - began)) s"
}

up() {
  local virtax=release append='' fresh='' base from='' id=none below made folders=() options="$*"
  mem=6144 cpus=4 cpu=host,migratable=off,+invtsc more_qemu=''
  while [ $# -gt 0 ]; do
    [ "$1" = --fresh ] || [ $# -ge 2 ] || usage
    case $1 in
      --fresh) fresh=1; shift; continue ;;
      --mem) mem=$2 ;;
      --cpus) cpus=$2 ;;
      --virtax) virtax=$2 ;;
      --append) append=$2 ;;
      --files) [ -d "$2" ] || die "$2 is not a folder"; folders+=("$2") ;;
      --cpu) cpu=$2 ;;
      --qemu) more_qemu=$2 ;;
      *) usage ;;
    esac
    shift 2
  done
  if running; then
    [ -z "$fresh" ] || die 'it runs: down first, then up with --fresh'
    [ "$options" = "$(cat "$dir/options")" ] || die "it runs with other options ($(cat "$dir/options")): down first"
    say "it runs already, made from $(basename "$(cat "$dir/disk.from")" .qcow2)"
    return
  fi
  need "$qemu" qemu-system-x86; need qemu-img qemu-utils; need python3 python3; need mke2fs e2fsprogs; need ip iproute2
  need ssh openssh-client; need curl curl
  [ -w /dev/kvm ] || die '/dev/kvm is missing or not ours to open'
  grep -qE '^(1|Y)' /sys/module/kvm_{amd,intel}/parameters/nested 2> /dev/null || die 'KVM inside KVM is switched off here'
  [ "${#dir}" -le 95 ] || die "the path $dir is too long for a socket"

  own_folder "$state"
  own_folder "$dir"
  exec 9> "$dir/lock"
  flock -n 9 || die 'somebody else is starting it right now'
  [ -f "$state/key" ] || ssh-keygen -q -t ed25519 -N '' -C ayw -f "$state/key"
  if [ ! -f "$dir/known_hosts" ]; then
    ssh-keygen -q -t ed25519 -N '' -C "$name" -f "$dir/ssh_host_ed25519_key"
    printf '%s %s\n' "$address" "$(cut -d' ' -f1,2 "$dir/ssh_host_ed25519_key.pub")" > "$dir/known_hosts"
  fi
  base=$(bash "$here/image.sh" base)
  below=$base
  # A disk only fits the very bytes that it was laid over. The same recipe made again gives other bytes.
  made=$(cat "$base.sha256")
  network
  if [ "$virtax" != none ]; then
    from=$(bash "$here/image.sh" virtax "$virtax")
    id=$(basename "$from")
    # Everything that decides what the installed disk holds is in its name, so an old one is never taken for a new one.
    below=$dir/installed-$id.$(printf '%s %s %s' "$made" "$guest" "$(inside)" | sha256sum | cut -c1-12).qcow2
  fi
  if [ -z "$fresh" ] && [ -f "$dir/disk.qcow2" ] && [ "$(cat "$dir/disk.from" "$dir/disk.over")" != "$below"$'\n'"$made" ]; then
    die "its disk was made from $(basename "$(cat "$dir/disk.from")" .qcow2), and not from what was asked for now: say --fresh to throw it away"
  fi
  printf '%s\n' "$options" > "$dir/options"
  if [ ! -f "$below" ]; then
    qemu-img create -q -f qcow2 -F qcow2 -b "$base" "$dir/new.qcow2"
    settings ''
    install_virtax "$from" "$below"
  fi
  if [ -n "$fresh" ] || [ ! -f "$dir/disk.qcow2" ]; then
    qemu-img create -q -f qcow2 -F qcow2 -b "$below" "$dir/disk.qcow2"
    echo "$below" > "$dir/disk.from"
    echo "$made" > "$dir/disk.over"
  fi
  settings "$append" "${folders[@]}"
  start "$dir/disk.qcow2"
  ready
  say "it is up at $address, virtax: $id"
}

crash() {
  local by=sysrq restart='' from boot at end line
  while [ $# -gt 0 ]; do
    [ $# -ge 2 ] || usage
    case $1 in
      --by) by=$2 ;;
      --restart) restart=$2 ;;
      *) usage ;;
    esac
    shift 2
  done
  running || die 'it does not run'
  boot=$(login 5 "${restart:+sysctl -qw kernel.panic=$restart;} sysctl -qw kernel.unknown_nmi_panic=1; cat /proc/sys/kernel/random/boot_id")
  from=$(stat -c %s "$dir/console.txt")
  at=$(now)
  case $by in
    # The login never ends in order: its server is gone. So it is cut after two seconds.
    sysrq) timeout 2 ssh -i "$state/key" -o BatchMode=yes -o UserKnownHostsFile="$dir/known_hosts" -o LogLevel=QUIET \
      "root@$address" 'echo c > /proc/sysrq-trigger' > /dev/null 2>&1 < /dev/null & ;;
    nmi) qmp inject-nmi ;;
    *) usage ;;
  esac
  end=$((SECONDS + 20))
  until line=$(grep -am1 'Kernel panic' <(tail -c "+$((from + 1))" "$dir/console.txt" | tr -d '\r')); do
    [ "$SECONDS" -lt "$end" ] || die "no panic on its console after 20 s"
    sleep 0.05
  done
  # A planted crash, and it says so. Times are CLOCK_MONOTONIC_RAW of this computer in nanoseconds.
  printf 'planted=%s\nasked_ns=%s\nconsole_from=%s\nboot_before=%s\npanic=%s\n' "$by" "$at" "$from" "$boot" "$line"
}

console() {
  local from=0 send
  [ -f "$dir/console.txt" ] || die 'it never ran'
  case ${1:-} in
    '') cat "$dir/console.txt" ;;
    --size) stat -c %s "$dir/console.txt" ;;
    --from) from=$2; if [ "${3:-}" = --follow ]; then tail -f -c "+$((from + 1))" "$dir/console.txt"; else tail -c "+$((from + 1))" "$dir/console.txt"; fi ;;
    --follow) tail -f "$dir/console.txt" ;;
    --send)
      send=$2
      python3 -I -c 'import socket, sys; s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); s.sendall((sys.argv[2] + "\n").encode())' "$dir/console" "$send"
      ;;
    *) usage ;;
  esac
}

show() {
  echo "address=$address"
  echo "bridge=$bridge"
  echo "folder=$dir"
  echo "console=$dir/console.txt"
  if running; then echo "pid=$(cat "$dir/qemu.pid")"; else echo 'pid='; fi
  echo "disk_from=$(basename "$(cat "$dir/disk.from" 2> /dev/null || echo none)" .qcow2)"
}

case $what in
  up) up "$@" ;;
  crash) crash "$@" ;;
  wait) ready ;;
  console) console "$@" ;;
  ssh) login 5 "$@" ;;
  show) show ;;
  down) stop "$@" ;;
  forget)
    stop --hard
    [ ! -d "$dir" ] || rm -r -- "$dir"
    ;;
  *) usage ;;
esac
