#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# virtax's own tests in a machine of server <n> of tests/rounds/next.sh, which is ready, was started since its last crash, and has the
# disk with the tests (disk.sh). suite.py plays it, and beside it panics.py notes when the server panicked.
#
#   suite.sh run|control <n> <new folder> <words for suite.py...>
#
# Ends with 0 when suite.py and the second count of the two callers say what they have to say. What the tests said is for judge.py.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
usage() { sed -n '3,/^set -/s/^# \{0,1\}//p' "$here/suite.sh" >&2; exit 2; }
[[ $# -ge 3 && $1 =~ ^(run|control)$ && $2 =~ ^[0-9]+$ && ! -e $3 ]] || usage
what=$1 n=$2 out=$3 rc=0 count=0
shift 3
console=$(bash "$here/../qemu/server.sh" show "$n" | sed -n 's/^console=//p')
[ -f "$console" ] || { echo "server $n has no console" >&2; exit 2; }
python3 -I "$here/../hundred/panics.py" "$out.panics" A="$console" &
looks=$!
trap 'kill "$looks" 2> /dev/null || true' EXIT # ignored: it has ended already
for _ in $(seq 50); do [ ! -e "$out.panics" ] || break; sleep 0.1; done
[ -e "$out.panics" ] || { echo 'the look at the console did not begin' >&2; exit 2; }
python3 -I "$here/suite.py" "$what" "$out" --server "$n" "$@" || rc=$?
kill "$looks"
wait "$looks" || true # ignored: it ends by that signal
mv "$out.panics" "$out/panics.txt"
python3 -I "$here/../hundred/count.py" "$out" > "$out/second-count.txt" 2>&1 || count=$?
cat "$out/second-count.txt"
# What the server had back after each panic. That is told, and decides nothing here.
if [ "$what" = run ] && [ -s "$out/panics.txt" ]; then
  python3 -I "$here/../rounds/next/whole.py" judge "$out/looks" "$(wc -l < "$out/panics.txt")" > "$out/whole.txt" 2>&1 || true # ignored: whole.txt has the word
  tail -n 1 "$out/whole.txt"
fi
echo "the machine and its callers: $rc, the second count: $count, panics: $(wc -l < "$out/panics.txt")"
[ "$rc" = 0 ] || exit "$rc"
[ "$what" = control ] || [ "$count" = 0 ]
