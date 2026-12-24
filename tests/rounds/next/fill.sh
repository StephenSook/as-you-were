#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Runs on a test server after a crash, when machines have gone on there. It takes memory, on purpose, until the kernel has
# ended so many programs for want of it, holds what it has for some seconds, and gives it back. It says which programs
# those were. It fails when the monitor of a machine that came back was one of them, or when they were not that many: then
# too little was tried.
#
#   fill.sh <programs> <seconds>
set -euo pipefail

if [ "${3:-}" != protected ]; then
  # The kernel must not end this program itself.
  exec systemd-run --quiet --wait --pipe --collect -p OOMScoreAdjust=-1000 bash "$0" "${1:?how many programs}" "${2:?how many seconds}" protected
fi
raised() { pgrep -f '^/usr/local/bin/virtax-vmm --orders /run/virtax/vmm/raised-' | sort -n | xargs; }
ended() { dmesg | sed -n 's/.*Out of memory: Killed process [0-9]* (\([^)]*\)).*/\1/p'; }
available() { awk '$1 == "MemAvailable:" { print int($2 / 1024) }' /proc/meminfo; }

before=$(raised)
known=$(ended | wc -l)
[ -n "$before" ] || { echo 'fill: no machine came back here'; exit 2; }
for one in $before; do echo "monitor $one: oom_score_adj $(cat "/proc/$one/oom_score_adj")"; done
place=$(mktemp -d)
mount -t tmpfs -o size=100% fill "$place"
trap 'umount "$place"; rmdir "$place"' EXIT
end=$((SECONDS + 60)) piece=0
while [ "$(ended | wc -l)" -lt $((known + $1)) ] && [ "$SECONDS" -lt "$end" ]; do
  piece=$((piece + 1))
  dd if=/dev/zero of="$place/$piece" bs=1M count=4 status=none || sleep 0.2
done
sleep "$2"
after=$(raised)
echo "taken: $((piece * 4)) MiB, available at the end: $(available) MiB"
echo "ended by the kernel: $(ended | tail -n +$((known + 1)) | sort | uniq -c | sort -rn | awk '{ printf "%s%s x%s", sep, $2, $1; sep = ", " }')"
echo "monitors before: $before; after: ${after:-none}"
[ "$before" = "$after" ] || exit 1
[ "$(ended | wc -l)" -ge $((known + $1)) ] || { echo "fill: the kernel had to end less than $1 programs"; exit 2; }
