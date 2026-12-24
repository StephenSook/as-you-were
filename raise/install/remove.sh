#!/usr/bin/env bash
# Takes back everything that install.sh did. The boot settings, units and drivers are then those from before it.
# The memory comes back with the next restart. A further call after an error goes on where the last one stopped.
# Usage: remove.sh
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
state=/var/lib/raise lib=/usr/lib/raise generator=/usr/lib/systemd/system-generators/raise
menu=/etc/default/grub.d/zz-raise.cfg grub=/boot/grub/grub.cfg
command=/usr/local/sbin/raise
[ $# = 0 ] || { echo 'usage: remove.sh'; exit 2; }
[ "$(id -u)" = 0 ] || { echo 'run this as root'; exit 2; }
[ -d "$state" ] || { echo 'Nothing of ours is installed. Nothing was changed.'; exit 0; }

refuse() { echo "$1 Nothing was changed."; exit 1; }
# As install.sh and came-up.sh.
install -d -m 0700 /run/raise
exec 7> /run/raise/install.lock
flock -w 60 7 || refuse 'The installer runs, or another removal.'
# Its machines use the memory of the dead Linux, and its storage server may be the one that was started before it.
! grep -q 'raise\.boot=' /proc/cmdline || refuse 'This Linux woke up after a crash. Restart the server first.'
# Without us virtax would start these from their disks.
# ignored: where that folder is not there, nobody waits.
waiting=$(find /keep/worker -name '*.json' -printf '%f ' 2> /dev/null) || true
[ -z "$waiting" ] || refuse "Machines that did not come back after a crash wait for a person: ${waiting//.json/}. Stop each of them (vx machine stop), then the worker takes its file away."
# From here on virtax's services would know nothing of what a second Linux has kept for them. These two would load it again.
for unit in raise-watch.timer raise-watch.service raise-arm.service raise-net.service; do
  # Before the first restart there are none.
  if [ "$(systemctl show --property LoadState --value "$unit")" = loaded ]; then systemctl stop "$unit"; fi
done
# What raise did not load itself in this start is a dump tool's, and it stays. raise takes out nothing else.
if [ -x "$lib/raise" ] && [ -e /run/raise/load.json ] && [ "$(cat /sys/kernel/kexec_crash_loaded)" != 0 ]; then
  said=$("$lib/raise" disarm 2>&1) || {
    # ignored: the reason to stop here is the more important one.
    systemctl start --no-block raise-net.service raise-watch.timer || true
    refuse "The second Linux that is loaded stays loaded: ${said#NOT PROTECTED: }."
  }
fi
# shellcheck source=raise/install/packages.sh
. "$here/packages.sh"

[ "$(readlink "$command")" != "$lib/raise" ] || rm "$command"
hangs=/etc/systemd/system.conf.d/90-raise.conf
rm -f "$generator" /etc/modprobe.d/raise.conf /etc/sysctl.d/90-raise.conf "$hangs" /usr/lib/systemd/system-shutdown/raise.shutdown
[ ! -d "${hangs%/*}" ] || rmdir --ignore-fail-on-non-empty "${hangs%/*}"
[ ! -f "$state/panics" ] || sysctl -q -p "$state/panics"
bash "$here/apic.sh" on
bash "$here/dumps.sh" on
systemctl daemon-reload

rm -f "$menu" /etc/grub.d/01_raise /etc/grub.d/42_raise "$(realpath "$grub").raise"
update-grub > /dev/null 2>&1 || { echo 'update-grub failed: call remove.sh again when that is repaired'; exit 1; }
if [ -f "$state/areas" ]; then
  # shellcheck source=/dev/null
  . "$state/areas"
  if grep -qF "memmap=$((KEEP_SIZE >> 20))M!$KEEP_AT" "$grub"; then
    echo "the boot menu still has our areas, and not from us: grep -rn 'memmap=' /etc/default/grub*"
    exit 1
  fi
fi
grub-editenv - unset raise_state raise_good
rm -rf "$lib"
# Last, because a further call needs it.
rm -rf "$state"
echo 'Removed. Restart this server now: until then the memory stays taken, and services that run go on with /keep.'
