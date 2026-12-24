#!/usr/bin/env bash
# Three servers of one virtax cluster crash within one second, with eight machines on two of them and a caller outside for
# each machine. One command from nothing to the verdict, on Linux with KVM, as root:
#
#   three.sh plain <new folder> [options]    virtax as its makers publish it. Every machine is lost: the control
#   three.sh behind <new folder> [options]   one worker crashes again and again: when does it follow the cluster again?
#
# The options are those of: cluster.py run, and behind.py. What the files in the folder mean is in README.md.
#
# It takes 14 GiB of memory and 8 processors. The servers and the caller have a network of their own, without a way to
# this computer's network. Only when they are made, which happens once, they load packages and the machines' image.
# AYW_STATE and AYW_CACHE   as for tests/qemu/server.sh, for these servers alone. They stay, so that the next run is short
# AYW_NET                   the number of their network (160)
# THEN                      a program to run at the end, while the servers are still there
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cluster=$here/../qemu/cluster.sh
export AYW_NET=${AYW_NET:-160}
export AYW_STATE=${AYW_STATE:-$HOME/.local/state/as-you-were-three}
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/three.sh" >&2; exit 2; }

round() { # in a network without anything
  mount -t sysfs -o ro,nosuid,nodev,noexec sysfs /sys
  [ "$(ls /sys/class/net)" = lo ] || { echo 'this is not a network of its own' >&2; exit 2; }
  ip link set lo up
  trap '"$cluster" down' EXIT
  "$cluster" up 3
  local said=0
  python3 -I "$here/$1" "${@:2}" || said=$?
  if [ -n "${THEN:-}" ]; then "$THEN"; fi
  return "$said"
}

case ${1:-} in
  plain | behind)
    if [ "$1" = plain ]; then program=(cluster.py run); else program=(behind.py); fi
    shift
    [ $# -ge 1 ] && [ ! -e "$1" ] || usage
    [ "$(id -u)" = 0 ] || { echo 'this needs root: it makes a network of its own' >&2; exit 2; }
    made=$AYW_STATE/cluster-$AYW_NET/prepared
    if [ ! -e "$made" ]; then
      (
        trap '"$cluster" down' EXIT
        "$cluster" up 3
        python3 -I "$here/cluster.py" prepare
      )
      touch "$made"
    fi
    exec unshare --net --mount --propagation private bash "$here/three.sh" round "${program[@]}" "$@" ;;
  round) shift; round "$@" ;;
  *) usage ;;
esac
