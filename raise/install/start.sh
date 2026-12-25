#!/usr/bin/env bash
# The first start with kept memory where GRUB cannot note anything, as on RAID or LVM: this Linux stops all services and
# starts the next one itself, without the firmware and without GRUB. GRUB still has the line from before, so whatever
# goes wrong with that start, the one after it is as before the installation. Only when it has come up GRUB gets our line
# (came-up.sh).
# Usage: start.sh
set -euo pipefail
lib=/usr/lib/raise
[ "$(id -u)" = 0 ] || { echo 'run this as root'; exit 2; }
refuse() { echo "$1 Nothing was changed."; exit 1; }
[ -s "$lib/line" ] || refuse 'Nothing of ours is installed.'
! grep -q 'raise\.boot=' /proc/cmdline || refuse 'This Linux woke up after a crash. Restart the server first.'
! grep -qF -- "$(cat "$lib/line")" /proc/cmdline || refuse 'This start has the kept memory already.'
tried=$(grub-editenv - list | sed -n 's/^raise_state=//p')
[[ $tried = start || $tried = started ]] || refuse 'On this server GRUB makes the first start: systemctl reboot.'

release=$(uname -r)
kernel=/boot/vmlinuz-$release initrd=/boot/initrd.img-$release
# As GRUB does it (zz-raise.cfg): of two crashkernel= only ours may be there. The name of the file is GRUB's own word. And
# where the kept memory is there already, only with another size for the second Linux, these are its words.
before=$(cat "$lib/came-up" 2> /dev/null || true) # ignored: there was no start with kept memory yet.
line="$(tr ' ' '\n' < /proc/cmdline | grep -vE '^(BOOT_IMAGE|crashkernel)=|^$' | grep -vxF -- "${before// /$'\n'}" | xargs) $(cat "$lib/line")"
# The tool for this is not on every server, and the call of the kernel is all that is needed.
python3 -I - "$kernel" "$initrd" "$line" << 'PY'
import ctypes, os, sys

KEXEC_FILE_LOAD = 320  # x86-64
kernel, initrd = (os.open(path, os.O_RDONLY | os.O_CLOEXEC) for path in sys.argv[1:3])
line = sys.argv[3].encode() + b"\0"
call = ctypes.CDLL(None, use_errno=True).syscall
call.argtypes = [ctypes.c_long, ctypes.c_int, ctypes.c_int, ctypes.c_ulong, ctypes.c_char_p, ctypes.c_ulong]
if call(KEXEC_FILE_LOAD, kernel, initrd, len(line), line, 0):
    sys.exit(f"the next Linux cannot be loaded: {os.strerror(ctypes.get_errno())}. Nothing was changed.")
PY
[ "$(cat /sys/kernel/kexec_loaded)" = 1 ] || refuse 'The next Linux is not loaded.'
grub-editenv - set raise_state=started
sync -f /boot/grub/grubenv
echo 'This Linux ends now, and the next one starts with kept memory. If it does not come up, press reset once: the start after it is as before the installation.'
systemctl kexec
