#!/usr/bin/env bash
# Only on this branch: what the crash path writes down on an Intel processor. What this prints was looked at and is no result.
#
#   intel.sh build <new folder>                               everything that has to be built, and <folder>.tar of it
#   intel.sh look <n> <that folder> <new folder> <number>     on server n: the comparison without a crash, then crashes
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }

build() {
  local to=$1 module
  mkdir "$to"
  # Where cargo says it put it: a build folder that was kept may hold older ones.
  module=$(cd "$repo/virtax" && cargo build --release --locked --package virtax-host-module --message-format=json | python3 -I -c '
import json, sys
made = [json.loads(line) for line in sys.stdin]
print(*[m["out_dir"] for m in made if m["reason"] == "build-script-executed" and "host-module" in m["package_id"]])')
  module=$(find "$module" -name virtax_host.ko)
  [ -f "$module" ]
  sha256sum "$module"
  HOST_MODULE=$module bash "$here/state.sh" build "$to/state"
  HOST_MODULE=$module bash "$here/cpu.sh" build "$to/cpu"
  tar -C "$to" -cf "$to.tar" .
}

look() {
  local n=$1 built=$2 out=$3 number=$4
  mkdir "$out"
  BUILT=$built/state bash "$here/state.sh" run "$n" "$out/state" 30 || echo "state.sh ended with $?"
  server console "$n" > "$out/state-console.txt" 2> /dev/null || true
  server forget "$n" --hard || true
  # shellcheck disable=SC2086 # a list of words
  BUILT=$built/cpu bash "$here/cpu.sh" run "$n" "$out/cpu" "${ROUNDS:-2}" ${KINDS:-1-quiet 2-quiet 1-busy 2-busy CONTROL-registers} ||
    echo "cpu.sh ended with $?"
  server console "$n" > "$out/cpu-console.txt" 2> /dev/null || true
  server down "$n" --hard || true
  echo "that was number $number"
}

"$@"
