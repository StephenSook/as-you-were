# nest.sh <name> <seconds>, in a server: starts one machine with a busy processor, says after how many seconds its command
# runs, and then counts for ten seconds what its processor costs this server. Raw files: /root/nest/<name>.*
name=$1 limit=$2
mkdir -p /root/nest
net=$(vx network list --json | jq -r '.networks[0].id // empty'); [ -n "$net" ] || net=$(vx network create --json 2> /dev/null | jq -r .id)
disk=$(vx disk copy "$(cat /root/python.disk)" --json 2> /dev/null | jq -r .id); vx disk wait "$disk" > /dev/null 2>&1
counts() { printf 'at=%s ' "$(date +%s.%N)"; for f in exits pf_taken tlb_flush io_exits mmio_exits halt_exits irq_exits irq_injections insn_emulation host_state_reload pages_4k pages_2m; do printf '%s=%s ' "$f" "$(cat "/sys/kernel/debug/kvm/$f")"; done; echo; }
at=$SECONDS
timeout "$limit" vx machine create "$disk" --cpus 1 --memory 256M --net eth0="$net" --wait --json -- python -u -c '
import time
n = 0
at = time.monotonic()
while True:
    for _ in range(20000):
        n += 1
    now = time.monotonic()
    if now - at >= 1:
        print("loops", n, "in", round(now - at, 4), "up", round(now, 1))
        n, at = 0, now
' > made.json 2> made.txt; rc=$?
echo "== $name: ended with $rc after $((SECONDS - at)) s; $(tail -n 1 made.txt | cut -c1-200)"
machine=$(vx machine list --json | jq -r '.machines[0].id')
T=/sys/kernel/tracing
echo 0 > $T/tracing_on; echo > $T/trace; echo 8192 > $T/buffer_size_kb; echo mono > $T/trace_clock
sleep 15
echo "before: $(counts)"
top -b -d 10 -n 2 | awk '/^top/ { n++ } n == 2' | head -n 16
echo "after: $(counts)"
for e in kvm_entry kvm_exit; do echo 1 > $T/events/kvm/$e/enable; done
echo 1 > $T/tracing_on; sleep 2; echo 0 > $T/tracing_on
echo 0 > $T/events/enable
gzip < $T/trace > "/root/nest/$name.inner.gz"; echo > $T/trace
timeout 60 vx machine logs "$machine" 2> /dev/null | grep loops | tail -n 12
vcpu=$(for t in /proc/"$(pgrep -x virtax-vmm | tail -n 1)"/task/*; do ! grep -qi vcpu "$t/comm" || basename "$t"; done | head -n 1)
echo "its thread: $(ps -L -o tid,comm,psr,pcpu,cls,rtprio,ni -p "$(pgrep -x virtax-vmm | tail -n 1)" | grep "$vcpu")"
timeout 120 vx machine stop "$machine" --force --wait > /dev/null 2>&1; timeout 60 vx machine remove "$machine" --disks boot > /dev/null 2>&1
exit 0
