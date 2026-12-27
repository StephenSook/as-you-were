#!/bin/bash
# shellcheck disable=SC2086,SC2016,SC2034 # kept as it ran that night, see notes.txt
# kicks.sh <n> <built folder> <out file> <name>: how many exits of the machine one frame costs that comes to wait
# behind a closed gate. A strict machine echoes UDP (hold_guest.py). The gate is closed; exits are counted for 2 s of
# nothing, then for 2 s in which 100 echoes arrive, whose answers wait. Three times. One line of JSON each.
set -u
n=$1 build=$2 file=$3 name=$4
src=${SRC:?the folder of this repository}
server() { bash $src/tests/qemu/server.sh "$@"; }
work=$(mktemp -d)
mkdir -p $work/over/etc/systemd/system/virtax-worker.service.d
printf '[Service]\nEnvironment=VIRTAX_STRICT_OWNER=1\n' > $work/over/etc/systemd/system/virtax-worker.service.d/10-strict.conf
server down "$n" > /dev/null 2>&1
server up "$n" --fresh --virtax "$build" --files $work/over > $work/up.txt 2>&1 || { echo "{\"name\":\"$name\",\"not_played\":\"the server did not come up\"}" >> "$file"; exit 2; }
address=$(server show "$n" | sed -n 's/^address=//p')
server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "${CARGO_TARGET_DIR:?where the asker was built}/release/save-cost"
server ssh "$n" 'for s in /run/virtax/vmm/*.sock; do nohup /root/save-cost pump "$s" 1 1000 > /dev/null 2>&1 & done; sleep 0.3'
read -r machine udp <<< "$(server ssh "$n" 'set -e
  program=$(cat)
  net=$(vx network create --name kicks --json | jq -r .id)
  machine=$(vx machine create "$(cat /root/python.disk)" --name kicks --cpus 1 --memory 512M --net "eth0=$net" --wait --json -- python -I -c "$program" | jq -r .id)
  udp=$(vx port allocate ports udp --to "$machine:eth0:8081" --json | jq -r .port)
  echo "$machine $udp"' < $src/tests/strict/hold_guest.py)"
[ -n "${udp:-}" ] || { echo "{\"name\":\"$name\",\"not_played\":\"no machine or port\"}" >> "$file"; server down "$n" > /dev/null 2>&1; exit 2; }
# The answers come while the pump runs: the machine echoes.
python3 -I -c 'import socket, sys
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(5)
for i in range(20):
    try:
        s.sendto(b"warm", (sys.argv[1], int(sys.argv[2]))); s.recvfrom(64); break
    except OSError: pass' "$address" "$udp"
server ssh "$n" 'cat > /root/exits.sh && chmod 700 /root/exits.sh' << 'ON'
#!/bin/bash
# exits.sh <what>: "begin" closes the gate; "count" prints the machine's exits and how many frames wait; "drain" opens.
monitor=$(/root/save-cost busy /run/virtax/vmm/*.sock | cut -d" " -f1)
# One machine on this server, so one folder of KVM's own counts; it is named after the thread that made the machine.
folder=$(ls -d /sys/kernel/debug/kvm/*-* 2> /dev/null)
mountpoint -q /sys/kernel/debug || mount -t debugfs none /sys/kernel/debug
case $1 in
  begin) pkill -x save-cost; sleep 0.5 ;;
  count) [ "$(echo "$folder" | wc -w)" = 1 ] || { echo "none none"; exit 0; }
         echo "$(cat "$folder/exits") $(/root/save-cost look "$monitor" | head -n 1 | jq -r ".waiting_to - .next")" ;;
  drain) /root/save-cost open "$monitor" 1 eth0 0 "$(/root/save-cost look "$monitor" | head -n 1 | jq -r .waiting_to)"; sleep 1 ;;
esac
ON
server ssh "$n" '/root/exits.sh begin; /root/exits.sh drain'
for rep in 1 2 3; do
  read -r e0 w0 <<< "$(server ssh "$n" '/root/exits.sh count')"
  sleep 2
  read -r e1 w1 <<< "$(server ssh "$n" '/root/exits.sh count')"
  python3 -I -c 'import socket, sys, time
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
for i in range(100):
    s.sendto(b"k%d" % i, (sys.argv[1], int(sys.argv[2]))); time.sleep(0.005)' "$address" "$udp"
  sleep 1.5
  read -r e2 w2 <<< "$(server ssh "$n" '/root/exits.sh count')"
  case "$e0$e1$e2${w1:-x}${w2:-x}" in *[!0-9]*) echo "{\"name\":\"$name\",\"rep\":$rep,\"not_played\":\"a count did not come: $e0 $e1 $e2 ${w1:-} ${w2:-}\"}" >> "$file"; continue ;; esac
  echo "{\"name\":\"$name\",\"monitor\":\"$(sha256sum "$build/virtax-vmm" | cut -c1-12)\",\"rep\":$rep,\"exits_in_2_s_of_nothing\":$((e1 - e0)),\"exits_in_2_s_with_100_echoes\":$((e2 - e1)),\"frames_waiting_before\":$w1,\"frames_waiting_after\":$w2}" >> "$file"
  server ssh "$n" '/root/exits.sh drain'
done
server down "$n" > /dev/null 2>&1
