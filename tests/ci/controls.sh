#!/usr/bin/env bash
# The controls of tests/rounds/cpu.sh that were played, judged again: each has to be WRONG, and for its own reason.
# controls.sh [<root of the repository>]
set -euo pipefail
cd "${1:-$(dirname "${BASH_SOURCE[0]}")/../..}"
# count.py ends with 0 where it judged nothing, so this many have to be among them.
least=3
code=0
said=$(python3 -B tests/rounds/cpu/count.py results/crash-controls-1/CONTROL-*/) || code=$?
printf '%s\n' "$said"
[ "$code" = 0 ] || { echo "controls: count.py ended with $code"; exit 1; }
judged=$(sed -nE 's/^CONTROL-[a-z-]+: [0-9]+ rounds, ([0-9]+) as it has to be, .*/\1/p' <<< "$said" | awk '{ n += $1 } END { print n + 0 }')
[ "$judged" -ge "$least" ] || { echo "controls: only $judged were judged, there were at least $least"; exit 1; }
echo "controls: $judged judged, each wrong for its own reason"
