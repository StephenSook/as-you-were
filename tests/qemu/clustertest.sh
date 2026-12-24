#!/usr/bin/env bash
# Real installation. Only use an otherwise empty cluster network.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cluster=$here/cluster.sh
export AYW_NET=${AYW_NET:-160}
server=$here/server.sh
trap '"$cluster" down' EXIT
"$cluster" up 3
snapshot() {
  for n in 60 61 62 63; do
    "$server" show "$n" | grep -E '^pid=[1-9][0-9]*$'
  done
  "$server" ssh 63 'vx node list; cat cluster/proof'
}
before=$(snapshot)
echo "$before"
"$cluster" up 3
# A control node that starts has no architecture in the list until it says it again, a moment later (virtax/cluster/src/apply.rs).
# So the two lists have 60 s to agree. A server that started anew, or another proof, never agrees again.
end=$((SECONDS+60)) shown=
until now=$(snapshot) && [ "$now" = "$before" ]; do
  [ -n "$shown" ] || { echo 'not as before the second installation:'; diff <(echo "$before") <(echo "$now") || shown=1; }
  if (( SECONDS >= end )); then echo 'and it stays so'; exit 1; fi
  sleep 1
done
# shellcheck disable=SC2016 # the count comes from the helper
"$server" ssh 63 'test "$(grep -c "already up to date" cluster/install.txt)" -eq 6'
echo 'PASS same four processes, proof and nodes, six roles up to date'
"$cluster" check
"$server" ssh 60 'systemctl stop virtax-ingress'
if report=$("$cluster" check); then echo 'missed stopped service'; exit 1; fi
echo "$report"
grep -q '^RED .*virtax-ingress.service' <<< "$report"
"$server" ssh 60 'systemctl start virtax-ingress'
"$cluster" check
"$cluster" down
trap - EXIT
for n in 60 61 62 63; do
  "$server" show "$n" | grep -x 'pid='
  test ! -e "/sys/class/net/ayw$AYW_NET-$n"
done
test ! -e "/sys/class/net/ayw$AYW_NET"
echo 'PASS no server, tap or bridge remains'
