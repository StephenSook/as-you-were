#!/usr/bin/env bash
# A server crashes and its second Linux goes on with its machines. Do the connections of a machine go on, whoever of the
# two ends has to speak first, also those that were opened in the last milliseconds before?
#
#   port.sh <n> [<result folder>]     the connections that callers opened through a public port of `vx port allocate`
#   opened.sh <n> [<result folder>]   the same round, judged by the connections that the machine opened to the outside
#   asked.sh <n> [<result folder>]    a crash with one caller only, who is silent after the first answer (asked.py).
#                                     Virtax's own start in the second Linux is held up for 10 s there, because it would
#                                     open the way again; on a real server it comes that late by itself.
#                                     It judges the way to the machine and not the machine, and run.py plays no part.
#
# n is a server that next.sh made ready. The caller is this computer, which is outside of that server. The machine is a
# new one, made with vx, and what the two ends do is in ways.py. The crash is that of a round of run.py, whose own machine
# is beside this one, so all that README.md asks of a crash round is judged too. The round passes when both pass.
# After a round the server needs an ordinary restart before the next one.
#
# Beside what run.py needs:
# AYW_SERVER   the server's driver (tests/qemu/server.sh)
# ROUNDS       the folder with the run.py that plays the round (this one)
# SEED         of the round, a new one if not given
# LEAVE_OUT    what the second Linux is not to put back, for a round that has to fail: `entered`, which callers came in
#              through the ingress, or `outside`, the kernel's table of the connections that machines opened
# LOAD         how many programs that do nothing but count run beside the round, on the processors that it may use (0)
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

if [ -n "${WAYS_DRIVER:-}" ]; then
  # run.py takes this program for the server's driver, so that both ends of the connections know of the crash.
  [ "$1" = crash ] || exec bash "$WAYS_DRIVER" "$@"
  # A dying Linux writes its last words to the console first. That takes tens of milliseconds, in which the processor that
  # crashed does nothing else and the others still work. Whatever waits for that one opens no connection any more. So the
  # crash happens on a processor that is drawn for it, and the machines and the card's packets are on the others.
  # shellcheck disable=SC2016 # for the server's own shell
  bash "$WAYS_DRIVER" ssh "$2" 'set -e
    processors=$(nproc) crash=$((RANDOM % $(nproc)))
    others=$(seq 0 $((processors - 1)) | grep -vx $crash | paste -sd,)
    card=$(ip -j route get ${SSH_CONNECTION%% *} | jq -r ".[0].dev") # the one that callers come in by
    for interrupt in /sys/class/net/$card/device/../msi_irqs/*; do echo $others > /proc/irq/${interrupt##*/}/smp_affinity_list; done
    systemctl set-property --runtime system.slice AllowedCPUs=$others
    systemctl set-property --runtime user.slice AllowedCPUs=$crash
    echo "the crash happens on processor $crash, everything else is on $others, $card too"' < /dev/null > "$WAYS_ORDER.processors"
  echo hurry > "$WAYS_ORDER"
  sleep 1
  if [ -n "$WAYS_CHANGE" ]; then
    # Without its place in the list raise-net does not look for the table in the dead Linux' memory.
    bash "$WAYS_DRIVER" ssh "$2" "set -e; systemctl stop raise-net; cd /keep/raise; jq -c '$WAYS_CHANGE' net.json > changed
      ! cmp -s changed net.json; mv changed net.json" < /dev/null >&2
  fi
  echo crash > "$WAYS_ORDER"
  bash "$WAYS_DRIVER" "$@"
  echo end > "$WAYS_ORDER"
  exit
fi

[ $# -ge 1 ] || { sed -n '5,6s/^# *//p' "$0" >&2; exit 2; }
n=$1 out=${2:-$(mktemp -d)} kind=${WAYS:-in} rounds=${ROUNDS:-$here}
[ "$kind" = asked ] && ends=asked.py || ends=ways.py
server=${AYW_SERVER:-$here/../qemu/server.sh}
[ -f "$server" ] || { echo "$server is not there"; exit 2; }
case ${LEAVE_OUT:-} in
  '') change= ;;
  entered) change='.ingress.flows |= map(select(.name != "VIRTAX_ENTERED"))' ;;
  outside) change='.connections = null' ;;
  *) echo 'LEAVE_OUT is entered or outside'; exit 2 ;;
esac
mkdir -p "$out"
out=$(cd "$out" && pwd)
on() { bash "$server" ssh "$n" "$@"; }

address=$(bash "$server" show "$n" | sed -n 's/^address=//p')
outside=$(ip -j route get "$address" | jq -r '.[0].prefsrc')
[ "$(on 'cat /sys/kernel/kexec_crash_loaded' < /dev/null)" = 1 ] || { echo "server $n has no second Linux: make it ready with next.sh"; exit 2; }

on 'cat > /root/ways.py' < "$here/$ends"
late=/etc/systemd/system/virtax-single-node.service.d/late.conf
if [ "$kind" = asked ]; then
  on "mkdir -p ${late%/*}; cat > $late; systemctl daemon-reload; sync" << 'END'
[Service]
ExecStartPre=/bin/sh -c '[ ! -e /proc/vmcore ] || sleep 10'
END
  echo 'PLANTED: virtax starts 10 s later in the second Linux' | tee "$out/planted.txt"
fi
machine=$(on "set -e
  net=\$(vx network create --json | jq -r .id)
  disk=\$(vx disk copy \$(cat /root/python.disk) --json | jq -r .id)
  vx disk wait \$disk > /dev/null 2>&1
  vx machine create \$disk --cpus 2 --memory 512M --net eth0=\$net --wait --json -- \
    python -I -c \"\$(cat /root/ways.py)\" machine $outside 2> /dev/null | jq -r .id")
[ -n "$machine" ] || { echo "INCOMPLETE server $n makes no machine"; exit 2; }
read -r tcp udp <<< "$(on "for what in tcp:8082 udp:8081; do
  vx port allocate ports \${what%:*} --to $machine:eth0:\${what#*:} --json | jq -r .port; done" | xargs)"
echo "server $address, machine $machine, public ports $tcp/tcp and $udp/udp"
[ -z "$change" ] || echo "PLANTED: the second Linux is not told of this table: $LEAVE_OUT" | tee "$out/planted.txt"

caller='' load=()
# The machine and its disk go away again, so that the next round on this server has the room.
tidy() {
  [ ! -e "$out/order.processors" ] || mv "$out/order.processors" "$out/processors.txt"
  [ -z "$caller" ] || kill "$caller" 2> /dev/null || true # ignored: it may have ended by itself
  [ ${#load[@]} = 0 ] || kill "${load[@]}" 2> /dev/null || true # ignored: their time may be over
  rm -f "$out/order"
  on "rm -f $late; systemctl daemon-reload; disk=\$(vx machine get $machine --json | jq -r '.shape.devices[].disk // empty')
    vx machine stop $machine --wait; vx machine remove $machine; vx disk remove \$disk" > /dev/null 2>&1 < /dev/null || true # ignored: the round counts
}
trap tidy EXIT

mkfifo "$out/order"
exec 9<> "$out/order" # held open: the caller reads from it until it hears `end`
: > "$out/told.json"
python3 -I "$here/$ends" caller "$address" "$tcp" "$udp" < "$out/order" > "$out/told.json" 2> "$out/caller-errors.txt" &
caller=$!
until grep -q '^ready$' "$out/told.json"; do
  kill -0 "$caller" 2> /dev/null || { cat "$out/caller-errors.txt"; exit 1; } # it gives up after two minutes
  sleep 0.2
done
# The list of virtax' network has to know this machine: raise-net writes it when something has changed.
# shellcheck disable=SC2016 # for the server's own shell
on 'for i in $(seq 40); do /usr/lib/raise/raise-net status /keep/raise/net.json && exit; sleep 0.25; done; exit 1' > "$out/status.txt" < /dev/null
for _ in $(seq "${LOAD:-0}"); do
  timeout 600 python3 -I -c 'import itertools; sum(itertools.repeat(1))' &
  load+=($!)
done
echo "$(uptime), and ${LOAD:-0} programs that count begin now, on processors $(sed -n 's/^Cpus_allowed_list:\t//p' /proc/self/status)" > "$out/load.txt"

commit=$(git -C "$rounds" rev-parse HEAD)
seed=${SEED:-$((RANDOM * 32768 + RANDOM + 1))}
judged=0
if [ "$kind" != asked ]; then
  (cd "$out" && WAYS_ORDER=$out/order WAYS_CHANGE=$change WAYS_DRIVER=$server AYW_SERVER=$here/port.sh AYW_COMMIT=$commit \
    python3 "$rounds/run.py" --rig qemu --suite A --takeover --server "$n" --run round --rounds 1 --seed "$seed") || judged=$?
else
  echo crash > "$out/order"
  bash "$server" crash "$n" > "$out/crash.txt" 2>&1
  bash "$server" wait "$n" >> "$out/crash.txt" 2>&1
  # shellcheck disable=SC2016 # for the server's own shell
  on 'udevadm trigger --action=add /sys/class/net/vx-ing && udevadm settle
    for device in /sys/class/net/*; do
      echo "${device##*/} addr_assign_type=$(cat "$device/addr_assign_type") $(udevadm info --query=property "$device" | grep "^USEC_INIT\|^ID_NET_LINK_FILE=" | paste -sd" ")"
    done' > "$out/devices.txt" < /dev/null
  echo again > "$out/order"
fi
wait "$caller" || { cat "$out/caller-errors.txt"; exit 1; }
caller=''

for file in steps net; do on "cat /run/raise/$file.txt" > "$out/$file.txt" < /dev/null; done
[ "$kind" = asked ] || on "vx machine logs $machine" > "$out/machine.txt" 2>&1 < /dev/null # virtax may still be held up
echo "raise-net: $(python3 -I "$here/objects.py" answer "$out/net.txt" || true)" # ignored: it says what is wrong, and the round counts
[ "$kind" = asked ] && ways=asked || ways='in out'
for way in $ways; do
  python3 -I "$here/$ends" judge "$way" "$out/told.json" "$out/machine.txt" > "$out/verdict-$way.txt" || true # ignored: the last line of it is read below
done
cat "$out/verdict-$kind.txt"
verdict=$(sed -n '$s/ .*//p' "$out/verdict-$kind.txt")
if [ "$kind" != asked ]; then
  [ "$kind" = in ] && other=out || other=in
  other=$(tail -n 1 "$out/verdict-$other.txt")
  echo "the connections of the other way: $other"
  [ "${other%% *}" != FAIL ] || verdict=FAIL
fi
[ "$verdict" != INCOMPLETE ] || exit 2
[ "$verdict $judged" = 'PASS 0' ]
