#!/usr/bin/env bash
# Says for each need whether this server has it, one line each, and ends with the number of failures.
# Usage: preflight.sh [--region <GiB>] --keep <GiB> [--machines <number>] [--second <MiB>] [--programs <folder>] [--install] [--console]
# --region: only on a server with machines (role.sh).
# --machines: how many it may have at most. --second: what is set aside for the second Linux. Both have a rule (size.sh).
# --programs: where raise-next is, which knows the drives that it can bring back. On an installed server it is there.
# --console: somebody can choose in the boot menu, so the server does not have to go back to the old line by itself.
# --install: the installer asks, so what it changes by itself does not count as a failure.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
region=0 keep=0 machines='' second=least programs=/usr/lib/raise install=0 console=0
while [ $# -gt 0 ]; do
  case $1 in
    --region) region=${2:-}; shift $(($# > 1 ? 2 : 1)) ;;
    --keep) keep=${2:-}; shift $(($# > 1 ? 2 : 1)) ;;
    --machines) machines=${2:-none}; shift $(($# > 1 ? 2 : 1)) ;;
    --second) second=${2:-}; shift $(($# > 1 ? 2 : 1)) ;;
    --programs) programs=${2:-}; shift $(($# > 1 ? 2 : 1)) ;;
    --install) install=1; shift ;;
    --console) console=1; shift ;;
    *) echo "unknown word $1"; exit 2 ;;
  esac
done
[ "$(id -u)" = 0 ] || { echo 'run this as root'; exit 2; }
# Most needs depend on this, so without an answer nothing else is looked at.
keeps=$(bash "$here/role.sh" 2>&1) || { printf 'FAIL  %-13s %s\nfailures: 1\n' keeps "$keeps"; exit 1; }
sizes=("$keep")
[ "$second" = least ] || sizes+=("$second")
if [ "$keeps" = machines ]; then sizes+=("$region"); elif [ "$region" != 0 ]; then
  echo 'this server keeps connections, no machines: without --region'
  exit 2
fi
for size in "${sizes[@]}"; do
  [[ $size =~ ^[1-9][0-9]{0,5}$ && $machines =~ ^(0|[1-9][0-9]{0,5})?$ ]] ||
    { echo "usage: preflight.sh --region <GiB> --keep <GiB> [--machines <number>] [--second <MiB>]"; exit 2; }
done
least=$(bash "$here/size.sh" "$region" "$keep" ${machines:+"$machines"}) || exit 2
# What an earlier installation has written down, and whether this start has its areas.
asked=0 KEEP_AT='' SECOND_WORDS='' in_force=0
if [ -f /var/lib/raise/areas ]; then
  # shellcheck source=/dev/null
  . /var/lib/raise/areas
  asked=$SECOND_MIB
  [[ " $(cat /proc/cmdline) " != *"!$KEEP_AT "* ]] || in_force=1
fi
if [ "$second" = least ]; then
  second=${least%% *}
  # The installer gives it more than before when it needs more, and never less.
  if [ "$asked" != 0 ] && { [ "$install" = 0 ] || [ "$asked" -gt "$second" ]; }; then second=$asked; fi
fi

failures=0
need() { # need <what> <what was found> <command that succeeds when it is good>
  local what=$1 found=$2
  shift 2
  if "$@" > /dev/null 2>&1; then printf 'ok    %-13s %s\n' "$what" "$found"; else
    printf 'FAIL  %-13s %s\n' "$what" "$found"
    failures=$((failures + 1))
  fi
}
# What the installer changes by itself is no reason to refuse the installation. On an installed server it is one.
later() { # later <what> <command that says NOT PROTECTED with its reasons>
  local what=$1 found rc=0
  shift
  found=$("$@") || rc=$?
  found=${found//NOT PROTECTED: /}
  if [ "$rc" = 0 ]; then need "$what" 'as it has to be' true
  elif [ -f /var/lib/raise/areas ] && [ "$install" = 0 ]; then need "$what" "${found//$'\n'/; }" false
  else printf 'note  %-13s %s (the installer switches it off)\n' "$what" "${found//$'\n'/; }"; fi
}

role=worker
[ "$keeps" = machines ] || role=ingress
need keeps "$keeps" true

release=$(uname -r)
# KVM has the state of a machine at other places in each build of the kernel. The program that reads it knows the builds
# with which that was tried, and tells them by more than their names.
tried='7.0.0-56-generic 7.0.0-44-generic 6.17.0-42-generic' # as in raise/state/src/kernels.rs: tests/qemu/test_preflight.py compares them
kernel_fits() { # says what it has found
  local said rc=2
  if [ "$keeps" != machines ]; then
    echo "$release (wanted: 7.0.0-*-generic of Ubuntu)"
    [[ $release =~ ^7\.0\.0-[0-9]+-generic$ ]]
    return
  fi
  if [ -f "$programs/raise-state" ]; then said=$("$programs/raise-state" kernel 2>&1); rc=$?; fi
  # 2 is one that does not know this question yet.
  if [ "$rc" != 2 ]; then
    echo "${said#raise-state: }"
    return "$rc"
  fi
  echo "$release (machines are kept on: ${tried// /, }). Which build of it this is, only the programs can tell (--programs)"
  [[ " $tried " == *" $release "* ]]
}
if runs=$(kernel_fits); then need kernel "$runs" true; else need kernel "$runs" false; fi

missing=
for option in KEXEC_FILE CRASH_HOTPLUG FUNCTION_TRACER KPROBES X86_PMEM_LEGACY FS_DAX PROC_KCORE DEVMEM FIRMWARE_MEMMAP; do
  grep -q "^CONFIG_$option=y" "/boot/config-$release" 2> /dev/null || missing+=" $option"
done
for module in nd_pmem nd_btt; do modinfo -k "$release" "$module" > /dev/null 2>&1 || missing+=" $module"; done
need options "missing:${missing:- none}" test -z "$missing"

# What is there and cannot be read is no good answer. SEEN is the root of another server's files, for the test.
lockdown() {
  local file=${SEEN:-}/sys/kernel/security/lockdown
  if [ -z "$(ls -A "${file%/*}" 2> /dev/null)" ]; then echo "unknown, ${file%/*} is empty"
  elif [ ! -e "$file" ]; then echo '[none]'
  else grep -so '\[.*\]' "$file" || echo "unknown, $file does not read"; fi
}
secure_boot() {
  local file=${SEEN:-}/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c said
  [ -e "$file" ] || { echo 'not there'; return; }
  said=$(od -An -tu1 -j4 -N1 "$file" 2> /dev/null | tr -d ' ')
  echo "${said:-unknown, $file does not read}"
}
lock=$(lockdown)
need lockdown "$lock (wanted: none, kept memory is read by its address)" test "$lock" = '[none]'

boot=$(secure_boot)
right_boot() { [ "$boot" = 0 ] || [ "$boot" = 'not there' ]; }
need 'secure boot' "$boot (wanted: 0 or not there, it locks kept memory)" right_boot

late=$(cat /sys/module/kernel/parameters/crash_kexec_post_notifiers 2> /dev/null)
need 'crash path' "crash_kexec_post_notifiers is ${late:-unknown} (wanted: N, nothing may run before the second Linux)" test "$late" = N

if [ "$keeps" = machines ]; then
  kvm=$([ -c /dev/kvm ] && echo there || echo 'not there: switch on virtualization in the firmware')
  need /dev/kvm "$kvm" test -c /dev/kvm

  if why=$(bash "$here/processor.sh" check); then need processor "$(sed -n '/^model name/{s/^[^:]*: //p;q}' /proc/cpuinfo)" true
  else need processor "${why#NOT PROTECTED: }" false; fi
fi

# Of two such words Linux takes the last one.
encryption=$(grep -ow 'mem_encrypt=[a-z]*' /proc/cmdline | tail -n 1)
need encryption "${encryption:-not switched on} (wanted: off, the second Linux has another key)" test "$encryption" != mem_encrypt=on

version=$(head -n 1 "/var/lib/virtax/installed-server-version-$role" 2> /dev/null)
wanted=0.1.19 # as in tests/qemu/virtax.txt: tests/qemu/test_preflight.py compares them
fits() { [[ $version =~ ^"$wanted"(\+ayw\.[0-9a-f]{12})?$ ]]; }
need virtax "${version:-not installed} (wanted: $wanted, or our build of it)" fits
# Beside another build of virtax than the one that they were made with our programs load nothing, and neither without a
# program that this server needs. raise loaded asks the same.
strangers() {
  local sum name file
  while read -r sum name; do
    [[ $name == virtax-* ]] || continue
    file=${SEEN:-}/usr/local/bin/$name
    if [ -e "$file" ]; then
      [ "$(sha256sum < "$file")" = "$sum  -" ] || echo "$name: of another build than these programs"
    else
      # Not every server has all programs of a release.
      case "$keeps $name" in 'machines virtax-vmm' | 'machines virtax-worker' | 'connections virtax-ingress') echo "$name: not there" ;; esac
    fi
  done < "$programs/release"
}
if [ -f "$programs/release" ]; then
  other=$(strangers | paste -sd ,)
  if [ -z "$other" ]; then need 'one build' 'virtax and these programs were made together' true
  elif [ -f /var/lib/raise/areas ] && [ "$install" = 0 ]; then need 'one build' "${other//,/, }, so nothing is loaded" false
  else printf 'note  %-13s %s\n' 'one build' "${other//,/, }. Nothing is loaded before the virtax of this release is installed"; fi
fi

# One that we do not know the installer leaves alone.
if unknown=$(bash "$here/dumps.sh" others); then later 'crash dumps' bash "$here/dumps.sh" check
else need 'crash dumps' "${unknown//NOT PROTECTED: /}" false; fi
[ "$keeps" != machines ] || later 'interrupts' bash "$here/apic.sh" check

# With such a driver a card writes where another computer says, and raise arm loads nothing. Ubuntu loads it by itself.
rdma=$(sed -n 's/^ib_uverbs [0-9]* [0-9]* \([^ ]*\) .*/\1/p' /proc/modules | tr , '\n' | grep -vE '^(rdma_.*|ib_.*|iw_.*|-|)$' | xargs)
if [ -n "$rdma" ]; then
  told="$rdma lets other computers write into this one's memory, so nothing would be loaded. When nothing here uses RDMA: printf 'blacklist %s\\n' $rdma > /etc/modprobe.d/no-rdma.conf, update-initramfs -u and a restart"
  if [ -f /var/lib/raise/areas ] && [ "$install" = 0 ]; then need rdma "$told" false; else printf 'note  %-13s %s\n' rdma "$told"; fi
fi

# The program that has to bring back this server's own system after a crash says itself whether it can.
if [ ! -f "$programs/raise-next" ]; then
  printf 'note  %-13s %s\n' 'own system' 'without the programs (--programs) nobody can say whether its drive comes back after a crash'
elif why=$("$programs/raise-next" check 2>&1); then need 'own system' 'its drive can be brought back after a crash' true
else need 'own system' "$(head -n 1 <<< "${why#raise-next: }")" false; fi

# python3 locks the packages while the menu is made (packages.sh).
grub() { command -v update-grub && [ -d /etc/default/grub.d ] && [ -f /boot/grub/grub.cfg ] && command -v python3; }
need 'boot menu' 'GRUB with /etc/default/grub.d, and python3' grub
# Where GRUB cannot write, the first start is made from the Linux that runs (start.sh).
starts() { [ "$(cat /proc/sys/kernel/kexec_load_disabled)" = 0 ] && command -v python3 && [ -f "/boot/vmlinuz-$release" ] && [ -f "/boot/initrd.img-$release" ]; }
if on=$(bash "$here/writes.sh"); then need 'way back' "GRUB notes on $on that a start failed" true
elif [ "$console" = 1 ]; then
  printf 'note  %-13s %s\n' 'way back' "GRUB cannot write to $on, and with --console the first start is no try: only a person there can go back to the old line"
else
  need 'way back' "GRUB cannot write to $on, so the first start is made from this Linux and GRUB gets the new line after it (wanted: kexec, python3, the kernel in /boot; without them --console, with somebody there)" starts
fi

# What is set aside for a second Linux now. The kernel does not say it while one is being loaded.
place=$(for _ in $(seq 30); do cat /sys/kernel/kexec_crash_size 2> /dev/null && break; sleep 1; done)
place=${place:-0}
# A place for a second Linux comes back at the next start, a dump tool's too, and so do our areas where they are in force.
total=$((($(sed -n 's/^MemTotal: *\([0-9]*\) kB/\1/p' /proc/meminfo) + place / 1024) / 1024))
[ "$in_force" = 0 ] || total=$((total + ((REGION_SIZE + KEEP_SIZE) >> 20)))
# Firmware and the kernel's own tables have taken some already, so half a GiB is forgiven.
want=$(((region + keep) * 1024 + second + 2048 - 512))
need memory "wants $((region + keep)) GiB for the kept areas, $second MiB for the second Linux and 2 GiB for this one; has $((total / 1024)) GiB" test "$total" -ge "$want"
# After a crash the next second Linux needs a place in what the dead one leaves. Not all of that comes back (docs/LIMITS.md), and
# how much is missing hangs on where Linux put itself. By a calculation with servers of many sizes each start had room from here on.
again() {
  local left=$((total - (region + keep) * 1024 - 2 * second)) least=$((second - 1280))
  [ "$least" -ge 1280 ] || least=1280
  [ "$left" -ge "$least" ] ||
    printf 'note  %-13s %s\n' 'next crash' "a first crash is protected. After it this server may have no room for the next second Linux until it is restarted: $((left > 0 ? left : 0)) MiB are left beside the kept areas and the places of two second Linuxes, and from $least MiB on there should always be room. raise status says after a crash how it is"
}
again
# Each machine takes a little of the server's own Linux too, and virtax's worker gives a machine no place without it (BESIDE, SPARE
# and PAGES in virtax/worker/bin/src/measure.rs). 800 MiB is what that Linux and virtax's programs had taken without a machine.
if [ "$keeps" = machines ]; then
  left=$((total - (region + keep) * 1024 - second)) most=${machines:-$((region * 4))}
  carries=$(((left - 800 - 256 - region * 8) / 64))
  [ "$carries" -ge 0 ] || carries=0
  [ "$carries" -ge "$most" ] ||
    printf 'note  %-13s %s\n' 'own memory' "about $left MiB are left for this server's own Linux: enough for about $carries machines, and the region is meant for up to $most. With fewer and larger machines that is no loss"
  # The worker's file is what virtax-install made of cluster.toml. A line from a release that did not tell virtax of the region was
  # reckoned from another memory.
  times=$(awk '/^\[/ { own = $0 == "[own]" } own && $1 == "overcommit" { print $3 }' /etc/virtax/worker.toml 2> /dev/null)
  case ${times//\"/} in
    '' | 1 | 1.0) ;;
    disabled) printf 'note  %-13s %s\n' overcommit "is \"disabled\" for this server in cluster.toml, so virtax promises the region without a limit. docs/INSTALL.md says what comes of it" ;;
    *) printf 'note  %-13s %s\n' overcommit "is $times for this server in cluster.toml, and that is now of the region: virtax promises it $times times. A line that an earlier release needed has to go (docs/INSTALL.md)" ;;
  esac
fi
if [ "$asked" != 0 ]; then
  wanted=${SECOND_WORDS:-crashkernel=${asked}M}
  has=$((place >> 20))
  # Before the restart that puts it in force, there is nothing to compare.
  if grep -qF -- "$wanted" /proc/cmdline; then
    # Another crashkernel= may count instead of ours, or there was no piece of memory of that size.
    words=$(grep -o 'crashkernel=[^ ]*' /proc/cmdline | xargs)
    need 'its place' "$asked MiB were asked for the second Linux, the kernel has set aside $has MiB ($words)" test "$has" -ge "$asked"
  fi
else
  foreign=$(grep -owE 'memmap=[^ ]*' /proc/cmdline | xargs)
  need 'kernel line' "areas of others on it: ${foreign:-none}" test -z "$foreign"
fi
if [ "$second" != "$asked" ]; then
  # At each start Linux puts itself somewhere else, also into the middle of what the kept areas leave free.
  if [ "$asked" = 0 ]; then at=$(bash "$here/place.sh" areas $((region + keep)))
  elif [ "$region" = 0 ]; then at=$KEEP_AT
  else at=$REGION_AT; fi
  if [ -n "$at" ] && said=$(bash "$here/place.sh" second "$second" "$at" $(((region + keep) << 30))); then
    read -r one best <<< "${said#*$'\n'}"
    if [ "$best" != 0 ]; then
      printf 'note  %-13s %s\n' 'its place' "about $best of 100 starts will have no room for the second Linux beside this one. raise status says so then, and one more start is the way out"
    elif [ "$one" != 0 ]; then
      printf 'note  %-13s %s\n' 'its place' "in one piece the second Linux would have no room in about $one of 100 starts, so it gets two"
    fi
  else need 'its place' "no single piece of memory above 4 GiB has $((region + keep)) GiB for the kept areas" false; fi
fi
need 'second Linux' "$second MiB (at least $least)" test "$second" -ge "${least%% *}"

echo "failures: $failures"
[ "$failures" = 0 ]
