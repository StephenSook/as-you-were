#!/usr/bin/env bash
# What a burst of answers costs behind the gate: time and number of openings until 1, 5, 20, 100 and 1,000 answers
# of a strict machine are out, next to the same bursts on a machine that is not strict.
#
#   burst.sh run <n> <folder> <out>    server n of tests/qemu/server.sh with the monitor from <folder> (hold.sh build).
#                                      No save exists yet: an asker lets what waits leave one "save" later, first
#                                      2,000 us (what a save of unchanged virtax took on this lab), then 330 us
#                                      (what a save took with our own monitor on real servers). Raw lines into <out>.
#
# The server runs inside a virtual computer on a shared lab: the times are for comparing the three rounds with each
# other, the numbers of openings are what carries over.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
# shellcheck source=tests/strict/which_monitor.sh
. "$here/which_monitor.sh"
target=${CARGO_TARGET_DIR:-$here/../../virtax/target}

machine() { # machine <n> <out> <name> <strict or nothing>: prints "tcp udp" of a new machine on a fresh server
  local n=$1 strict=$4 over=$2/over-$3
  mkdir -p "$over/etc/systemd/system/virtax-worker.service.d"
  if [ -n "$strict" ]; then
    printf '[Service]\nEnvironment=VIRTAX_STRICT_OWNER=1\n' > "$over/etc/systemd/system/virtax-worker.service.d/10-strict.conf"
  fi
  server down "$n" >&2
  server up "$n" --fresh --virtax "$build" --files "$over" >&2
  server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "$target/release/save-cost"
  # shellcheck disable=SC2016 # the server puts these in
  server ssh "$n" 'set -e
    program=$(cat)
    for s in /run/virtax/vmm/*.sock; do nohup /root/save-cost pump "$s" 1 2000 "/root/rounds.$(basename "$s").txt" < /dev/null > /dev/null 2>&1 & done
    sleep 0.3
    net=$(vx network create --name burst --json | jq -r .id)
    machine=$(vx machine create "$(cat /root/python.disk)" --name burst --cpus 1 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    tcp=$(vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r .port)
    udp=$(vx port allocate ports udp --to "$machine:eth0:8081" --json | jq -r .port)
    echo "$tcp $udp"' < "$here/hold_guest.py"
}

run() {
  local n=$1 out=$3 address tcp udp sums
  build=$2
  mkdir "$out"
  which_monitor "$build/virtax-vmm" "$out"
  read -r tcp udp <<< "$(machine "$n" "$out" strict strict)"
  address=$(server show "$n" | sed -n 's/^address=//p')
  python3 -I "$here/burst.py" "$address" "$tcp" "$udp" "$out/strict-2000us.jsonl" "strict, opening 2000 us later" \
    -- bash "$here/../qemu/server.sh" ssh "$n" > /dev/null
  # shellcheck disable=SC2016
  # ignored: the stand-in may have ended by itself; the next line starts the one that counts
  server ssh "$n" 'pkill -x save-cost || true; sleep 0.5; s=$(/root/save-cost busy /run/virtax/vmm/*.sock | cut -d" " -f1)
    nohup /root/save-cost pump "$s" 1 330 /root/rounds.fast.txt < /dev/null > /dev/null 2>&1 &'
  python3 -I "$here/burst.py" "$address" "$tcp" "$udp" "$out/strict-330us.jsonl" "strict, opening 330 us later" \
    -- bash "$here/../qemu/server.sh" ssh "$n" > /dev/null
  server ssh "$n" 'cat /root/rounds.*.txt' > "$out/openings.txt" || true # ignored: a round that made no opening has no such file, and its sums say so
  read -r tcp udp <<< "$(machine "$n" "$out" plain '')"
  python3 -I "$here/burst.py" "$address" "$tcp" "$udp" "$out/not-strict.jsonl" "not strict" \
    -- bash "$here/../qemu/server.sh" ssh "$n" > /dev/null
  { date -u +%FT%TZ; echo "load of the computer under the server: $(cut -d' ' -f1-3 /proc/loadavg)"; } > "$out/server.txt"
  server down "$n"
  server faults "$n" > "$out/faults.txt" || [ $? = 3 ]
  python3 -I "$here/burst.py" sum "$out/strict-2000us.jsonl" "$out/strict-330us.jsonl" "$out/not-strict.jsonl" | tee "$out/sum.txt"
  sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
  printf '%s\n' "$sums" > "$out/SHA256SUMS"
}

case ${1:-}:$# in
  run:4) run "$2" "$3" "$4" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/burst.sh" >&2; exit 2 ;;
esac
