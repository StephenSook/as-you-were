#!/usr/bin/env bash
# How long has a server no second Linux while `raise arm` loads another one in place of the one that waits, and does
# raise say so meanwhile?
#
#   exchange.sh <n> [<exchanges>]
#
# n is a server of server.sh on which a second Linux waits: place/restarts.sh <n> 1 makes one.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# -ge 1 && $1 =~ ^[1-9]$ && ${2:-20} =~ ^[1-9][0-9]*$ ]] || { sed -n '5s/^# *//p' "$0" >&2; exit 2; }
bash "${SERVER:-$here/server.sh}" ssh "$1" "bash -s ${2:-20}" << 'EOS'
set -uo pipefail
without() { raise status --json | jq .without_ms; }
# The look of each minute would come in between.
systemctl stop raise-watch.timer
trap 'systemctl start raise-watch.timer' EXIT
[ "$(raise status --json | jq .protected)" = true ] || { echo 'no second Linux waits here'; exit 1; }
seen=$(mktemp -d)
(until [ -e "$seen/end" ]; do cat /run/raise/server.json; echo; done | jq -c .lacks | uniq > "$seen/lacks") &
took=()
for ((i = 1; i <= $1; i++)); do
  before=$(without)
  raise arm > "$seen/arm" 2>&1 || { cat "$seen/arm"; exit 1; }
  took+=($(($(without) - before)))
  echo "exchange $i: ${took[-1]} ms without a second Linux"
done
touch "$seen/end"
wait
mapfile -t took < <(printf '%s\n' "${took[@]}" | sort -n)
echo "middle $(((took[($1 - 1) / 2] + took[$1 / 2]) / 2)) ms, most ${took[-1]} ms"
echo "raise said that none is loaded: $(grep -c 'the second Linux was taken out' "$seen/lacks") times in $1 exchanges"
[ "$(grep -c 'the second Linux was taken out' "$seen/lacks")" = "$1" ] && [ "$(raise status --json | jq .protected)" = true ]
EOS
