#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# alike.sh, on the server, before each of the three measurements of part 2 and right after a usual restart: that all three begin alike.
# It pauses what Ubuntu does by itself, until the next restart, and waits at most 3 hours until the drives have nothing to put in order.
# It ends with 0 when all is so, and then a measurement may begin
set -uo pipefail; bad=0; want() { if [ "$2" = "$3" ]; then echo "ok  $1"; else echo "NOT $1: $2"; bad=1; fi; }
units='apt-daily.timer apt-daily-upgrade.timer apt-daily.service apt-daily-upgrade.service unattended-upgrades.service fwupd-refresh.timer man-db.timer mdcheck_start.timer mdcheck_continue.timer fstrim.timer'
for unit in $units; do systemctl stop "$unit" 2> /dev/null || true; done  # ignored: a server need not have each of them, and the next lines look
busy() { grep -cE 'resync|recovery|reshape|check *=' /proc/mdstat 2> /dev/null || true; }
for _ in $(seq 1080); do [ "$(busy)" -gt 0 ] || break; sleep 10; done
want 'no drive is put in order' "$(busy)" 0
want 'what Ubuntu does by itself is paused' "$(for unit in $units; do systemctl is-active "$unit"; done | grep -cE '^(active|activating)$')" 0
want 'no machine is there' "$(vx machine list --json | jq '.machines | length')" 0
want 'this Linux began the usual way' "$(grep -c 'raise\.boot=' /proc/cmdline)" 0
echo "up for $(cut -d. -f1 /proc/uptime) s, load $(cut -d' ' -f1-3 /proc/loadavg), $(awk '/^MemAvailable/ {print int($2 / 1024)}' /proc/meminfo) MiB free, $(uname -r)"
exit $bad
