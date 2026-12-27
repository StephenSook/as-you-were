#!/usr/bin/env bash
# A switch passes nothing in the first moment after a server's card came up. The second Linux does not know its router's
# hardware address any more, and its first question for it is lost. How long do the packets of a machine wait then?
#
#   switch.sh <n> [<result folder>]
#
# The round of port.sh, with such a switch between the server and its caller (switch.py), who is its router here. It passes
# when the connections go on as port.sh asks for, and the first packet of the server comes soon after the switch opened.
# The caller keeps the server's hardware address through the crash, as a router does.
#
# Beside what port.sh needs:
# SWITCH   for how many milliseconds the switch passes nothing (300)
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

if [ -n "${SWITCH_DRIVER:-}" ]; then
  # port.sh takes this program for the server's driver, so that the switch knows of the crash.
  [ "$1" != crash ] || : > "$SWITCH_CRASH"
  exec bash "$SWITCH_DRIVER" "$@"
fi

[ $# -ge 1 ] || { sed -n '5s/^# *//p' "$0" >&2; exit 2; }
n=$1 out=${2:-$(mktemp -d)} server=${AYW_SERVER:-$here/../qemu/server.sh} card=ayw$AYW_NET-$1
mkdir -p "$out"
crash=$(cd "$out" && pwd)/crash
rm -f "$crash"
[ -e "/sys/class/net/$card" ] || { echo "the card of server $n does not end here as $card"; exit 2; }
address=$(bash "$server" show "$n" | sed -n 's/^address=//p')
way=$(ip -j route get "$address" | jq -r '.[0].dev')
bash "$server" ssh "$n" true < /dev/null
hardware=$(ip -j neigh show "$address" dev "$way" | jq -r '.[0].lladdr // empty')
[ -n "$hardware" ] || { echo "server $n is not known here by its hardware address"; exit 2; }
switch=''
tidy() {
  [ -z "$switch" ] || kill "$switch" 2> /dev/null || true # ignored: it may have ended by itself
  rm -f "$crash"
  ip neigh replace "$address" lladdr "$hardware" dev "$way" nud stale
}
trap tidy EXIT
ip neigh replace "$address" lladdr "$hardware" dev "$way" nud permanent

python3 -I "$here/switch.py" play "$card" "${SWITCH:-300}" "$crash" > "$out/switch.txt" &
switch=$!
went_on=0
SWITCH_DRIVER=$server SWITCH_CRASH=$crash AYW_SERVER=$here/switch.sh bash "$here/port.sh" "$n" "$out" || went_on=$?
[ -e "$crash" ] || { echo "the server was not told to crash"; exit "$went_on"; }
wait "$switch" || { switch=''; echo "FAIL the switch was not played to its end"; exit 1; }
switch=''
judged=0
python3 -I "$here/switch.py" judge "$out/switch.txt" | tee "$out/verdict-switch.txt" || judged=$?
[ "$went_on" = 0 ] || echo "the round itself ended with $went_on"
case "$went_on $judged" in
  '0 0') ;;
  *1*) exit 1 ;;
  *) exit 2 ;;
esac
