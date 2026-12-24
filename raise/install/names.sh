#!/usr/bin/env bash
# What is on this drive, in udev's words? For names.rules: udev could not read it just now, because something writes to it.
# Usage: names.sh <drive>
# It ends with 1 when nothing was found in about two seconds. udev waits for it. Only a read that the kernel does not let go of can
# make that longer, and then udev's own read of that drive hangs as well.
set -uo pipefail
up() { # up: hundredths of a second since this Linux started, a clock that nobody sets
  local seconds
  read -r seconds _ < /proc/uptime
  now=$((10#${seconds/./}))
}
up
end=$((now + 200))
while up && [ "$now" -lt "$end" ]; do
  printf -v left '%d.%02d' $(((end - now) / 100)) $(((end - now) % 100))
  # With its whole path, because udev's programs have no PATH. It only reads, so it can be killed.
  if said=$(timeout -s KILL "$left" /usr/sbin/blkid --probe --output udev "$1") && [[ $said == *ID_FS_USAGE=* ]]; then
    printf '%s\n' "$said"
    exit 0
  fi
  sleep 0.05
done
exit 1
