#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Rounds in one Linux: a machine's monitor and the storage server under it end without a word, at any moment, and new
# ones go on with the machine. It works on memory, disk, a connection, its serial port and vsock the whole time, and
# everything it has is read again and worked out again at the end. The same checks have to find each machine that goes
# on from less than what is kept.
#
#   monitor.sh [rounds] [ends in each] [rounds of each control]        (10 3 5)
#
# It needs root, KVM, virtax's kernel module, a C compiler that links statically, and what builds virtax's worker.
# KERNEL    the machine's kernel (/usr/share/virtax/guest/bzImage, as virtax installs it)
# BUILT     a folder with virtax-worker and virtax-vmm; they are built from here otherwise. The monitor is the one
#           that is shipped. The storage server has to keep its tables of open requests (VIRTAX_KEEP_STORAGE), or no
#           disk is kept, and it is built for tests: the shipped one refuses to keep them on a drive, where this puts
#           them. No Linux crashes here, so a drive holds them.
# OUT       where the logs go; a new folder otherwise. results.txt in it is what is counted.
# ONLY      a word of the names of the tests to run; all otherwise
# A crash of the server's Linux is not what happens here: both programs are stopped by a debugger or a signal.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
rounds=${1:-10} ends=${2:-3} controls=${3:-5}
[[ "$rounds $ends $controls" =~ ^[1-9][0-9]*\ [1-9][0-9]*\ [1-9][0-9]*$ ]] || { sed -n '3,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
[ "$(id -u)" = 0 ] || { echo 'monitor.sh: it needs root, for KVM and a network of its own' >&2; exit 2; }
kernel=${KERNEL:-/usr/share/virtax/guest/bzImage}
[ -r "$kernel" ] || { echo "monitor.sh: there is no kernel for the machine at $kernel" >&2; exit 2; }
[ -e /dev/virtax-memory ] || { echo "monitor.sh: virtax's kernel module is not loaded" >&2; exit 2; }
out=${OUT:-$(mktemp -d "${TMPDIR:-/tmp}/monitor.XXXXXX")}
mkdir -p "$out/tmp"
echo "monitor.sh: everything is written to $out"

cc -static -O2 -pthread -Wall -Wextra -Werror -o "$out/guest" "$here/monitor_guest.c"

cd "$here/../../virtax"
target=${CARGO_TARGET_DIR:-$PWD/target}
if [ -z "${BUILT:-}" ]; then
  {
    cargo build --locked --release -p virtax-vmm &&
      cargo build --locked --release -p virtax-worker -p virtax-storage --features virtax-storage/testing
  } > "$out/build.log" 2>&1 || { tail -20 "$out/build.log" >&2; exit 1; }
  BUILT=$target/release
fi
sha256sum "$BUILT/virtax-worker" "$BUILT/virtax-vmm" "$kernel" "$out/guest" > "$out/SHA256SUMS"
cargo test --locked -p virtax-vmm --test kept_rounds --no-run --message-format=json-render-diagnostics \
  > "$out/tests.json" 2> "$out/tests.log" || { tail -20 "$out/tests.log" >&2; exit 1; }
tests=$(python3 -I - "$out/tests.json" << 'PY'
import json, sys
built, = {said["executable"] for said in map(json.loads, open(sys.argv[1]))
          if said.get("executable") and said["target"]["name"] == "kept_rounds"}
print(built)
PY
)

# A network of its own: 10.99.0.1 is the far end of the machine's connection.
net=monitor-$$
trap 'ip netns del "$net" 2> /dev/null; rm -rf "$out/tmp"' EXIT
ip netns add "$net"
ip -n "$net" link set lo up
ip -n "$net" tuntap add dev machine0 mode tap
ip -n "$net" addr add 10.99.0.1/24 dev machine0
ip -n "$net" link set machine0 up

code=0
: > "$out/results.txt"
env TMPDIR="$out/tmp" VIRTAX_LOG="${VIRTAX_LOG:-warn}" VIRTAX_TRY_RESULTS="$out/results.txt" VIRTAX_TRY_KERNEL="$kernel" \
  VIRTAX_TRY_GUEST="$out/guest" VIRTAX_TRY_WORKER="$BUILT/virtax-worker" VIRTAX_TRY_VMM="$BUILT/virtax-vmm" \
  VIRTAX_TRY_TAP=machine0 \
  VIRTAX_TRY_ADDRESS=10.99.0.1 VIRTAX_TRY_MACHINES=10.99.0.2 VIRTAX_TRY_ROUNDS="$rounds" VIRTAX_TRY_ENDS="$ends" \
  VIRTAX_TRY_CONTROLS="$controls" \
  ip netns exec "$net" "$tests" --ignored --nocapture --test-threads=1 ${ONLY:+"$ONLY"} > "$out/rounds.log" 2>&1 || code=$?

count() { grep -cE "$1" "$out/results.txt" || true; } # ignored: none found is the count 0
# What is said, the lines it is counted from, and how many there have to be when all tests ran.
counted() {
  local found
  found=$(count "$2")
  echo "$1 $found"
  [ -n "${ONLY:-}" ] || [ "$found" = "$3" ] || { echo "monitor.sh: that has to be $3" >&2; code=1; }
}
counted 'rounds right:     ' '^round [0-9]+ right' "$rounds"
counted 'rounds wrong:     ' '^round [0-9]+ WRONG' 0
counted 'ends gone on from:' '^went on after' "$((rounds * ends))"
for control in BeforeFeatures BeforeStart IndexAlone; do
  counted "control $control, its own failure:" "^control $control [0-9]+ wrong: " "$controls"
  counted "control $control, all:" "^control $control " "$controls"
done
grep -E '^(held back|kept is|elsewhere|reset|restart|size|arrived|called|cost|sent)' "$out/results.txt" || true # ignored: the counts above say what is missing
grep -E '^test result|panicked' "$out/rounds.log" || true # ignored: the next line looks for the right one
grep -qE '^test result: ok\. [1-9][0-9]* passed; 0 failed; 0 ignored' "$out/rounds.log" ||
  { echo "monitor.sh: no test ran to its end${ONLY:+ that has $ONLY in its name}" >&2; code=1; }
exit "$code"
