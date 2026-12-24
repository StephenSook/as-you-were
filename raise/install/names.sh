#!/usr/bin/env bash
# What is on this drive, in udev's words? For names.rules: udev could not read it just now, because something writes to it.
# Usage: names.sh <drive>
# It ends with 1 when nothing was found in two seconds. udev waits for it.
set -uo pipefail
while [ "$SECONDS" -lt 2 ]; do
  # With its whole path, because udev's programs have no PATH.
  if said=$(timeout -k 1 2 /usr/sbin/blkid --probe --output udev "$1") && [[ $said == *ID_FS_USAGE=* ]]; then
    printf '%s\n' "$said"
    exit 0
  fi
  sleep 0.05
done
exit 1
