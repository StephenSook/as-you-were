#!/bin/bash
# two.sh <vectors>|none <crashes> <seed> [xapic] [nvme]: inside ctl/trial.sh, with its N, OUT, BUILD and SERVER. From now on each Linux of this server that
# dies leaves these vectors waiting in the local APIC of the processor on which it ends (two.ko). Then a row of crashes, as tests/chain/chain.sh plays it.
# xapic: with the older way to the local APIC (nox2apic). nvme, sata: with drives whose driver is a module. Both as lab-3 has it, and both from a new start.
set -u; vectors=$1 crashes=$2 seed=$3; shift 3; ways=" $* "; at=/lib/modules/7.0.0-56-generic/extra words=()
on() { bash "$SERVER" ssh "$N" "$@"; }
if [ $# -gt 0 ]; then
  [[ $ways != *' nvme '* ]] || export QEMU=qemu-nvme; [[ $ways != *' sata '* ]] || export QEMU=qemu-sata
  [[ $ways != *' xapic '* ]] || words=(--append nox2apic)
  # smt: two cores with two threads each. After a crash on a second thread Linux 7.0 starts more processors than maxcpus=1 says.
  [[ $ways != *' smt '* ]] || export SMT=1
  bash "$SERVER" down "$N" || exit 2
  bash "$SERVER" up "$N" --virtax "$BUILD" --mem 8448 --cpus 4 "${words[@]}" || { echo 'NOT RUN: it did not come up'; exit 2; }
  for _ in $(seq 180); do on /usr/lib/raise/raise status > "$OUT/status-own.txt" 2>&1 < /dev/null && break; sleep 1; done; head -1 "$OUT/status-own.txt"
fi
if [ "$vectors" != none ]; then
  on "mkdir -p $at && cat > $at/two.ko && echo two > /etc/modules-load.d/two.conf && echo 'options two vectors=$vectors' > /etc/modprobe.d/two.conf && depmod && modprobe two && cat /sys/module/two/parameters/vectors && sync" < two.ko || { echo 'NOT RUN: the fault is not planted'; exit 2; }
fi
echo "the way: $(on 'dmesg | grep -oE "x2apic enabled|x2apic: .*|APIC routing to: .*" | tr "\n" " "; grep -o nox2apic /proc/cmdline; lsblk -dno NAME | tr "\n" " "' < /dev/null)"
bash "$TREE/tests/chain/chain.sh" run "$N" "$OUT/row" --crashes "$crashes" --seed "$seed"; code=$?
on 'cat /proc/cmdline; lsmod | grep two; journalctl -b -k --no-pager | grep -iE "Stale|spurious|No irq|TIMER:|local APIC|x2apic|APIC routing"; grep -E "^ *0:|virtio|nvme|ahci" /proc/interrupts; tail -n 6 /keep/raise/wakes.jsonl' < /dev/null > "$OUT/two-after.txt" 2>&1; cut -c1-250 "$OUT/two-after.txt"
on "bash -s" < checks-116.sh > "$OUT/checks.txt" 2>&1; echo "checks: $?"; cut -c1-300 "$OUT/checks.txt"
grep -aE 'two:|Kernel panic|local APIC|TEST-ONLY|Stale|NETDEV' "$AYW_STATE"/ayw"$AYW_NET"-"$N"/console.txt | cut -c1-200 | tail -30
exit $code
