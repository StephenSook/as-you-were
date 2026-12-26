#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# A row of crashes of one server with no restart in between, and all that counts it. Server <n> is one of
# tests/rounds/next.sh, ready, and was started since its last crash.
#
#   chain.sh run|control <n> <new folder> [<words for chain.py run...>]
#
# In the folder are what chain.py wrote, the second count of the two connections (second-count.txt), and what each Linux of
# the row had of the server (whole.txt). It ends with 0 when all three are as they have to be: in a control that is a machine
# that was lost with the second crash.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
usage() { sed -n '3,/^set -/s/^# \{0,1\}//p' "$here/chain.sh" >&2; exit 2; }
[[ $# -ge 3 && $1 =~ ^(run|control)$ && $2 =~ ^[0-9]+$ && ! -e $3 ]] || usage
what=$1 n=$2 out=$3 rc=0 count=0 its=0
shift 3
console=$(bash "$here/../qemu/server.sh" show "$n" | sed -n 's/^console=//p')
[ -f "$console" ] || { echo "server $n has no console" >&2; exit 2; }

python3 -I "$here/../hundred/panics.py" "$out.panics" A="$console" &
looks=$!
trap 'kill "$looks" 2> /dev/null || true' EXIT # ignored: it has ended already
for _ in $(seq 50); do [ ! -e "$out.panics" ] || break; sleep 0.1; done
[ -e "$out.panics" ] || { echo 'the look at the console did not begin' >&2; exit 2; }
python3 -I "$here/chain.py" "$what" "$out" --server "$n" "$@" || rc=$?
kill "$looks"
wait "$looks" || true # ignored: it ends by that signal
mv "$out.panics" "$out/panics.txt"

python3 -I "$here/../hundred/count.py" "$out" > "$out/second-count.txt" 2>&1 || count=$?
cat "$out/second-count.txt"
if [ "$what" = control ]; then
  # All three of them: the machine, the connection that asks and the one that listens.
  its=$(grep -c '^LOST: ' "$out/second-count.txt" || true) # ignored: 0 is an answer
  [ "$rc $count $its" = '0 1 3' ] || { echo "a control that did not come as it had to: $rc, $count and $its"; exit 1; }
  exit 0
fi
# As many crashes as there were: when the row ended early that is not all of them, and then chain.py says so.
python3 -I "$here/../rounds/next/whole.py" judge "$out/looks" "$(wc -l < "$out/panics.txt")" > "$out/whole.txt" 2>&1 || its=$?
cat "$out/whole.txt"
echo "the machine and its callers: $rc, the second count: $count, the server: $its"
[ "$rc" = 0 ] || exit "$rc"
[ "$count$its" = 00 ]
