#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Two things that wire.ko has to do, in a virtual server: another computer hears the line of a panic although a second
# Linux is loaded, and the module lets go of the card when the card's driver takes it away.
# usage: test.sh <wire.ko>      ends with the number of checks that failed
# It needs KVM, and from Ubuntu qemu-system-x86, kexec-tools, busybox-static, cpio, zstd. No root.
set -euo pipefail
[ $# = 1 ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
work=$(mktemp -d)
trap 'kill "${listener:-}" 2> /dev/null || true; rm -r -- "$work"' EXIT  # ignored: the listener may have ended already
kernel=${KERNEL:-/boot/vmlinuz-$(uname -r)}
[ -r "$kernel" ] || { echo "$kernel cannot be read: name a copy with KERNEL" >&2; exit 2; }
tree=$work/tree
mkdir -p "$tree"/{bin,proc,sys,dev,tmp}
install -m 755 "$(command -v busybox)" "$tree/bin/busybox"
install -m 644 "$1" "$tree/wire.ko"
install -m 644 "$kernel" "$tree/vmlinuz"
path=$(PATH=$PATH:/usr/sbin command -v kexec)
install -m 755 "$path" "$tree/bin/kexec"
ldd "$path" | grep -o '/[^ ]*' | while read -r library; do install -D -m 755 "$library" "$tree$library"; done
module=$(/sbin/modinfo -n e1000)
zstd -q -d -o "$tree/e1000.ko" "$module"
cat > "$tree/init" <<'GUEST'
#!/bin/busybox sh
export PATH=/bin
/bin/busybox --install -s /bin 2> /dev/null
mount -t proc p /proc; mount -t sysfs s /sys; mount -t devtmpfs d /dev
insmod /e1000.ko
sleep 1
ip link set eth0 up; ip addr add 10.0.2.15/24 dev eth0
for _ in 1 2 3 4 5; do ping -c 1 -W 1 10.0.2.2 > /dev/null && break; sleep 1; done
mac=$(ip neigh show 10.0.2.2 | sed -n 's/.*lladdr \([^ ]*\).*/\1/p')
insmod /wire.ko card=eth0 from=10.0.2.15 to=10.0.2.2 mac="$mac" port="$(sed 's/.*port=\([0-9]*\).*/\1/' /proc/cmdline)" || echo 'SAYS no wire'
echo '<1>as-you-were a planted line' > /dev/kmsg
if grep -q word=panic /proc/cmdline; then
  kexec -p /vmlinuz --append='console=ttyS0 panic=-1 nr_cpus=1' && echo SAYS loaded
  sleep 1
  echo c > /proc/sysrq-trigger
fi
card=$(basename "$(readlink -f /sys/class/net/eth0/device)")
echo "$card" > /sys/bus/pci/drivers/e1000/unbind && echo 'SAYS the card is free'
echo '<1>as-you-were it goes on' > /dev/kmsg
rmmod wire && echo 'SAYS the module is gone'
poweroff -f
GUEST
chmod 755 "$tree/init"
(cd "$tree" && find . | cpio -o -H newc --quiet) > "$work/image"

failed=0
check() { # check <what> <text that has to be in it> <file>
  if grep -aqF -- "$2" "$3"; then echo "ok    $1"; else failed=$((failed + 1)); echo "FAIL  $1: \"$2\" is not in what it said"; tail -4 "$3"; fi
}
port=$(python3 -c 'import socket; s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
python3 -I -u -c '
import socket, sys
heard = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
heard.bind(("127.0.0.1", int(sys.argv[1])))
with open(sys.argv[2], "ab", buffering=0) as out:
    while True:
        out.write(heard.recv(65536))' "$port" "$work/heard" &
listener=$!
for word in panic unbind; do
  timeout 40 qemu-system-x86_64 -enable-kvm -cpu host -m 1024 -smp 2 -display none -no-reboot -serial stdio \
    -nic user,model=e1000 -kernel "$kernel" -initrd "$work/image" \
    -append "console=ttyS0 panic=-1 loglevel=4 crashkernel=256M word=$word port=$port" < /dev/null > "$work/$word" 2>&1 || true  # ignored: each Linux here ends by a panic or at the time limit; the checks below read what it said
done
check 'the second Linux is loaded' 'SAYS loaded' "$work/panic"
check 'another computer hears a planted line' 'as-you-were a planted line' "$work/heard"
check 'another computer hears the panic although a second Linux is loaded' 'Kernel panic - not syncing: sysrq triggered crash' "$work/heard"
check 'the driver can take the card away' 'SAYS the card is free' "$work/unbind"
check 'the module can go after that' 'SAYS the module is gone' "$work/unbind"
echo "$failed failed"
[ "$failed" = 0 ]
