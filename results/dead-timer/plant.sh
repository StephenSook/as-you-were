#!/bin/bash
# plant.sh <crashes> <seed> <MiB> [alive]: it wants N, a server that tests/rounds/next.sh made ready, and OUT, BUILD, SERVER and TREE. That server goes down in order
# and comes up again from its own disk with qemu-dead. Its first Linux gets no_timer_check on its own line, or it would not start either.
# Then a row of crashes, as tests/chain/chain.sh plays it with a real machine of virtax and two connections.
here=$(cd "$(dirname "$0")" && pwd)
set -u; crashes=$1 seed=$2 mem=$3; [ "${4:-}" != alive ] || export ALIVE=1
on() { bash "$SERVER" ssh "$N" "$@" < /dev/null; }
bash "$SERVER" down "$N" || exit 2
QEMU=$here/qemu-dead bash "$SERVER" up "$N" --virtax "$BUILD" --mem "$mem" --cpus 4 --append no_timer_check || { echo 'NOT RUN: it did not come up'; exit 2; }
for _ in $(seq 180); do on /usr/lib/raise/raise status > "$OUT/status-planted.txt" 2>&1 && break; sleep 1; done; head -3 "$OUT/status-planted.txt"
{ on 'cat /proc/cmdline; dmesg | grep -iE "IRQ0 override|remapping en|TIMER:|Hypervisor detected|kvm-clock|apic timer|PM-Timer"; grep -E "^ *0:|LOC:" /proc/interrupts; grep -o "no_timer_check" /sys/kernel/kexec_crash_loaded 2>/dev/null'; } > "$OUT/planted.txt" 2>&1; cut -c1-200 "$OUT/planted.txt"
bash "$TREE/tests/chain/chain.sh" run "$N" "$OUT/row" --crashes "$crashes" --seed "$seed"; code=$?
on 'uptime; cat /proc/cmdline; grep -E "^ *0:|LOC:|IO-APIC" /proc/interrupts; dmesg | grep -iE "IRQ0 override|remapping en|TIMER:|Stale|apic timer"' > "$OUT/planted-after.txt" 2>&1; cut -c1-330 "$OUT/planted-after.txt"
exit $code
