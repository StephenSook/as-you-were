#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# The servers for loop.py, from nothing to the last round, on Linux with KVM, as root:
#
#   live.sh prepare <our release>               makes them once: two that crash in turn, one with the way in and a control
#                                               node, and one with the shared pool. Those two never crash
#   live.sh play <our release> <new folder> <words for loop.py...>
#                                               starts them, tries every order without a crash (<new folder>-trial), plays,
#                                               and stops them. They keep their disks. A trial that is red ends it with 2
#
# <our release> is the unpacked archive that tests/qemu/release.sh made. The servers and the caller have a network of their own,
# without a way to this computer's network, but for DOOR. AYW_STATE, AYW_CACHE and AYW_NET are as for tests/qemu/cluster.sh, for these
# servers alone.
# DOOR         a port of this computer. With it, door.sh lets those who come to that port in to the page, and to nothing else:
#              DOOR_FROM alone, the address of a proxy, or all (all)
#              It changes this computer's network: only for a computer that is ours alone
# DOOR_NET     the file of another network, under /proc, that gets the door instead of this computer's own. For a trial
# CONSOLE      a port of this computer, in the same network as the door. There console.py tells the same visitors at once what the
#              servers' consoles say. The words for loop.py then need --console, the address of that port as a browser names it.
#              CONSOLE_EACH and CONSOLE_VISITOR are for it what --each and --visitor are for the page (0 and none)
# WORKER_MEM   MiB of each of the two servers (7680)
# REGION       GiB of it that are kept for the memory of machines (2)
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
rounds=$here/../rounds cluster=$here/../qemu/cluster.sh server=$here/../qemu/server.sh
usage() { sed -n '3,/^set -/s/^# \{0,1\}//p' "$here/live.sh" >&2; exit 2; }
if [ $# -lt 2 ] || [ ! -s "$2/manifest.json" ] || [ -z "${AYW_STATE:-}" ] || [ -z "${AYW_NET:-}" ]; then usage; fi
kind=$1 ours=$(cd "$2" && pwd)
shift 2
export AYW_STATE AYW_NET
up() { "$cluster" up 3 --virtax "$ours" --worker-mem "${WORKER_MEM:-7680}" --control-mem 2048; }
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
    [ "$(cat "$AYW_STATE/prepared")" = "$(sha256sum < "$ours/manifest.json")" ] || { echo 'they were made with another release' >&2; exit 2; }
    # The first program's network is the computer's own, and it can still be named from the other one.
    if [ -n "${DOOR:-}" ] && [ -z "${DOOR_NET:-}" ] && [ "$(readlink /proc/1/ns/net)" != "$(readlink /proc/self/ns/net)" ]; then echo 'this is not the network of the computer' >&2; exit 2; fi
    exec unshare --net --mount --propagation private bash "$here/live.sh" inside "$ours" "$@" ;;
  inside)
    mount -t sysfs -o ro,nosuid,nodev,noexec sysfs /sys
    [ "$(ls /sys/class/net)" = lo ] || { echo 'this is not a network of its own' >&2; exit 2; }
    ip link set lo up
    net=${DOOR_NET:-/proc/1/ns/net}
    told=
    # Each step may fail, and the servers are taken down all the same.
    ends() {
      [ -z "$told" ] || kill "$told" 2> /dev/null || echo 'console.py had ended before' >&2
      [ -z "${DOOR:-}" ] || bash "$here/door.sh" close "$net" || echo 'the door was not closed' >&2
      "$cluster" down
    }
    trap ends EXIT
    door=()
    if [ -n "${DOOR:-}" ]; then bash "$here/door.sh" open "$DOOR" "$net" "${DOOR_FROM:-all}"; door=(--door "${DOOR_FROM:-all}"); fi
    up
    for n in 61 62; do
      # shellcheck disable=SC2016 # read by the server
      "$server" ssh "$n" 'for i in $(seq 90); do ! /root/raise/programs/raise loaded > /dev/null || exit 0; sleep 2; done; /root/raise/programs/raise loaded; exit 1'
    done
    python3 -I "$here/loop.py" try "$1-trial" --servers 61 62
    if [ -n "${CONSOLE:-}" ]; then
      console() { "$server" show "$1" | sed -n 's/^console=//p'; }
      A=$(console 61) B=$(console 62)
      nsenter --net="$net" python3 -I "$here/console.py" "$CONSOLE" "${DOOR_FROM:-all}" "${CONSOLE_EACH:-0}" "${CONSOLE_VISITOR:--}" A="$A" B="$B" &
      told=$!
      sleep 2; kill -0 "$told" || { told=; echo 'console.py does not run' >&2; exit 2; }
    fi
    python3 -I "$here/loop.py" run "$1" --servers 61 62 "${door[@]}" "${@:2}" ;;
  *) usage ;;
esac
