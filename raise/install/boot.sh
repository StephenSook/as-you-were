#!/usr/bin/env bash
# /boot has its drive: the kernel for the second Linux lies there, and what GRUB reads.
# A start after a crash can leave the server without it. Right after the check of its file system the name was gone by which
# /etc/fstab knows that drive, and systemd waits for a name. It is back when udev has read the drives once more.
# Usage: boot.sh
# It says nothing when all is well. When /boot was missing it says how it went, and ends with 1 when it still is.
set -euo pipefail
# A server without such a drive has no such unit.
case $(timeout -k 2 20 systemctl show --property LoadState,ActiveState --value boot.mount | xargs) in
  'loaded active' | not-found*) exit 0 ;;
esac
# ignored: whether that helped shows in the next step.
timeout -k 2 30 udevadm trigger --action=change --subsystem-match=block || true
# ignored: as above.
timeout -k 2 30 udevadm settle --timeout=20 || true
if timeout -k 2 60 systemctl start boot.mount 2> /dev/null; then echo '/boot had no drive after the start of this server, and has it again'
else
  echo '/boot has no drive: systemctl status boot.mount'
  exit 1
fi
