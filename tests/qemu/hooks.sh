#!/usr/bin/env bash
# Does our kernel module follow the functions that it has to, for as long as a machine is kept, and how long does it take to
# begin? A crash round does not notice one that is not followed: a note is missing then, and that shows only when the crash
# comes within a few instructions. And the time counts for the first machine that is kept, which waits for it.
# Usage: hooks.sh <number of the virtual server> <times>
# The server is one of server.sh with our build and no machine. amdgpu is loaded there, whose functions are so many that a
# search by name goes through them for a second.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# = 2 && $1 =~ ^[1-9]$ && $2 =~ ^[1-9][0-9]*$ ]] || { sed -n '5s/^# *//p' "$0" >&2; exit 2; }
n=$1 times=$2 bad=0
on() { bash "${SERVER:-$here/server.sh}" ssh "$n" "$@" < /dev/null; }
vx() { said=$(on "vx $*" 2>&1) || { echo "vx $*: $said"; exit 2; }; }
check() { # check <what> <wanted> <got>
  if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1: wanted $2, got $3"; bad=$((bad + 1)); fi
}
stopping='kdump_nmi_callback kdump_nmi_shootdown_cpus'
kept='cpu_emergency_disable_virtualization kdump_nmi_callback kdump_nmi_shootdown_cpus kvm_apic_ack_interrupt kvm_arch_vcpu_ioctl_run kvm_check_and_inject_events kvm_lapic_sync_from_vapic kvm_pic_read_irq kvm_vcpu_reset svm_cancel_injection'
followed() { on "awk '{print \$1}' /sys/kernel/tracing/enabled_functions | LC_ALL=C sort | xargs"; }
gone() { # waits until the last machine's functions are let go, which the kernel does some time after its end
  for _ in $(seq 60); do
    said=$(followed)
    [ "$said" != "$stopping" ] || break
    sleep 0.5
  done
}
took() { # what the monitor of the newest machine says its start took, in microseconds, with the time to be kept
  on "cat /run/virtax/vmm/*.log" | sed 's/\x1b\[[0-9;]*m//g' | grep 'the machine is made' | sort | tail -n 1 | grep -o 'started=[0-9]*' | cut -d= -f2
}

on 'modprobe amdgpu' || { echo "server $n has no amdgpu"; exit 2; }
echo "of amdgpu $(on "grep -c '\[amdgpu\]' /sys/kernel/tracing/available_filter_functions") functions can be followed"
check 'without a machine only the stop of the processors is followed' "$stopping" "$(followed)"
# shellcheck disable=SC2016 # for the server's own shell
machine=$(on 'set -e
  net=$(vx network create --json | jq -r .id)
  disk=$(vx disk copy $(cat /root/python.disk) --json | jq -r .id)
  vx disk wait $disk > /dev/null 2>&1
  vx machine create $disk --cpus 2 --memory 256M --net eth0=$net --wait --json -- sleep infinity 2> /dev/null | jq -r .id')
[ -n "$machine" ] || { echo "no machine could be made on server $n"; exit 2; }
check 'with one all are' "$kept" "$(followed)"
all=("$(took)")
right=0
for _ in $(seq "$times"); do
  vx machine stop "$machine" --force --wait
  gone
  vx machine start "$machine" --wait
  again=$(followed)
  if [ "$said" = "$stopping" ] && [ "$again" = "$kept" ]; then right=$((right + 1)); else echo "after the last one: $said; kept again: $again"; fi
  all+=("$(took)")
done
check 'and so each time that the last one goes and comes again' "$times" "$right"
check 'none of the probes that say where they begin is left' 0 "$(on 'wc -l < /sys/kernel/debug/kprobes/list')"
mapfile -t all < <(printf '%s\n' "${all[@]}" | sort -n)
echo "the first machine that is kept waits for it: middle ${all[${#all[@]} / 2]} us, most ${all[-1]} us, of ${#all[@]} starts"
check 'that is under a tenth of a second' yes "$([ "${all[-1]}" -lt 100000 ] && echo yes || echo no)"
vx machine stop "$machine" --force --wait
vx machine remove "$machine" --disks boot
[ "$bad" = 0 ] || { echo "hooks: $bad wrong"; exit 1; }
echo 'hooks: all as it has to be'
