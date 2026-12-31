#!/usr/bin/env bash
# A test server that may die: a virtual computer with Ubuntu 24.04, Linux 7.0 and real virtax on one node. Which release: virtax.txt.
# It needs an x86-64 Linux computer with KVM. What runs on that computer is outside of the server: it sees the server
# only over the network and over its serial console, and it stays alive when the server's Linux crashes.
#
#   server.sh up <n> [options]        make it if it is new, start it, wait until virtax answers. One that runs already with
#                                     the same options is left alone; with others, or with --fresh, this stops with an error.
#       --mem <MiB>                   memory (AYW_MEM, or 6144)
#       --cpus <n>                    processors (4)
#                                     AYW_POOL is the size of virtax's pool (8GiB), for a server with more than a few disks
#       --virtax release|none|ours|<dir>   the makers' own build (as is), no virtax, our build, or one that you made:
#                                     see image.sh for what <dir> holds
#       --add "<packages>"            also install these Ubuntu packages, as of the day that image.sh names: --add kdump-tools
#       --append "<arguments>"        more kernel arguments, taken as they are: --append 'memmap=2G!4G crashkernel=512M',
#                                     --append mitigations=off. Of two crashkernel= the last one counts, and that is this
#                                     one, but a size with ,high loses to any without, as the package kdump-tools adds it
#       --files <dir>                 lay this folder over / before the system starts (owner root); may be given again
#       --fresh                       throw the disk away and start from the state right after the installation
#       --cpu <model>                 processor for qemu (host,+invtsc)
#       --shadow-stacks               leave nousershstk out. It is on the kernel line because a QEMU that does not know shadow
#                                     stacks can hand them on by half: then the server dies, also one that has nothing to do
#       --qemu "<arguments>"          more arguments for qemu
#   server.sh virtax <n> release|<dir>  virtax-install up once more in the running server, with this virtax. This is the way for
#                                     a changed program, unit or module, as an owner would do it; nothing is copied in by hand
#   server.sh crash <n> [options]     a real panic of its Linux. What happens then is the server's own matter: nothing is
#                                     forced from outside. A loaded second Linux takes over; else it restarts or stays dead.
#       --by sysrq|nmi                through its own /proc/sysrq-trigger, or by an interrupt from outside, without a login
#       --by memory:<p>:<address>     processor <p> finds the memory at this address broken beyond repair (a machine check)
#       --by change:<version>         no crash: it is told to go over to that Linux (raise patch), and what it says to that is in
#                                     change.txt beside its console. This waits until the other Linux begins
#       --restart <seconds>           set kernel.panic to this before (Linux' own default is 0: stay dead). Needs a login
#       --boot <id>                   its boot id, read by the caller. Then no login comes right before the order, which needs
#                                     the processors that the server's machines need. Not together with --restart
#   server.sh wait <n>                wait until it can be logged in to and, if virtax is on it, both nodes are alive
#   server.sh console <n>             the serial console from the start on; every Linux that ran on it is in there
#       --size                        only how many bytes there are now
#       --from <byte>                 only what came after this byte
#       --follow                      go on printing
#       --send "<text>"               type a line into it
#   server.sh faults <n> [--from <byte>]  the lines on its console, since its last start or after this byte, that say: it died
#                                     of the computer under it. If there are any this ends with 3, and what was measured on
#                                     it counts neither for nor against anything
#   server.sh ssh <n> [command]       as root; standard input and exit code go through. vx is ready to use there
#   server.sh show <n>                address, process, console file, versions: one name=value per line
#   server.sh session <n> <command...>   runs the command, and until it ends nobody else can start, change, crash, stop or
#                                     delete this server
#   server.sh there <n>               which parts of a server with virtax as published are here: base <path>, virtax, installed
#   server.sh down <n> [--hard]       shut it down, with --hard pull the plug. The disk stays.
#   server.sh forget <n>              the same, and the disk goes too
#
# The switches of KVM are as virtax's installer sets them (/etc/modprobe.d/99-virtax-*.conf). It asks for AVIC on AMD, but
# KVM shows no AVIC to a virtual computer: what depends on it has to be tried on a real one.
#
# AYW_STATE   disks, consoles and keys of the servers (default: ~/.local/state/as-you-were). Keep it out of any repository;
#             it has to be ours alone.
# AYW_CACHE   what they are made from, see image.sh
# AYW_RANGE   the first two parts of their addresses: 192.168, or 198.18, which is kept for tests of networks (RFC 2544) and
#             is less likely in a home: ./try takes that one, and looks first whether somebody uses it
# AYW_NET     third part of their addresses (88): server n is 192.168.<net>.<10+n> on the bridge ayw<net>. Whoever
#             works beside others on one computer takes a number of their own; then nothing is shared.
# AYW_MEM     memory of a server in MiB, where --mem does not say it
# QEMU        another qemu-system-x86_64
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
state=${AYW_STATE:-${XDG_STATE_HOME:-$HOME/.local/state}/as-you-were}
net=${AYW_NET:-88} range=${AYW_RANGE:-192.168}
qemu=${QEMU:-qemu-system-x86_64}

say() { printf 'server %s: %s\n' "${n:-}" "$*" >&2 || true; } # ignored: whoever reads this may be gone, and the work goes on
# shellcheck source=/dev/null
. "$here/common.sh"
state=$(whole "$state")
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/server.sh" >&2; exit 2; }
admin() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi; }
now() { python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))'; }

[ $# -ge 2 ] || usage
what=$1 n=$2
shift 2
[[ $n =~ ^[1-9][0-9]?$ ]] || { n=''; die 'the number of a server is 1 to 99'; }
[[ $net =~ ^[0-9]{1,3}$ ]] && [ "$net" -le 255 ] || die 'AYW_NET is a number up to 255'
case $range in
  192.168) bridge=ayw$net ;;
  198.18) bridge=aywt$net ;;
  *) die 'AYW_RANGE is 192.168 or 198.18' ;;
esac
name=$bridge-$n
address=$range.$net.$((10 + n))
dir=$state/$name
if [ -e "$state" ] || [ -L "$state" ]; then own_folder "$state"; fi
[ ! -L "$dir" ] || die "$dir is a link"

alive=''
running() { # Does our server run, and as which process (alive)? When nobody can say that, all ends here, and nothing is stopped or deleted.
  local code=0
  alive=$(python3 -I "$here/alive.py" "$dir") || code=$?
  case $code in
    0) return 0 ;;
    3) return 1 ;;
    *) die 'whether it runs cannot be said, so nothing was stopped or deleted' ;;
  esac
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
  # In the foreground: else it has a process group of its own, and Ctrl+C does not reach it.
  # shellcheck disable=SC2086 # three words, or none
  ${limit:+timeout --foreground $limit} ssh -i "$state/key" -o BatchMode=yes -o ConnectTimeout="$wait" -o ServerAliveInterval=5 -o ServerAliveCountMax=3 \
    -o UserKnownHostsFile="$dir/known_hosts" -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=yes \
    -o IdentitiesOnly=yes -o LogLevel=ERROR "root@$address" "$@"
}

faults() { # faults [--from <byte>]: bit 0x40 of a page fault's error code is an access to a shadow stack
  local from found
  from=$(cat "$dir/begun" 2> /dev/null || echo 0)
  if [ $# -gt 0 ]; then [ "$1" = --from ] && [ $# = 2 ] || usage; from=$2; fi
  [ -f "$dir/console.txt" ] || die 'it never ran'
  # 1 is grep's word for: none. Whatever else goes wrong is no answer, and must not look like one.
  found=$(tail -c "+$((from + 1))" "$dir/console.txt" | tr -d '\r' | {
    grep -aE 'segfault at .* error [4-7c-f][0-9a-f] |control protection|Attempted to kill init! exitcode=0x0000008b' || [ $? = 1 ]
  }) || die "its console could not be read: $dir/console.txt"
  [ -n "$found" ] || return 0
  echo "$found"
  return 3
}

lost() { # lost <reason>: the end of a wait, with the reason behind it if the console knows one
  local found
  found=$(faults) || [ $? != 3 ] || die "INVALID, it died of shadow stack faults: $(head -1 <<< "$found")"
  die "$1, see $dir/console.txt"
}

ready() { # ready [bare]: wait until it answers; with virtax on its disk that means virtax too, unless this says bare
  local end=$((SECONDS + 180))
  until login 2 true 2> /dev/null; do
    running || lost 'it stopped running'
    [ "$SECONDS" -lt "$end" ] || lost 'no login after 180 s'
    sleep 0.5
  done
  [ -z "${1:-}" ] || return 0
  # Linux says that it does not know the word nousershstk, and still does what it says: it looks for it before it reads
  # the rest of the line. So it is not asked, but the processors are.
  if [ -n "$(cat "$dir/shadow" 2> /dev/null)" ]; then
    login 5 '! grep -qw user_shstk /proc/cpuinfo' || die 'it has shadow stacks, although it was told to have none (or it does not answer any more)'
  fi
  [[ $(cat "$dir/disk.from") == */installed-* ]] || return 0
  # shellcheck disable=SC2016 # the server puts these in
  login 5 'end=$((SECONDS + 120))
    until [ "$(timeout 5 vx node list 2> /dev/null | grep -c alive)" -ge 2 ]; do [ "$SECONDS" -lt "$end" ] || exit 1; sleep 0.5; done' ||
    lost 'virtax did not get both nodes alive in 120 s'
}

# What we make in the network carries our name, with the folder of its server. Whatever does not is left as it is.
mark=as-you-were
by=''
made_by() { # made_by <network card>: sets by to the mark that is on it, and to nothing if there is none, or no such card
  by=''
  [ -e "/sys/class/net/$1" ] || return 0
  by=$(cat "/sys/class/net/$1/ifalias" 2> /dev/null) || [ ! -e "/sys/class/net/$1" ] ||
    die "whose the network card $1 is cannot be read, so nothing was stopped or deleted"
}

cables() { # One at a time on this computer: or one server takes the bridge away while another puts its cable on it.
  exec 8< /sys/class/net
  flock -w 30 8 || die 'somebody holds the network of this computer for more than 30 s'
}

room() { # Nobody else here has these addresses. Or a bridge of ours cuts this computer off from its router, or from a VPN.
  local ours='' who
  made_by "$bridge"
  [ "$by" != "$mark" ] || ours=$bridge
  [ -n "$ours" ] || [ ! -e "/sys/class/net/$bridge" ] || die "the bridge $bridge is there, and it is not one of ours: take another AYW_NET"
  who=$(python3 -I "$here/free.py" "$range.$net.0/24" ${ours:+"$ours"}) ||
    die "the addresses $range.$net.0/24 are not free on this computer (${who:-it cannot say why}): take another AYW_NET"
}

card() { # card <name> <our mark> bridge|cable: a network card that gets its name last, when our mark is on it already
  local new
  half_made
  # Until then it has a name drawn by chance, which was written down before the card is there: so it is known also without a mark.
  new=ayw-$(od -An -N5 -tx1 /dev/urandom | tr -d ' \n')
  [ ! -e "/sys/class/net/$new" ] || die "there is a network card $new already, and we did not make it: start again"
  echo "$new" > "$dir/half-made"
  case $3 in
    bridge) admin ip link add "$new" type bridge ;;
    cable) admin ip tuntap add dev "$new" mode tap user "$(id -un)" ;;
  esac
  admin ip link set "$new" alias "$2"
  admin ip link set "$new" name "$1"
  rm -- "$dir/half-made"
}

half_made() { # takes away the card that a start left behind which broke off between the lines of card
  local new
  [ -f "$dir/half-made" ] || return 0
  new=$(cat "$dir/half-made")
  if [[ $new =~ ^ayw-[0-9a-f]{10}$ ]] && [ -e "/sys/class/net/$new" ]; then
    made_by "$new"
    case $by in
      '' | "$mark" | "$mark $dir") admin ip link delete "$new" ;;
      *) die "the network card $new has a mark that is not ours: look at it. Nothing was changed" ;;
    esac
  fi
  rm -- "$dir/half-made"
}

network() { # the bridge and this server's cable, in the network that we stand in
  cables
  room
  if [ ! -e "/sys/class/net/$bridge" ]; then
    card "$bridge" "$mark" bridge
  fi
  admin ip address replace "$range.$net.1/24" dev "$bridge"
  admin ip link set "$bridge" up
  if [ ! -e "/sys/class/net/$name" ]; then
    card "$name" "$mark $dir" cable
  else
    made_by "$name"
    [ "$by" = "$mark $dir" ] || die "the cable $name belongs to somebody else ($by): take another number or another AYW_NET"
  fi
  # Also when it was there before: a cable falls off a bridge that was removed in between.
  admin ip link set "$name" master "$bridge"
  admin ip link set "$name" up
  exec 8<&-
}

unplug() { # the cable, and the bridge after the last one: only what has our mark on it
  cables
  half_made
  made_by "$name"
  if [ "$by" = "$mark $dir" ]; then
    admin ip link delete "$name"
  fi
  made_by "$bridge"
  if [ "$by" = "$mark" ] && [ -z "$(ls "/sys/class/net/$bridge/brif")" ]; then
    admin ip link delete "$bridge"
  fi
  exec 8<&-
}

settings() { # settings <kernel arguments> <folder>...: the small disk that makes a plain image this one server
  local args=$1 tree=$dir/tree folder size
  shift
  [[ $args != *\'* && $args != *$'\n'* ]] || die 'a kernel argument with a quote or a new line in it does not work'
  [ ! -d "$tree" ] || rm -r -- "$tree"
  mkdir -p "$tree"/{etc/netplan,etc/ssh,etc/sysctl.d,root/.ssh,disk}
  # Else Ubuntu keeps the end of a program off the console, and Linux says only ten of them in 5 s: faults has to see all.
  # And an interrupt from outside has to end in a panic also when no login works any more, see crash.
  printf 'kernel.printk = 7 4 1 7\nkernel.printk_ratelimit = 0\nkernel.unknown_nmi_panic = 1\n' > "$tree/etc/sysctl.d/99-ayw-console.conf"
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
  # GRUB shows a menu inside of its menu only what is exported, and an older kernel that was chosen is started from there.
  printf "set ayw_args='%s'\nexport ayw_args\n" "$args" > "$tree/disk/args.cfg"
  size=$(($(du -sk "$tree/disk" | cut -f1) * 11 / 10 + 1024))
  [ ! -f "$dir/settings.img" ] || rm -- "$dir/settings.img"
  truncate -s "${size}K" "$dir/settings.img"
  mke2fs -q -t ext2 -L AYW -d "$tree/disk" "$dir/settings.img"
  rm -r -- "$tree"
}

mac() { printf '52:54:%02x:%02x:00:%02x' "$1" "$net" "$n"; }

start() { # start <disk>
  stat -c %s "$dir/console.txt" > "$dir/begun" 2> /dev/null || echo 0 > "$dir/begun"
  : > "$dir/qemu.txt"
  # Without the internet its Linux asks for names again and again, and QEMU keeps a socket for each of these questions for
  # minutes. With the usual 1024 files none was left after four minutes, and nobody could give QEMU an order any more.
  ulimit -n "$(ulimit -Hn)"
  # logappend: what an earlier Linux said last stays in the file. The clock runs through a restart into a second Linux.
  # shellcheck disable=SC2086 # more_qemu is a list of words
  "$qemu" -name "$name" -machine q35,accel=kvm -cpu "$cpu" -smp "$cpus" -m "$mem" -nodefaults -display none \
    -daemonize -pidfile "$dir/qemu.pid" -D "$dir/qemu.txt" -qmp "unix:$dir/qmp,server=on,wait=off" \
    -chardev "socket,id=console,path=$dir/console,server=on,wait=off,logfile=$dir/console.txt,logappend=on" -serial chardev:console \
    -drive "file=$1,if=virtio,discard=unmap" -drive "file=$dir/settings.img,if=virtio,format=raw,readonly=on" \
    -netdev "tap,id=outside,ifname=$name,script=no,downscript=no" -device "virtio-net-pci,netdev=outside,mac=$(mac 0)" \
    -netdev user,id=internet -device "virtio-net-pci,netdev=internet,mac=$(mac 1)" $more_qemu 6>&- 9>&-
}

stopped() { # stopped <seconds>: did it end by itself in this time?
  local end=$((SECONDS + $1))
  while running; do
    [ "$SECONDS" -lt "$end" ] || return 1
    sleep 0.2
  done
}

hold() { # hold <seconds to wait>: whoever starts a server, changes it, stops it or deletes it has its lock, one at a time
  exec 9> "$dir/lock"
  flock -w "$1" 9 || die 'somebody else is starting or changing it right now: wait for that, or stop it'
  # Between the two lines above the folder may have been deleted and made again. Then this is not its lock any more.
  [ "$dir/lock" -ef /dev/fd/9 ] || die 'somebody else has just deleted it right now: try again'
}

in_use() {
  local who
  who=$(cat "$dir.session")
  die "$name is in use (${who:-a command of server.sh}): wait until that ends, or stop it. Nothing was changed"
}

alone() { # nobody has this server for a whole session, or we are in that session
  [ -d "$state" ] || return 0
  if [ "${AYW_SESSION:-}" = "$dir" ]; then
    # The word alone is not enough: that session may have ended, and another one may have begun.
    [ /dev/fd/6 -ef "$dir.session" ] && flock -n 6 && return
    die "the session that this belongs to does not have $name any more. Nothing was changed"
  fi
  exec 6>> "$dir.session"
  flock -n -s 6 || in_use
}

session() { # session <command...>
  local code=0
  [ $# -gt 0 ] || usage
  own_folder "$state"
  exec 6>> "$dir.session"
  flock -n 6 || in_use
  echo "process $$, since $(date -u +%T) UTC" > "$dir.session"
  # The lock is open as 6 in the command and in all that it starts, so it is held until the last of them has ended, also when
  # this one here is killed. Only what may run on after them is started without it: the server above all.
  AYW_SESSION=$dir "$@" || code=$?
  : > "$dir.session"
  exit "$code"
}

pair() { # pair <file> <name>: a key with its public half. Both are whole when they get their names, the secret one last
  [ "$(ssh-keygen -y -P '' -f "$1" 2> /dev/null | cut -d' ' -f1,2)" = "$(cut -d' ' -f1,2 "$1.pub" 2> /dev/null)" ] && [ -s "$1.pub" ] && return
  rm -f -- "$1.new" "$1.new.pub"
  ssh-keygen -q -t ed25519 -N '' -C "$2" -f "$1.new" < /dev/null
  sync "$1.new" "$1.new.pub"
  mv -f "$1.new.pub" "$1.pub"
  mv -f "$1.new" "$1"
}

stop() { # stop [--hard]
  if running; then
    if [ "${1:-}" = --hard ] || ! qmp system_powerdown || ! stopped 40; then
      # Its door for that is gone when somebody deleted the folder below it.
      { [ -S "$dir/qmp" ] && qmp quit; } || { running && kill "$alive"; } || true # ignored: the next line looks whether it stopped
      stopped 10 || die 'it does not stop'
    fi
  fi
  unplug
}

inside() { # what is done in the server to install virtax: https://docs.virtax.dev/setup/install/one-server
  cat << 'INSIDE'
set -euo pipefail
address=$2 version=$3 from=$4 guest=$5 script=$6 pool=$7 packages=${8:-}
installer() { # from the release that is handed out, checked as the docs say
curl -fsS -o SHA256SUMS "$from/releases/$version/SHA256SUMS"
curl -fsS -o virtax-install-linux-x86_64 "$from/releases/$version/virtax-install-linux-x86_64"
grep ' virtax-install-linux-x86_64$' SHA256SUMS | sha256sum --check --quiet
mv virtax-install-linux-x86_64 virtax-install
chmod 755 virtax-install
}
up() {
sed -i "s,^url = .*,url = \"$from\",; s/^version = .*/version = \"$version\"/" cluster.toml
./virtax-install up cluster.toml > install.txt 2>&1 || { tail -5 install.txt | cut -c1-300 >&2; exit 1; }
curl -fsS -o install-vx.sh "$from/install-vx.sh"
echo "$script  install-vx.sh" | sha256sum --check --quiet
VIRTAX_BASE_URL=$from VIRTAX_VERSION=$version VIRTAX_INSTALL_DIR=/usr/local/lib/vx sh install-vx.sh > /dev/null
}
again() {
cd /root/cluster
installer
up
}
add() {
[ -n "$packages" ] || return 0
export DEBIAN_FRONTEND=noninteractive
apt-get -qq update
apt-get -qq install --no-install-recommends $packages > /dev/null
}
new() {
[ "$version" != none ] || { add; return; }
card=$(ip -j address | jq -r --arg at "$address" '.[] | select(any(.addr_info[]; .local == $at)) | .ifname')
mkdir -m 700 /root/cluster
cd /root/cluster
# The installer runs here and logs in to this same server, as it would from an administrator's computer.
ssh-keygen -q -t ed25519 -N '' -f /root/.ssh/id_ed25519
cat /root/.ssh/id_ed25519.pub >> /root/.ssh/authorized_keys
ssh-keyscan -t ed25519 "$address" > /root/.ssh/known_hosts 2> /dev/null
echo 'net.ipv4.conf.all.rp_filter = 2' > /etc/sysctl.d/90-virtax.conf
sysctl -q --system > /dev/null
installer
./virtax-install init --example single-node > /dev/null
sed -i "s/ubuntu@192\.0\.2\.10/root@$address/
  s/192\.0\.2\.10/$address/g; s/^outside = .*/outside = \"$card\"/; s/^size = \"64GiB\"/size = \"$pool\"/" cluster.toml
up
# The key of the cluster stays in this one folder of the server; the tool reads it when it is called.
cat > /usr/local/bin/vx << VX
#!/bin/sh
VIRTAX_API=$address VIRTAX_API_KEY=\$(cat /root/cluster/.virtax-state/api-key) exec /usr/local/lib/vx/vx "\$@"
VX
chmod 755 /usr/local/bin/vx
for _ in $(seq 120); do [ "$(vx node list 2> /dev/null | grep -c alive)" -lt 2 ] || break; sleep 0.5; done
for turn in "60 $guest" "240 $guest"; do
  read -r seconds places <<< "$turn"
  for place in $places; do
    began=$SECONDS
    disk=$(vx disk from-image "$place" --name python --json | jq -r .id)
    if timeout "$seconds" vx disk wait "$disk" > /dev/null; then break 2; fi
    echo "the image for the machine did not come from ${place%%/*} in $((SECONDS - began)) s" >&2
    vx disk remove "$disk" > /dev/null || echo "the disk $disk could not be removed" >&2
    disk=''
  done
done
[ -n "$disk" ] || { echo "the image for the machine came from none of these: $guest" >&2; exit 1; }
echo "$disk" > /root/python.disk
add
}
# Read as a whole before it runs, and without this text as its input: a program in it would eat the rest.
"$1" < /dev/null
INSIDE
}

# The guest that the tests use. It is fetched while virtax is installed, so that a round needs no internet. Three places have
# it, the same one by its hash: the first that brings it is taken.
guest=python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc
guest="docker.io/library/$guest public.ecr.aws/docker/library/$guest mirror.gcr.io/library/$guest"

# It goes into a command line and into a file of settings.
pool=${AYW_POOL:-8GiB}
[[ $pool =~ ^[1-9][0-9]*GiB$ ]] || { echo "AYW_POOL is not a size like 8GiB: $pool" >&2; exit 2; }

web='' unfinished='' limit=''
tidy() { # at every end: no web server is left, and no server that is not finished
  [ -z "$web" ] || kill "$web" 2> /dev/null || true # ignored: it may have ended by itself
  [ -z "$unfinished" ] || stop --hard
}
trap tidy EXIT

run_inside() { # run_inside new|again <folder from image.sh, or none> [packages]
  local version=none port=0 script
  if [ "$2" != none ]; then
    version=$(ls "$2/releases")
    serve "$2" "$dir/web.txt" || die "the release is not handed out, see $dir/web.txt"
  fi
  # 10.0.2.2 is this computer's own loopback as the server sees it, so nothing is open to a network.
  script=$(sha256sum < "$here/../../virtax/release/install-vx.sh" | cut -d' ' -f1)
  inside | limit=1200 login 5 "bash -s -- $1 $address $version http://10.0.2.2:$port '$guest' $script $pool '${3:-}'" ||
    { [ $? != 124 ] || lost 'the installation was not finished after 20 minutes'; lost 'the installation failed'; }
  if [ -n "$web" ]; then
    kill "$web"
    web=''
  fi
}

lay_in() { # lay_in <folder from image.sh, or none> <packages> <disk to make>
  local began=$SECONDS
  say 'installing, a minute or two'
  start "$dir/new.qcow2"
  ready bare
  run_inside new "$1" "$2"
  login 5 'systemctl poweroff' 2> /dev/null || true # ignored: the connection ends with the server, and the next line looks whether it stopped
  stopped 60 || die 'it does not shut down after the installation'
  sha256sum < "$dir/new.qcow2" > "$3.sha256"
  # On the disk before it gets its name, or a power cut leaves a finished name without what belongs to it.
  sync "$dir/new.qcow2" "$3.sha256"
  mv "$dir/new.qcow2" "$3"
  say "installed, after $((SECONDS - began)) s"
}

renew() { # renew release|<folder with our build>
  local from
  [ $# = 1 ] || usage
  [ ! -d "$dir" ] || hold 5
  running || die 'it does not run'
  [[ $(cat "$dir/disk.from") == */installed-* ]] || die 'there is no virtax on it'
  from=$(bash "$here/image.sh" virtax "$1")
  run_inside again "$from"
  basename "$from" > "$dir/virtax"
  ready
  say "virtax-install up ended well, with $(basename "$from")"
}

installed() { # installed <kind and version> <hash of the base> [packages]
  # Everything that decides what the installed disk holds is in its name, so an old one is never taken for a new one.
  local id
  id=$(printf '%s %s %s %s %s' "$2" "$guest" "$pool" "${3:-}" "$(inside)" | sha256sum | cut -c1-12)
  echo "$dir/$1.$id.qcow2"
}

as_made() { [ -f "$1" ] && [ -f "$1.sha256" ] && sha256sum --check --quiet --status "$1.sha256" < "$1"; } # as_made <installed disk>

there() {
  local have base made disk release
  have=$(bash "$here/image.sh" there)
  echo "$have"
  base=$(sed -n 's/^base //p' <<< "$have")
  [ -n "$base" ] || return 0
  made=$(cat "$base.sha256")
  release=$(of_virtax version)
  disk=$(installed "installed-virtax-$release" "$made")
  ! as_made "$disk" || echo installed
}

up() {
  local virtax=release append='' add='' fresh='' base from=none id=none below made why kind=added folders=() options="$*${AYW_MEM:+ (AYW_MEM=$AYW_MEM)}"
  mem=${AYW_MEM:-6144} cpus=4 cpu=host,+invtsc more_qemu='' shadow=nousershstk
  while [ $# -gt 0 ]; do
    [[ $1 = --fresh || $1 = --shadow-stacks ]] || [ $# -ge 2 ] || usage
    case $1 in
      --fresh) fresh=1; shift; continue ;;
      --shadow-stacks) shadow=''; shift; continue ;;
      --mem) mem=$2 ;;
      --cpus) cpus=$2 ;;
      --virtax) virtax=$2 ;;
      --append) append=$2 ;;
      --add) [[ $2 =~ ^[a-z0-9][a-z0-9.+\ -]*$ ]] || die "not names of packages: $2"; add=$2 ;;
      --files) [ -d "$2" ] || die "$2 is not a folder"; folders+=("$2") ;;
      --cpu) cpu=$2 ;;
      --qemu) more_qemu=$2 ;;
      *) usage ;;
    esac
    shift 2
  done
  if running; then
    [ -z "$fresh" ] || die 'it runs: down first, then up with --fresh'
    [ -f "$dir/options" ] || die 'it runs, but its start did not end well: down first'
    [ "$options" = "$(cat "$dir/options")" ] || die "it runs with other options ($(cat "$dir/options")): down first"
    say "it runs already, made from $(basename "$(cat "$dir/disk.from")" .qcow2)"
    return
  fi
  need "$qemu" qemu-system-x86; need qemu-img qemu-utils; need python3 python3; need mke2fs e2fsprogs; need ip iproute2
  need ssh openssh-client; need curl curl
  may_kvm
  grep -qE '^(1|Y)' /sys/module/kvm_{amd,intel}/parameters/nested 2> /dev/null || die 'KVM inside KVM is switched off here'
  [ "${#dir}" -le 95 ] || die "the path $dir is too long for a socket"

  room
  own_folder "$state"
  alone
  own_folder "$dir"
  hold 0
  ! running || die 'somebody else has started it right now'
  # Several servers may start at once in a new folder: one of them makes the key, or ssh-keygen asks and waits for ever.
  exec 7< "$state"
  flock 7
  pair "$state/key" ayw
  exec 7<&-
  pair "$dir/ssh_host_ed25519_key" "$name"
  printf '%s %s\n' "$address" "$(cut -d' ' -f1,2 "$dir/ssh_host_ed25519_key.pub")" > "$dir/known_hosts"
  base=$(bash "$here/image.sh" base)
  below=$base
  # A disk only fits the very bytes that it was laid over. The same recipe made again gives other bytes.
  made=$(cat "$base.sha256")
  # From here on a start that breaks off, also by Ctrl+C, takes down again what it put up.
  unfinished=1
  network
  if [ "$virtax" != none ]; then
    from=$(bash "$here/image.sh" virtax "$virtax")
    id=$(basename "$from") kind=installed
  fi
  if [ "$from$add" != none ]; then
    below=$(installed "$kind-$id" "$made" "$add")
  fi
  if [ -z "$fresh" ] && [ -f "$dir/disk.qcow2" ] && [ "$(cat "$dir/disk.from" "$dir/disk.over")" != "$below"$'\n'"$made" ]; then
    die "its disk was made from $(basename "$(cat "$dir/disk.from")" .qcow2), and not from what was asked for now: say --fresh to throw it away"
  fi
  # The server's own disk is laid over this one and reads from it all the time. So it fits no other that is made later, and
  # with --fresh it goes first: or a start that breaks off now leaves it to the next one.
  if [ -z "$fresh" ] && [ -f "$dir/disk.qcow2" ] && [ ! -f "$below" ]; then
    die "the disk with virtax is not there any more, so nothing on this server can be trusted: say --fresh to make it again"
  fi
  if [ -n "$fresh" ] && [ -f "$dir/disk.qcow2" ]; then rm -- "$dir/disk.qcow2"; fi
  if [ "$below" != "$base" ] && [ -f "$below" ] && ! as_made "$below"; then
    # Two different things for whoever reads it: one is no fault of the disk.
    if [ -f "$below.sha256" ]; then
      why='the disk with virtax is not as it was made, so nothing on this server can be trusted'
    else
      why='the disk with virtax has no checksum beside it, as when an older version of these scripts made it, so it cannot be checked'
    fi
    [ -n "$fresh" ] || die "$why: say --fresh to make it again"
    say "$why: it is made again"
    rm -- "$below"
  fi
  # Written down at the end only: a start that broke off is not one that can be used.
  [ ! -f "$dir/options" ] || rm -- "$dir/options"
  if [ ! -f "$below" ]; then
    qemu-img create -q -f qcow2 -F qcow2 -b "$base" "$dir/new.qcow2"
    settings "$shadow"
    lay_in "$from" "$add" "$below"
  fi
  if [ -n "$fresh" ] || [ ! -f "$dir/disk.qcow2" ]; then
    qemu-img create -q -f qcow2 -F qcow2 -b "$below" "$dir/disk.qcow2"
    echo "$below" > "$dir/disk.from"
    echo "$made" > "$dir/disk.over"
    echo "$id" > "$dir/virtax"
  fi
  settings "$shadow $append" "${folders[@]}"
  echo "$shadow" > "$dir/shadow"
  say 'starting'
  start "$dir/disk.qcow2"
  ready
  [ "$virtax" = none ] || login 5 'python3 -I -' < "$here/kvm.py" || die 'no KVM inside of this server, so virtax cannot run a machine on it'
  printf '%s\n' "$options" > "$dir/options"
  unfinished=''
  say "it is up at $address, virtax: $(cat "$dir/virtax")"
}

crash() {
  local by=sysrq restart='' from boot='' at look yet end line planted order=''
  while [ $# -gt 0 ]; do
    [ $# -ge 2 ] || usage
    case $1 in
      --by) by=$2 ;;
      --restart) restart=$2 ;;
      --boot) boot=$2 ;;
      *) usage ;;
    esac
    shift 2
  done
  [ -z "$boot" ] || [ -z "$restart" ] || usage
  running || die 'it does not run'
  # The interrupt needs no login: a server that hangs has none. Then only its boot id is not known.
  [ -n "$boot" ] || boot=$(login 5 "${restart:+sysctl -qw kernel.panic=$restart;} cat /proc/sys/kernel/random/boot_id") ||
    { [ "$by$restart" = nmi ] && boot=unknown; } || die 'no login, so it cannot be told what to do'
  from=$(stat -c %s "$dir/console.txt")
  at=$(now)
  case $by in
    # The login never ends in order: its server is gone. So it is cut as soon as the panic is seen, and no later one gets it.
    sysrq) timeout 20 ssh -i "$state/key" -o BatchMode=yes -o UserKnownHostsFile="$dir/known_hosts" -o LogLevel=QUIET \
      "root@$address" 'echo c > /proc/sysrq-trigger' > /dev/null 2>&1 < /dev/null 6>&- & order=$! ;;
    nmi) qmp inject-nmi ;;
    # Bank 4 with a valid, enabled error that was not corrected, at a known address, after which nothing here is sure.
    memory:[0-9]*:0x*)
      IFS=: read -r _ line end <<< "$by"
      qmp human-monitor-command "{\"command-line\": \"mce $line 4 0xbe00000000000135 0x5 $end 0x8c\"}"
      ;;
    # It looks at everything and makes an image before it goes, which takes some seconds. It says why when it does not go.
    change:[0-9]*)
      timeout 200 ssh -i "$state/key" -o BatchMode=yes -o UserKnownHostsFile="$dir/known_hosts" -o LogLevel=QUIET \
        "root@$address" "/usr/lib/raise/raise patch --kernel $(printf %q "${by#change:}")" > "$dir/change.txt" 2>&1 < /dev/null 6>&- & order=$!
      ordered "$by" "$at" "$from" "$boot" "$order"
      return
      ;;
    *) usage ;;
  esac
  case $by in sysrq) planted='sysrq triggered crash' ;; nmi) planted=NMI ;; memory:*) planted='Fatal ' ;; esac
  end=$((SECONDS + 20))
  # The line is looked for while the server writes it. Half of it would read like another panic than the planted one.
  # When a look finds none, the panic came after the beginning of that look. The last of these is what can be said of its time.
  yet=$at
  until look=$(now); line=$(planted_end "$by" < <(tail -c "+$((from + 1))" "$dir/console.txt" | tr -d '\r\0')); do
    yet=$look
    [ "$SECONDS" -lt "$end" ] || die "no panic on its console after 20 s"
    sleep 0.05
  done
  [ -z "$order" ] || kill "$order" 2> /dev/null || true # ignored: it may have ended by itself
  # shellcheck disable=SC2154 # by_nmi is in common.sh
  [[ $line == *"Kernel panic - not syncing: $planted"* || $line == *"$by_nmi"* ]] || die "it panicked by itself, before the planted crash: $line"
  # A planted crash, and it says so. Times are CLOCK_MONOTONIC_RAW of this computer in nanoseconds.
  printf 'planted=%s\nasked_ns=%s\npanic_after_ns=%s\nconsole_from=%s\nboot_before=%s\npanic=%s\n' "$by" "$at" "$yet" "$from" "$boot" "$line"
}

ordered() { # ordered <change:version> <when> <from> <boot id> <process>: waits for the line with which it goes and for the next Linux
  local by=$1 at=$2 from=$3 boot=$4 order=$5 yet=$2 look line='' rest='' goes='virtax_host: this kernel goes over to the second one, as it was told to'
  # Without the last line: half of it can be there.
  until look=$(now); line=$(tail -c "+$((from + 1))" "$dir/console.txt" | tr -d '\r\0' | sed '$d' |
    awk -v goes="$goes" 'index($0, goes) && !found++'); [ -n "$line" ]; do
    yet=$look
    kill -0 "$order" 2> /dev/null || die "it did not go over: $(tail -c 1000 "$dir/change.txt")"
    sleep 0.02
  done
  # It can come back from there, and then it says so.
  until rest=$(tail -c "+$((from + 1))" "$dir/console.txt" | tr -d '\r\0' | sed "0,/$goes/d"); [[ $rest = *'Linux version '* ]]; do
    kill -0 "$order" 2> /dev/null || die "it did not go over: $(tail -c 1000 "$dir/change.txt")"
    sleep 0.05
  done
  kill "$order" 2> /dev/null || true # ignored: it may have ended by itself
  printf 'planted=change\nto=%s\nasked_ns=%s\npanic_after_ns=%s\nseen_ns=%s\nconsole_from=%s\nboot_before=%s\npanic=%s\n' "${by#change:}" "$at" "$yet" "$look" "$from" "$boot" "$line"
}

console() {
  local from=0
  [ -f "$dir/console.txt" ] || die 'it never ran'
  case ${1:-} in
    '') cat "$dir/console.txt" ;;
    --size) stat -c %s "$dir/console.txt" ;;
    --from) from=$2; if [ "${3:-}" = --follow ]; then tail -f -c "+$((from + 1))" "$dir/console.txt"; else tail -c "+$((from + 1))" "$dir/console.txt"; fi ;;
    --follow) tail -f "$dir/console.txt" ;;
    --send)
      # Bit by bit, as a serial line takes it. What is on the way when we hang up would be lost.
      python3 -I - "$dir/console" "$2" << 'PY'
import socket, sys, time
line = (sys.argv[2] + "\n").encode()
with socket.socket(socket.AF_UNIX) as s:
    s.connect(sys.argv[1])
    for i in range(0, len(line), 8):
        s.sendall(line[i:i + 8])
        time.sleep(0.02)
    time.sleep(0.5)
PY
      ;;
    *) usage ;;
  esac
}

show() {
  echo "address=$address"
  echo "bridge=$bridge"
  echo "folder=$dir"
  echo "console=$dir/console.txt"
  if running; then echo "pid=$alive"; else echo 'pid='; fi
  echo "virtax=$(cat "$dir/virtax" 2> /dev/null || echo none)"
  echo "disk_from=$(basename "$(cat "$dir/disk.from" 2> /dev/null || echo none)" .qcow2)"
}

case $what in virtax | crash | down | forget) alone ;; esac
# The codes of faults and ssh are what came out, and no failure of this script.
case $what in
  up) up "$@" ;;
  session) session "$@" ;;
  there) there ;;
  virtax) renew "$@" ;;
  crash) crash "$@" ;;
  wait) ready ;;
  console) console "$@" ;;
  faults) faults "$@" || exit ;;
  ssh) login 5 "$@" || exit ;;
  show) show ;;
  down)
    [ ! -d "$dir" ] || hold 5
    stop "$@"
    ;;
  forget)
    [ ! -d "$dir" ] || hold 5
    stop --hard
    if [ -d "$dir" ]; then
      # The word on who made it goes last. When this breaks off, ./try forget still knows what is left.
      find "$dir" -mindepth 1 -maxdepth 1 ! -name made-by-try -exec rm -r -- {} +
      rm -r -- "$dir"
    fi
    ;;
  *) usage ;;
esac
