#!/usr/bin/env bash
# The main control: a machine on unchanged virtax v0.1.18, its server panics for real and starts again in the normal way.
# What has to come out: the caller's connection is gone, the machine started from zero, the value in its memory is lost.
#
#   plain.sh run <n> <folder> [--no-crash]   one round on server n of tests/qemu/server.sh, raw output into the new folder.
#                                            The server's disk is thrown away and starts from the installed state.
#                                            With --no-crash nothing is planted: then the check has to say "kept".
#   plain.sh check <folder>...               what the raw output of these rounds shows, counted again from the files
#
# Exit code: 0 the control lost everything as it has to, 1 it did not, 2 a round is not complete.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/plain.sh" >&2; exit 2; }
nanoseconds() { python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))'; }

run() {
  local n=$1 out=$2 calm=${3:-} address machine at port value before after asked from planted said caller seconds=60 tree
  case $calm in '') ;; --no-crash) seconds=15 ;; *) usage ;; esac
  mkdir "$out"
  server down "$n"
  server up "$n" --fresh --virtax release
  address=$(server show "$n" | sed -n 's/^address=//p')

  # shellcheck disable=SC2016 # the server puts these in
  read -r machine at port <<< "$(server ssh "$n" 'set -e
    program=$(cat)
    net=$(vx network create --name plain --json | jq -r .id)
    machine=$(vx machine create "$(cat /root/python.disk)" --name plain --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address) \(.port)\""' \
    < "$here/plain_guest.py")"
  [ "$at" = "$address" ] || { echo 'the public port is at another address than the server' >&2; exit 2; }

  value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  before=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id)
  # Its program needs a moment until it listens. This connection hands no value over.
  python3 -I "$here/plain.py" ask "$address" "$port" 30 "$out/start.jsonl" "$value" --again
  python3 -I "$here/plain.py" ask "$address" "$port" "$seconds" "$out/caller.jsonl" "$value" &
  caller=$!
  sleep 4
  if [ -n "$calm" ]; then
    planted=0 asked=$(nanoseconds) from=$(server console "$n" --size)
    sleep 5
  else
    planted=1 said=$(server crash "$n" --restart 2)
    asked=$(sed -n 's/^asked_ns=//p' <<< "$said") from=$(sed -n 's/^console_from=//p' <<< "$said")
  fi
  python3 -I "$here/plain.py" ask "$address" "$port" 180 "$out/after.jsonl" "$value" --again
  wait "$caller"
  server wait "$n"
  after=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id)

  # The state of this repository that the round ran with: git rev-parse <commit>^{tree} gives the same.
  tree=$(git -C "$here" rev-parse 'HEAD^{tree}')
  [ -z "$(git -C "$here" status --porcelain)" ] || tree="$tree with changes"
  # Addresses are taken out, and the hashes of the certificates in Linux: they are public, but look like keys to a scanner.
  # Apart from that the console is kept as it came.
  server console "$n" --from "$from" | tr -d '\r' |
    sed -E "s/([0-9]{1,3}\.){3}[0-9]{1,3}/(address)/g; s/(X\.509 cert '.*: )[0-9a-f]{40}'/\1(hash)'/" > "$out/console-1.txt"
  server ssh "$n" "jq -n --arg kernel \"\$(uname -r)\" --arg virtax \"\$(vx version | head -1)\" \
    --arg processor \"\$(lscpu | sed -n 's/^Model name: *//p')\" --argjson machine \"\$(vx machine get $machine --json)\" \
    '{kernel: \$kernel, virtax: \$virtax, processor: \$processor, phase_after: \$machine.phase}'" |
    jq --arg value "$value" --argjson crash "$asked" --argjson planted "$planted" --arg before "$before" --arg after "$after" \
      --arg utc "$(date -u +%FT%TZ)" --arg tree "$tree" '. + {utc: $utc, tree: $tree, planted: $planted, crash_ns: $crash, value: $value,
      server_boot_before: $before, server_boot_after: $after}' > "$out/meta.json"
  (cd "$out" && sha256sum -- *.jsonl *.txt meta.json > SHA256SUMS)
  server down "$n"
  check "$out"
}

check() {
  local folder worst=0 code
  for folder in "$@"; do
    (cd "$folder" && sha256sum --check --quiet SHA256SUMS) || { echo "INCOMPLETE $folder: a file was changed"; exit 2; }
    code=0
    python3 -I "$here/plain.py" check "$folder" || code=$?
    [ "$code" -le "$worst" ] || worst=$code
  done
  return "$worst"
}

case ${1:-}:$# in
  run:3 | run:4) shift; run "$@" ;;
  check:1) usage ;;
  check:*) shift; check "$@" ;;
  *) usage ;;
esac
