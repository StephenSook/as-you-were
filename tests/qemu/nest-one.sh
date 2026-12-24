# nest-one.sh <server> <name> <seconds> <folder>, on the computer: nest.sh in the server, and meanwhile what this computer's
# KVM does for that server in one second. Raw files go to the folder.
server=${SERVER:-tests/qemu/server.sh} n=$1 name=$2 limit=$3 out=$4
sudo() { if [ "$(id -u)" = 0 ]; then "$@"; else command sudo "$@"; fi; }
bash "$server" ssh "$n" "bash -s $name $limit" < tests/qemu/nest.sh > "$out/$name.txt" 2>&1 &
said=$!
for _ in $(seq $((limit + 120))); do
  ! grep -q '^before:' "$out/$name.txt" || break
  kill -0 "$said" 2> /dev/null || break
  sleep 1
done
sleep 2
# shellcheck disable=SC2016
sudo bash -c '
  T=/sys/kernel/tracing/instances/nest; mkdir -p $T; echo 0 > $T/tracing_on
  echo 16384 > $T/buffer_size_kb; echo mono > $T/trace_clock
  for p in $(pgrep -f qemu-system); do ls /proc/$p/task; done > $T/set_event_pid
  for e in kvm_entry kvm_exit kvm_nested_vmenter kvm_nested_vmexit kvm_msr; do echo 1 > $T/events/kvm/$e/enable; done
  echo 1 > $T/tracing_on; sleep 1; echo 0 > $T/tracing_on; echo 0 > $T/events/enable
  gzip < $T/trace; cat $T/per_cpu/cpu*/stats | grep overrun >&2; rmdir $T' > "$out/$name.outer.gz" 2> "$out/$name.lost"
wait "$said"
bash "$server" ssh "$n" "cat /root/nest/$name.inner.gz" < /dev/null > "$out/$name.inner.gz"
cat "$out/$name.txt"
