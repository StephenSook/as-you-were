#!/usr/bin/env bash
# Looks whether virtax's storage server and its worker run with their folders in /keep. One that was started before the
# installation does not, and a crash takes what it has. And whether only root gets into /keep.
# Usage: kept.sh check
#   says NOT PROTECTED with the reason and ends with 1 when there is one
set -euo pipefail
[ "$*" = check ] || { echo 'usage: kept.sh check'; exit 2; }

bad=0
while read -r unit word; do
  pid=$(systemctl show --property MainPID --value "$unit")
  # One that does not run has nothing to lose, and it gets the folders when it starts.
  if [ "$pid" != 0 ] && ! grep -qzxF "$word" "/proc/$pid/environ"; then
    echo "NOT PROTECTED: $unit was started without /keep: systemctl restart $unit"
    bad=1
  fi
done << 'UNITS'
virtax-storage.service VIRTAX_KEEP_STORAGE=/keep/storage
virtax-worker.service VIRTAX_KEEP_MACHINES=/keep/machines
UNITS
if [ "$(stat -c '%U %a' /keep)" != 'root 700' ]; then
  echo 'NOT PROTECTED: others than root get into /keep, where the state of machines is: chown root /keep && chmod 700 /keep'
  bad=1
fi
exit "$bad"
