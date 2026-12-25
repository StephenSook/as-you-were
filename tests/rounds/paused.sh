#!/usr/bin/env bash
# Does a pause alone make a machine miss traps of its breakpoint, as some did soon after the crash of their server? One test
# server with virtax as published, and nothing of ours. As in our own rig after a crash it runs on one processor, and the two
# of the machine share it. virtax takes no machine with more processors than its server has, so the server has two until the
# machine runs, and then one is switched off. The machine's monitor is stopped 120 times for 1.3 s and goes on for 1.7 s each
# time. No crash is ordered. Without both of the machine's processors on the one that is left, at the beginning and at the
# end, there is no answer. What the answers mean was written down before the first run: results/traps-below/README.md.
#
#   paused.sh <n> <folder>   server n of tests/qemu/server.sh, made anew, and the raw output into the new folder. On the real
#                            server, as root, with 7 GiB of memory free. It takes about 8 minutes. With PLANTED=<n> the
#                            machine leaves out a write after each n-th pause, and the answer is whether these were seen.
#                            With MOVED=1 the thread of the server's one processor is moved on every 5 ms for 407 ms after
#                            each pause, as it may be after a crash (below.py moves and enough).
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/paused.sh" >&2; exit 2; }
[ $# = 2 ] && [ ! -e "$2" ] || usage
n=$1
mkdir "$2"
out=$(cd "$2" && pwd)
looks=''
away() {
  [ -z "$looks" ] || kill "$looks" 2> /dev/null || true # ignored: it may have ended by itself
  server down "$n"
}
trap away EXIT

server up "$n" --fresh --virtax release --mem 6144 --cpus 2
# Where the processors of the test server run on the real one. It changes nothing there without MOVED.
: > "$out/log.txt"
python3 "$here/below.py" looked "$(server show "$n" | sed -n 's/^pid=//p')" "$out/looked.txt" "$out/log.txt" ${MOVED:+0} & looks=$!
tar -C "$here" -c traps.py | server ssh "$n" 'mkdir /root/traps && tar -x --no-same-owner -C /root/traps'
server ssh "$n" "bash -s ${PLANTED:-}" > "$out/log.txt" 2>&1 << 'THERE'
set -euo pipefail
cd /root/traps
net=$(vx network create --name paused --json | jq -r .id)
disk=$(vx disk copy "$(cat /root/python.disk)" --json | jq -r .id)
vx disk wait "$disk"
machine=$(vx machine create "$disk" --name paused --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
  -- python -I -c 'import time; time.sleep(1e9)' | jq -r .id)
# Beside it are monitors that wait for a next machine. Only this one has processors.
monitor=$(grep -lx virtax-cpu-0 /proc/[0-9]*/task/[0-9]*/comm 2> /dev/null | cut -d / -f 3) ||
  true # ignored: a thread can end while they are looked at. Whether one monitor was found is asked next.
[ "$(wc -w <<< "$monitor")" = 1 ]
echo 0 > /sys/devices/system/cpu/cpu1/online
[ "$(nproc)" = 1 ]
{
  uname -r
  sed -n 's/^model name.*: //p' /proc/cpuinfo
  echo "processors of this server: $(nproc)"
  sha256sum "$(command -v virtax-worker)" "$(command -v virtax-vmm)"
} > where.txt
# On which processor of this server each one of the machine ran last, and for how many ticks until then.
ran() {
  local task
  for task in /proc/"$monitor"/task/*; do
    case $(cat "$task/comm") in virtax-cpu-*) awk -v "when=$1" '{ print when, substr($2, 2, length($2) - 2), $39, $14 + $15 }' "$task/stat" ;; esac
  done
}
count() { vx machine exec "$machine" -- python -I -c "$(cat traps.py)" count "$@"; }

# How long a turn takes here says how many it takes for 120 times 1.7 s, with a tenth more.
from=$(date +%s%N)
count 300 > pace.txt
turns=$((120 * 1700 * 11 / 10 * 300 * 1000000 / ($(date +%s%N) - from)))
echo "$turns turns"
count "$turns" ${1:+after "$1"} > traps.txt &
counting=$!
sleep 2
ran begin > ran.txt
for _ in $(seq 120); do
  kill -STOP "$monitor"
  sleep 1.3
  kill -CONT "$monitor"
  echo 'goes on'
  sleep 1.7
done
ran end >> ran.txt
wait "$counting"
THERE
kill "$looks"
wait "$looks"
looks=''
server ssh "$n" 'tar -C /root/traps -c where.txt pace.txt traps.txt ran.txt' < /dev/null | tar -x --no-same-owner -C "$out"
python3 -I "$here/traps.py" paused "$out/traps.txt" "$out/ran.txt" | tee "$out/said.txt"
