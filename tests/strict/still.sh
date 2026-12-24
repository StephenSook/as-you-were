#!/usr/bin/env bash
# One instant of a strict machine again and again (Gate.Still, Gate.GoOn), on a running machine that answers.
#
#   still.sh run <n> <folder> <out> [--paused-first]
#                                      server n of tests/qemu/server.sh with the monitor from <folder> (hold.sh build).
#                                      With --paused-first the last step refuses the gate of a machine that an order
#                                      has paused, whose queues' threads still run then.
#                                      An asker is the stand-in for the saver: it takes the instant, asks the module's
#                                      list of written pages, lets the machine go on and opens the gate up to the
#                                      frames that the state holds. NOTHING IS COPIED ANYWHERE: no save exists yet.
#                                      Raw lines into the new folder <out>.
#                                      It ends with 0 when every step is ok, 1 when a step says NOT, and 3 when
#                                      something could not be asked at all: such a round is INCOMPLETE.
#
# The server runs inside a virtual computer on a shared lab: the times are for comparing rounds with each other.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
target=${CARGO_TARGET_DIR:-$here/../../virtax/target}

run() {
  local n=$1 build=$2 out=$3 mode=${4:-} address machine tcp udp over sums code=0
  mkdir "$out"
  over=$out/over
  mkdir -p "$over/etc/systemd/system/virtax-worker.service.d"
  printf '[Service]\nEnvironment=VIRTAX_STRICT_OWNER=1:new\nEnvironment=VIRTAX_STRICT_OWNERS=/var/lib/virtax-strict-owners\n' > "$over/etc/systemd/system/virtax-worker.service.d/10-strict.conf"
  server down "$n"
  server up "$n" --fresh --virtax "$build" --files "$over"
  address=$(server show "$n" | sed -n 's/^address=//p')
  server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "$target/release/save-cost"
  server ssh "$n" 'cat > /root/stand_ins.sh && chmod 700 /root/stand_ins.sh' < "$here/stand_ins.sh"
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
    /root/stand_ins.sh start 1000 ;;
  stand-ins) # how many of them live, how many were started, how many monitors there are, what the ended ones said
    /root/stand_ins.sh count ;;
  pause) # an order pauses the machine: its processors stand, the threads of its devices run
    found
    ./save-cost pause "$monitor" ;;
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
  higher) # a word under a higher owner number than the gate's: a newer owner has the machine
    found
    ./save-cost word "$monitor" 2 ;;
  gate)
    found
    ./save-cost gate "$monitor" ;;
  asis-begin) # the first copy of the machine's memory as it is now is taken; the second one comes 3 s after it
    found
    nohup ./save-cost stands "$monitor" "$region" "$size" asis 3000 say < /dev/null > asis.out 2> asis.err &
    for _ in $(seq 1 300); do if grep -q '^copied$' asis.out; then break; fi; sleep 0.1; done
    grep -q '^copied$' asis.out || { echo 'the first copy of the memory was not taken within 30 s' >&2; exit 1; } ;;
  asis-end) # is anything of the machine's memory changed since that first copy?
    for _ in $(seq 1 300); do if grep -q pages_changed asis.out; then break; fi; sleep 0.1; done
    cat asis.err >&2
    tail -n 1 asis.out ;;
  leave | resume | phase | go-on)
    [ "$1" != leave ] || quiet
    found
    case $1 in
      leave | go-on) ./save-cost "$1" "$monitor" 1 ;;
      *) ./save-cost "$1" "$monitor" ;;
    esac ;;
esac
ON
  server ssh "$n" '/root/still.sh pump-all; sleep 0.3; systemctl show virtax-worker -p Environment' > "$out/worker-environment.txt"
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
  # shellcheck disable=SC2086 # no fifth word is no word
  python3 -I "$here/still.py" "$address" "$tcp" "$udp" "$out" ${mode#--} -- bash "$here/../qemu/server.sh" ssh "$n" | tee "$out/steps.txt" || code=$?
  server ssh "$n" '/root/stand_ins.sh count' > "$out/stand-ins.txt" || true # ignored: a look for the record, not a step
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
  run:4 | run:5) shift; run "$@" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/still.sh" >&2; exit 2 ;;
esac
