#!/usr/bin/env bash
# Finds the kept disk by its place and size and gives it a file system when it has none.
# Runs at every normal start before /keep is mounted. Memory loses its content with the power, so
# an empty kept disk is normal and is made again under the same id. A damaged one is not empty: after a crash
# it can hold the only copy of the machines, so only a person may throw it away. When a Linux without our words has run
# in between, it took this memory for itself, as after a loss of power, and what still looks right is not to be trusted.
# What is somebody else's stays as it is in every case, and in a second Linux nothing at all is made anew.
# Usage: keep.sh [new]
#   new: throw our own kept disk away, whatever is on it, and make an empty one
set -euo pipefail
case ${1:-} in '' | new) ;; *) echo 'usage: keep.sh [new]'; exit 2 ;; esac
# shellcheck source=/dev/null
. /var/lib/raise/areas
used=/var/lib/raise/used # is there since such a Linux ran

# After a crash the second Linux has mounted it already and machines use it.
if mountpoint -q /keep; then
  chmod 0700 /keep
  echo '/keep is mounted already'
  [ "${1:-}" != new ] || { echo '/keep is in use: systemctl stop keep.mount first, which stops virtax here too. Nothing was changed.'; exit 1; }
  exit 0
fi

# A Linux that woke up after a crash has machines on this disk, whatever it looks like.
second=''
! grep -q 'raise\.boot=' /proc/cmdline || second=yes
if [ "$second ${1:-}" = 'yes new' ]; then
  echo 'This Linux woke up after a crash, and the kept disk may hold the only copy of its machines. Restart the server first. Nothing was changed.'
  exit 1
fi
# The files that say which machines must not be started again are there, so virtax's services wait for it.
trap 'rc=$?; [ "$rc" = 0 ] || echo "No machine starts on this server while /keep is not there."; exit "$rc"' EXIT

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
  echo "no kept disk at $KEEP_AT with $((KEEP_SIZE)) bytes; there is: ${seen:-none}"
  if [[ " $(cat /proc/cmdline) " != *"!$KEEP_AT "* ]]; then
    : > "$used"
    sync -f "$used"
    echo 'This Linux uses its memory itself, so the next start with kept memory makes a new one.'
  fi
  exit 1
fi

format() {
  if [ -n "$second" ]; then
    echo "$1. This Linux woke up after a crash, so $device may hold the only copy of its machines and stays as it is. A restart of the server makes a new one."
    exit 1
  fi
  mke2fs -q -F -t ext4 -b 4096 -m 0 -L keep -U "$KEEP_ID" "$device"
  rm -f "$used"
  echo "$1: a new file system on $device"
}
damaged() { # damaged <how that was seen>
  echo "$device is our kept disk and it is damaged: $1. It may hold the only copy of machines, so it stays as it is."
  echo "To look at it and repair it: e2fsck $device"
  echo 'To throw it away: bash /usr/lib/raise/keep.sh new && systemctl start multi-user.target'
  exit 1
}
# The file system has a copy of its own record at the start of some of its pieces of 128 MiB: 1 and the powers of 3, 5 and
# 7. Does one of them have our id?
copies() {
  local base at id
  for base in 3 5 7; do
    for ((at = 1; at < KEEP_SIZE >> 27; at *= base)); do
      id=$(dd if="$device" bs=4096 skip=$((at << 15)) count=1 status=none | od -An -tx1 -v -j104 -N16 | tr -d ' \n')
      [ "$id" != "${KEEP_ID//-/}" ] || return 0
    done
  done
  return 1
}

found=0
signature=$(blkid -p -o export "$device") || found=$?
# A drive that is divided has a PTTYPE instead.
type=$(sed -n 's/^\(PT\)\?TYPE=//p' <<< "$signature" | xargs) id=$(sed -n 's/^UUID=//p' <<< "$signature")
wrong=''
case $found in
  0) if [ "$type" = ext4 ] && [ "$id" = "$KEEP_ID" ]; then state=ours; else state=other; fi ;;
  2) state=empty ;; # nothing at all was found. Any other bad end does not mean that it is empty.
  *) echo "cannot tell what is on $device (blkid ended with $found)"; exit 1 ;;
esac
if [ "$state" != ours ] && copies; then state=ours wrong='its start is gone'; fi
if [ "$state" != other ] && [ -e "$used" ]; then state=used; fi

case "$state ${1:-}" in
  'other '*)
    echo "$device has something that is not ours: ${type:-unknown} ${id:-without id}. It stays as it is. When nobody needs it: wipefs -a $device && systemctl start multi-user.target"
    exit 1
    ;;
  'empty '*) format 'the kept disk was empty' ;;
  'used '*) format 'a start without kept memory has used it' ;;
  'ours new') format 'the old one was thrown away as asked' ;;
  *)
    [ -z "$wrong" ] || damaged "$wrong"
    rc=0
    e2fsck -p "$device" || rc=$?
    # 1 is repaired. From 4 on it cannot be used.
    [ "$rc" -lt 4 ] || damaged "e2fsck ended with $rc"
    ;;
esac

# What is kept names addresses in memory and holds the state of machines. Its root is closed before anybody sees it.
aside=$(mktemp -d /run/raise-keep.XXXXXX)
mount -o dax=always,sync "$device" "$aside"
chmod 0700 "$aside"
umount "$aside"
rmdir "$aside"
