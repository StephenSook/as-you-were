#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# The live page with many visitors through real crashes, on Linux with KVM, as root. After `live.sh prepare`:
#
#   crowd.sh <our release> <new folder> <words for crowd.py run> -- <words for loop.py run>
#
# Two networks are made for it alone, a computer with the door and a visitor's side with a stand-in for a proxy. This computer's own
# network is not touched, and that is looked at before and after. The loop writes to <new folder>, crowd.py to <new folder>-crowd,
# and crowd_count.py says there what became of the visitors. AYW_STATE, AYW_CACHE and AYW_NET are as for live.sh.
# Exit code: that of the loop, and when that is 0, the one of the count.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
usage() { sed -n '3,/^set -/s/^# \{0,1\}//p' "$here/crowd.sh" >&2; exit 2; }
[ $# -ge 4 ] || usage
ours=$1 out=$2 crowd=$2-crowd many=()
shift 2
while [ $# -gt 0 ] && [ "$1" != -- ]; do many+=("$1"); shift; done
[ "${1:-}" = -- ] || usage
shift
if [ -e "$out" ] || [ -e "$crowd" ]; then echo "$out is there already" >&2; exit 2; fi
# What of this computer's network a door could have changed. Not the counters, and not the cards that come and go with others' tests.
own() {
  nft list ruleset | sed -E 's/counter packets [0-9]+ bytes [0-9]+/counter/' &&
    { ip route show table all | grep -c 203.0.113. || true; } && # ignored: none is an answer too, and the number is compared
    cat /proc/sys/net/ipv4/ip_forward
}
before=$(own)
started=()
trap 'kill "${started[@]}" 2> /dev/null || true' EXIT # ignored: some of them have ended
network() { # network: a new one, held by a program that ends by itself when this script cannot end it
  unshare --net sleep 6h &
  started+=($!)
  for _ in $(seq 100); do [ "$(readlink "/proc/$!/ns/net")" = "$(readlink /proc/self/ns/net)" ] || break; sleep 0.05; done
  nsenter --net="/proc/$!/ns/net" ip link set lo up
}
network; computer=${started[0]}
network; visitor=${started[1]}
at() { nsenter --net="/proc/$1/ns/net" "${@:2}"; }
beside() { nsenter --net="/proc/$visitor/ns/net" "$@" & started+=($!); }
at "$computer" ip link add name to-visitor type veth peer name to-computer netns "/proc/$visitor/ns/net"
at "$computer" ip addr add 203.0.113.1/24 dev to-visitor
at "$computer" ip link set to-visitor up
at "$visitor" ip addr add 203.0.113.2/24 dev to-computer
at "$visitor" ip link set to-computer up
at "$visitor" ip route add local 10.77.0.0/16 dev lo
beside python3 -I "$here/stand_in.py" 203.0.113.2 8000 203.0.113.1 7000
beside python3 -I "$here/stand_in.py" 203.0.113.2 8001 203.0.113.1 7001
beside python3 -I "$here/crowd.py" run "$crowd" --page 203.0.113.2:8000 --consoles 203.0.113.2:8001 --net 10.77 "${many[@]}"
seen=${started[-1]}
for _ in $(seq 100); do [ ! -e "$crowd/streams.jsonl" ] || break; sleep 0.1; done
[ -e "$crowd/streams.jsonl" ] || { echo 'crowd.py did not begin' >&2; exit 2; }
code=0
# The address of the consoles is a name that leads nowhere: no browser comes, and crowd.py asks them by itself.
DOOR=7000 DOOR_FROM=203.0.113.2 DOOR_NET=/proc/$computer/ns/net CONSOLE=7001 CONSOLE_EACH=20 CONSOLE_VISITOR=x-real-ip \
  bash "$here/live.sh" play "$ours" "$out" --way proxy --visitor x-real-ip --each 20 --console https://consoles.example "$@" || code=$?
touch "$crowd/over"
wait "$seen" || { echo 'crowd.py ended with an error' >&2; [ "$code" != 0 ] || code=2; }
[ "$before" = "$(own)" ] || echo 'the rules of this computer are not as they were before' >&2
judged=0
python3 -I "$here/crowd_count.py" "$out" "$crowd" > "$crowd/count.txt" || judged=$?
tail -n 5 "$crowd/count.txt"
[ "$code" != 0 ] || code=$judged
exit "$code"
