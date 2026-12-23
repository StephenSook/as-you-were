#!/usr/bin/env bash
# Takes back everything that install.sh did. The boot settings, units and drivers are then those from before it.
# The memory comes back with the next restart. A further call after an error goes on where the last one stopped.
# Usage: remove.sh
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
state=/var/lib/raise lib=/usr/lib/raise units=/etc/systemd/system
menu=/etc/default/grub.d/zz-raise.cfg grub=/boot/grub/grub.cfg
[ $# = 0 ] || { echo 'usage: remove.sh'; exit 2; }
[ "$(id -u)" = 0 ] || { echo 'run this as root'; exit 2; }
[ -d "$state" ] || { echo 'Nothing of ours is installed. Nothing was changed.'; exit 0; }

refuse() { echo "$1 Nothing was changed."; exit 1; }
# Its machines use the memory of the dead Linux, and its storage server may be the one that was started before it.
! grep -q 'raise\.still=' /proc/cmdline || refuse 'This Linux woke up after a crash. Restart the server first.'
# Without us virtax would start these from their disks.
# ignored: where that folder is not there, nobody waits.
waiting=$(find /keep/worker -name '*.json' -printf '%f ' 2> /dev/null) || true
[ -z "$waiting" ] || refuse "Machines that did not come back after a crash wait for a person: ${waiting//.json/}. Stop each of them (vx machine stop), then the worker takes its file away."
# From here on virtax's services would know nothing of what a second Linux has kept for them.
if [ "$(cat /sys/kernel/kexec_crash_loaded)" != 0 ]; then
  # ignored: the next line asks the kernel itself.
  kexec -p -u > /dev/null 2>&1 || true
  [ "$(cat /sys/kernel/kexec_crash_loaded)" = 0 ] || refuse 'The second Linux is loaded and could not be unloaded: raise disarm.'
fi

rm -f "$units/virtax-storage.service.d/keep.conf" "$units/virtax-worker.service.d/raise.conf"
# Somebody else may have a file there too.
# ignored: a folder that is not there is what we want.
rmdir --ignore-fail-on-non-empty "$units/virtax-storage.service.d" "$units/virtax-worker.service.d" 2> /dev/null || true
[ ! -e "$units/raise-net.service" ] || systemctl disable --quiet --now raise-net.service
[ ! -e "$units/keep.mount" ] || systemctl disable --quiet keep.mount
rm -f "$units/raise-net.service" "$units/keep.mount" "$units/raise-keep.service" /etc/modprobe.d/raise.conf /etc/sysctl.d/90-raise.conf
bash "$here/apic.sh" on
bash "$here/dumps.sh" on
systemctl daemon-reload

rm -f "$menu"
update-grub > /dev/null 2>&1 || { echo 'update-grub failed: call remove.sh again when that is repaired'; exit 1; }
if [ -f "$state/areas" ]; then
  # shellcheck source=/dev/null
  . "$state/areas"
  if grep -qF "memmap=$((KEEP_SIZE >> 20))M!$KEEP_AT" "$grub"; then
    echo "the boot menu still has our areas, and not from us: grep -rn 'memmap=' /etc/default/grub*"
    exit 1
  fi
fi
rm -rf "$lib"
# Last, because a further call needs it.
rm -rf "$state"
echo 'Removed. Restart this server now: until then the memory stays taken, and services that run go on with /keep.'
