#!/usr/bin/env bash
# One instant of a strict machine again and again (Gate.Still, Gate.GoOn), on a running machine that answers.
#
#   still.sh run <n> <folder> <out>    server n of tests/qemu/server.sh with the monitor from <folder> (hold.sh build).
#                                      An asker is the stand-in for the saver: it takes the instant, asks the module's
#                                      list of written pages, lets the machine go on and opens the gate up to the
#                                      frames that the state holds. NOTHING IS COPIED ANYWHERE: no save exists yet.
#                                      Raw lines into the new folder <out>.
#                                      Ends with 1 when a step says NOT, and with 75 when the round was not
#                                      played: no first answer of the machine within a minute.
#   NO_STAND_IN=1 still.sh run <n> <folder> <out>
#                                      the control of the round itself: no stand-in is started. It has to end with
#                                      75 after about a minute, and with no step.
#
# The server runs inside a virtual computer on a shared lab: the times are for comparing rounds with each other.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
# shellcheck source=tests/strict/which_monitor.sh
. "$here/which_monitor.sh"
target=${CARGO_TARGET_DIR:-$here/../../virtax/target}

run() {
  local n=$1 build=$2 out=$3 address machine tcp udp over sums code=0
  mkdir "$out"
  which_monitor "$build/virtax-vmm" "$out"
  over=$out/over
  mkdir -p "$over/etc/systemd/system/virtax-worker.service.d"
  printf '[Service]\nEnvironment=VIRTAX_STRICT_OWNER=1\n' > "$over/etc/systemd/system/virtax-worker.service.d/10-strict.conf"
  server down "$n"
  server up "$n" --fresh --virtax "$build" --files "$over"
  address=$(server show "$n" | sed -n 's/^address=//p')
  server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "$target/release/save-cost"
  server ssh "$n" 'cat > /root/still.sh && chmod 700 /root/still.sh' <<'ON'
#!/bin/bash
# The stand-ins for a saver on this server. One of them at a time has the gate.
set -eu
cd /root
found() {
  monitor=$(./save-cost busy /run/virtax/vmm/*.sock | cut -d" " -f1)
  read -r region size <<< "$(./save-cost regions | awk '$3 == "mapped=true" { print $1, $2 }' | sed -n 1p)"
}
quiet() { # ends the stand-in that runs, by its own number; it can have left the machine standing still
  if [ -s stand-in.pid ]; then
    kill "$(cat stand-in.pid)" 2> /dev/null || true # ignored: the stand-in may have ended by itself
    : > stand-in.pid
    sleep 0.2
    found
    ./save-cost go-on "$monitor" 1 >> left-standing.txt
  fi
}
case $1 in
  pump-all) # while the machine starts, the monitor that gets it is not known yet
    for s in /run/virtax/vmm/*.sock; do nohup ./save-cost pump "$s" 1 1000 < /dev/null > /dev/null 2>&1 & echo $! >> pumps.pid; done ;;
  idle)
    while read -r pid; do kill "$pid" 2> /dev/null || true; done < pumps.pid # ignored: a stand-in may have ended by itself
    found
    ./save-cost still "$monitor" 1 "$region" "$size" 200 5000 > still-idle.jsonl ;;
  load)
    found
    nohup ./save-cost still "$monitor" 1 "$region" "$size" 20000 2000 < /dev/null > still-load.jsonl 2> still-load.err &
    echo $! > stand-in.pid ;;
  stop) quiet ;;
  pump)
    quiet
    found
    nohup ./save-cost pump "$monitor" 1 1000 < /dev/null > /dev/null 2>&1 &
    echo $! > stand-in.pid ;;
  stands)
    quiet
    found
    ./save-cost stands "$monitor" "$region" "$size" "$2" 300 ;;
  look)
    found
    ./save-cost look "$monitor" ;;
  leave | resume | phase | go-on)
    [ "$1" != leave ] || quiet
    found
    case $1 in
      leave | go-on) ./save-cost "$1" "$monitor" 1 ;;
      *) ./save-cost "$1" "$monitor" ;;
    esac ;;
esac
ON
  server ssh "$n" 'systemctl show virtax-worker -p Environment' > "$out/worker-environment.txt"
  # shellcheck disable=SC2016 # the server puts these in
  read -r machine tcp udp <<< "$(server ssh "$n" 'set -e
    program=$(cat)
    net=$(vx network create --name still --json | jq -r .id)
    machine=$(vx machine create "$(cat /root/python.disk)" --name still --cpus 1 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    tcp=$(vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r .port)
    udp=$(vx port allocate ports udp --to "$machine:eth0:8081" --json | jq -r .port)
    echo "$machine $tcp $udp"' < "$here/hold_guest.py")"
  [ -n "$udp" ] || { echo 'the machine or its ports are not there' >&2; exit 2; }
  # The stand-ins start when the machine is there. The worker makes monitors as it needs them, and one that was
  # made after the stand-ins has none: its machine then answers nothing, for a reason that is not the monitor's.
  [ -n "${NO_STAND_IN:-}" ] || server ssh "$n" '/root/still.sh pump-all; sleep 0.3'
  python3 -I "$here/still.py" "$address" "$tcp" "$udp" "$out" -- bash "$here/../qemu/server.sh" ssh "$n" | tee "$out/steps.txt" || code=$?
  server ssh "$n" 'cat /root/still-load.err 2> /dev/null' > "$out/still-load.err" || true # ignored: a round without errors has no such file
  server ssh "$n" 'cat /root/left-standing.txt 2> /dev/null' > "$out/left-standing.txt" || true # ignored: a round in which nothing was left standing has no such file
  server ssh "$n" "vx machine get $machine --json | jq -c '{phase, cpus, memory}'" > "$out/machine-after.json" || true # ignored: a look for the record, not a step
  server ssh "$n" 'uname -r; vx version | head -1; cut -d" " -f1-3 /proc/loadavg' > "$out/server.txt" || true # ignored: a look for the record, not a step
  { date -u +%FT%TZ; echo "load of the computer under the server: $(cut -d' ' -f1-3 /proc/loadavg)"; } >> "$out/server.txt"
  server down "$n"
  server faults "$n" > "$out/faults.txt" || [ $? = 3 ]
  python3 -I "$here/still.py" facts "$out" "${COMMIT:-$(git -C "$here" rev-parse HEAD)}" "bash tests/strict/still.sh run $n <folder of the monitor> <out>"
  sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
  printf '%s\n' "$sums" > "$out/SHA256SUMS"
  return "$code"
}

case ${1:-}:$# in
  run:4) shift; run "$@" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/still.sh" >&2; exit 2 ;;
esac
