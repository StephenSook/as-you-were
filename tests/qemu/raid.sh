#!/usr/bin/env bash
# Inside a test server: puts /boot on a RAID1 of md, as rented servers often have it. GRUB can read that and cannot write
# to it. The second drive of the RAID is missing: for GRUB and for Linux it is the same RAID with one drive less.
# The server has to be restarted after it.
set -euo pipefail
[ "$(systemd-detect-virt)" != none ] || { echo 'this changes the drives of the computer it runs on: only inside a virtual one' >&2; exit 2; }
part=$(findmnt -no SOURCE /boot)
drive=/dev/$(lsblk -no PKNAME "$part")
efi=$(findmnt -no SOURCE /boot/efi || true)  # ignored: a server without UEFI has no such partition, and efi stays empty
copy=$(mktemp -d /root/boot.XXXXXX)
[ -z "$efi" ] || umount /boot/efi
cp -a /boot/. "$copy/"
umount /boot
mdadm --create /dev/md0 --run --level=1 --metadata=1.2 --raid-devices=2 "$part" missing
mkfs.ext4 -q -L BOOT /dev/md0
mount /dev/md0 /boot
cp -a "$copy/." /boot/
[ -z "$efi" ] || mount "$efi" /boot/efi
rm -r -- "$copy"
sed -i "s#^[^[:space:]]*[[:space:]]*/boot[[:space:]]#UUID=$(blkid -s UUID -o value /dev/md0) /boot #" /etc/fstab
mdadm --detail --scan >> /etc/mdadm/mdadm.conf
systemctl daemon-reload
update-initramfs -u
grub-install "$drive"
update-grub
echo "GRUB reads /boot through $(grub-probe --target=abstraction /boot/grub | xargs)"
