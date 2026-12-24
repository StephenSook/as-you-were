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
  "${CC:-cc}" -O2 -Wall -Wextra -Werror -static -pthread -o "$to/traps" "$here/cpu/traps.c"
  tar -C "$to" -cf "$to.tar" .
}

look() {
  local n=$1 built=$2 out=$3 number=$4
  mkdir "$out"
  # The same loop on this computer itself, and in a server of ours before anything of ours is in it.
  { echo 'on this computer'; sudo "$built/traps" 20 2; } > "$out/traps.txt" 2>&1 || true
  server up "$n" --fresh --mem 4096 --cpus 4 || true
  server ssh "$n" 'cat > /root/traps && chmod +x /root/traps' < "$built/traps" || true
  { echo 'in a server without our parts'; server ssh "$n" 'uname -r; lsmod | grep -c virtax; /root/traps 60 2'; } >> "$out/traps.txt" 2>&1 || true
  cat "$out/traps.txt"
  server forget "$n" --hard || true
  BUILT=$built/state bash "$here/state.sh" run "$n" "$out/state" 30 || echo "state.sh ended with $?"
  server console "$n" > "$out/state-console.txt" 2> /dev/null || true
  server forget "$n" --hard || true
  # shellcheck disable=SC2086 # a list of words
  BUILT=$built/cpu bash "$here/cpu.sh" run "$n" "$out/cpu" "${ROUNDS:-2}" ${KINDS:-2-busy 2-busy-one 2-busy-unwatched 2-quiet 1-busy 1-quiet CONTROL-registers 1-busy-nmi 2-busy-nmi} ||
    echo "cpu.sh ended with $?"
  server console "$n" > "$out/cpu-console.txt" 2> /dev/null || true
  server down "$n" --hard || true
  echo "that was number $number"
}

"$@"
