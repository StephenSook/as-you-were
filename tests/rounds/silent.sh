#!/usr/bin/env bash
# Only on this branch. What is it when a machine falls silent? Watches the open connection of a round for <seconds>, before
# the crash and again after the comeback. At the first silence of 15 seconds, and at the end, it takes what the server says
# of the machine, of its monitor, of its network and of itself, before anything is stopped.
#
#   silent.sh <server> <machine> <caller.jsonl> <seconds> <folder for what was taken> <address> <port> <before|after>
#   silent.sh <server> late <seconds> <folder>   the same once, when after <seconds> it was not stopped: a machine that does
#                                                not come up, or does not answer
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
if [ "$2" = late ]; then n=$1 machine='' heard='' seconds=$3 to=$4 address=127.0.0.1 port=1 when=late
else n=$1 machine=$2 heard=$3 seconds=$4 to=$5 address=$6 port=$7 when=$8; fi
mkdir -p "$to"
on() { timeout "$1" bash "$here/../qemu/server.sh" ssh "$n" "$2" < /dev/null; }

taken=''
take() { # take <name>
  # First what goes over each card of the server while somebody asks: the old connection sends again, and a new one comes.
  # shellcheck disable=SC2016 # for the server's own shell
  on 40 'command -v tcpdump > /dev/null || { echo "no tcpdump"; exit; }
    timeout 12 tcpdump -nni any -tttt -c 6000 "not port 22"' > "$to/$1-packets.txt" 2>&1 &
  # What the old connection's own computer knows of it: what is not confirmed yet, and how often it sent that again.
  ss -tinom "dst $address and dport = :$port" > "$to/$1-caller.txt" 2>&1 || true # ignored: its file says it
  timeout 12 python3 -I "$here/plain.py" ask "$address" "$port" 8 "$to/$1-new.jsonl" x --again &
  # shellcheck disable=SC2016 # for the server's own shell
  on 420 "machine=$machine"'
    v() { echo; echo "=== $*"; timeout 25 "$@" 2>&1 || echo "--- code $?"; }
    v date -u; v cat /proc/uptime /proc/loadavg; v free -m
    for pid in $(pgrep -x virtax-vmm); do
      v tr "\0" " " < /proc/$pid/cmdline; v ls -l /proc/$pid/fd
      for turn in 1 2 3; do
        for task in /proc/$pid/task/*; do echo "$turn $(cat "$task/comm") $(cut -d" " -f3,14,15,39 "$task/stat") $(cat "$task/wchan")"; done
        sleep 2
      done
      for task in /proc/$pid/task/*; do echo "== $(cat "$task/comm")"; cat "$task/stack"; done
    done
    inner=$(vx machine get "$machine" --json | grep -oE "([0-9]{1,3}\.){3}[0-9]{1,3}" | sort -u | head -5)
    for at in $inner; do v ping -c 3 -W 2 "$at"; done
    v cat /proc/interrupts; sleep 3; v cat /proc/interrupts
    v vx machine exec "$machine" -- sh -c "cat /proc/uptime; tail -n 3 /root/ticks.txt; sleep 2; tail -n 1 /root/ticks.txt; cat /proc/loadavg"
    v timeout 5 vx machine console "$machine"
    v vx machine list
    v vx machine get "$machine" --json
    v systemctl --failed --no-pager; v systemctl list-jobs --no-pager
    v systemctl show -p ActiveState,ActiveEnterTimestampMonotonic,ExecMainStartTimestampMonotonic,NRestarts virtax-worker.service virtax-storage.service virtax-ingress.service raise-arm.service
    v ip -d -s link; v ip addr; v ip rule; v ip route show table all; v ip neigh; v ss -tinp
    for dev in $(ls /sys/class/net); do v tc -s filter show dev "$dev" ingress; v tc -s filter show dev "$dev" egress; done
    v nft list ruleset
    [ -d /sys/kernel/debug/kvm ] || mount -t debugfs none /sys/kernel/debug
    for turn in 1 2; do echo "=== kvm $turn"; grep -rs . /sys/kernel/debug/kvm/ | grep -v ":0$" | head -400; sleep 2; done
    tool=$(ls /usr/lib/linux-tools/*/bpftool /usr/sbin/bpftool 2> /dev/null | head -1)
    if [ -n "$tool" ]; then
      v "$tool" net; v "$tool" prog; v "$tool" link; v "$tool" map
      for map in $("$tool" map | sed -n "s/^\([0-9]*\):.*/\1/p"); do echo "== map $map"; timeout 10 "$tool" map dump id "$map" 2>&1 | head -300; done
    fi
    v vx machine exec "$machine" -- sh -c "tail -n 400 /root/ticks.txt; cat /proc/interrupts; ip -s link; ip neigh; cat /proc/net/tcp; dmesg | tail -60"
    v raise status
    for file in /run/raise/living /run/raise/steps.txt /run/raise/net.txt /run/raise/why /keep/raise/wakes.jsonl /keep/raise/went.json /run/virtax/vmm/*.log /run/raise/storage.txt /var/lib/virtax/worker/ended.json /var/lib/virtax/raised/last.json; do v tail -c 20000 "$file"; done
    v dmesg' > "$to/$1.txt" 2>&1 || echo "taking $1 ended with $?" >> "$to/$1.txt"
  on 60 'journalctl -b --no-pager -o short-monotonic' > "$to/$1-journal.txt" 2>&1 || true # ignored: what came is kept
  ss -tinom "dst $address and dport = :$port" >> "$to/$1-caller.txt" 2>&1 || true # ignored: its file says it
  wait
  bash "$here/beside.sh" take "$n" "$machine" "$to/$1"
  taken=yes
}

if [ "$when" = late ]; then
  sleep "$seconds"
  machine=$(on 30 'vx machine list --json | jq -r ".. | .id? // empty" | grep ^mch_ | head -1' || true) # ignored: then the rest is taken
  echo "LATE: after $seconds s the machine ${machine:-(none)} was not up, or did not answer" | tee -a "$to/notes.txt"
  take late
  exit
fi
python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))' > "$to/$when-from.txt"
began=$SECONDS
while [ $((SECONDS - began)) -lt "$seconds" ]; do
  # How long ago was the last answer, by the clock of this computer that the caller writes too?
  age=$(python3 -I -c '
import json, sys, time
last = int(open(sys.argv[2]).read())
for line in open(sys.argv[1]):
    if line.endswith("\n") and "\"answer\"" in line:
        last = json.loads(line)["ns"]
print((time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - last) // 10**9)' "$heard" "$to/$when-from.txt")
  if [ "$age" -ge 15 ] && [ -z "$taken" ]; then
    echo "SILENT for $age s, $((SECONDS - began)) s into the state $when" | tee -a "$to/notes.txt"
    take "$when-silent"
  fi
  sleep 2
done
[ -n "$taken" ] || echo "never silent for 15 s in $seconds s of the state $when" | tee -a "$to/notes.txt"
[ -n "${ONLY_SILENT:-}" ] || take "$when-end"
