#!/usr/bin/env bash
# Does a caller outside get a reset when nobody holds a machine's public port any more? Three cases on unchanged
# virtax v0.1.18, each with a fresh server and machine: the monitor frozen, the monitor killed, the machine stopped.
#
#   silence.sh run <n> <out>     server n of tests/qemu/server.sh. Raw lines into the new folder <out>.
#
# One server holds all of virtax here: its ingress and its worker are the same Linux.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
target=${CARGO_TARGET_DIR:-$here/../../virtax/target}

run() {
  local n=$1 out=$2 address port machine case sums code=0
  mkdir "$out"
  for case in stopped killed ended; do
    server down "$n"
    server up "$n" --fresh --virtax release
    address=$(server show "$n" | sed -n 's/^address=//p')
    server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "$target/release/save-cost"
    # shellcheck disable=SC2016 # the server puts these in
    read -r machine port <<< "$(server ssh "$n" 'set -e
      program=$(cat)
      net=$(vx network create --name silence --json | jq -r .id)
      machine=$(vx machine create "$(cat /root/python.disk)" --name silence --cpus 1 --memory 512M --net "eth0=$net" --wait --json \
        -- python -I -c "$program" | jq -r .id)
      echo "$machine $(vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r .port)"' < "$here/hold_guest.py")"
    python3 -I "$here/silence.py" "$address" "$port" "$machine" "$out/seen.jsonl" "$case" -- bash "$here/../qemu/server.sh" ssh "$n" | tee -a "$out/steps.txt" || code=3
    server ssh "$n" 'vx machine list 2>&1 | tail -3' > "$out/machines-after-$case.txt" || true # ignored: a look for the record, not a step
  done
  { date -u +%FT%TZ; echo "load of the computer under the server: $(cut -d' ' -f1-3 /proc/loadavg)"; } > "$out/server.txt"
  server down "$n"
  server faults "$n" > "$out/faults.txt" || [ $? = 3 ]
  python3 -I "$here/silence.py" facts "$out" "${COMMIT:-$(git -C "$here" rev-parse HEAD)}" "bash tests/strict/silence.sh run $n <out>"
  sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
  printf '%s\n' "$sums" > "$out/SHA256SUMS"
  return "$code"
}

case ${1:-}:$# in
  run:3) run "$2" "$3" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/silence.sh" >&2; exit 2 ;;
esac
