#!/usr/bin/env bash
# nmis.sh <folder of the server> <file> <mark>: for which processors of this server KVM accepted an interrupt that cannot be held off
# (NMI), and what was written to the ports that reset it or switch it off, as KVM tells it of this one QEMU, until <mark> is there.
# Needs perf and root.
# The time is the one since the start of the computer. The first line of the file says what that is on the clock.
set -uo pipefail
at=$1 file=$2 mark=$3
# DOWN: also each time that this processor of the server runs at all
more=(); [ -z "${DOWN:-}" ] || more=(-e kvm:kvm_entry --filter "vcpu_id == $DOWN")
began=$(date +%s)
until [ -e "$mark" ] || { [ -s "$at/qemu.pid" ] && [ "$(stat -c %Y "$at/qemu.pid")" -ge "$began" ]; }; do sleep 0.2; done
while [ ! -e "$mark" ]; do
  pid=$(cat "$at/qemu.pid" 2> /dev/null); [ -n "$pid" ] && [ -d "/proc/$pid" ] || { sleep 0.2; continue; }
  sleep 1
  data=$file-$pid.data
  [ ! -e "$data" ] || { sleep 1; continue; }
  echo "$(date -u +%T.%N) is $(cut -d' ' -f1 /proc/uptime) s since the start of the host, process $pid" >> "$file"
  perf record -q -k mono -e kvm:kvm_apic_accept_irq --filter 'dm >= 1024 && dm <= 1536' ${more[@]+"${more[@]}"} -e kvm:kvm_pio --filter 'port == 0xcf9 || port == 0x604' \
    -p "$pid" -o "$data" & recorder=$!
  until [ -e "$mark" ] || [ ! -d "/proc/$pid" ]; do sleep 0.5; done
  kill -INT "$recorder" 2> /dev/null; wait "$recorder"
  # What perf lost stands among the rest, and count.py counts nothing then.
  perf script -i "$data" --ns --show-lost-events -F tid,time,event,trace 2>> "$file.err" >> "$file" || echo "PERF_RECORD_LOST: perf script ended with $?" >> "$file"
done
