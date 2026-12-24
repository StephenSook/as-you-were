#!/usr/bin/env bash
# Does the crash path tell a non-maskable interrupt from what the kernel only counts as one? A module asks its own lines
# (virtax/worker/kernel/c/crash_nmi.h) inside an interrupt, in a breakpoint of the kernel and in a debug trap. Nothing crashes.
#
#   nmi.sh build <new folder>             needs the headers of the test server's kernel: VIRTAX_KERNEL_HEADERS names them
#   nmi.sh run <n> <that folder> <file>   on server n of tests/qemu/server.sh, which is there; what the module said goes into the file
#
# Exit code: 0 all as it has to be, 1 it is not, 2 the module did not say it all.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)

build() {
  local headers=${VIRTAX_KERNEL_HEADERS:-/lib/modules/$(uname -r)/build}
  cp -R "$here/nmi" "$1"
  # shellcheck disable=SC2046 # the words are a list
  make -C "$headers" "M=$(cd "$1" && pwd)" "CRASH_PATH=$repo/virtax/worker/kernel/c" \
    $(sh "$repo/virtax/worker/kernel/compiler" "$headers") modules
}

run() {
  local n=$1 built=$2 out=$3 loaded=0
  server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
  server ssh "$n" 'cat > /root/nmi.ko' < "$built/nmi.ko"
  # shellcheck disable=SC2016 # the server puts these in
  server ssh "$n" 'insmod /root/nmi.ko; code=$?; dmesg | grep "nmi: "; exit $code' > "$out" || loaded=$?
  cat "$out"
  [ "$(grep -c 'in_nmi() alone would' "$out")" = 10 ] || { echo 'the module did not ask at each place' >&2; exit 2; }
  grep -q 'nmi: 0 wrong$' "$out" && [ "$loaded" = 0 ]
}

case ${1:-} in
  build) [ $# = 2 ] && build "$2" ;;
  run) [ $# = 4 ] && run "$2" "$3" "$4" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2 ;;
esac
