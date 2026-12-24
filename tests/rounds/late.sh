#!/usr/bin/env bash
# After a crash callers are led to a machine only where the last list of the network and the dead Linux' memory say the
# same. Where they do not, or one of them says nothing, does the machine still go on, and what do its callers hear until
# virtax itself leads them again?
#
#   late.sh <n> [<result folder>]
#
# n is a server that next.sh made ready. The caller is this computer, which is outside of that server. New machines get
# public ports, nothing keeps the list any more, and the server crashes. What is planted between the two is LATE:
#   port      (default) one machine, whose second port is given after the last list
#   machine   the second of two machines is made after the last list
#   moved     that port leads to the second of two machines since then, and to the first one in the list
#   damaged   in the moment of the crash the entry of the second of two machines leads to the tap of the first
#   unread    the tables of virtax are not found in the dead Linux' memory, so no machine is sure
#   gone      list and memory agree, but a file is missing without which the second of two machines cannot go on
# The caller opens a new connection to one port of each kind all the time, and each machine says its boot id. The round
# passes when `raise-net` has named each machine that waits and no other, each machine is the same start as before and got
# no packet of another one, each port leads to its machine again, and no caller was refused. With `gone` the connections of
# the second machine have to be ended, and nobody but a new start of it may answer at its port.
#
# AYW_SERVER   the server's driver (tests/qemu/server.sh)
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# -ge 1 ] || { sed -n '5s/^# *//p' "$0" >&2; exit 2; }
n=$1 out=${2:-$(mktemp -d)} what=${LATE:-port}
case $what in
  port) of=1 waiting=0 ;;
  moved | gone) of=2 waiting=0 ;;
  machine | damaged) of=2 waiting=1 ;;
  unread) of=2 waiting=2 ;;
  *) echo 'LATE is port, moved, machine, damaged, unread or gone'; exit 2 ;;
esac
server=${AYW_SERVER:-$here/../qemu/server.sh}
[ -f "$server" ] || { echo "$server is not there"; exit 2; }
mkdir -p "$out"
on() { bash "$server" ssh "$n" "$@" < /dev/null; }
taps() { on 'ls /sys/fs/bpf/virtax-net/taps'; }
# Which start of each machine this is, and how many packets it got that were for another address.
inside() {
  local machine
  for machine in "${machines[@]}"; do
    # shellcheck disable=SC2016 # for the machine's own shell
    on "vx machine exec $machine -- sh -c 'cat /proc/sys/kernel/random/boot_id; grep ^Ip: /proc/net/snmp | cut -d\" \" -f6 | tail -1'" |
      xargs echo "$machine"
  done
}
address=$(bash "$server" show "$n" | sed -n 's/^address=//p')
[ "$(on 'cat /sys/kernel/kexec_crash_loaded')" = 1 ] || { echo "server $n has no second Linux: make it ready with next.sh"; exit 2; }

made() { on "set -e
  net=\$(vx network create --json | jq -r .id)
  disk=\$(vx disk copy \$(cat /root/python.disk) --json | jq -r .id)
  vx disk wait \$disk > /dev/null 2>&1
  vx machine create \$disk --cpus 1 --memory 512M --net eth0=\$net --wait --json -- python -I -c '
import socket
boot = open(\"/proc/sys/kernel/random/boot_id\", \"rb\").read()
door = socket.create_server((\"0.0.0.0\", 8082), backlog=1024)
while True:
    connection = door.accept()[0]
    try:
        connection.sendall(boot)
    except OSError:
        pass
    connection.close()
' 2> /dev/null | jq -r .id"; }
has_machine() { [ -n "${machines[-1]}" ] || { echo "INCOMPLETE server $n makes no machine"; exit 2; }; }
port() { on "vx port allocate ports tcp --to $1:eth0:8082 --json | jq -r .port"; }
prober='' machines=()
tidy() {
  local machine
  [ -z "$prober" ] || kill "$prober" 2> /dev/null || true # ignored: it may have ended by itself
  for machine in "${machines[@]}"; do
    # The disk too, or the pool is full after some rounds.
    on "disk=\$(vx machine get $machine --json | jq -r '.shape.devices[].disk // empty')
      vx machine stop $machine --wait; vx machine remove $machine; vx disk remove \$disk" > /dev/null 2>&1 || true # ignored: the round counts
  done
}
trap tidy EXIT

machines+=("$(made)")
has_machine
listed=$(port "${machines[0]}")
first=$(taps)
[ "$(wc -w <<< "$first")" = 1 ] || { echo "there are other machines on server $n: $first"; exit 2; }
second() {
  machines+=("$(made)")
  has_machine
  late=$(port "${machines[1]}")
}
[ "$what" = port ] || [ "$what" = machine ] || second
if [ "$what" = moved ]; then
  id=$(on "vx port list --json | jq -r '.ports[] | select(.port == $late) | .id'")
  on "vx port route $id --to ${machines[0]}:eth0:8082" > /dev/null
  sleep 1 # so that the list has it
fi
# shellcheck disable=SC2016 # for the server's own shell
on 'for i in $(seq 40); do /usr/lib/raise/raise-net status /keep/raise/net.json && exit; sleep 0.25; done; exit 1' > "$out/status.txt"
on 'systemctl stop raise-net'
die='echo c > /proc/sysrq-trigger'
case $what in
  port) late=$(port "${machines[0]}") planted="port $late is not" ;;
  moved)
    on "vx port route $id --to ${machines[1]}:eth0:8082" > /dev/null
    planted="port $late is too, but with the other machine"
    ;;
  machine) second; planted="port $late is not, and neither is its machine" ;;
  gone)
    lost=$(comm -13 <(echo "$first") <(taps))
    on "rm /keep/machines/${machines[1]}/asset-*"
    planted="port $late is too, but its machine cannot go on, because the files that it was started from are not kept"
    ;;
  damaged)
    planted="port $late is too, but the entry of its machine leads to the tap of the other one when the server dies"
    bash "$server" ssh "$n" 'cat > /root/late.py' < "$here/late.py"
    die="python3 -I /root/late.py die $(comm -13 <(echo "$first") <(taps)) $first"
    ;;
  unread)
    planted="port $late is too, but where the tables of virtax' programs lie is wrong in it"
    on 'cd /keep/raise; jq -c ".kernel.addresses.map_idr = 0" net.json > changed; ! cmp -s changed net.json; mv changed net.json'
    ;;
esac
echo "server $address, machines ${machines[*]}, port $listed is in the list, and PLANTED: $planted" | tee "$out/round.txt"
uptime > "$out/load.txt"
inside > "$out/before.txt"
[ "$what" = gone ] && probe="probe-gone" || probe=probe
python3 -I "$here/late.py" "$probe" "$address" "$listed" "$late" > "$out/heard.txt" &
prober=$!
sleep 3
before=$(on 'cat /proc/sys/kernel/random/boot_id')
python3 -c 'import time; print("crash", time.monotonic())' > "$out/crash.txt"
timeout 5 bash "$server" ssh "$n" "$die" < /dev/null > "$out/die.txt" 2>&1 || true # ignored: the server dies of it, and the round sees whether it did
ended=0
wait "$prober" || ended=$?
prober=''
for _ in $(seq 60); do
  now=$(on 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null) || now=''
  [ -z "$now" ] || [ "$now" = "$before" ] || break
  sleep 1
done
for file in steps net; do on "cat /run/raise/$file.txt" > "$out/$file.txt"; done
inside > "$out/after.txt" || true # ignored: a machine that is missing in it is seen below
cat "$out/after.txt"
grep '^LEFT OUT: machine .* has no network' "$out/net.txt" || true # ignored: it finds nothing when no machine waits, and they are counted below
if [ "$what" = gone ]; then
  cmp <(head -1 "$out/before.txt") <(head -1 "$out/after.txt") || { echo 'FAIL the first machine is not what it was' | tee "$out/verdict.txt"; exit 1; }
  grep -qE "\"ended\":\{\"$lost\":[1-9]" "$out/net.txt" || { echo "FAIL no connection of $lost was ended" | tee "$out/verdict.txt"; exit 1; }
  python3 -I "$here/late.py" judge-gone "$out/heard.txt" "$out/crash.txt" "$listed" "$late" | tee "$out/verdict.txt"
  exit
fi
cmp "$out/before.txt" "$out/after.txt" || { echo 'FAIL the machines are not what they were' | tee "$out/verdict.txt"; exit 1; }
[ "$ended" = 0 ] || { echo "INCOMPLETE the callers of a port heard nothing until the end"; exit 2; }
python3 -I "$here/late.py" judge "$of" "$out/heard.txt" "$out/crash.txt" "$listed" "$late" | tee "$out/verdict.txt"
waited=$(grep -c '^LEFT OUT: machine .* has no network' "$out/net.txt" || true) # ignored: it counts 0 as well, and says that with an error
[ "$waited" = "$waiting" ] || { echo "FAIL $waited machines were left without a network, not $waiting" | tee -a "$out/verdict.txt"; exit 1; }
