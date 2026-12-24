#!/usr/bin/env bash
# Does what the crash path writes down of a machine say the same as virtax's own save? Small machines run on a virtual
# server and are stopped wherever they are. Then both are asked, and every field is compared byte by byte: also after
# all registers were given other values. No crash is needed for this; tests/rounds/cpu.sh has the crashes.
#
#   state.sh run <n> <folder> [<machines>]   that many machines (default 60) on server n of tests/qemu/server.sh, raw
#                                            output into the new folder. The server's disk is thrown away.
#   state.sh check <folder>                  what the raw output shows, counted again from the files
#
# CONTROL: the same with one byte of each record changed before it is read. It has to be seen, or the test sees nothing.
#
# Exit code: 0 no byte differs and the control was seen, 1 it is not so, 2 not complete or not valid.
# HOST_MODULE names a kernel module that is built already; without it zig has to be on the PATH.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/state.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }

# Where the kept region lies on the test's server, and how large it is.
AT=0x180000000
SIZE=0x40000000

build() { # build <folder>: everything the server gets, made from this tree
  local to=$1 cargo=${CARGO:-cargo}
  if [ -n "${BUILT:-}" ]; then
    cp -R "$BUILT/." "$to/"
    return
  fi
  if [ -n "${HOST_MODULE:-}" ]; then
    cp "$HOST_MODULE" "$to/virtax_host.ko"
  else
    cp -R "$repo/virtax/worker/kernel" "$to/kernel"
    # shellcheck disable=SC2046 # the file is a list of words
    (cd "$to/kernel" && zig $(grep -v '^#' zig-as-c) -femit-bin=host.c zig/host.zig && make) > "$to/module.txt" 2>&1 ||
      { tail -5 "$to/module.txt" >&2; exit 2; }
    cp "$to/kernel/virtax_host.ko" "$to/"
  fi
  # What cargo says it made: a build folder may hold others of the same name.
  (cd "$repo/raise" && "$cargo" build --release --locked --quiet -p raise-state --example against_virtax --bins \
    --message-format=json) > "$to/built.json"
  python3 -I -c '
import json, shutil, sys
made = [json.loads(line) for line in sys.stdin]
for name in ("against_virtax", "raise-state"):
    paths = [m["executable"] for m in made if m.get("executable") and m["target"]["name"] == name]
    if len(paths) != 1:
        sys.exit(f"cargo made {len(paths)} programs with the name {name}")
    shutil.copy(paths[0], sys.argv[1] + "/" + name)' "$to" < "$to/built.json"
}

on() { server ssh "$n" "$@"; }

run() {
  [ $# = 2 ] || [ $# = 3 ] || usage
  n=$1 out=$2
  local machines=${3:-60} tree seed from
  mkdir "$out"
  out=$(cd "$out" && pwd)
  work=$(mktemp -d)
  # shellcheck disable=SC2064 # this very folder
  trap "rm -r -- '$work'" EXIT
  say 'building'
  build "$work"
  say 'a new server'
  server down "$n"
  server up "$n" --fresh --virtax none --mem 6144 --cpus 4 --append "nousershstk memmap=$((SIZE >> 30))G\$$AT"
  tar -C "$work" -c virtax_host.ko against_virtax raise-state | on 'mkdir -p /root/state && tar -x -C /root/state'
  on "insmod /root/state/virtax_host.ko keep_at=$AT keep_size=$SIZE && if grep -q GenuineIntel /proc/cpuinfo; then modprobe -r kvm_intel; modprobe kvm_intel enable_apicv=0; else modprobe kvm_amd; fi && { grep -H . /sys/module/kvm_*/parameters/* || true; } && /root/state/raise-state arm" \
    > "$out/arm.txt"
  from=$(server console "$n" --size)
  seed=$((RANDOM * 32768 + RANDOM))
  say "$machines machines, seed $seed"
  on "/root/state/against_virtax $machines $seed; echo \"exit code \$?\"" > "$out/compared.txt" 2>&1 || true  # ignored: check takes the result from the file, and says INCOMPLETE where it is not whole
  on "/root/state/against_virtax 3 $seed --spoil; echo \"exit code \$?\"" > "$out/CONTROL.txt" 2>&1 || true  # ignored: check takes the result from the file, and says INCOMPLETE where it is not whole
  server console "$n" --from "$from" | tr -d '\r' > "$out/console.txt"
  tree=$(git -C "$repo" rev-parse 'HEAD^{tree}')
  [ -z "$(git -C "$repo" status --porcelain)" ] || tree="$tree with changes"
  { on 'uname -r; sed -n "s/^model name.*: //p" /proc/cpuinfo | head -1'; echo "tree $tree"; echo "$machines machines, seed $seed"; } \
    > "$out/where.txt"
  server down "$n"
  (cd "$out" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) > "$work/sums"
  mv "$work/sums" "$out/SHA256SUMS"
  check "$out"
}

total() { # total <file>: "<records> <bytes> <bytes that differ>", added up from the lines of the fields
  awk '/ bytes compared, .* of them not 0, .* differ$/ { bytes += $(NF - 9); differ += $(NF - 1); fields++ }
       / records, .* bytes compared, .* differ$/ { records = $1; said = $3; wrong = $6 }
       END { if (!fields || bytes != said || differ != wrong) exit 1; printf "%.0f %.0f %.0f\n", records, bytes, differ }' "$1"
}

check() {
  local whole spoiled code=0 machines
  (cd "$1" && sha256sum --check --quiet SHA256SUMS) || { echo "INCOMPLETE $1: a file was changed"; exit 2; }
  if grep -aqE 'segfault at .* error (44|46)|exitcode=0x0000008b|BUG:|Oops|WARNING:' "$1/console.txt"; then
    echo "INVALID $1: the server itself was in trouble"
    exit 2
  fi
  machines=$(sed -n 's/^\([0-9]*\) machines, seed .*/\1/p' "$1/where.txt")
  whole=$(total "$1/compared.txt") || { echo "INCOMPLETE $1: compared.txt is not whole"; exit 2; }
  spoiled=$(total "$1/CONTROL.txt") || { echo "INCOMPLETE $1: CONTROL.txt is not whole"; exit 2; }
  # shellcheck disable=SC2086 # three numbers
  set -- $whole $spoiled
  # Two looks after each of four stops of a machine.
  [ "$1" = $((machines * 8)) ] && [ "$4" = 24 ] || { echo "INCOMPLETE: $1 and $4 records, not $((machines * 8)) and 24"; exit 2; }
  if [ "$3" = 0 ]; then
    echo "PASS $machines machines, $1 records: $2 bytes compared, 0 differ"
  else
    echo "FAIL $machines machines, $1 records: $3 of $2 bytes differ"
    code=1
  fi
  if [ "$6" = 0 ]; then
    echo 'FAIL CONTROL: a changed byte was not seen'
    code=1
  else
    echo "CONTROL as it has to be: with one byte of each record changed, $6 of $5 bytes differ"
  fi
  return "$code"
}

case ${1:-} in
  build) mkdir "$2"; build "$2" ;;
  run) shift; run "$@" ;;
  check) [ $# = 2 ] || usage; check "$2" ;;
  *) usage ;;
esac
