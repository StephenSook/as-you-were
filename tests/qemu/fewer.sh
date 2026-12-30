#!/usr/bin/env bash
# After a panic on another processor than the one that the server started with, the second Linux runs without that one until the
# next ordinary start. Which machines does virtax still put on such a server? One that asks for as many processors as the server
# had before is refused, and one that asks for as many as are left runs. The machine that was there keeps all of its own.
# After the restart the larger one is taken again.
# Usage: fewer.sh <number of the virtual server>
# The server is one of server.sh with a region of 1 GiB and no machine, on which a second Linux waits: tests/rounds/next.sh ready
# makes one, with four processors.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# = 1 && $1 =~ ^[1-9]$ ]] || { sed -n '6s/^# *//p' "$0" >&2; exit 2; }
n=$1 bad=0
on() { timeout 300 bash "${SERVER:-$here/server.sh}" ssh "$n" "$@" < /dev/null; }
check() { # check <what> <wanted> <got>
  if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1: wanted $2, got $3"; bad=$((bad + 1)); fi
}
boot() { on 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null; }
counts() { on "vx node get worker-0 --json | jq .cpus"; }
other() { # other <boot id>: waits for another Linux than this one, and until virtax's worker has said how it is
  local now
  for _ in $(seq 180); do
    now=$(boot) || now=''
    [ -z "$now" ] || [ "$now" = "$1" ] || break
    sleep 1
  done
  # shellcheck disable=SC2016 # the server puts these in
  on 'for _ in $(seq 60); do
      ! vx machine list > /dev/null 2>&1 || ! systemctl is-active --quiet virtax-worker || break
      sleep 1
    done'
  sleep 25 # the worker says every ten seconds what it has
}
make() { # make <processors>: "running", or what vx said when it made no machine
  on "disk=\$(vx disk copy \$(cat /root/python.disk) --json | jq -r .id)
    vx disk wait \$disk > /dev/null
    if timeout 60 vx machine create \$disk --cpus $1 --memory 256M --net eth0=$net --wait --json -- sleep infinity \
      > made 2> said; then
      jq -r '\"\(.phase) \(.id)\"' made; else tr '\n' ' ' < said; fi"
}
phase() { on "vx machine get $1 --json | jq -r '\"\(.phase) \(.shape.cpus)\"'"; }

on 'raise loaded' > /dev/null || { echo "no second Linux waits on server $n"; exit 2; }
all=$(on nproc)
[ "$all" -gt 1 ] || { echo "server $n has one processor"; exit 2; }
net=$(on 'vx network create --json | jq -r .id')
check 'virtax counts all processors' "$all" "$(counts)"
read -r said old <<< "$(make "$all")"
check 'a machine with as many as the server has is taken' running "$said"

was=$(boot)
echo "PLANTED: a panic on processor $((all - 1))"
timeout 5 bash "${SERVER:-$here/server.sh}" ssh "$n" "taskset -c $((all - 1)) sh -c 'echo c > /proc/sysrq-trigger'" \
  < /dev/null > /dev/null 2>&1 || true # ignored: the connection dies with the server
other "$was"
check 'it went on in a second Linux with the machine' "$was 1 {}" \
  "$(on 'jq -r "\"\(.boot) \(.machines | length) \(.refused)\"" /keep/raise/went.json')"
check 'that machine has all its processors' "running $all" "$(phase "$old")"
check 'the second Linux runs on one processor less' $((all - 1)) "$(on nproc)"
check 'and virtax counts as many' $((all - 1)) "$(counts)"
said=$(make "$all")
echo "      $said"
# ignored: 0 is an answer
none=$(grep -c 'no worker has room for the machine' <<< "$said" || true)
check 'a new one with as many as there were is refused, for want of room' 1 "$none"
read -r said new <<< "$(make $((all - 1)))"
check 'and one with as many as are left runs' running "$said"

on "for machine in $old $new; do vx machine stop \$machine --force --wait > /dev/null; done"
was=$(boot)
on 'systemctl reboot' || true # ignored: the connection ends with the server
other "$was"
check 'after the restart virtax counts all of them' "$all" "$(counts)"
read -r said _ <<< "$(make "$all")"
check 'and takes the larger machine again' running "$said"
[ "$bad" = 0 ] || { echo "fewer: $bad wrong"; exit 1; }
echo 'fewer: all as it has to be'
