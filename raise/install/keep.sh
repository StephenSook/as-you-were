#!/usr/bin/env bash
# Finds the kept disk by its place and size and gives it a file system when it has none.
# Runs at every normal start before /keep is mounted. Memory loses its content with the power, so
# an empty kept disk is normal and is made again under the same id.
set -euo pipefail
# shellcheck source=/dev/null
. /var/lib/raise/areas

# After a crash the second Linux has mounted it already and machines use it.
if mountpoint -q /keep; then echo '/keep is mounted already'; exit 0; fi

device='' seen=''
for disk in /sys/class/block/pmem*; do
  [ -e "$disk/device/resource" ] || continue
  at=$(cat "$disk/device/resource") size=$(($(cat "$disk/size") * 512))
  seen+="${seen:+, }$(basename "$disk") at $at with $size bytes"
  if [ $((at)) = $((KEEP_AT)) ] && [ "$size" = $((KEEP_SIZE)) ]; then device=/dev/$(basename "$disk"); fi
done
[ -n "$device" ] || { echo "no kept disk at $KEEP_AT with $((KEEP_SIZE)) bytes; there is: ${seen:-none}"; exit 1; }

format() {
  mke2fs -q -F -t ext4 -b 4096 -m 0 -L keep -U "$KEEP_ID" "$device"
  udevadm settle
  echo "$1: a new file system on $device"
}
found=0
signature=$(blkid -p -o export "$device") || found=$?
# blkid ends with 2 when it finds nothing at all. Any other bad end does not mean that it is empty.
if [ "$found" = 2 ]; then format 'the kept disk was empty'; exit 0; fi
[ "$found" = 0 ] || { echo "cannot tell what is on $device (blkid ended with $found)"; exit 1; }
type=$(sed -n 's/^TYPE=//p' <<< "$signature") id=$(sed -n 's/^UUID=//p' <<< "$signature")
if [ "$type" != ext4 ] || [ "$id" != "$KEEP_ID" ]; then
  echo "$device has something that is not ours: ${type:-unknown} ${id:-without id}. It stays as it is."
  exit 1
fi
rc=0
e2fsck -p "$device" || rc=$?
# 1 is repaired. From 4 on it cannot be used, and a normal start needs nothing of what was in it.
if [ "$rc" -ge 4 ]; then format 'the kept disk was damaged'; fi
