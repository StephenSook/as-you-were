#!/usr/bin/env bash
# Says for each need whether this server has it, one line each, and ends with the number of failures.
# Usage: preflight.sh --region <GiB> --keep <GiB> --second <MiB> [--strict]
set -uo pipefail
region=0 keep=0 second=0 strict=0
while [ $# -gt 0 ]; do
  case $1 in
    --region) region=${2:-}; shift 2 ;;
    --keep) keep=${2:-}; shift 2 ;;
    --second) second=${2:-}; shift 2 ;;
    --strict) strict=1; shift ;;
    *) echo "unknown word $1"; exit 2 ;;
  esac
done
for size in "$region" "$keep" "$second"; do
  [[ $size =~ ^[1-9][0-9]{0,5}$ ]] || { echo "usage: preflight.sh --region <GiB> --keep <GiB> --second <MiB> [--strict]"; exit 2; }
done
[ "$(id -u)" = 0 ] || { echo 'run this as root'; exit 2; }

failures=0
need() { # need <what> <what was found> <command that succeeds when it is good>
  local what=$1 found=$2
  shift 2
  if "$@" > /dev/null 2>&1; then printf 'ok    %-13s %s\n' "$what" "$found"; else
    printf 'FAIL  %-13s %s\n' "$what" "$found"
    failures=$((failures + 1))
  fi
}
has() { local w; for w in "${@:2}"; do [[ " $1 " == *" $w "* ]] || return 1; done; }

release=$(uname -r)
known_kernel() { [[ $release =~ ^7\.0\.0-[0-9]+-generic$ ]]; }
need kernel "$release (wanted: 7.0.0-*-generic of Ubuntu)" known_kernel

missing=
for option in KEXEC_FILE CRASH_HOTPLUG FUNCTION_TRACER X86_PMEM_LEGACY FS_DAX PROC_KCORE DEVMEM; do
  grep -q "^CONFIG_$option=y" "/boot/config-$release" 2> /dev/null || missing+=" $option"
done
for module in nd_pmem nd_btt; do modinfo -k "$release" "$module" > /dev/null 2>&1 || missing+=" $module"; done
need options "missing:${missing:- none}" test -z "$missing"

lock=$(grep -o '\[.*\]' /sys/kernel/security/lockdown 2> /dev/null || echo '[none]')
need lockdown "$lock (wanted: none, kept memory is read by its address)" test "$lock" = '[none]'

kvm=$([ -c /dev/kvm ] && echo there || echo 'not there: switch on virtualization in the firmware')
need /dev/kvm "$kvm" test -c /dev/kvm

flags=$(sed -n '/^flags/{s/^[^:]*: //p;q}' /proc/cpuinfo)
model=$(sed -n '/^model name/{s/^[^:]*: //p;q}' /proc/cpuinfo)
known_processor() { { has "$flags" svm || has "$flags" vmx; } && has "$flags" constant_tsc nonstop_tsc xsave; }
need processor "$model (wanted: svm or vmx, constant_tsc, nonstop_tsc, xsave)" known_processor

encryption=$(grep -ow 'mem_encrypt=[a-z]*' /proc/cmdline)
need encryption "${encryption:-not switched on} (wanted: off, the second Linux has another key)" test "$encryption" != mem_encrypt=on

version=$(head -n 1 /var/lib/virtax/installed-server-version-worker 2> /dev/null)
need virtax "${version:-not installed} (wanted: 0.1.18)" test "$version" = 0.1.18

others=$(systemctl is-enabled kdump-tools.service kdump.service 2> /dev/null | grep -cx enabled)
need 'crash kernel' "$others services of kdump, which would load their own over ours" test "$others" = 0

grub() { command -v update-grub && [ -d /etc/default/grub.d ] && [ -f /boot/grub/grub.cfg ]; }
need 'boot menu' 'GRUB with /etc/default/grub.d' grub

# With our areas in force the memory is taken already, and to ask for it again would be wrong.
if [ -f /var/lib/raise/areas ]; then
  need memory 'set aside by an earlier install' true
else
  foreign=$(grep -owE '(memmap|crashkernel)=[^ ]*' /proc/cmdline | xargs)
  need 'kernel line' "areas of others on it: ${foreign:-none}" test -z "$foreign"
  total=$(($(sed -n 's/^MemTotal: *\([0-9]*\) kB/\1/p' /proc/meminfo) / 1024))
  # Firmware and the kernel's own tables have taken some already, so half a GiB is forgiven.
  want=$(((region + keep) * 1024 + second + 2048 - 512))
  need memory "wants $((region + keep)) GiB for the kept areas, $second MiB for the second Linux and 2 GiB for this one; has $((total / 1024)) GiB" test "$total" -ge "$want"
fi
least=$((384 + 16 * keep))
need 'second Linux' "$second MiB (at least $least MiB beside a kept disk of $keep GiB)" test "$second" -ge "$least"

if [ "$strict" = 1 ]; then
  cards=$(find /sys/class/infiniband -mindepth 1 -maxdepth 1 -printf '%f ' 2> /dev/null)
  need card "${cards:-no card with RDMA}" test -n "$cards"
fi

echo "failures: $failures"
[ "$failures" = 0 ]
