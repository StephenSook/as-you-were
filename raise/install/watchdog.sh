#!/usr/bin/env bash
# For the second Linux (raise-watchdog.service): when a driver hangs while it restarts the server, the watchdog of the
# hardware has to end that. It needs its driver, and Ubuntu loads none by itself. restart.sh starts it in the end.
# Usage: watchdog.sh
set -euo pipefail
for driver in hpwdt iTCO_wdt sp5100_tco i6300esb; do
  [ ! -e /dev/watchdog0 ] || break
  # The driver of the bridge says that this one is there. `raise grow` asks before anybody has loaded that.
  # ignored: a server without that bridge has no such watchdog.
  if [ "$driver" = iTCO_wdt ]; then modprobe lpc_ich 2> /dev/null || true; fi
  # ignored: some of them do not load without their hardware. Whether there is a watchdog now is asked below.
  modprobe "$driver" 2> /dev/null || true
  # ignored: it is no harm when one without hardware stays.
  [ -e /dev/watchdog0 ] || modprobe -r "$driver" 2> /dev/null || true
done
if [ ! -e /dev/watchdog0 ]; then
  echo 'There is no watchdog here: when a restart of this server hangs, somebody has to press reset.'
  exit 0
fi
# finalrd takes what is there when the server goes down.
mkdir -p /run/finalrd
ln -sf /usr/lib/raise/restart.sh /run/finalrd/raise.finalrd
echo "$(cat /sys/class/watchdog/watchdog0/identity) ends a restart that hangs"
