#!/usr/bin/env bash
# The server's Linux tells a machine of a packet in five steps, and it may crash between any two of them. The packet is in the
# machine's memory then, which is kept, but the word that it is there may be lost. Does the machine still find it by itself?
#
#   signal.sh ready <n> <build> <folder>   server n of tests/qemu/server.sh, new, with this build (next.sh ready), and one
#                                          machine that answers over UDP. Raw output into the new folder
#   signal.sh play <n> <folder> <place>    one crash with the server's network thread at that place (signal/places). The
#                                          server and its machine have to be new: after it, it is made ready again
#
# The machine's program answers nothing by itself and its card is quiet. It gets one question, whose packet the thread
# brings, and the server panics while the thread stands at the place. No second packet is sent for 30 seconds after the
# comeback: any packet would make the machine look at its card, and hide the loss. Only then it is asked again, and says when
# each question came in. signal/judge.py says what that means. A monitor that does not raise each card's interrupts once at
# the comeback (Transport::announce) has to fail at the first four places: that is the control.
#
# Exit code: 0 the machine saw it by itself, 1 it did not, 2 this was no round.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/signal.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
on() { server ssh "$n" "$@"; }
own=17070 crashes=3 # the caller's port, and the processor that panics
ask() { python3 -I "$here/signal/ask.py" "$address" "$port" "$own" "$out/asked.jsonl" "$@"; }

ready() {
  local path
  n=$1
  mkdir "$3"
  out=$(cd "$3" && pwd)
  path=/lib/modules/$(uname -r)/build
  cp -R "$here/cpu/stand" "$out/stand"
  # shellcheck disable=SC2046 # the words are a list
  make -C "$path" "M=$out/stand" $(sh "$here/../../virtax/worker/kernel/compiler" "$path") modules > "$out/stand.txt" 2>&1 ||
    { tail -5 "$out/stand.txt" >&2; exit 2; }
  bash "$here/next.sh" ready "$n" "$2" > "$out/ready.txt" 2>&1 || { tail -5 "$out/ready.txt" >&2; exit 2; }
  on 'cat > /root/stand.ko' < "$out/stand/stand.ko"
  # shellcheck disable=SC2016 # the server puts these in
  on 'set -e -o pipefail; program=$(cat); net=$(vx network create --name signal --json | jq -r .id)
    machine=$(vx machine create "$(cat /root/python.disk)" --name signal --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    vx port allocate ports udp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address) \(.port)\""' \
    < "$here/signal/guest.py" > "$out/machine.txt"
  say "server $n has the machine $(cut -d' ' -f1 "$out/machine.txt")"
}

play() {
  local function boot from place=$3
  n=$1
  out=$(cd "$2" && pwd)
  function=$(sed -n "s/^$place  *\([a-z_]*\) .*/\1/p" "$here/signal/places")
  [ -n "$function" ] || { echo "signal/places has no $place" >&2; exit 2; }
  read -r _ address port < "$out/machine.txt"
  ask 1 60 1 || { echo 'the machine never answered' >&2; exit 2; }
  # The thread may be on any processor but the one that panics.
  # shellcheck disable=SC2016 # the server puts these in
  on 'for task in /proc/[0-9]*/task/*; do case $(cat "$task/comm" 2> /dev/null) in vhost-*) taskset -pc 0-2 "${task##*/}" ;; esac; done' \
    > "$out/threads.txt" < /dev/null
  # The server looks for its neighbour again some seconds after the last packet. That has to be over.
  sleep 20
  boot=$(on cat /proc/sys/kernel/random/boot_id < /dev/null)
  from=$(server console "$n" --size)
  echo 1000 > "$out/question.txt"
  echo "place $place" >> "$out/where.txt"
  on "insmod /root/stand.ko place=$place function=$function who=vhost- on=$crashes" < /dev/null > "$out/insmod.txt" 2>&1 ||
    { cat "$out/insmod.txt" >&2; exit 2; }
  sleep 1
  on true < /dev/null || { echo 'something else was at the place before the question' >&2; exit 2; }
  ask 1000 1000 3 || true # ignored: only a machine that is back within 3 seconds answers it, and signal/judge.py knows that
  say 'the question is out; now the second Linux'
  for _ in $(seq 240); do
    [ "$(timeout 5 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" cat /proc/sys/kernel/random/boot_id < /dev/null 2> /dev/null || echo "$boot")" = "$boot" ] || break
    sleep 1
  done
  sleep 30
  ask 1001 1120 1 || say 'no answer after the crash'
  server console "$n" --from "$from" | tr -d '\r' > "$out/console.txt"
  on 'cat /run/raise/steps.txt' > "$out/steps.txt" < /dev/null || true # ignored: a server that did not come back has none
  python3 -I "$here/signal/judge.py" "$out" || exit
}

case ${1:-}:$# in
  ready:4) shift; ready "$@" ;;
  play:4) shift; play "$@" ;;
  *) usage ;;
esac
