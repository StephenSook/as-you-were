#!/usr/bin/env bash
# Does `raise status` say that the machines here may take more of the kept region than there is? virtax promises a region once,
# unless its configuration says more, and here that says twice. A machine then has to be no larger than what is free at that moment,
# so two of 768 MiB get their promise on a region of 1 GiB. Both write as much as they can. When the region is full they stand still,
# as `raise status` had said, and when one is stopped the other has to go on where it was.
# Usage: short.sh <number of the virtual server> [crash]
# With `crash` the server's Linux dies while they stand still: both have to come back, and the other has to go on then.
# The server is one of server.sh with a region of 1 GiB and no machine, on which a second Linux waits: place/restarts.sh <n> 1
# makes one.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# -le 2 && ${1:-} =~ ^[1-9]$ && ${2:-crash} = crash ]] || { sed -n '6s/^# *//p' "$0" >&2; exit 2; }
n=$1 crash=${2:-} bad=0
# A quarter of an hour is longer than all that is asked here takes. Without it one call that never comes back holds the test.
on() { timeout 900 bash "${SERVER:-$here/server.sh}" ssh "$n" "$@" < /dev/null; }
check() { # check <what> <wanted> <got>
  if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1: wanted $2, got $3"; bad=$((bad + 1)); fi
}
# ignored: it ends with 1 when the server is not protected, and its first line says that too.
first() { on 'raise status || true' | sed -n '1s/.*Linux: //p'; }
field() { on "raise status --json | jq -c '$1'"; }
make() { # make: a machine of 768 MiB with a disk of its own, and its name
  on "disk=\$(vx disk copy \$(cat /root/python.disk) --json | jq -r .id)
    vx disk wait \$disk > /dev/null
    vx machine create \$disk --cpus 1 --memory 768M --net eth0=$net --wait --json -- sleep infinity | jq -r .id"
}
running() { on "vx machine list --json | jq '[.machines[] | select(.phase == \"running\")] | length'"; }
small=', but the kept region is too small for all machines'

on 'raise loaded' > /dev/null || { echo "no second Linux waits on server $n"; exit 2; }
# jq writes a number as virtax wrote it, so 1.0, and a sum in its own way, so 1: only the sum can be compared with 1 and 2.
times=$(on "vx node get worker-0 --json | jq -c '.overcommit + 0'")
if [ "$times" != 2 ]; then
  check 'virtax promises the region once' 1 "$times"
  on "sed -i '/^\[own\]\$/a overcommit = 2.0' /etc/virtax/worker.toml && systemctl restart virtax-worker"
  for _ in $(seq 60); do
    times=$(on "vx node get worker-0 --json | jq -c '.overcommit + 0'")
    [ "$times" != 2 ] || break
    sleep 1
  done
fi
check 'and twice when that is written' 2 "$times"
net=$(on 'vx network create --json | jq -r .id')
check 'without a machine there is room' 'yes 0 null' "$(first) $(field .region.may_take) $(field .short)"
one=$(make)
check 'one machine fits' 'yes null' "$(first) $(field .short)"
two=$(make)
check 'two are more than there is, and the first line says so' "yes$small" "$(first)"
said=$(on 'raise status' | grep '^TOO SMALL: ' || true) # ignored: the next line names what is missing
echo "      $said"
check 'the second line has both numbers' 1 "$(grep -cE 'may still take [0-9]+ MiB of the kept region, and [0-9]+ MiB are left' <<< "$said" || true)" # ignored: 0 is an answer
check 'and they are those that the module gives' true "$(field '.region.may_take > .region.left and .region.left > 0')"
check 'the second Linux waits all the same' 0 "$(on 'raise loaded > /dev/null; echo $?')"
check 'and no strict machine is kept from starting by it' '[]' "$(on 'jq -c .lacks /run/raise/server.json')"

# Both at the same time: what a machine does not use any more goes back to the region. No answer in 20 s is one too.
echo '      both write 640 MiB now and keep them'
start=$(on "vx machine exec $one -- cat /proc/sys/kernel/random/boot_id")
on "for machine in $one $two; do
    systemd-run --quiet --collect timeout 600 vx machine exec \$machine -- python3 -I -c 'import time; x = bytearray(b\"x\") * (640 << 20); time.sleep(600)'
  done"
for _ in $(seq 60); do
  left=$(field .region.left)
  [ "$left" != 0 ] || break
  sleep 1
done
check 'the region is full' 0 "$left"
sleep 5
still=0
for machine in "$one" "$two"; do
  on "timeout 20 vx machine exec $machine -- true" > /dev/null 2>&1 || still=$((still + 1))
done
check 'a machine stands still, and both are shown as running' 'yes 2' "$([ "$still" -gt 0 ] && echo yes || echo no) $(running)"
echo "      $still of 2 did not answer"
check 'the second Linux still waits' 0 "$(on 'raise loaded > /dev/null; echo $?')"
if [ -n "$crash" ]; then
  was=$(on 'cat /proc/sys/kernel/random/boot_id')
  echo 'PLANTED: a panic'
  timeout 5 bash "${SERVER:-$here/server.sh}" ssh "$n" 'echo c > /proc/sysrq-trigger' < /dev/null > /dev/null 2>&1 ||
    true # ignored: the connection dies with the server
  for _ in $(seq 120); do
    now=$(on 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null) || now=''
    [ -z "$now" ] || [ "$now" = "$was" ] || break
    sleep 1
  done
  check 'it went on in a second Linux with both machines' "$was 2 {}" \
    "$(on 'jq -r "\"\(.boot) \(.machines | length) \(.refused)\"" /keep/raise/went.json')"
  for _ in $(seq 60); do
    [ "$(running || true)" != 2 ] || break # ignored: virtax's worker needs a moment, and the last answer counts.
    sleep 1
  done
fi
on "vx machine stop $two --force --wait" > /dev/null
check 'when the other is stopped it goes on, in the same start' "$start" "$(on "timeout 60 vx machine exec $one -- cat /proc/sys/kernel/random/boot_id")"
on "vx machine stop $one --force --wait; for machine in $one $two; do vx machine remove \$machine --disks boot; done" > /dev/null
for _ in $(seq 30); do
  said=$(field .short)
  [ "$said" != null ] || break
  sleep 1
done
check 'and without them there is room again' null "$said"
[ "$bad" = 0 ] || { echo "short: $bad wrong"; exit 1; }
echo 'short: all as it has to be'
