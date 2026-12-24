#!/usr/bin/env bash
# Finds the kept disk by its place and size, gives it a file system when it has none, and mounts it on /keep. It runs at
# every normal start before anybody uses that. Memory loses its content with the power, so an empty kept disk is normal
# and is made again under the same id. A damaged one is not empty: it says which machines must not be started by
# themselves, so only a person may throw it away. When a Linux without our words has run in between, it took this memory
# for itself, and what still looks right is not to be trusted. What is somebody else's stays as it is in every case, and
# in a second Linux nothing at all is made anew.
# What is refused here does not keep the server from its work: /keep is ordinary memory then (keep.mount), and why is in
# /run/raise/refused, for raise status.
# Usage: keep.sh [new | used]
#   new: throw our own kept disk away, whatever is on it, and make an empty one
#   used: only write down whether the Linux that runs took the memory of the kept disk for itself
set -euo pipefail
case ${1:-} in '' | new | used) ;; *) echo 'usage: keep.sh [new | used]'; exit 2 ;; esac
# shellcheck source=/dev/null
. /var/lib/raise/areas
used=/var/lib/raise/used # is there since such a Linux ran
words=$(cat /proc/cmdline)
# A failed read says nothing about this start.
[ -n "$words" ] || { echo '/proc/cmdline is empty'; exit 1; }
refused=/run/raise/refused device='' told=''
unprotected=/run/virtax/storage/unprotected # raise-keep.service writes it whenever this did not go well
anew='bash /usr/lib/raise/keep.sh new && systemctl reboot'

# Whether each byte of the kept disk is usual memory by a list of ranges, and no line of it says anything else of one.
# Then no drive of anybody can lie there, and no memory with a battery.
usual() { # usual < <first> <last> <type>, as whole numbers
  local start=$((KEEP_AT)) end=$((KEEP_AT + KEEP_SIZE - 1)) at from to type
  at=$start
  while read -r from to type; do
    [ "$to" -ge "$start" ] && [ "$from" -le "$end" ] || continue
    [ "$type" = 'System RAM' ] && [ "$from" -le "$at" ] || return 1
    [ "$to" -lt "$at" ] || at=$((to + 1))
  done
  [ "$at" -gt "$end" ]
}
firmware() {
  local part from to type
  for part in /sys/firmware/memmap/*; do
    from=$(cat "$part/start") && to=$(cat "$part/end") && type=$(cat "$part/type") || type=unknown from=$KEEP_AT to=$KEEP_AT
    echo "$((from)) $((to)) $type"
  done | sort -n
}
running() { sed -nE 's/^([0-9a-f]+)-([0-9a-f]+) : (.*)/0x\1 0x\2 \3/p' /proc/iomem | while read -r from to type; do echo "$((from)) $((to)) $type"; done; }
# A Linux without our words has this memory as its own, unless the firmware calls it something else.
taken() {
  [[ " $words " != *"!$KEEP_AT "* ]] && usual < <(running) || return 1
  : > "$used"
  sync -f "$used"
}
if [ "${1:-}" = used ]; then
  taken || true # ignored: a Linux that did not take it leaves it as it is
  exit 0
fi

# ignored: it ends with 1 when nothing is mounted there.
mounted=$(findmnt -n -o FSTYPE --mountpoint /keep) || true
# After a crash the second Linux has mounted it already and machines use it.
if [ "$mounted" = ext4 ]; then
  chmod 0700 /keep
  rm -f "$unprotected"
  echo '/keep is mounted already'
  [ "${1:-}" != new ] || { echo '/keep is in use: systemctl stop keep.mount first, which stops virtax here too. Nothing was changed.'; exit 1; }
  exit 0
fi

# A Linux that woke up after a crash has machines on this disk, whatever it looks like.
second=''
[[ $words != *raise.boot=* ]] || second=yes
if [ "$second ${1:-}" = 'yes new' ]; then
  echo 'This Linux woke up after a crash, and the kept disk may hold the only copy of its machines. Restart the server first. Nothing was changed.'
  exit 1
fi

install -d -m 0700 /run/raise
tell() { # tell <what raise status has to say as long as this Linux runs>
  echo "$1" | tee "$refused.new"
  mv "$refused.new" "$refused"
  told=yes
}
refuse() { # refuse <why> <what a person can do>
  tell "the kept disk${device:+ $device} was refused because $1. It stays as it is. $2"
  exit 1
}
# shellcheck disable=SC2329 # the trap calls it
late() { tell 'the kept disk was refused because keep.sh did not come to its end in time: journalctl -b -u raise-keep.service'; exit 1; }
trap late TERM
trap 'rc=$?; [ "$rc" = 0 ] || [ -n "$told" ] || tell "the kept disk was refused because keep.sh ended with $rc: journalctl -b -u raise-keep.service"; exit "$rc"' EXIT

look() { # sets device, or seen to what is there instead
  local disk at size
  device='' seen=''
  for disk in /sys/class/block/pmem*; do
    [ -e "$disk/device/resource" ] || continue
    at=$(cat "$disk/device/resource") size=$(($(cat "$disk/size") * 512))
    seen+="${seen:+, }$(basename "$disk") at $at with $size bytes"
    if [ $((at)) = $((KEEP_AT)) ] && [ "$size" = $((KEEP_SIZE)) ]; then device=/dev/$(basename "$disk"); fi
  done
  [ -n "$device" ]
}
# This one driver is all it waits for. To wait for every device of the server can take long: the driver of a graphics
# card was seen to try for nine seconds after a crash.
modprobe nd_pmem
for _ in $(seq 100); do ! look || break; sleep 0.1; done
if [ -z "$device" ]; then
  if [[ " $words " != *"!$KEEP_AT "* ]]; then
    next='The next start can have it again'
    ! taken || next='This Linux uses that memory itself, so the next start with kept memory makes a new one'
    refuse "this start has no kept memory at $KEEP_AT" "$next: systemctl reboot"
  fi
  refuse "there is none at $KEEP_AT with $((KEEP_SIZE)) bytes, only: ${seen:-none}" 'Call install.sh once more, then restart the server.'
fi

# Reads the first and the last MiB, because blkid says "nothing" also when it could not read, and the places of the
# copies: the file system has one of its own record at the start of some of its pieces of 128 MiB, which are 1 and the
# powers of 3, 5 and 7. Does one of them have our id?
copy=''
readable() {
  local base at id
  for at in 0 $(((KEEP_SIZE >> 20) - 1)); do
    dd if="$device" of=/dev/null bs=1M skip="$at" count=1 status=none || return 1
  done
  for base in 3 5 7; do
    for ((at = 1; at < KEEP_SIZE >> 27; at *= base)); do
      id=$(dd if="$device" bs=4096 skip=$((at << 15)) count=1 status=none | od -An -tx1 -v -j104 -N16 | tr -d ' \n') || return 1
      [ "$id" != "${KEEP_ID//-/}" ] || copy=yes
    done
  done
}
format() { # the one way to a new file system, whoever asks for it
  if [ -n "$second" ]; then
    echo "$1. This Linux woke up after a crash, so $device may hold the only copy of its machines and stays as it is. A restart of the server makes a new one."
    exit 1
  fi
  # What was on it before says nothing about whose memory it is now: somebody can have put other memory in.
  if [[ " $words " != *" memmap=$((KEEP_SIZE >> 20))M!$KEEP_AT "* ]] || ! usual < <(firmware); then
    refuse 'the firmware does not call it usual memory of this server' 'Another place for it takes a removal and a new installation.'
  fi
  mke2fs -q -F -t ext4 -b 4096 -m 0 -L keep -U "$KEEP_ID" "$device"
  rm -f "$used"
  echo "$1: a new file system on $device"
}
damaged() { refuse "it is damaged: $1" "To look at it and repair it: e2fsck -f $device && systemctl reboot. To throw it away: $anew"; }

readable || refuse 'it cannot be read' "To empty it: dd if=/dev/zero of=$device bs=1M; $anew"
unknown="so what is on it is not known" away="When nobody needs it: wipefs -a $device && $anew"
found=0
signature=$(blkid -p -o export "$device") || found=$?
[ "$found" = 0 ] || [ "$found" = 2 ] || refuse "blkid ended with $found, $unknown" "$away"
[ "$found" != 0 ] || [ -n "$signature" ] || refuse "blkid found something and does not name it, $unknown" "$away"
names=$(wipefs --noheadings --output TYPE,LABEL,UUID "$device") || refuse "wipefs ended with $?, $unknown" "$away"
# A drive that is divided has a PTTYPE instead of a type.
names+=$'\n'$(for name in '\(PT\)\?TYPE' LABEL UUID; do sed -n "s/^$name=//p" <<< "$signature"; done | xargs)
names=$(sed -E 's/ +/ /g; s/ $//; /^$/d' <<< "$names" | sort -u)
ours="ext4 keep $KEEP_ID"
case $names in
  "$ours") state=ours ;;
  '') state=empty ;;
  *) refuse "something that is not ours is on it: $(grep -vxF -- "$ours" <<< "$names" | paste -sd ,)" "$away" ;;
esac
[ "$state$copy" != emptyyes ] || state=headless
[ ! -e "$used" ] || state=used

case "$state ${1:-}" in
  'used '*) format 'a start without kept memory has used it' ;;
  *' new') format 'the old one was thrown away as asked' ;;
  # Nobody knows anything on it. It is not all zeros either: what the Linux before the last restart had there is still
  # there.
  'empty '*) format 'the kept disk was empty' ;;
  'headless '*) damaged 'its start is gone' ;;
  'ours '*)
    # All of it, not only whether it was left in good order: memory that was without power for a moment can have a good
    # start and broken pieces behind it. The file system has a sum on each record of its own.
    rc=0
    e2fsck -f -p "$device" || rc=$?
    # 1 is repaired. From 4 on it cannot be used.
    [ "$rc" -lt 4 ] || damaged "e2fsck ended with $rc"
    ;;
esac

if [ -n "$mounted" ]; then
  tell 'the kept disk was refused at this start and is in order now. The next start has it: systemctl reboot'
  exit 0
fi
# What is kept names addresses in memory and holds the state of machines. Its root is closed before anybody sees it.
aside=$(mktemp -d /run/raise-keep.XXXXXX)
mount -o dax=always,sync "$device" "$aside"
chmod 0700 "$aside"
umount "$aside"
rmdir "$aside"
mkdir -p /keep
mount -o dax=always,sync,nosuid,nodev,noexec "$device" /keep
rm -f "$refused" "$unprotected"
# As long as systemd has not seen it, it would mount ordinary memory over it.
for _ in $(seq 100); do
  [ "$(timeout -k 2 20 systemctl show --property ActiveState --value keep.mount)" != active ] || exit 0
  sleep 0.1
done
umount /keep
refuse 'systemd did not see in 10 s that it was mounted' 'Restart the server: systemctl reboot'
