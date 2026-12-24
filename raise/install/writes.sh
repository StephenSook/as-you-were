#!/usr/bin/env bash
# Whether GRUB can write into its own folder on this server: only then it can note that a start failed (menu.sh).
# Prints on what that folder is, and ends with 1 when it cannot.
# Usage: writes.sh
set -uo pipefail
layer=$(grub-probe --target=abstraction /boot/grub 2> /dev/null | xargs) kind=$(grub-probe --target=fs /boot/grub 2> /dev/null)
echo "${layer:+$layer }${kind:-unknown}"
# As in GRUB's own 00_header: it cannot write to these, nor through RAID or LVM.
[ -z "$layer" ] && [[ -n $kind && ! $kind =~ ^(btrfs|cpiofs|newc|odc|romfs|squash4|tarfs|zfs)$ ]]
