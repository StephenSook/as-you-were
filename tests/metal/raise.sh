#!/usr/bin/env bash
# As You Were on this rented server, on which virtax.sh has put virtax: the kept areas, the start with them, and the second
# Linux. It runs on the server itself, as root, in a copy of this repository, and does what tests/rounds/next.sh does for a
# server of tests/qemu/server.sh. Usage, in this order:
#   raise.sh install <folder of programs> <region, GiB> <kept disk, GiB> [more words for raise/install/install.sh]
#   raise.sh start       this Linux ends and the next one starts with the kept areas. The watchdog is left running
#   raise.sh image       stops the watchdog, makes the second Linux' image and loads it
#   raise.sh remove      takes it all back. The memory comes back with the next restart
# <folder of programs> is what tests/qemu/release.sh made, unpacked. WATCHDOG is the time in seconds for the start (900).
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
to=/root/raise
die() { echo "$1" >&2; exit 1; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/raise.sh" >&2; exit 2; }
[ "$(id -u)" = 0 ] || die 'run this as root'

install_it() { # install_it <programs> <region> <kept disk> [words]
  local name programs=$1 region=$2 keep=$3
  shift 3
  [ -s "$programs/manifest.json" ] || die "$programs is not an unpacked release"
  [ ! -e "$to" ] || die "$to is there already"
  mkdir -p -- "$to/tree/raise/net" "$to/tree/virtax/worker/storage/systemd"
  cp -R "$repo/raise/install" "$repo/raise/image" "$to/tree/raise/"
  cp "$repo/raise/net/image.sh" "$repo/raise/net/raise-net.service" "$to/tree/raise/net/"
  cp "$repo/virtax/worker/storage/systemd/keep.conf" "$to/tree/virtax/worker/storage/systemd/"
  cp "$repo/tests/rounds/next/server.sh" "$programs"/raise/bin/* "$programs"/virtax-host-dkms_*_all.deb "$to/"
  for name in virtax-control virtax-worker virtax-vmm virtax-ingress; do
    cmp -- "$programs/$name" "/usr/local/bin/$name" || die "this server runs another $name"
    cp "$programs/$name" "$to/"
  done
  bash "$to/tree/raise/install/list.sh" "$to"
  bash "$to/tree/raise/install/install.sh" --region "$region" --keep "$keep" --programs "$to" "$@"
  bash "$to/server.sh" settings
  # The second Linux gets the drivers of the watchdogs that are there when it is loaded, and takes them over. One that
  # comes later would strike in the middle of a comeback. Ubuntu loads none of these drivers by itself.
  mkdir -p /etc/systemd/system/raise-arm.service.d
  printf '[Service]\nExecStartPre=/sbin/modprobe sp5100_tco\n' > /etc/systemd/system/raise-arm.service.d/watchdog.conf
  systemctl daemon-reload
}

start() {
  bash "$here/virtax.sh" keep
  # Before anything that stops a card. The driver of the watchdog does not know that it runs, so nothing here stops it.
  python3 -I "$here/watchdog.py" restart "${WATCHDOG:-900}"
  bash /usr/lib/raise/start.sh
}

image() {
  python3 -I "$here/watchdog.py" off
  bash /usr/lib/raise/came-up.sh check
  bash "$to/server.sh" image
}

# remove.sh takes back what install.sh did. The rest was made by next/server.sh.
remove() {
  bash "$to/tree/raise/install/remove.sh"
  systemctl disable --quiet raise-net.service raise-arm.service
  rm /etc/systemd/system/raise-{net,arm}.service /etc/systemd/system/virtax-worker.service.d/raise-state.conf \
    /etc/systemd/system/raise-arm.service.d/watchdog.conf
  rmdir /etc/systemd/system/raise-arm.service.d
  systemctl daemon-reload
  rm -r -- "$to"
}

case ${1:-} in
  install) [ $# -ge 4 ] || usage; shift; install_it "$@" ;;
  start) [ $# = 1 ] || usage; start ;;
  image) [ $# = 1 ] || usage; image ;;
  remove) [ $# = 1 ] || usage; remove ;;
  *) usage ;;
esac
