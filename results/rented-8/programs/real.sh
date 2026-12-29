#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# usage, on the caller's server, in the folder of real.py: real.sh try|plant|row|control <new folder> <words for real.py...>
# As tests/chain/chain.sh: panics.py looks at the console beside it, then the second counter counts, which reads the raw files alone, and
# whole.py says what each Linux had of the server. It writes said.txt into the folder and ends with 0 when all came as it has to.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 2
part=$1 out=$2 rc=0 count=0 its=0; shift 2
[ ! -e "$out" ] || { echo "$out is there"; exit 2; }
console=${AYW_STATE:?}/metal-2/console.txt; [ -f "$console" ] || { echo 'no console'; exit 2; }
from=$(bash tests/metal/server.sh show 2 | sed -n 's/^listener_address=//p'); [ -n "$from" ] || { echo 'the server does not say from where it is asked'; exit 2; }
python3 -I tests/hundred/panics.py "$out.panics" A="$console" & looks=$!
trap 'kill "$looks" 2> /dev/null' EXIT
for _ in $(seq 50); do [ ! -e "$out.panics" ] || break; sleep 0.1; done; [ -e "$out.panics" ] || { echo 'the look at the console did not begin'; exit 2; }
python3 -B real.py "$part" "$out" --server 2 --caller "$from" --last "${LAST:-1798578000}" "$@" > "$out.said" 2>&1 || rc=$?
kill "$looks"; wait "$looks" 2> /dev/null; mv "$out.panics" "$out/panics.txt"; mv "$out.said" "$out/said.txt"
python3 -I tests/hundred/count.py "$out" > "$out/second-count.txt" 2>&1 || count=$?
python3 -I tests/rounds/next/whole.py judge "$out/looks" "$(wc -l < "$out/panics.txt")" > "$out/whole.txt" 2>&1 || its=$?
lost=$(grep -c '^LOST: ' "$out/second-count.txt")
case $part in
  control) [ "$rc $count $lost" = '0 1 3' ] && word='THE CONTROL FAILED AS IT HAS TO' || word="THE CONTROL DID NOT COME AS IT HAS TO: $rc, $count and $lost" ;;
  row) [ "$rc $count" = '0 0' ] && word=HELD || word="NOT HELD: the loop $rc, the second counter $count" ;;
  try) [ "$rc $count" = '0 0' ] && word='THE TRIAL WENT THROUGH' || word="THE TRIAL DID NOT: $rc and $count" ;;
  plant) grep -q 'pages of the machine.s memory were wrong' "$out/said.txt" && [ "$count" = 1 ] && word='BOTH COUNTERS SAW THE CHANGED BYTE' || word="THE CHANGED BYTE WAS NOT SEEN: $rc and $count" ;;
esac
echo "$word (the server whole again: $([ "$its" = 0 ] && echo yes || echo "no, see whole.txt"))" | tee "$out/word.txt"
