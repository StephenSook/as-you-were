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
#   unfinished  list and memory agree, but `raise-net put` is ended in the middle, with all that it has started, and then
#             asked for once more (unfinished.c). ENDED_AT is what it has just made then: `card`, the name of the server's
#             card, `host`, the way to the ingress node, `tap`, the one of the second of two machines (default), or `all`,
#             which is everything, and only the cards are not up yet
#   left      one machine as with `port`, on a server that has lost another one: that could not go on after a crash of its own,
#             because a file was missing, and virtax still has it when the server is started again in the ordinary way. Only
#             then the machine of the round is made. Each is the first one since a start, so their memory has the same name
# The caller opens a new connection to one port of each kind all the time, and each machine says its boot id. The round
# passes when `raise-net` has named each machine that waits and no other, each machine is the same start as before and got
# no packet of another one, each port leads to its machine again, and no caller was refused. With `gone` the connections of
# the second machine have to be ended, and nobody but a new start of it may answer at its port. With `unfinished` the second
# `put` has to be refused and to change nothing. After such a round the image of the second Linux has to be made anew, not
# only the server started again. With `left` the machine that was lost is stopped after the crash, as virtax tells a person
# to do, and the machine of the round has to go on through that too.
#
# AYW_SERVER   the server's driver (tests/qemu/server.sh)
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# -ge 1 ] || { sed -n '5s/^# *//p' "$0" >&2; exit 2; }
n=$1 out=${2:-$(mktemp -d)} what=${LATE:-port}
case $what in
  port | left) of=1 waiting=0 ;;
  moved | gone | unfinished) of=2 waiting=0 ;;
  machine | damaged) of=2 waiting=1 ;;
  unread) of=2 waiting=2 ;;
  *) echo 'LATE is port, moved, machine, damaged, unread, gone, unfinished or left'; exit 2 ;;
esac
case ${ENDED_AT:=tap} in card | host | tap | all) ;; *) echo 'ENDED_AT is card, host, tap or all'; exit 2 ;; esac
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
boot() { on 'cat /proc/sys/kernel/random/boot_id'; }
another() { # another <boot id>: until another Linux than that one answers
  local now
  for _ in $(seq 120); do
    now=$(boot 2> /dev/null) || now=''
    [ -z "$now" ] || [ "$now" = "$1" ] || return 0
    sleep 1
  done
  echo 'INCOMPLETE the server did not come back'
  exit 2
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
# This raise-net and no other on the server, and in the image of its second Linux. next.sh has the programs in a folder of
# its own too, and makes the image by its own hand.
exchange() {
  bash "$server" ssh "$n" "set -e; cat > /root/exchanged; sum=\$(sha256sum < /root/exchanged | cut -c1-64)
    for folder in /usr/lib/raise /root/raise/programs; do
      [ -e \$folder/raise-net ] || continue
      install -m 755 /root/exchanged \$folder/raise-net.new; mv \$folder/raise-net.new \$folder/raise-net
      sed -i \"s/^[0-9a-f]*  raise-net\$/\$sum  raise-net/\" \$folder/release
    done
    rm /root/exchanged; systemctl restart raise-net
    if [ -e /proc/vmcore ]; then
      echo 'no second Linux waits behind this one: after the restart its image has to be made anew'
    elif [ -e /root/raise/server.sh ]; then
      for i in \$(seq 40); do /usr/lib/raise/raise-net status /keep/raise/net.json && break; sleep 0.25; done
      bash /root/raise/server.sh image
    else
      systemctl restart raise-arm
    fi" < "$1"
}
prober='' machines=() real='' behind=''
restart() { # in the ordinary way, and until a second Linux is ready again
  local was
  was=$(boot)
  on 'systemctl reboot' > /dev/null 2>&1 || true # ignored: the connection ends with the server
  another "$was"
  SERVER=$server bash "$here/next.sh" placed "$n" >> "$out/placed.txt" 2>&1 || { echo 'INCOMPLETE the server has no second Linux again'; exit 2; }
}
tidy() {
  local machine
  if [ -n "$real" ]; then
    exchange "$real" > "$out/exchanged-back.txt" 2>&1 || echo "server $n still has the planted raise-net"
    rm -f "$out/raise-net" "$out/unfinished"
  fi
  [ -z "$prober" ] || kill "$prober" 2> /dev/null || true # ignored: it may have ended by itself
  for machine in "${machines[@]}" ${behind:+"$behind"}; do
    # The disk too, or the pool is full after some rounds.
    on "disk=\$(vx machine get $machine --json | jq -r '.shape.devices[].disk // empty')
      vx machine stop $machine --wait; vx machine remove $machine; vx disk remove \$disk" > /dev/null 2>&1 || true # ignored: the round counts
  done
}
trap tidy EXIT

[ "$what" != left ] || restart
machines+=("$(made)")
has_machine
# shellcheck disable=SC2016 # for the server's own shell
written() { on 'for i in $(seq 40); do /usr/lib/raise/raise-net status /keep/raise/net.json && exit; sleep 0.25; done; exit 1'; }
if [ "$what" = left ]; then
  behind=${machines[0]}
  memory() { on "jq -er '.\"${machines[0]}\".regions[].name' /var/lib/virtax/worker/held.json"; }
  name=$(memory)
  written > /dev/null
  on "rm /keep/machines/$behind/asset-*"
  before=$(boot)
  timeout 5 bash "$server" ssh "$n" 'echo c > /proc/sysrq-trigger' < /dev/null > /dev/null 2>&1 || true # ignored: the server dies of it
  another "$before"
  left() { on "for i in \$(seq 60); do journalctl -b --no-pager -o cat -u virtax-worker | grep 'did not come back.*$behind' && exit; sleep 1; done; exit 1"; }
  left > "$out/left-crash.txt" || { echo 'INCOMPLETE the first machine was not lost'; exit 2; }
  restart
  left > "$out/left-restart.txt" || { echo 'INCOMPLETE virtax has forgotten the lost machine'; exit 2; }
  machines=("$(made)")
  has_machine
  echo "the memory of the lost machine is $name, that of the new one $(memory)" | tee "$out/left.txt"
  [ "$(memory)" = "$name" ] || { echo 'INCOMPLETE the memory of the two machines has not the same name'; exit 2; }
fi
listed=$(port "${machines[0]}")
first=$(taps)
[ "$(wc -w <<< "$first")" = 1 ] || { echo "there are other machines on server $n: $first"; exit 2; }
second() {
  machines+=("$(made)")
  has_machine
  late=$(port "${machines[1]}")
}
case $what in port | machine | left) ;; *) second ;; esac
if [ "$what" = unfinished ]; then
  case $ENDED_AT in
    card) at=/sys/class/net/$(on "ip -j route get $(ip -j route get "$address" | jq -r '.[0].prefsrc') | jq -r '.[0].dev'") ;;
    host) at=/sys/class/net/vx-ing ;;
    tap) at=/sys/fs/bpf/virtax-net/taps/$(comm -13 <(echo "$first") <(taps)) ;;
    all) at=/run/raise/net-asked.json ;; # written right before the cards go up
  esac
  on 'cat /usr/lib/raise/raise-net' > "$out/raise-net"
  gcc -static -O2 -Wall -Wextra -DAT="\"$at\"" -DREAL="\"$out/raise-net\"" -o "$out/unfinished" "$here/unfinished.c"
  real=$out/raise-net
  exchange "$out/unfinished" > "$out/exchanged.txt" 2>&1 || { echo 'INCOMPLETE the second Linux was not made anew'; exit 2; }
  [ "$(on 'cat /sys/kernel/kexec_crash_loaded')" = 1 ] || { echo 'INCOMPLETE the second Linux was not made anew'; exit 2; }
fi
if [ "$what" = moved ]; then
  id=$(on "vx port list --json | jq -r '.ports[] | select(.port == $late) | .id'")
  on "vx port route $id --to ${machines[0]}:eth0:8082" > /dev/null
  sleep 1 # so that the list has it
fi
written > "$out/status.txt"
on 'systemctl stop raise-net'
die='echo c > /proc/sysrq-trigger'
case $what in
  port) late=$(port "${machines[0]}") planted="port $late is not" ;;
  left) late=$(port "${machines[0]}") planted="port $late is not, and the server has lost the machine $behind before" ;;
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
  unfinished) planted="port $late is too, but the network is ended when $at is there, and asked for once more" ;;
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
before=$(boot)
python3 -c 'import time; print("crash", time.monotonic())' > "$out/crash.txt"
timeout 5 bash "$server" ssh "$n" "$die" < /dev/null > "$out/die.txt" 2>&1 || true # ignored: the server dies of it, and the round sees whether it did
ended=0
wait "$prober" || ended=$?
prober=''
another "$before"
for file in steps net; do on "cat /run/raise/$file.txt" > "$out/$file.txt"; done
if [ "$what" = unfinished ]; then
  for file in unfinished-1 unfinished-2; do on "cat /run/raise/$file" > "$out/$file.txt"; done
fi
inside > "$out/after.txt" || true # ignored: a machine that is missing in it is seen below
cat "$out/after.txt"
grep '^LEFT OUT: machine .* has no network' "$out/net.txt" || true # ignored: it finds nothing when no machine waits, and they are counted below
if [ "$what" = gone ]; then
  cmp <(head -1 "$out/before.txt") <(head -1 "$out/after.txt") || { echo 'FAIL the first machine is not what it was' | tee "$out/verdict.txt"; exit 1; }
  grep -qE "\"ended\":\{\"$lost\":[1-9]" "$out/net.txt" || { echo "FAIL no connection of $lost was ended" | tee "$out/verdict.txt"; exit 1; }
  python3 -I "$here/late.py" judge-gone "$out/heard.txt" "$out/crash.txt" "$listed" "$late" | tee "$out/verdict.txt"
  exit
fi
if [ "$what" = left ]; then
  on "journalctl -b -o short-monotonic --no-pager -u virtax-worker | grep -E '$behind|${machines[0]}'" > "$out/worker.txt" || true # ignored: it is only kept
  wrong=0
  fail() { wrong=1; echo "FAIL $*" | tee -a "$out/verdict.txt"; }
  on "timeout 60 vx machine stop $behind --wait" > "$out/stop.txt" 2>&1 || fail 'the machine that was lost before cannot be stopped'
  sleep 10
  inside > "$out/after-stop.txt" || true # ignored: a machine that is missing in it is seen below
  for door in "$listed" "$late"; do timeout 5 cat < "/dev/tcp/$address/$door" || echo silence; done > "$out/callers-after-stop.txt" 2>&1
  cmp -s "$out/before.txt" "$out/after.txt" || fail 'virtax does not have the machine that went on'
  [ "$(sort -u "$out/callers-after-stop.txt")" = "$(cut -d' ' -f2 "$out/before.txt")" ] || fail 'the stop of the machine that was lost before ended the one that went on'
  [ "$wrong" = 0 ] || exit 1
  cmp "$out/before.txt" "$out/after-stop.txt" || { fail 'after the stop of the lost machine the other one is not what it was'; exit 1; }
fi
cmp "$out/before.txt" "$out/after.txt" || { echo 'FAIL the machines are not what they were' | tee "$out/verdict.txt"; exit 1; }
if [ "$what" = unfinished ]; then
  grep -q '^PLANTED: put was ended' "$out/net.txt" || { echo 'INCOMPLETE the network was not ended in the middle'; exit 2; }
  grep '^raise-net: .* is not finished' "$out/net.txt" || { echo 'FAIL the second one was not refused' | tee "$out/verdict.txt"; exit 1; }
  cmp "$out/unfinished-1.txt" "$out/unfinished-2.txt" || { echo 'FAIL the second one changed something' | tee "$out/verdict.txt"; exit 1; }
fi
[ "$ended" = 0 ] || { echo "INCOMPLETE the callers of a port heard nothing until the end"; exit 2; }
python3 -I "$here/late.py" judge "$of" "$out/heard.txt" "$out/crash.txt" "$listed" "$late" | tee "$out/verdict.txt"
waited=$(grep -c '^LEFT OUT: machine .* has no network' "$out/net.txt" || true) # ignored: it counts 0 as well, and says that with an error
[ "$waited" = "$waiting" ] || { echo "FAIL $waited machines were left without a network, not $waiting" | tee -a "$out/verdict.txt"; exit 1; }
