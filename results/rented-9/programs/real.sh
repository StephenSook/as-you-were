#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# usage, on the caller's server, in the folder of real.py: real.sh try|plant|row|plain <new folder> <words for real.py...>
# As tests/chain/chain.sh: panics.py looks at the console beside it, and beacon.py asks the public beacon. Then the second counter counts,
# which reads the raw files alone, whole.py says what each Linux had of the server, and draws.py checks every draw once more.
# It writes said.txt into the folder and ends with 0 when all came as it has to.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 2
part=$1 out=$2 rc=0 count=0 its=0 draws=0; shift 2
[ ! -e "$out" ] || { echo "$out is there"; exit 2; }
console=${AYW_STATE:?}/metal-2/console.txt; [ -f "$console" ] || { echo 'no console'; exit 2; }
from=$(bash tests/metal/server.sh show 2 | sed -n 's/^listener_address=//p'); [ -n "$from" ] || { echo 'the server does not say from where it is asked'; exit 2; }
python3 -I tests/hundred/panics.py "$out.panics" A="$console" & looks=$!
# In practice on a virtual server SERVE_WITH leads out of the test net, and PROGRAM is practice.py.
# shellcheck disable=SC2086 # some words, or none
${SERVE_WITH:-} python3 -B "$PWD/tests/chain/beacon.py" serve "$PWD/$out.beacon" & serves=$!
trap 'kill "$looks" "$serves" 2> /dev/null' EXIT
for _ in $(seq 50); do [ ! -e "$out.panics" ] || [ ! -d "$out.beacon" ] || break; sleep 0.1; done
[ -e "$out.panics" ] && [ -d "$out.beacon" ] || { echo 'the look at the console or the beacon did not begin'; exit 2; }
python3 -B "${PROGRAM:-real.py}" "$part" "$out" --server 2 --caller "$from" --last "${LAST:?}" --beacon "$out.beacon" "$@" > "$out.said" 2>&1 || rc=$?
kill "$looks" "$serves"; wait "$looks" "$serves" 2> /dev/null; mv "$out.panics" "$out/panics.txt"; mv "$out.said" "$out/said.txt"; mv "$out.beacon" "$out/beacon"
python3 -I tests/hundred/count.py "$out" > "$out/second-count.txt" 2>&1 || count=$?
python3 -I tests/rounds/next/whole.py judge "$out/looks" "$(wc -l < "$out/panics.txt")" > "$out/whole.txt" 2>&1 || its=$?
python3 -B draws.py "$out" > "$out/draws.txt" 2>&1 || draws=$?
lost=$(grep -c '^LOST: ' "$out/second-count.txt") load=$(cut -d' ' -f1 "$out/load/word.txt" 2> /dev/null)
case $part in
  row) [ "$rc $count $its $draws $load" = '0 0 0 0 HELD' ] && word=HELD || word="NOT HELD TO THE END: the loop $rc, the second counter $count, the server $its, the draws $draws, the load ${load:-without a word}" ;;
  plain) [ "$rc $count $lost $draws $load" = '0 1 3 0 LOST' ] && word='VIRTAX ALONE LOST BOTH MACHINES, AS IT HAS TO' || word="THE CONTROL DID NOT COME AS IT HAS TO: $rc, $count, $lost, $draws and ${load:-no word}" ;;
  try) [ "$rc $count $load" = '0 0 HELD' ] && word='THE TRIAL WENT THROUGH' || word="THE TRIAL DID NOT: $rc, $count and ${load:-no word}" ;;
  plant) grep -q 'pages of the machine.s memory were wrong' "$out/said.txt" && [ "$count" = 1 ] && word='BOTH COUNTERS SAW THE CHANGED BYTE' || word="THE CHANGED BYTE WAS NOT SEEN: $rc and $count" ;;
esac
echo "$word" | tee "$out/word.txt"
case $word in HELD | VIRTAX* | *THROUGH | BOTH*) exit 0 ;; *) exit 1 ;; esac
