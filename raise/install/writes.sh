#!/usr/bin/env bash
# Whether GRUB can write into its own folder on this server: only then it can note that a start failed (menu.sh).
# Prints on what that folder is, and ends with 1 when it cannot, or when nobody can tell.
# Usage: writes.sh
set -euo pipefail
ask() { grub-probe --target="$1" /boot/grub 2> /dev/null || { echo "something unknown (grub-probe does not tell the $1)"; return 1; }; }
layer=$(ask abstraction) || { echo "$layer"; exit 1; }
kind=$(ask fs) || { echo "$kind"; exit 1; }
# Empty when there is nothing between the drive and the file system.
layer=$(xargs <<< "$layer")
echo "${layer:+$layer }${kind:-unknown}"
# As in GRUB's own 00_header: it cannot write to these, nor through RAID or LVM.
[ -z "$layer" ] && [[ -n $kind && ! $kind =~ ^(btrfs|cpiofs|newc|odc|romfs|squash4|tarfs|zfs)$ ]]
