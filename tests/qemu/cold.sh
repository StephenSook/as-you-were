#!/usr/bin/env bash
# Has a server its kept disk at each start after the power was off? That memory is empty then, so the disk gets a new file
# system while the server starts, beside everything else that looks at new drives.
# Usage: cold.sh <number of the virtual server> <starts> [slow | unnamed]
#   slow      planted: udev has looked at the kept disk, and is busy with it for 6 s while the file system is made
#   unnamed   planted: udev gives the kept disk no further name, as when it is never told of the new file system
# As for install.sh: SERVER_WORDS are those with which server.sh made it. The installer has put raise on it before.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 1
server=${SERVER:-tests/qemu/server.sh}
[[ $# -ge 2 && $2 =~ ^[1-9][0-9]*$ && ${3:-slow} =~ ^(slow|unnamed)$ ]] || { sed -n '4s/^# //p' "$0" >&2; exit 2; }
n=$1 starts=$2 planted=${3:-} without=0 took=()
read -ra made <<< "${SERVER_WORDS:?are those with which server.sh made this server}"

on() { bash "$server" ssh "$n" "$1" < /dev/null; }
if [ "$planted" = unnamed ]; then
  on 'echo "SUBSYSTEM==\"block\", KERNEL==\"pmem0\", SYMLINK=\"\"" > /etc/udev/rules.d/99-planted.rules; sync' || exit 1
elif [ "$planted" = slow ]; then
  on 'mkdir -p /etc/systemd/system/raise-keep.service.d
    printf "[Service]\nExecStartPre=/bin/sleep 2\n" > /etc/systemd/system/raise-keep.service.d/planted.conf
    echo "SUBSYSTEM==\"block\", KERNEL==\"pmem0\", PROGRAM=\"/bin/sleep 6\"" > /etc/udev/rules.d/61-planted.rules; sync' || exit 1
fi
for ((i = 1; i <= starts; i++)); do
  bash "$server" down "$n" > /dev/null 2>&1
  bash "$server" up "$n" "${made[@]}" > /dev/null 2>&1 || echo "start $i: virtax did not come up"
  # shellcheck disable=SC2016 # it runs over there
  said=$(on 'for _ in $(seq 100); do systemctl list-jobs --no-legend | grep -qE "keep|x2duuid" || break; sleep 1; done
    findmnt -no FSTYPE,SOURCE /keep || echo none none
    journalctl -b -o cat -u raise-keep.service | grep -c "the kept disk was empty: a new file system"
    systemctl show --property InactiveExitTimestampMonotonic,ActiveEnterTimestampMonotonic raise-keep.service | cut -d= -f2 | sort -n
    dmesg | sed -n "s/.*kvm-clock: using sched offset of \([0-9]*\) cycles.*/\1/p" | head -1
    systemctl is-active virtax-storage; find /dev/disk/by-uuid -lname "*/pmem0" | wc -l
    cat /proc/sys/kernel/random/boot_id' | xargs)
  read -r type source new from to cycles storage names boot <<< "$said"
  [ -n "${boot:-}" ] || { echo "start $i said: $said"; exit 1; }
  [ "$planted" != unnamed ] || [ "$names" = 0 ] || { echo "start $i: the kept disk has its name, so nothing was planted"; exit 1; }
  # A server that is only restarted has its memory still, and shows nothing.
  [ "$new" = 1 ] || { echo "start $i: no new file system was made, so its memory was not empty"; exit 1; }
  [ "$type $source" = 'ext4 /dev/pmem0' ] || without=$((without + 1))
  took+=($(((to - from) / 1000)))
  echo "start $i: /keep is $type on $source, clock offset $cycles cycles, raise-keep took $(((to - from) / 1000)) ms, virtax-storage is $storage, boot $boot"
done
if [ -n "$planted" ]; then on 'rm -rf /etc/systemd/system/raise-keep.service.d /etc/udev/rules.d/??-planted.rules; sync'; fi
mapfile -t took < <(printf '%s\n' "${took[@]}" | sort -n)
echo "raise-keep: middle ${took[starts / 2]} ms, most ${took[-1]} ms"
case $planted in slow) how=', with a slow udev' ;; unnamed) how=', without a name from udev' ;; *) how='' ;; esac
echo "$starts starts after the power was off$how: $without without the kept disk"
[ "$without" = 0 ]
