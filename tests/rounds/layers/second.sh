#!/usr/bin/env bash
# Runs in the test server: loads the Linux that starts after the crash. It is the same kernel with the same build of the
# module, and all that it does is to load the module over the kept region, say what each region of a machine's memory has
# (the test program sums), and end.
#   second.sh <what sums does beside: taken, or changed for the control that must fail>
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
root=$(mktemp -d)
kernel=$(uname -r)
mkdir -p "$root"/{bin,dev,proc,sys,tmp}
busybox=$(command -v busybox || echo /usr/lib/initramfs-tools/bin/busybox)
cp "$busybox" "$root/bin/busybox"
cp "$here/sums" /usr/bin/sha256sum "$root/bin/"
module=$(modinfo -n virtax_host)
case $module in
  *.zst) zstd -dqf "$module" -o "$root/virtax_host.ko" ;;
  *) cp "$module" "$root/virtax_host.ko" ;;
esac
for library in $(ldd "$here/sums" /usr/bin/sha256sum "$busybox" 2> /dev/null | grep -o '/[^ ]*' | grep -v ':$' | sort -u); do
  mkdir -p "$root$(dirname "$library")"
  cp -L "$library" "$root$library"
done
for name in keep_at keep_size keep_room; do
  echo "$name=$(cat "/sys/module/virtax_host/parameters/$name")"
done > "$root/parameters"
cat > "$root/init" << INIT
#!/bin/busybox sh
export PATH=/bin
busybox mount -t proc proc /proc
busybox mount -t sysfs sys /sys
busybox mount -t devtmpfs dev /dev
busybox insmod /virtax_host.ko \$(busybox cat /parameters)
echo "layers: the kept region: \$(busybox cat /sys/module/virtax_host/parameters/keep_state)"
busybox dmesg | busybox grep virtax_host
VIRTAX_SUMS=$1 sums --ignored --nocapture --exact sums || echo "layers: a failure: sums"
busybox dmesg | busybox grep -iE "bug:|oops|call trace" && echo "layers: a failure: the kernel complained"
echo
echo "layers: done"
busybox poweroff -f
INIT
chmod 755 "$root/init"
(cd "$root" && find . | cpio --quiet -o -H newc | gzip -1) > /boot/ayw-layers.initramfs
rm -r -- "$root"
region=$(grep -o 'memmap=[^ ]*' /proc/cmdline | tr '\n' ' ')
[ -n "$region" ] || { echo 'the kernel was not told to leave a region alone' >&2; exit 1; }
kexec -p -s "/boot/vmlinuz-$kernel" --initrd=/boot/ayw-layers.initramfs \
  --append="console=ttyS0 rdinit=/init panic=-1 quiet maxcpus=1 $region"
[ "$(cat /sys/kernel/kexec_crash_loaded)" = 1 ]
[ "$(cat /sys/module/kernel/parameters/crash_kexec_post_notifiers)" = N ]
