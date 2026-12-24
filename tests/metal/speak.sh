#!/usr/bin/env bash
# Runs on the server that is to crash, once after each start of a Linux on it, also of the second one: sends all that
# Linux says on its console to another server over the network card (wire/). What Linux had said before comes first.
#   speak.sh <address of the listener> <port>
set -euo pipefail
to=$1 port=$2
! grep -q '^wire ' /proc/modules || rmmod wire
for _ in $(seq 100); do
  way=$(ip -4 -o route get "$to" 2> /dev/null) && [[ $way == *' src '* ]] && break
  sleep 0.1
done
word() { sed -n "s/.* $1 \([^ ]*\).*/\1/p" <<< "$way"; }
card=$(word dev) from=$(word src) next=$(word via)
if [ -z "$card" ] || [ -z "$from" ]; then echo "there is no way to the listener: $way" >&2; exit 1; fi
for _ in $(seq 50); do
  ping -c 1 -W 1 "${next:-$to}" > /dev/null || true  # ignored: the ping only makes Linux ask for the address of its neighbour, read on the next line
  mac=$(ip -4 neigh show "${next:-$to}" dev "$card" | sed -n 's/.*lladdr \([^ ]*\).*/\1/p')
  [ -z "$mac" ] || break
  sleep 0.1
done
[ -n "$mac" ] || { echo 'the next one on the way to the listener does not answer' >&2; exit 1; }
# What was said before goes out only at the level that the console has now, and most of it is below the usual one. The
# level holds for the serial port too, which is slow, so it goes back.
usual=$(cut -f1 /proc/sys/kernel/printk)
dmesg -n 8
insmod "$(dirname "${BASH_SOURCE[0]}")/wire/$(uname -r)/wire.ko" card="$card" from="$from" to="$to" mac="$mac" port="$port"
sleep 2
dmesg -n "$usual"
