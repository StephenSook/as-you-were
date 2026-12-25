#!/usr/bin/env bash
# In a server whose machine gives no answers any more, as root. Nothing is changed or stopped.
#   look.sh quiet   reads only what the kernel has written down anyway: no probe, no interrupt, no word to the machine
#   look.sh more    what the server says of itself and of the machine. Its last part asks the machine
v() { echo; echo "=== $*"; timeout 25 "$@" 2>&1 || echo "--- code $?"; }
threads() {
  local pid task
  for pid in $(pgrep -x virtax-vmm); do
    for task in /proc/"$pid"/task/*; do
      # Its state, the ticks that it ran in its program and in the kernel, its processor, and what it waits in.
      echo "$pid ${task##*/} $(cat "$task/comm") $(sed 's/.*) //' "$task/stat" | cut -d' ' -f1,12,13,37) $(cat "$task/wchan") $(cut -d' ' -f1-4 "$task/syscall")"
    done
  done
}
counters() { grep -rsH . /sys/kernel/debug/kvm/ | grep -v ':0$'; }
case $1 in
  quiet)
    for turn in 1 2; do
      echo "=== $(cut -d' ' -f1 /proc/uptime) threads $turn"; threads
      echo "=== KVM's counters $turn"; counters
      echo "=== interrupts $turn"; cat /proc/interrupts
      [ "$turn" = 2 ] || sleep 3
    done
    for pid in $(pgrep -x virtax-vmm); do
      for task in /proc/"$pid"/task/*; do echo "=== stack of ${task##*/} $(cat "$task/comm")"; cat "$task/stack"; done
    done
    ;;
  more)
    v cat /proc/uptime /proc/loadavg; v free -m; v cat /proc/pressure/cpu /proc/pressure/memory /proc/pressure/io
    v ss -tinp; v ip -s link; v ip neigh
    for unit in worker ingress storage control; do v journalctl -b --no-pager -o short-monotonic -n 200 -u "virtax-$unit"; done
    v dmesg
    v vx machine list
    machine=$(vx machine list --json | grep -o 'mch_[0-9a-z]*' | head -n 1)
    v timeout 5 vx machine console "$machine"
    v vx machine exec "$machine" -- sh -c 'cat /proc/uptime /proc/loadavg /proc/interrupts; sleep 2; cat /proc/uptime /proc/interrupts; dmesg | tail -n 40'
    ;;
esac
exit 0
