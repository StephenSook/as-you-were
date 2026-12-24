#!/usr/bin/env bash
# A test server on which a machine made with vx goes on when its Linux crashes. This only makes it ready: virtax is
# installed by its own installer from a release with our build in it, and the kept areas and the second Linux are in
# force. What becomes of a machine there is for tests/rounds/run.py to say (see README.md).
#
#   next.sh ready <n> <release>   server n of tests/qemu/server.sh, new, with this release: a folder for its option --virtax
#   next.sh more <n>              server n, which runs with our release already, as each server of a cluster. One without a
#                                 worker keeps only connections, and has no region
#
# TOOLS names a folder with raise-first, raise, raise-state, raise-net and raise-next that are built already; without it
# they are built here. REGION is the size of the kept region for machines in GiB (1).
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/next.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }
on() { server ssh "$n" "$@"; }

tools() { # tools <folder>: the programs that the server gets
  local part made
  if [ -n "${TOOLS:-}" ]; then
    cp "$TOOLS"/{raise-first,raise,raise-state,raise-net,raise-next} "$1/"
    return
  fi
  for part in . net next; do
    made=$(cd "$repo/raise/$part" && cargo build --release --locked --quiet --bins --message-format=json |
      python3 -I -c 'import json, sys
for said in map(json.loads, sys.stdin):
    if said.get("executable"):
        print(said["executable"])')
    # shellcheck disable=SC2086 # one path in each line
    cp $made "$1/"
  done
}

restarted() { # restarted <boot id>: wait until another Linux than this one can be logged in to
  local id
  for _ in $(seq 240); do
    id=$(on cat /proc/sys/kernel/random/boot_id 2> /dev/null || true)
    [ -z "$id" ] || [ "$id" = "$1" ] || return 0
    sleep 0.5
  done
  echo 'the server did not come back' >&2
  exit 2
}

prepare() {
  local boot keeps sizes region=${REGION:-1}
  work=$(mktemp -d)
  # shellcheck disable=SC2064 # this very folder
  trap "rm -r -- '$work'" EXIT
  tools "$work"
  mkdir -p "$work/tree/raise/net" "$work/tree/virtax/worker/storage/systemd"
  cp -R "$repo/raise/install" "$repo/raise/image" "$work/tree/raise/"
  cp "$repo/virtax/worker/storage/systemd/keep.conf" "$work/tree/virtax/worker/storage/systemd/"
  cp "$repo/raise/net/image.sh" "$repo/raise/net/raise-net.service" "$work/tree/raise/net/"
  cp "$here/next/server.sh" "$work/"
  tar -C "$work" -c . | on 'mkdir -p /root/raise && tar -x --no-same-owner -C /root/raise'
  keeps=$(on 'bash /root/raise/tree/raise/install/role.sh')
  case $keeps in
    # With 976 MiB, the least that the installer takes, the second Linux had no memory left after a comeback.
    machines) sizes="--region $region --keep 1 --second 2048" ;;
    connections) sizes='--keep 1 --second 2048' ;;
  esac
  on "bash /root/raise/tree/raise/install/install.sh $sizes" >&2
  on 'bash /root/raise/server.sh settings'
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  on 'systemctl reboot' || true
  restarted "$boot"
  server wait "$n"
  on 'bash /root/raise/server.sh image'
  say "server $n is ready and keeps $keeps"
}

ready() {
  n=$1
  say 'a new server'
  server up "$n" --fresh --virtax "$2" --mem $((6144 + ${REGION:-1} * 1024)) --cpus 4
  prepare
}

case ${1:-} in
  ready) [ $# = 3 ] || usage; ready "$2" "$3" ;;
  more) [ $# = 2 ] || usage; n=$2; prepare ;;
  *) usage ;;
esac
