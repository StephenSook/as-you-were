#!/usr/bin/env bash
# Does a machine miss traps of a hardware breakpoint from the crash of its server on? It runs on the server itself, as root,
# with our build in force, and in two parts, because the server crashes between them. It orders no crash: that is for whoever
# has the server. Only the machine that the first part makes is touched. Needs vx and jq, and a disk with python in it.
#
#   across.sh start <disk> <folder> [<turns>]   makes a machine with two processors, a network and a disk of its own, in
#                                               which traps.py makes so many turns (3000, about two minutes). It ends when
#                                               the machine is protected. The crash has to come within a quarter of the
#                                               turns, and the folder has to be on a disk that keeps it.
#   across.sh end <folder>                      after the comeback: waits for the last turn, fetches what the machine wrote
#                                               on its own disk, says what became of it (traps.py across), and takes the
#                                               machine away. Exit code: 0 no trap missed, 1 some, 2 no answer. Without a
#                                               line that begins with RIGHT or WRONG there is no answer either
#
# The control: with PLANTED=<turn> one write of the machine is left out in this turn, which has to come after the crash. Then
# the answer has to be 1, and to name this turn.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/across.sh" >&2; exit 2; }
kept=/sys/module/virtax_host/parameters/crash_kept
wakes=/keep/raise/wakes.jsonl

start() {
  local disk net machine
  [ "$(cat /sys/kernel/kexec_crash_loaded)" = 1 ] || { echo 'no second Linux is loaded here' >&2; exit 2; }
  ! grep -q . "$kept" || { echo 'there are machines on this server' >&2; exit 2; }
  mkdir "$2"
  {
    uname -r
    sed -n 's/^model name.*: //p' /proc/cpuinfo | head -1
    echo "a hypervisor below this server: $(grep -c -m 1 '^flags.* hypervisor' /proc/cpuinfo || true)" # ignored: none is 0
    cat /proc/sys/kernel/random/boot_id
    echo "virtax_host $(cat /sys/module/virtax_host/srcversion)"
    sha256sum "$(command -v virtax-worker)" "$(command -v virtax-vmm)"
  } > "$2/where.txt"
  net=$(vx network create --name across --json | jq -r .id)
  disk=$(vx disk copy "$1" --json | jq -r .id)
  vx disk wait "$disk" > /dev/null
  # shellcheck disable=SC2016 # the machine's own shell reads this
  machine=$(vx machine create "$disk" --name across --cpus 2 --memory 512M --net "eth0=$net" --wait --json -- sh -c \
    'python -I -c "$1" count "$2" "$3" > /traps.new && mv /traps.new /traps.txt; exec sleep infinity' across \
    "$(cat "$here/traps.py")" "${3:-3000}" "${PLANTED:-0}" |
    jq -r .id)
  printf '%s\n' "$machine" "$disk" "$net" > "$2/made.txt"
  for _ in $(seq 60); do
    if grep . "$kept" > "$2/kept.txt"; then
      # A file that is young when the server crashes is empty afterwards, this script too: then `end` would say nothing.
      sync
      echo "$machine is protected: $(cat "$2/kept.txt")"
      return
    fi
    sleep 0.5
  done
  echo "$machine is not protected" >&2
  exit 2
}

end() {
  local machine disk net was crashed code=0
  { read -r machine; read -r disk; read -r net; } < "$1/made.txt"
  was=$(sed -n 4p "$1/where.txt")
  crashed=$(jq -r --arg was "$was" 'select(.boot == $was and .went_on) | .utc' "$wakes")
  [ -n "$crashed" ] || { echo "INCOMPLETE nothing went on after a crash of the Linux $was"; exit 2; }
  jq -c --arg was "$was" 'select(.boot == $was)' "$wakes" > "$1/wake.jsonl"
  for _ in $(seq 300); do
    ! vx machine exec "$machine" -- cat /traps.txt > "$1/traps.txt" 2> /dev/null || break
    sleep 2
  done
  python3 -I "$here/traps.py" across "$1/traps.txt" "$crashed" | tee "$1/said.txt" || code=$?
  vx machine stop "$machine" --wait > /dev/null
  vx machine remove "$machine" > /dev/null
  vx disk remove "$disk" > /dev/null
  vx network remove "$net" > /dev/null
  return "$code"
}

case ${1:-}-$# in
  start-3 | start-4) shift; start "$@" ;;
  end-2) end "$2" ;;
  *) usage ;;
esac
