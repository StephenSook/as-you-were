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
[ "$(snapshot)" = "$before" ]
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
