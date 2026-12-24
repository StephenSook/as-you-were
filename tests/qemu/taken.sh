#!/usr/bin/env bash
# A card is taken away from the running Linux and stays in the server. raise makes its second Linux anew without it. Does a
# machine still go on after a crash, and when it does not, did raise status say so before?
#
#   taken.sh <n> usb|net leave|remove|writes <result folder>
#
# usb: a driver of the second Linux's own kernel resets the card. net: none does, so the bus is taken from it.
# leave: the control, the card stays. remove: Linux takes it away, and its driver takes the bus from it. writes: it has the bus
# again after that, as a card has it that was lost while it worked.
# n is a server of server.sh on which a second Linux waits, started with both cards:
#   server.sh up <n> --fresh ... --qemu '-device qemu-xhci -device usb-tablet -device e1000e', then place/restarts.sh <n> 1
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# = 4 && "$1 $2 $3" =~ ^[1-9]\ (usb|net)\ (leave|remove|writes)$ ]] || { sed -n '5s/^# *//p' "$0" >&2; exit 2; }
n=$1 kind=$2 how=$3 out=$4 bad=0
mkdir -p "$out"
on() { timeout 300 bash "${SERVER:-$here/server.sh}" ssh "$n" "$1" < /dev/null; }
check() { # check <what> <wanted> <got>: two empty answers are no agreement
  if [ -n "$2" ] && [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1: wanted $2, got $3"; bad=1; fi
}
boot() { on 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null; }
other() { # other <boot id>: waits until another Linux answers
  local now
  for _ in $(seq 240); do
    now=$(boot)
    [ -z "$now" ] || [ "$now" = "$1" ] || return 0
    sleep 1
  done
  echo 'the server does not answer any more'
  exit 1
}
waits() { # until a second Linux waits
  for _ in $(seq 180); do ! on 'raise loaded > /dev/null' || return 0; sleep 1; done
  echo "no second Linux waits on server $n"
  exit 2
}
inside() { on "vx machine exec $1 -- cat /proc/sys/kernel/random/boot_id" 2> /dev/null; }
bus() { on "setpci -A intel-conf1 -s ${card#0000:} COMMAND"; } # past Linux, which does not know the card any more

if on 'grep -q raise.boot= /proc/cmdline'; then
  was=$(boot)
  on 'systemctl reboot' > /dev/null 2>&1
  other "$was"
fi
waits
case $kind in usb) device=0x000d ;; net) device=0x10d3 ;; esac
card=$(on "grep -l $device /sys/bus/pci/devices/*/device | cut -d/ -f6")
[ -n "$card" ] || { echo "server $n has no such card"; exit 2; }
# shellcheck disable=SC2016 # for the server's own shell
machine=$(on 'set -e; [ -s net ] || vx network create --json | jq -r .id > net
  disk=$(vx disk copy $(cat /root/python.disk) --json | jq -r .id)
  vx disk wait $disk > /dev/null 2>&1
  timeout 180 vx machine create $disk --cpus 1 --memory 256M --net eth0=$(cat net) --json --wait -- sleep infinity | jq -r .id')
began=$(inside "$machine")
[ -n "$began" ] || { echo "server $n makes no machine"; exit 2; }
{
  on 'vx version | head -1'
  echo "$kind $how: card $card, $(on "basename \$(readlink /sys/bus/pci/devices/$card/driver)"), command $(bus)"
  if [ "$how" != leave ]; then
    on "echo 1 > /sys/bus/pci/devices/$card/remove; raise loaded"
    # The timer does it within a minute. This is the same unit, only sooner.
    for _ in $(seq 40); do on 'systemctl start raise-watch.service; raise loaded > /dev/null' && break; sleep 3; done
    echo "taken away: command $(bus)"
  fi
  if [ "$how" = writes ]; then
    on "setpci -A intel-conf1 -s ${card#0000:} COMMAND=0006"
    echo "it has the bus again: command $(bus)"
  fi
  on 'jq -c "{cards, gone}" /run/raise/load.json; raise status; echo "raise status ended with $?"'
} > "$out/before.txt" 2>&1
check 'raise status says yes' "protected against a crash of this server's Linux: yes" "$(grep '^protected against a crash' "$out/before.txt")"
wakes=$(on 'cat /keep/raise/wakes.jsonl 2> /dev/null | wc -l')
from=$(bash "${SERVER:-$here/server.sh}" console "$n" --size)
was=$(boot)
echo "crash at $(date -u +%FT%TZ)" >> "$out/before.txt"
timeout 10 bash "${SERVER:-$here/server.sh}" ssh "$n" "taskset -c 1 sh -c 'echo c > /proc/sysrq-trigger'" < /dev/null > /dev/null 2>&1
other "$was"
sleep 20
bash "${SERVER:-$here/server.sh}" console "$n" --from "$from" > "$out/console.txt"
now=$(inside "$machine")
went=$(on "tail -n +$((wakes + 1)) /keep/raise/wakes.jsonl | jq -r .went_on")
{
  on "tail -n +$((wakes + 1)) /keep/raise/wakes.jsonl; raise status"
  echo "machine $machine: $began before the crash, ${now:-no answer} after it"
} > "$out/after.txt" 2>&1
# Or the server has more of them at each further round, until raise says that there are too many for its memory.
on "vx machine stop $machine --force --wait && vx machine remove $machine --disks all" > /dev/null 2>&1 || echo "left: machine $machine"
if [ "$kind $how" = 'net writes' ]; then
  check 'raise status named the card' 1 "$(grep -c "^note: this card was taken away from this Linux: $card " "$out/before.txt")"
  check 'no machine went on' false "$went"
  check 'and the reason is the card' 1 "$(grep -c "NOT GOING ON: card $card .* is not on the list of the loader" "$out/console.txt")"
else
  check 'the machine went on' "true $began" "$went $now"
fi
exit "$bad"
