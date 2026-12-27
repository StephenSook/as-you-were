#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Runs on a test server after a crash, when machines have gone on there. It takes memory, on purpose, until the kernel has
# had to end so many programs for it. It holds that for some seconds and gives it back. It says which programs those were.
# It fails when the monitor of a machine that came back was one of them, or when they were not as many as asked for: then
# too little was tried.
#
#   fill.sh <programs> <seconds>    begins, and does not wait: the login from which it was called can be one of the
#                                   programs that end
#   fill.sh said <programs>         waits for the end, and says what came of it
set -euo pipefail

said=/run/fill.txt
raised() { pgrep -f '^/usr/local/bin/virtax-vmm --orders /run/virtax/vmm/raised-' | sort -n | xargs; }
ended() { dmesg | sed -n 's/.*Out of memory: Killed process [0-9]* (\([^)]*\)).*/\1/p'; }
available() { awk '$1 == "MemAvailable:" { print int($2 / 1024) }' /proc/meminfo; }

if [ "${1:-}" = said ]; then
  for _ in $(seq 100); do ! grep -qs '^ended by the kernel' "$said" || break; sleep 1; done
  cat "$said"
  grep -q '^monitors: all there' "$said" || exit 1
  [ "$(sed -n 's/^ended by the kernel: \([0-9]*\).*/\1/p' "$said")" -ge "${2:?how many programs}" ] ||
    { echo "fill: the kernel had to end less than $2 programs"; exit 2; }
  exit
fi
if [ "${3:-}" != protected ]; then
  # The kernel must not end this program itself.
  exec systemd-run --quiet --collect -p OOMScoreAdjust=-1000 bash "$(realpath "$0")" "${1:?how many programs}" "${2:?how many seconds}" protected
fi

before=$(raised)
known=$(ended | wc -l)
[ -n "$before" ] || { echo 'fill: no machine came back here' > "$said"; exit 2; }
for one in $before; do echo "monitor $one: oom_score_adj $(cat "/proc/$one/oom_score_adj")"; done > "$said"
place=$(mktemp -d)
mount -t tmpfs -o size=100% fill "$place"
trap 'umount "$place"; rmdir "$place"' EXIT
# What is called available is less than what the kernel finds when it looks for more. So it is taken piece by piece until
# programs end, and never more than the server has.
most=$(awk '$1 == "MemTotal:" { print int($2 / 1024 / 16) }' /proc/meminfo)
end=$((SECONDS + 60))
for _ in $(seq "$most"); do
  [ $(($(ended | wc -l) - known)) -lt "$1" ] && [ "$SECONDS" -lt "$end" ] || break
  dd if=/dev/zero bs=1M count=16 status=none >> "$place/all" || break
done
sleep "$2"
{
  echo "taken: $(($(stat -c %b "$place/all") / 2048)) MiB, available at the end: $(available) MiB"
  after=$(raised)
  if [ "$before" = "$after" ]; then echo 'monitors: all there'; else echo "monitors before: $before; after: ${after:-none}"; fi
  echo "ended by the kernel: $(($(ended | wc -l) - known)): $(ended | tail -n +$((known + 1)) | sort | uniq -c | sort -rn | awk '{ printf "%s%s x%s", sep, $2, $1; sep = ", " }')"
} >> "$said"
