#!/usr/bin/env bash
# What one save of a virtax machine costs with virtax's own parts, unchanged: pause, state, list of written pages, going on.
#
#   save-cost.sh build                 builds the asker (tests/strict/save-cost) with virtax's own lock file
#   save-cost.sh run <n> <folder>      a machine (1 GiB, 2 processors, a network card, a disk) on server n of
#                                      tests/qemu/server.sh; 200 saves each at 10, 100, 1,000 and 10,000 written pages.
#                                      Raw lines into the new folder: one per save, and the vmm's own word on the steps of each state.
#   save-cost.sh sum <folder>          middle and worst 1 % of every step, counted from the raw lines
#
# The server runs inside a virtual computer: the times are those of a machine two levels deep, not of a real server.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
target=${CARGO_TARGET_DIR:-$here/save-cost/target}

build() {
  # The lock file here was made from virtax's own, so the asker is built from the same versions as virtax.
  (cd "$here/save-cost" && cargo build --release --locked 2>&1) | tail -3
  ls -la "$target/release/save-cost"
}

run() {
  local n=$1 out=$2 address machine at port socket region size pages
  mkdir "$out"
  server down "$n"
  server up "$n" --fresh --virtax release
  address=$(server show "$n" | sed -n 's/^address=//p')
  # shellcheck disable=SC2016 # the server puts these in
  read -r machine at port <<< "$(server ssh "$n" 'set -e
    program=$(cat)
    net=$(vx network create --name cost --json | jq -r .id)
    machine=$(vx machine create "$(cat /root/python.disk)" --name cost --cpus 2 --memory 1G --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address) \(.port)\""' \
    < "$here/save_cost_guest.py")"
  [ "$at" = "$address" ] || { echo 'the public port is at another address than the server' >&2; exit 2; }
  server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "$target/release/save-cost"
  server ssh "$n" '/root/save-cost regions' > "$out/regions.txt"
  # shellcheck disable=SC2016
  socket=$(server ssh "$n" '/root/save-cost busy $(ps -eo args | grep -o "/[^ ]*\.sock" | sort -u)' | tee "$out/busy.txt" | sed -n 1p | cut -d' ' -f1)
  read -r region size <<< "$(awk '$3 == "mapped=true" && $2 == 1073741824 { print $1, $2 }' "$out/regions.txt" | sed -n 1p)"
  [ -n "$socket" ] && [ -n "$region" ] || { echo 'the machine, its vmm or its memory is not found' >&2; exit 2; }
  server ssh "$n" 'uname -r; vx version | head -1; nproc; cut -d" " -f1-3 /proc/loadavg' > "$out/server.txt"
  { date -u +%FT%TZ; lscpu | sed -n 's/^Model name: *//p'; echo "load of the computer under the server: $(cut -d' ' -f1-3 /proc/loadavg)"; } >> "$out/server.txt"
  for pages in 10 100 1000 10000; do
    python3 -I "$here/save_cost.py" drive "$address" "$port" "$pages" 200 "$out/saves-$pages.jsonl" \
      -- bash "$here/../qemu/server.sh" ssh "$n" "/root/save-cost run $socket $region $size /root/steps-$pages.txt; sleep 8"
    echo "$pages pages: $(wc -l < "$out/saves-$pages.jsonl") saves, load here $(cut -d' ' -f1-3 /proc/loadavg)" | tee -a "$out/load.txt"
  done
  server ssh "$n" 'cat /root/steps-*.txt' > "$out/vmm-steps.txt" || true # ignored: a vmm that logged no step has no such file
  server ssh "$n" "vx machine get $machine --json | jq -c '{phase, cpus, memory}'" > "$out/machine-after.json" || true # ignored: a look for the record, not a step
  server down "$n"
  # Lines that say the server died of the computer under it: then the times count for nothing.
  server faults "$n" > "$out/faults.txt" || [ $? = 3 ]
  (cd "$out" && sha256sum -- * > SHA256SUMS)
  python3 -I "$here/save_cost.py" sum "$out"
}

case ${1:-}:$# in
  build:1) build ;;
  run:3) run "$2" "$3" ;;
  sum:2) python3 -I "$here/save_cost.py" sum "$2" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/save-cost.sh" >&2; exit 2 ;;
esac
