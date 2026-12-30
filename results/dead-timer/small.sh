#!/bin/bash
# small.sh: does Linux 7.0.0-56 come up when no tick of IRQ 0 arrives, behind an IOMMU that passes on the interrupts?
# A small virtual server, without kexec and without anything of ours. "acpi_skip_timer_override" makes Linux look for the timer at pin 0
# of the IO-APIC, while QEMU has it at pin 2: so not one tick comes. kvm=off: else Linux sees KVM and leaves the look out by itself.
# shellcheck disable=SC2034,SC2086,SC2155 # it is kept as it ran
set -u; cd "$(dirname "$0")" && mkdir -p small && cd small || exit 2
K=/boot/vmlinuz-7.0.0-56-generic M=/lib/modules/7.0.0-56-generic
rm -rf root.new; mkdir -p root.new/{bin,mod,proc,sys,dev}; cp /usr/bin/busybox root.new/bin/busybox
modprobe --set-version 7.0.0-56-generic --all --show-depends --ignore-install nvme e1000e | awk '$1 == "insmod" && !seen[$2]++ {print $2}' > mods.txt
while read -r f; do zstd -q -d -f -o "root.new/mod/$(basename "${f%.zst}")" "$f"; basename "${f%.zst}" >> root.new/mod/list; done < mods.txt
cat > root.new/init <<'INIT'
#!/bin/busybox sh
/bin/busybox mount -t proc proc /proc; /bin/busybox mount -t sysfs sysfs /sys; /bin/busybox mount -t devtmpfs dev /dev
b=/bin/busybox
$b echo "CAME UP: $($b cut -d' ' -f1 /proc/uptime) s; words: $($b grep -o 'acpi_skip[^ ]*\|no_timer_check\|pmtmr=[^ ]*' /proc/cmdline | $b tr '\n' ' ')"
$b dmesg | $b grep -iE 'TIMER:|remapping en|IRQ0|apic timer|PM-Timer|Switched to|hpet0|hpet:' | $b cut -c1-150
$b grep -E '^ *0:|LOC:' /proc/interrupts
a=$($b cut -d' ' -f1 /proc/uptime); $b sleep 2; echo "slept 2 s: from $a to $($b cut -d' ' -f1 /proc/uptime)"
for m in $($b cat /mod/list); do $b insmod /mod/$m; done
n=0; while [ ! -b /dev/nvme0n1 ] && [ $n -lt 50 ]; do $b sleep 0.1; n=$((n+1)); done
$b dd if=/dev/nvme0n1 of=/dev/null bs=1M count=64 iflag=direct 2>&1 | $b tail -1
$b dd if=/dev/zero of=/dev/nvme0n1 bs=1M count=16 oflag=direct 2>&1 | $b tail -1
$b ip link set eth0 up; $b udhcpc -i eth0 -n -q -t 5 2>&1 | $b tail -1
$b grep -E '^ *0:|^ *[0-9]+:.*(nvme|eth|timer|ttyS)|LOC:' /proc/interrupts
for f in /sys/devices/system/clockevents/clockevent*/current_device /sys/devices/system/clockevents/broadcast/current_device; do [ -e $f ] && echo "$f: $($b cat $f)"; done | $b sed 's#/sys/devices/system/clockevents/##' | $b tr '\n' ' '
echo; echo "DONE at $($b cut -d' ' -f1 /proc/uptime) s"; $b poweroff -f
INIT
chmod +x root.new/init; (cd root.new && find . | cpio -o -H newc --quiet | gzip -1) > initrd.gz
truncate -s 256M disk.img
one() { # one <name> <kvm words> <kernel words>
  local t0=$(date +%s.%N)
  timeout 40 qemu-system-x86_64 -name "timer-$1" -machine q35,accel=kvm,kernel-irqchip=split -cpu "$2" -smp 4 -m 1536 -nodefaults -display none -no-reboot \
    -device amd-iommu,intremap=on -serial "file:$1.txt" -kernel $K -initrd initrd.gz -append "console=ttyS0 panic=-1 quiet nousershstk $3" \
    -drive file=disk.img,if=none,id=d,format=raw -device nvme,drive=d,serial=t -netdev user,id=n -device e1000e,netdev=n < /dev/null 2> "$1.err"
  local rc=$?; tr -d '\r' < "$1.txt" > "$1.log"
  echo "=== $1 ($2; $3): qemu ended $rc after $(echo "$(date +%s.%N) - $t0" | bc | cut -c1-5) s"
  grep -aE 'CAME UP|panic|slept|copied|lease|DONE|timer|TIMER|remapping|clockevent|^ *[0-9]+:|LOC:|PM-Timer|hpet' "$1.log" | cut -c1-170 | head -${LINES_MAX:-24}; [ -s "$1.err" ] && head -2 "$1.err"
}
"$@"
