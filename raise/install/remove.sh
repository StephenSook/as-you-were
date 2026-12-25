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
# Without us virtax would start these from their disks. Who waits is written on the kept disk. When a start has the memory of
# that and has refused it, /keep is ordinary memory and knows nothing of them. A start without our words has used that
# memory itself, so nothing is left there.
unseen='Whether machines wait for a person after a crash cannot be seen'
if [ -e "$state/areas" ]; then
  # shellcheck source=/dev/null
  . "$state/areas"
  words=$(cat /proc/cmdline) && [ -n "$words" ] || refuse "$unseen: /proc/cmdline does not read."
  if [[ " $words " = *"!$KEEP_AT "* ]] && [ "$(findmnt -n -o FSTYPE --mountpoint /keep)" != ext4 ]; then
    why=$(cat /run/raise/refused 2> /dev/null) || why='why is in journalctl -b -u raise-keep.service'
    refuse "$unseen, because the kept disk is not mounted: ${why%.}. When nobody needs what is on it: grub-reboot raise-without && systemctl reboot, and then call this again."
  fi
fi
waiting=''
if [ -e /keep ]; then
  # Asked for by its name it would be not there and not readable in the same words.
  waiting=$(find /keep -mindepth 1 -maxdepth 1 -name worker 2>&1) || refuse "$unseen: $waiting."
  [ -z "$waiting" ] || waiting=$(find /keep/worker -ignore_readdir_race -name '*.json' -printf '%f ' 2>&1) || refuse "$unseen: $waiting."
fi
[ -z "$waiting" ] || refuse "Machines that did not come back after a crash wait for a person: ${waiting//.json/}. Stop each of them (vx machine stop), then the worker takes its file away."
# shellcheck source=/dev/null
. "$here/packages.sh"
# Only arm.sh loads a second Linux by itself, and it waits for this lock. So nothing has to be stopped before the one that
# is loaded is out, and a refusal leaves all as it was.
exec 9> /run/raise/arm.lock
flock -n 9 || {
  echo 'A second Linux is being made ready. That can take some minutes, and this waits for its end.'
  flock -w 600 9 || refuse 'It has not ended in 10 minutes: systemctl status raise-arm raise-watch.'
}
# After all that waits. The boot menu lies there: when /boot has lost its drive update-grub fails, and by then our units would be
# gone while the menu still takes the memory.
said=$(bash "$here/boot.sh") || refuse "${said:-/boot could not be looked at}."
[ -z "$said" ] || echo "$said"
# systemd can have no unit for it although it had a drive: the line in /etc/fstab went away, or systemd could not read it.
if [ -d "$state/before" ] && ! mountpoint -q /boot; then
  mounts=$(cat "$state/before/mounts") || refuse 'Whether /boot had a drive before the installation cannot be read.'
  [[ $'\n'$mounts != *$'\n/boot '* ]] || refuse '/boot is not mounted, and it was before the installation: mount /boot.'
fi
# A drive that somebody mounted there would go with it, and what is on it would be deleted. And a folder that is a mount
# itself cannot be moved: that would end every removal, after all else is gone.
for folder in "$state" "$lib"; do
  there=$(awk -v at="$folder" '$5 == at || index($5, at "/") == 1 {print $5; exit}' /proc/self/mountinfo) ||
    refuse "Whether something is mounted at $folder cannot be read."
  [ -z "$there" ] || refuse "Something is mounted at $there, and what is on it is not ours: umount it first."
done
# What the installer wrote down goes into this folder at the end, and only that is deleted. It is new, so nothing in it is
# somebody else's. It goes when it is empty.
gone=$(mktemp -d "$state.XXXXXX") || refuse "No folder can be made beside $state."
trap 'rmdir "$gone" 2> /dev/null || true' EXIT # ignored: with something left in it, it stays, and that was said
# What raise did not load itself in this start is a dump tool's, and it stays. raise takes out nothing else.
if [ -x "$lib/raise" ] && [ -e /run/raise/load.json ] && [ "$(cat /sys/kernel/kexec_crash_loaded)" != 0 ]; then
  said=$("$lib/raise" disarm 2>&1) || refuse "The second Linux that is loaded stays loaded: ${said#NOT PROTECTED: }."
fi
# From here on virtax's services would know nothing of what a second Linux has kept for them.
for unit in raise-watch.timer raise-watch.service raise-arm.service raise-net.service; do
  # Before the first restart there are none.
  if [ "$(systemctl show --property LoadState --value "$unit")" = loaded ]; then systemctl stop "$unit"; fi
done

[ "$(readlink "$command")" != "$lib/raise" ] || rm "$command"
hangs=/etc/systemd/system.conf.d/90-raise.conf
rm -f "$generator" /etc/modprobe.d/raise.conf /etc/sysctl.d/90-raise.conf "$hangs" /usr/lib/systemd/system-shutdown/raise.shutdown \
  /etc/udev/rules.d/61-raise-names.rules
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
# Why the last crash took the machines with it: a later installation would tell it as its own.
rm -f /var/lib/virtax/raised/last.json
rm -rf --one-file-system "$lib"
made=''
[ ! -e "$state/keep-made" ] || made=yes
# A further call needs all of it or nothing, so it goes away in one step.
mv -T "$state" "$gone/state"
echo 'Removed. Restart this server now: until then the memory stays taken, and services that run go on with /keep.'
# It can go now only when nothing was mounted there yet. One that was there before the installation stays.
[ -z "$made" ] || rmdir /keep 2> /dev/null || echo 'After it the folder /keep is empty and nobody needs it: rmdir /keep'
rm -rf --one-file-system "$gone/state" || { echo "Something of what the installer had written down could not be deleted, and nobody needs it: $gone"; exit 1; }
