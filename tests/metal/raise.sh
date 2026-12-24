#!/usr/bin/env bash
# As You Were on this rented server, on which virtax.sh has put virtax. It runs on the server itself, as root, in a copy of
# this repository, and only calls what the package brings: the installer, the first start, and remove.sh. What a server of
# ours needs beside that is the watchdog, because nobody can press its reset button. Usage, in this order:
#   raise.sh install <package> <region, GiB> <kept disk, GiB> [more words for the package's install.sh]
#   raise.sh start              the first start with kept memory, where install.sh asks for start.sh. The watchdog runs on
#   raise.sh ready              stops the watchdog, and says whether a second Linux waits and why not. Ends with 0 when it does
#   raise.sh remove <package>   takes it all back. The memory comes back with the next restart
# <package> is what tests/qemu/release.sh made, unpacked. A further install puts a newer release over the older one.
# WATCHDOG is the time in seconds for the start (900).
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
die() { echo "$1" >&2; exit 1; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/raise.sh" >&2; exit 2; }
[ "$(id -u)" = 0 ] || die 'run this as root'

# The machines' own programs and those that wake them come from one release, or a crash is no proof for any.
install_it() { # install_it <package> <region> <kept disk> [words]
  local name package=$1 region=$2 keep=$3
  shift 3
  [ -s "$package/manifest.json" ] || die "$package is not an unpacked release"
  for name in virtax-control virtax-worker virtax-vmm virtax-ingress; do
    cmp -- "$package/$name" "/usr/local/bin/$name" || die "this server runs another $name"
  done
  # Or the services would not start in a second Linux either: the file in /run is the dead Linux' one.
  bash "$here/virtax.sh" keep
  bash "$package/raise/install/install.sh" --region "$region" --keep "$keep" --programs "$package/raise/bin" "$@"
}

start() {
  # Before anything that stops a card. The driver of the watchdog does not know that it runs, so nothing here stops it.
  python3 -I "$here/watchdog.py" restart "${WATCHDOG:-900}"
  bash /usr/lib/raise/start.sh
}

ready() {
  python3 -I "$here/watchdog.py" off
  /usr/lib/raise/raise loaded
  /usr/lib/raise/raise status
}

case ${1:-} in
  install) [ $# -ge 4 ] || usage; shift; install_it "$@" ;;
  start) [ $# = 1 ] || usage; start ;;
  ready) [ $# = 1 ] || usage; ready ;;
  remove) [ $# = 2 ] || usage; bash "$2/raise/install/remove.sh" ;;
  *) usage ;;
esac
