#!/usr/bin/env bash
# What a strict machine costs on the server it runs on, beside a machine of the same server that is not strict.
# Nothing of the server is reached from outside: the caller is a program of the server itself, which reaches its
# machines at their inner addresses (virtax puts the route there). No port is opened.
#
#   price.sh run <out> [-- <command that runs its last word as a shell line on the server>]
#                                 the round on a server where virtax runs already, with the monitor and the module
#                                 that are to be measured. Without a command: on this computer itself, as root.
#                                 The server has to have a disk named python, or the file /root/python.disk with
#                                 its id. ASKER=<path> to the built asker (tests/strict/save-cost), default from
#                                 CARGO_TARGET_DIR. PRICE_CPUS="<for the machines> <for the caller>", for example
#                                 "0-4,6-10 5,11": every vmm is pinned to the first, the caller to the second.
#                                 PRICE_MODES="pump listed;still 2000" for some of the strict machine's modes only.
#                                 Raw lines into the new folder <out>.
#   price.sh lab <n> <folder> <out>  the same on server n of tests/qemu/server.sh, made fresh with the monitor (and
#                                 the module, if a package of it lies there) from <folder>, and stopped after.
#
# What the round does to the server, and undoes at its end (undone.txt in <out> lists it): two machines and one
# network of their own; the gates of the monitors that had no machine yet are closed, so that the next machine made
# is strict; one program, one helper and this round's own Python file in /root; one event of KVM's trace switched
# on and off; /sys/kernel/debug/kvm read. At the end the worker is started again, which makes its monitors anew.
# It ends with 0, with 1 when a step says NOT, and with 3 when something could not be asked: INCOMPLETE.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
asker=${ASKER:-${CARGO_TARGET_DIR:-$here/../../virtax/target}/release/save-cost}

run() { # run <out> <remote command words...>
  local out=$1 code=0 sums
  shift
  [ -x "$asker" ] || { echo "the asker is not built: $asker" >&2; exit 2; }
  mkdir "$out"
  on() { if [ $# -gt 1 ]; then "${@:2}" "$1"; else bash -c "$1"; fi; }
  on 'cat > /root/save-cost && chmod 700 /root/save-cost' "$@" < "$asker"
  on 'cat > /root/price_caller.py' "$@" < "$here/price.py"
  on 'cat > /root/price_guest.py' "$@" < "$here/hold_guest.py"
  on 'cat > /root/price.sh && chmod 700 /root/price.sh' "$@" < "$here/price_server.sh"
  if [ -n "${PRICE_CPUS:-}" ]; then on 'cat > /root/price.cpus' "$@" <<< "$PRICE_CPUS"; fi
  if [ $# -gt 0 ]; then
    python3 -I "$here/price.py" "$out" -- "$@" | tee "$out/steps.txt" || code=$?
  else
    python3 -I "$here/price.py" "$out" -- bash -c | tee "$out/steps.txt" || code=$?
  fi
  python3 -I "$here/price.py" facts "$out" "${COMMIT:-$(git -C "$here" rev-parse HEAD 2> /dev/null || echo unknown)}" "bash tests/strict/price.sh run <out>" || code=3
  { date -u +%FT%TZ; echo "load: $(cut -d' ' -f1-3 /proc/loadavg) on the computer that ran this script"; } > "$out/when.txt"
  sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
  printf '%s\n' "$sums" > "$out/SHA256SUMS"
  return "$code"
}

lab() { # lab <n> <folder> <out>
  local n=$1 build=$2 out=$3 code=0
  bash "$here/../qemu/server.sh" down "$n"
  bash "$here/../qemu/server.sh" up "$n" --fresh --virtax "$build"
  run "$out" bash "$here/../qemu/server.sh" ssh "$n" || code=$?
  bash "$here/../qemu/server.sh" down "$n"
  bash "$here/../qemu/server.sh" faults "$n" > "$out.faults.txt" || [ $? = 3 ]
  return "$code"
}

case ${1:-}:$#:${3:-} in
  run:2:) run "$2" ;;
  run:*:--) out=$2; shift 3; run "$out" "$@" ;;
  lab:4:*) lab "$2" "$3" "$4" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/price.sh" >&2; exit 2 ;;
esac
