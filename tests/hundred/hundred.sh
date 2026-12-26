#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# The servers for loop.py, from nothing to the last round, on Linux with KVM, as root:
#
#   hundred.sh prepare <our release>             makes them once: two that crash in turn, one with the way in and a control
#                                                node, and one with the shared pool. Those two never crash
#   hundred.sh play <our release> <new folder> <words for loop.py run...>
#                                                starts them, plays two controls (<new folder>-control-second and -network), then
#                                                two rounds without a crash (<new folder>-trial), then the series, counts all of
#                                                it with the second counter too, and stops them. They keep their disks. When a
#                                                control or the trial is not as it has to be, the series does not begin, and this
#                                                ends with 2
#
# <our release> is the unpacked archive that tests/qemu/release.sh made. The servers and the caller have a network of their own,
# without a way to this computer's network. AYW_STATE, AYW_CACHE and AYW_NET are as for tests/qemu/cluster.sh, for these servers
# alone.
# WORKER_MEM   MiB of each of the two servers (7680)
# REGION       GiB of it that are kept for the memory of machines (2)
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
rounds=$here/../rounds cluster=$here/../qemu/cluster.sh server=$here/../qemu/server.sh
usage() { sed -n '3,/^set -/s/^# \{0,1\}//p' "$here/hundred.sh" >&2; exit 2; }
if [ $# -lt 2 ] || [ ! -s "$2/manifest.json" ] || [ -z "${AYW_STATE:-}" ] || [ -z "${AYW_NET:-}" ]; then usage; fi
kind=$1 ours=$(cd "$2" && pwd)
shift 2
export AYW_STATE AYW_NET
up() { "$cluster" up 3 --virtax "$ours" --worker-mem "${WORKER_MEM:-7680}" --control-mem 2048; }
# Its verdict stays beside what it counted. 0 is held, 1 is lost.
count() { local rc=0; python3 -I "$here/count.py" "$1" > "$1/second-count.txt" 2>&1 || rc=$?; cat "$1/second-count.txt"; return "$rc"; }
case $kind in
  prepare)
    (umask 077 && mkdir -p "$AYW_STATE")
    [ ! -e "$AYW_STATE/prepared" ] || { echo 'they are made already' >&2; exit 2; }
    trap '"$cluster" down' EXIT
    up
    python3 -I "$rounds/cluster.py" prepare
    for n in 61 62; do
      # Linux puts itself at a random address at each start. On servers this small it can lie in the middle of the only
      # stretch that is long enough for the second one, and then there is no place for that.
      # shellcheck disable=SC2016 # read by the server
      "$server" ssh "$n" "echo 'GRUB_CMDLINE_LINUX=\"\$GRUB_CMDLINE_LINUX nokaslr\"' > /etc/default/grub.d/90-one-address.cfg"
      SERVER=$server REGION=${REGION:-2} bash "$rounds/next.sh" more "$n" "$ours"
    done
    sha256sum < "$ours/manifest.json" > "$AYW_STATE/prepared" ;;
  play)
    [ $# -ge 1 ] || usage
    [ "$(cat "$AYW_STATE/prepared")" = "$(sha256sum < "$ours/manifest.json")" ] || { echo 'they were made with another release' >&2; exit 2; }
    exec unshare --net --mount --propagation private bash "$here/hundred.sh" inside "$ours" "$@" ;;
  inside)
    mount -t sysfs -o ro,nosuid,nodev,noexec sysfs /sys
    [ "$(ls /sys/class/net)" = lo ] || { echo 'this is not a network of its own' >&2; exit 2; }
    ip link set lo up
    trap '"$cluster" down' EXIT
    up
    for n in 61 62; do
      # shellcheck disable=SC2016 # read by the server
      "$server" ssh "$n" 'for i in $(seq 90); do ! /root/raise/programs/raise loaded > /dev/null || exit 0; sleep 2; done; /root/raise/programs/raise loaded; exit 1'
    done
    console() { "$server" show "$1" | sed -n 's/^console=//p'; }
    play() { # play <what> <new folder> <more words for loop.py>, and beside it the look at the consoles
      local rc=0 looks
      python3 -I "$here/panics.py" "$2.panics" A="$(console 61)" B="$(console 62)" &
      looks=$!
      for _ in $(seq 50); do [ ! -e "$2.panics" ] || break; sleep 0.1; done
      [ -e "$2.panics" ] || { echo 'the look at the consoles did not begin' >&2; return 2; }
      python3 -I "$here/loop.py" "$@" --servers 61 62 || rc=$?
      kill "$looks" || rc=2
      wait "$looks" || true # ignored: it ends by that signal
      mv "$2.panics" "$2/panics.txt" || rc=2
      return "$rc"
    }
    # What the second counter has to say of the machine, of the connection that asks and of the one that listens.
    control() {
      play control "$1-control-$2" --without "$2" || return 2
      count "$1-control-$2" || [ $? = 1 ] || return 2
      [ "$(sed -n 's/^\(HELD\|LOST\): .*/\1/p' "$1-control-$2/second-count.txt" | xargs)" = "$3" ] ||
        { echo "without the $2 the second counter had to say: $3" >&2; return 2; }
    }
    if ! control "$1" second 'LOST LOST LOST' || ! control "$1" network 'HELD HELD LOST' ||
      ! play try "$1-trial" || ! count "$1-trial"; then
      echo 'the series does not begin' >&2
      exit 2
    fi
    rc=0
    play run "$1" "${@:2}" || rc=$?
    count "$1" || { [ "$rc" != 0 ] || rc=1; }
    exit "$rc" ;;
  *) usage ;;
esac
