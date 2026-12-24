# nest.sh <name> <MiB> <seconds>, in a server: starts one machine of this size, and says after how many seconds its command
# runs, or that it does not in that time. Meanwhile it writes down what KVM counts, and where the machine's processor is.
name=$1 size=$2 limit=$3
net=$(vx network list --json | jq -r '.networks[0].id // empty'); [ -n "$net" ] || net=$(vx network create --json 2> /dev/null | jq -r .id)
disk=$(vx disk copy "$(cat /root/python.disk)" --json 2> /dev/null | jq -r .id); vx disk wait "$disk" > /dev/null 2>&1
counts() { for f in exits pf_taken pf_fixed pf_spurious tlb_flush remote_tlb_flush io_exits mmio_exits halt_exits irq_exits irq_injections request_irq_exits hypercalls insn_emulation host_state_reload pages_4k pages_2m mmu_shadow_zapped mmu_recycled; do [ ! -e "/sys/kernel/debug/kvm/$f" ] || printf '%s=%s ' "$f" "$(cat "/sys/kernel/debug/kvm/$f")"; done; echo; }
( for i in $(seq 40); do sleep 10; echo "$((i * 10)) s: $(counts)"; done ) > counts.txt 2>&1 &
loop=$!
at=$SECONDS
timeout "$limit" vx machine create "$disk" --cpus 1 --memory "${size}M" --net eth0="$net" --wait --json -- sleep infinity > made.json 2> made.txt; rc=$?
took=$((SECONDS - at))
kill $loop
echo "== $name, $size MiB: ended with $rc after $took s; $(tail -n 1 made.txt | cut -c1-200)"
machine=$(vx machine list --json | jq -r '.machines[0].id')
if [ "$rc" != 0 ]; then
  pid=$(pgrep -x virtax-vmm | tail -n 1)
  ps -L -o tid,comm,stat,pcpu,time -p "$pid"
  for _ in $(seq 25); do for t in /proc/"$pid"/task/*; do ! grep -qi vcpu "$t/comm" || echo "$(cut -d' ' -f3,14,15 "$t/stat") $(sed -n 1,3p "$t/stack" | xargs)"; done; sleep 0.2; done
  cat /sys/kernel/debug/tracing/available_events 2> /dev/null | grep -c kvm
  echo 1 > /sys/kernel/debug/tracing/events/kvm/kvm_exit/enable; echo 1 > /sys/kernel/debug/tracing/events/kvm/kvm_entry/enable; echo 1 > /sys/kernel/debug/tracing/events/kvm/kvm_inj_virq/enable; echo 1 > /sys/kernel/debug/tracing/events/kvm/kvm_apic_accept_irq/enable
  sleep 2; echo 0 > /sys/kernel/debug/tracing/events/kvm/enable
  grep -v '^#' /sys/kernel/debug/tracing/trace | grep -o 'reason [A-Za-z_]*\|kvm_inj_virq.*\|kvm_apic_accept_irq.*' | sort | uniq -c | sort -rn | head -n 20
  grep -v '^#' /sys/kernel/debug/tracing/trace | tail -n 60; echo > /sys/kernel/debug/tracing/trace
  timeout 60 vx machine logs "$machine" 2> /dev/null | tail -n 40
  cat /run/virtax/vmm/*.log | tail -n 40
fi
cat counts.txt
timeout 120 vx machine stop "$machine" --force --wait > /dev/null 2>&1; timeout 60 vx machine remove "$machine" --disks boot > /dev/null 2>&1
exit 0
