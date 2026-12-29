#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# usage, on the caller's server, in the folder of five.py: way.sh <way> <new folder>
# As real.sh of rented-9, for one crash. Ends with 0 when the round was held and the server died in this way
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 2
way=$1 out=$2 rc=0 count=0 its=0 draws=0
[ ! -e "$out" ] || { echo "$out is there"; exit 2; }
console=${AYW_STATE:?}/metal-2/console.txt; [ -f "$console" ] || { echo 'no console'; exit 2; }
from=$(bash tests/metal/server.sh show 2 | sed -n 's/^listener_address=//p'); [ -n "$from" ] || { echo 'the server does not say from where it is asked'; exit 2; }
python3 -B as_way.py "$way" panics "$out.panics" A="$console" & looks=$!
# shellcheck disable=SC2086 # some words, or none
${SERVE_WITH:-} python3 -B "$PWD/tests/chain/beacon.py" serve "$PWD/$out.beacon" & serves=$!
trap 'kill "$looks" "$serves" 2> /dev/null' EXIT
for _ in $(seq 50); do [ ! -e "$out.panics" ] || [ ! -d "$out.beacon" ] || break; sleep 0.1; done
[ -e "$out.panics" ] && [ -d "$out.beacon" ] || { echo 'the look at the console or the beacon did not begin'; exit 2; }
python3 -B "${PROGRAM:-five.py}" "$way" "$out" --server 2 --caller "$from" --last "${LAST:?}" --beacon "$out.beacon" > "$out.said" 2>&1 || rc=$?
kill "$looks" "$serves"; wait "$looks" "$serves" 2> /dev/null; mv "$out.panics" "$out/panics.txt"; mv "$out.said" "$out/said.txt"; mv "$out.beacon" "$out/beacon"
python3 -B as_way.py "$way" count "$out" > "$out/second-count.txt" 2>&1 || count=$?
python3 -I tests/rounds/next/whole.py judge "$out/looks" "$(wc -l < "$out/panics.txt")" > "$out/whole.txt" 2>&1 || its=$?
python3 -B draws.py "$out" > "$out/draws.txt" 2>&1 || draws=$?
load=$(cut -d' ' -f1 "$out/load/word.txt" 2> /dev/null) died=$(cut -d: -f1 "$out/way-word.txt" 2> /dev/null)
ended=$(head -n 1 "$out/stopped.txt" 2> /dev/null) word=
case $ended in
  'NOT BEGUN '*) word='NOT BEGUN' ;;  # Before any order to crash.
  *': NOT CRASHED: '*) word="NOT CRASHED: ${ended##*: NOT CRASHED: }" ;;  # The same Linux runs on, and both machines too.
esac
[ -n "$word" ] || { [ "$rc $count $its $draws $load" = '0 0 0 0 HELD' ] && word=HELD || word="NOT HELD: the loop $rc, the second counter $count, the server $its, the draws $draws, the load ${load:-without a word}"; }
echo "$word, ${died:-no word on the way}" | tee "$out/word.txt"
[ "$word, $died" = 'HELD, THIS WAY' ]
