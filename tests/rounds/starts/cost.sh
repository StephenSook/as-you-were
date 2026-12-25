#!/usr/bin/env bash
# In a server, as root, after its start was judged: what the server has counted since it runs. It only reads, once. What costs
# least comes first, so that the numbers are not those of this look itself. The machine is asked last: what its program wrote, and
# how often that program was started.
v() { echo; echo "=== $*"; timeout 25 "$@" 2>&1 || echo "--- code $?"; }
echo "=== uptime $(cat /proc/uptime)"
v cat /proc/stat
v cat /proc/vmstat
v cat /proc/meminfo
v cat /proc/diskstats
v cat /proc/pressure/cpu /proc/pressure/memory /proc/pressure/io
v grep -r . /sys/fs/cgroup --include=cpu.stat --include=io.stat --include=memory.current --include=memory.peak --include=memory.stat --include=cpu.pressure --include=memory.pressure --include=io.pressure
v grep -rsH . /sys/kernel/debug/kvm/
v grep -sH . /sys/module/kvm_amd/parameters/avic /sys/module/kvm_amd/parameters/npt /sys/module/kvm_amd/parameters/nested /sys/module/kvm/parameters/tdp_mmu \
  /sys/module/kvm/parameters/halt_poll_ns /sys/kernel/mm/transparent_hugepage/enabled /sys/kernel/mm/transparent_hugepage/shmem_enabled /proc/sys/kernel/bpf_stats_enabled
# Each program that still runs: when it began, and the ticks that it had in its own code and in the kernel.
echo; echo "=== programs: process, name, state, ticks in its code, ticks in the kernel, those of its ended children, began at tick, pages now"
for stat in /proc/[0-9]*/stat; do
  sed -E 's/^([0-9]+) \((.*)\) (.*)$/\1 [\2] \3/' "$stat" 2> /dev/null |
    awk '{ name = $0; sub(/\] .*/, "]", name); sub(/^[0-9]+ /, "", name); rest = $0; sub(/^.*\] /, "", rest); split(rest, f, " ");
           print $1, name, f[1], f[12], f[13], f[14] "+" f[15], f[20], f[22] }'
done
v cat /proc/interrupts
v systemctl list-units --no-pager --plain --state=running,failed,activating
for file in /run/raise/steps.txt /run/raise/why /run/raise/storage.txt; do [ ! -e "$file" ] || v tail -c 20000 "$file"; done
# With the moments of virtax's own steps: when it opened the image, when the monitor came, when init answered.
v journalctl -b --no-pager -o short-monotonic -n 6000
for log in /run/virtax/vmm/*.log; do [ ! -e "$log" ] || v tail -c 100000 "$log"; done
v vx machine list
machine=$(vx machine list --json | grep -o 'mch_[0-9a-z]*' | head -n 1)
# What its program wrote until it ended, followed since its first answer: a machine that has stopped gives no log any more.
v cat /root/followed.txt
v timeout 10 vx machine logs "$machine"
v timeout 20 vx machine exec "$machine" --no-terminal -- dmesg
exit 0
