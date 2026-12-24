#!/usr/bin/env bash
# Only on this branch. What is it when a machine falls silent some seconds after its server came back? Watches the open
# connection of a round for <seconds> after the comeback. At the first silence of 15 seconds, or at the end, it takes what
# the server says of the machine, of its monitor, of its network and of itself, before anything is stopped.
#
#   silent.sh <server> <machine> <caller.jsonl> <seconds> <folder for what was taken> <address> <port>
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
n=$1 machine=$2 heard=$3 seconds=$4 to=$5 address=$6 port=$7
mkdir -p "$to"
on() { timeout "$1" bash "$here/../qemu/server.sh" ssh "$n" "$2" < /dev/null; }

# Every second, on the server itself: is the machine's program served, and how much did each thread of the monitor run?
# shellcheck disable=SC2016 # for the server's own shell
watch='
machine=$1
while :; do
  read -r up _ < /proc/uptime
  for pid in $(pgrep -x virtax-vmm); do
    for task in /proc/$pid/task/*; do echo "T $up $(cat "$task/stat")"; done
  done
  echo "L $up $(cat /proc/loadavg) $(systemctl is-active virtax-worker.service virtax-storage.service | xargs)"
  # What came out of the machine's card and what went into it.
  for card in $(ls /sys/class/net | grep -v "^lo$"); do echo "C $up $card $(cat /sys/class/net/$card/statistics/{rx_packets,tx_packets,rx_dropped,tx_dropped} | xargs)"; done
  sleep 1
done'
on 40 "cat > /root/watch.sh << 'EOF'
$watch
EOF
systemd-run --quiet --collect --unit look-watch sh -c 'exec bash /root/watch.sh $machine > /root/watch.txt 2>&1'" ||
  echo 'the watch did not start' | tee -a "$to/notes.txt"

taken=''
take() { # take <name>
  # First what goes over each card of the server while somebody asks: the old connection sends again, and a new one comes.
  # shellcheck disable=SC2016 # for the server's own shell
  on 40 'command -v tcpdump > /dev/null || { echo "no tcpdump"; exit; }
    timeout 12 tcpdump -nni any -tttt -c 6000 "not port 22"' > "$to/$1-packets.txt" 2>&1 &
  timeout 12 python3 -I "$here/plain.py" ask "$address" "$port" 8 "$to/$1-new.jsonl" x --again || true # ignored: its file says it
  wait
  # shellcheck disable=SC2016 # for the server's own shell
  on 420 "machine=$machine"'
    v() { echo; echo "=== $*"; timeout 25 "$@" 2>&1 || echo "--- code $?"; }
    v date -u; v cat /proc/uptime /proc/loadavg; v free -m
    v vx machine exec "$machine" -- sh -c "cat /proc/uptime; tail -n 3 /root/ticks.txt; sleep 2; tail -n 1 /root/ticks.txt; cat /proc/loadavg"
    v timeout 5 vx machine console "$machine"
    v vx machine list
    v vx machine get "$machine" --json
    v systemctl --failed --no-pager; v systemctl list-jobs --no-pager
    v systemctl show -p ActiveState,ActiveEnterTimestampMonotonic,ExecMainStartTimestampMonotonic,NRestarts virtax-worker.service virtax-storage.service virtax-ingress.service raise-arm.service
    v ip -d -s link; v ip addr; v ip rule; v ip route show table all; v ip neigh; v ss -tinp
    for dev in $(ls /sys/class/net); do v tc -s filter show dev "$dev" ingress; v tc -s filter show dev "$dev" egress; done
    v nft list ruleset
    for pid in $(pgrep -x virtax-vmm); do
      v tr "\0" " " < /proc/$pid/cmdline; v ls -l /proc/$pid/fd
      for turn in 1 2 3; do
        for task in /proc/$pid/task/*; do echo "$turn $(cat "$task/comm") $(cut -d" " -f3,14,15,39 "$task/stat") $(cat "$task/wchan")"; done
        sleep 2
      done
      for task in /proc/$pid/task/*; do echo "== $(cat "$task/comm")"; cat "$task/stack"; done
    done
    [ -d /sys/kernel/debug/kvm ] || mount -t debugfs none /sys/kernel/debug
    for turn in 1 2; do echo "=== kvm $turn"; grep -rs . /sys/kernel/debug/kvm/ | grep -v ":0$" | head -400; sleep 2; done
    v cat /proc/interrupts; sleep 3; v cat /proc/interrupts
    tool=$(ls /usr/lib/linux-tools/*/bpftool /usr/sbin/bpftool 2> /dev/null | head -1)
    if [ -n "$tool" ]; then
      v "$tool" net; v "$tool" prog; v "$tool" link; v "$tool" map
      for map in $("$tool" map | sed -n "s/^\([0-9]*\):.*/\1/p"); do echo "== map $map"; timeout 10 "$tool" map dump id "$map" 2>&1 | head -300; done
    fi
    inner=$(vx machine get "$machine" --json | grep -oE "([0-9]{1,3}\.){3}[0-9]{1,3}" | sort -u | head -5)
    for at in $inner; do v ping -c 3 -W 2 "$at"; done
    v vx machine exec "$machine" -- sh -c "tail -n 400 /root/ticks.txt; cat /proc/interrupts; ip -s link; ip neigh; cat /proc/net/tcp; dmesg | tail -60"
    v raise status
    for file in /run/raise/living /run/raise/steps.txt /run/raise/net.txt /run/raise/why /keep/raise/wakes.jsonl /keep/raise/went.json /run/virtax/vmm/*.log; do v tail -c 20000 "$file"; done
    v dmesg' > "$to/$1.txt" 2>&1 || echo "taking $1 ended with $?" >> "$to/$1.txt"
  on 60 'journalctl -b --no-pager -o short-monotonic' > "$to/$1-journal.txt" 2>&1 || true # ignored: what came is kept
  on 60 'cat /root/watch.txt' > "$to/$1-watch.txt" 2>&1 || true # ignored: the same
  taken=yes
}

began=$SECONDS
while [ $((SECONDS - began)) -lt "$seconds" ]; do
  # How long ago was the last answer, by the clock of this computer that the caller writes too?
  age=$(python3 -I -c '
import json, sys, time
last = 0
for line in open(sys.argv[1]):
    if line.endswith("\n") and "\"answer\"" in line:
        last = json.loads(line)["ns"]
print((time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - last) // 10**9)' "$heard")
  if [ "$age" -ge 15 ]; then
    echo "SILENT for $age s, $((SECONDS - began)) s after the first login" | tee -a "$to/notes.txt"
    take silent
    break
  fi
  sleep 2
done
[ -n "$taken" ] || { echo "never silent for 15 s in $seconds s after the first login" | tee -a "$to/notes.txt"; take calm; }
