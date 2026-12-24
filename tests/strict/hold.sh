#!/usr/bin/env bash
# The gate of a strict machine, seen from outside on a running machine: frames wait, and leave in order when it opens.
#
#   hold.sh build <folder>                   builds virtax-vmm as it lies here and the asker; the monitor goes into <folder>
#   hold.sh run <n> <folder> <out>           one round on server n of tests/qemu/server.sh with the monitor from <folder>:
#                                            every machine of that server is strict (docs/HOLD.md), nothing ties the gate
#                                            to a save: an asker opens it. Raw lines into the new folder <out>.
#   hold.sh run <n> <folder> <out> --not-strict
#                                            the control: the same round with a machine that has no gate. It has to end
#                                            with 1 at the step "no echo leaves".
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
target=${CARGO_TARGET_DIR:-$here/../../virtax/target}

build() {
  local into=$1
  mkdir -p "$into"
  (cd "$here/../../virtax" && cargo build --release --locked -p virtax-vmm)
  (cd "$here/save-cost" && cargo build --release --locked)
  cp "$target/release/virtax-vmm" "$into/virtax-vmm"
  ls -la "$into/virtax-vmm" "$target/release/save-cost"
}

run() {
  local n=$1 build=$2 out=$3 mode=${4:-} address machine tcp udp over sums code=0
  mkdir "$out"
  # What is laid over the server's files before it starts: the one line that makes its machines strict.
  over=$out/over
  mkdir -p "$over/etc/systemd/system/virtax-worker.service.d"
  if [ "$mode" != --not-strict ]; then
    printf '[Service]\nEnvironment=VIRTAX_STRICT_OWNER=1:new\nEnvironment=VIRTAX_STRICT_OWNERS=/var/lib/virtax-strict-owners\n' > "$over/etc/systemd/system/virtax-worker.service.d/10-strict.conf"
  fi
  server down "$n"
  server up "$n" --fresh --virtax "$build" --files "$over"
  address=$(server show "$n" | sed -n 's/^address=//p')
  server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "$target/release/save-cost"
  # The stand-in for a saver while the machine starts: each monitor's gate is opened to wherever frames wait.
  # shellcheck disable=SC2016 # the server puts these in
  server ssh "$n" 'started=0
    for s in /run/virtax/vmm/*.sock; do nohup /root/save-cost pump "$s" 1 1000 < /dev/null > /dev/null 2> "/root/pump.$(basename "$s").err" & started=$((started + 1)); done
    echo "$started" > /root/pumps.count; sleep 0.3
    systemctl show virtax-worker -p Environment' > "$out/worker-environment.txt"
  # shellcheck disable=SC2016
  read -r machine tcp udp <<< "$(server ssh "$n" 'set -e
    program=$(cat)
    net=$(vx network create --name hold --json | jq -r .id)
    machine=$(vx machine create "$(cat /root/python.disk)" --name hold --cpus 1 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    tcp=$(vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r .port)
    udp=$(vx port allocate ports udp --to "$machine:eth0:8081" --json | jq -r .port)
    echo "$machine $tcp $udp"' < "$here/hold_guest.py")"
  [ -n "$udp" ] || { echo 'the machine or its ports are not there' >&2; exit 2; }
  python3 -I "$here/hold.py" "$address" "$tcp" "$udp" "$out" -- bash "$here/../qemu/server.sh" ssh "$n" | tee "$out/steps.txt" || code=$?
  if [ "$mode" != --not-strict ] && [ "$code" = 0 ]; then
    # What the monitor writes into the machine's memory has to be in the module's list of written pages, or a save
    # taken after it would be wrong without a sign. It writes the used ring when a queue takes a frame, and it takes
    # each frame the moment the machine hands it over. So one taking is made to happen between two copies of the
    # memory: with the gate closed the machine is asked for more echoes than a queue's buffer holds frames, so that
    # the last ones wait in the ring; then only its processors are paused, the list is emptied, the memory copied,
    # the gate opened, which makes room, and the memory copied again. The used index has to have moved, and its
    # page has to differ and be in the list.
    python3 -I -c 'import socket, sys, time
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
for number in range(20000):
    s.sendto(b"w%05d" % number, (sys.argv[1], int(sys.argv[2])))
    if number % 50 == 49:
        time.sleep(0.01)' "$address" "$udp"
    sleep 2
    # shellcheck disable=SC2016
    server ssh "$n" 'set -e
      monitor=$(/root/save-cost busy /run/virtax/vmm/*.sock | cut -d" " -f1)
      read -r region size <<< "$(/root/save-cost regions | awk "\$3 == \"mapped=true\" { print \$1, \$2 }" | sed -n 1p)"
      /root/save-cost look "$monitor"
      /root/save-cost shown "$monitor" "$region" "$size" 1' | tee "$out/shown.jsonl"
    if tail -n 1 "$out/shown.jsonl" | jq -e '.frames_in_the_ring == 0' > /dev/null; then
      echo 'INCOMPLETE  no frame waited in the ring behind a full buffer: whether the used ring is in the list was not seen'
      code=3
    else
      tail -n 1 "$out/shown.jsonl" | jq -e '.taken_while_paused > 0 and .used_index_moved > 0 and .used_index_pages_changed and .used_index_pages_told and .changed_and_not_told == 0 and .stood_still_to_the_end' \
        > /dev/null || { echo 'NOT  the used ring that the monitor wrote while the processors stood is in the list of written pages'; code=1; }
    fi
  fi
  # What the stand-ins said as they ended, if one did: a stand-in that ends unseen leaves a gate that nothing opens.
  server ssh "$n" 'grep -H . /root/pump.*.err' > "$out/stand-ins.txt" || true # ignored: no stand-in said anything
  server ssh "$n" "vx machine get $machine --json | jq -c '{phase, cpus, memory}'" > "$out/machine-after.json" || true # ignored: a look for the record, not a step
  server ssh "$n" 'uname -r; vx version | head -1; cut -d" " -f1-3 /proc/loadavg' > "$out/server.txt" || true # ignored: a look for the record, not a step
  { date -u +%FT%TZ; echo "load of the computer under the server: $(cut -d' ' -f1-3 /proc/loadavg)"; echo "mode: ${mode:-strict}"; } >> "$out/server.txt"
  server down "$n"
  server faults "$n" > "$out/faults.txt" || [ $? = 3 ]
  sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
  printf '%s\n' "$sums" > "$out/SHA256SUMS"
  return "$code"
}

case ${1:-}:$# in
  build:2) build "$2" ;;
  run:4 | run:5) shift; run "$@" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/hold.sh" >&2; exit 2 ;;
esac
