#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# usage, on the caller's server, in the folder of trial.py: ORDER=<first>,0 pair.sh <new folder>
# As real.sh of results/rented-9, for one round of two crashes. All three counters count it, and it ends with 0 when it was held
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 2
out=$1 rc=0 count=0 its=0
[ ! -e "$out" ] || { echo "$out is there"; exit 2; }
console=${AYW_STATE:?}/metal-2/console.txt; [ -f "$console" ] || { echo 'no console'; exit 2; }
from=$(bash tests/metal/server.sh show 2 | sed -n 's/^listener_address=//p'); [ -n "$from" ] || { echo 'the server does not say from where it is asked'; exit 2; }
python3 -I tests/hundred/panics.py "$out.panics" A="$console" & looks=$!
mkdir "$out.beacon"  # real.py wants its folder. No moment is drawn here, so nothing is asked of the beacon.
trap 'kill "$looks" 2> /dev/null' EXIT
for _ in $(seq 50); do [ ! -e "$out.panics" ] || break; sleep 0.1; done
[ -e "$out.panics" ] || { echo 'the look at the console did not begin'; exit 2; }
python3 -B "${PROGRAM:-trial.py}" row "$out" --server 2 --caller "$from" --last "${LAST:?}" --beacon "$out.beacon" --crashes 2 > "$out.said" 2>&1 || rc=$?
kill "$looks"; wait "$looks" 2> /dev/null; mv "$out.panics" "$out/panics.txt"; mv "$out.said" "$out/said.txt"; rmdir "$out.beacon"
python3 -I tests/hundred/count.py "$out" > "$out/second-count.txt" 2>&1 || count=$?
python3 -I tests/rounds/next/whole.py judge "$out/looks" "$(wc -l < "$out/panics.txt")" > "$out/whole.txt" 2>&1 || its=$?
python3 -I third.py "$out" > "$out/third-count.txt" 2>&1; third=$(tail -n 1 "$out/third-count.txt" | cut -c1-80)
load=$(cut -d' ' -f1 "$out/load/word.txt" 2> /dev/null)
[ "$rc $count $its $load $third" = '0 0 0 HELD HELD through 2' ] && word=HELD ||
  word="NOT HELD: the loop $rc, the second counter $count, the third counter: ${third:-no word}, the server $its, the load ${load:-without a word}"
echo "$word" | tee "$out/word.txt"
[ "$word" = HELD ]
