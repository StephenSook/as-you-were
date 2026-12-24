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
#                                               on its own disk, and says what became of it (traps.py across). Exit code: 0 no
#                                               trap missed, 1 some, 2 no answer. Without a line that begins with RIGHT or
#                                               WRONG there is no answer either. With an answer it takes the machine away,
#                                               without one it leaves it with its disk and network, to look why
#   across.sh away <folder>                     takes away what `start` made
#
# The control: with PLANTED=<turn> one write of the machine is left out in this turn, which has to come after the crash. Then
# the answer has to be 1, and to name this turn. WAIT is how many seconds `end` waits for the last turn (600).
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/across.sh" >&2; exit 2; }
kept=/sys/module/virtax_host/parameters/crash_kept
wakes=${WAKES:-/keep/raise/wakes.jsonl}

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

away() {
  local machine disk net
  { read -r machine; read -r disk; read -r net; } < "$1/made.txt"
  vx machine stop "$machine" --wait > /dev/null && vx machine remove "$machine" > /dev/null &&
    vx disk remove "$disk" > /dev/null && vx network remove "$net" > /dev/null
}

left() { # left <folder>: there was no answer, and what is there may say why
  echo "The machine is left as it is, with its disk and its network. This takes them away: across.sh away $1"
  exit 2
}

end() {
  local machine was crashed code=0 last=$((SECONDS + ${WAIT:-600}))
  read -r machine < "$1/made.txt"
  was=$(sed -n 4p "$1/where.txt")
  crashed=$(jq -r --arg was "$was" 'select(.boot == $was and .went_on) | .utc' "$wakes")
  jq -c --arg was "$was" 'select(.boot == $was)' "$wakes" > "$1/wake.jsonl"
  [ -n "$crashed" ] || { echo "INCOMPLETE nothing went on after a crash of the Linux $was"; left "$1"; }
  # A machine that does not answer at all would hold the order for ever.
  until timeout 20 vx machine exec "$machine" -- cat /traps.txt > "$1/traps.txt" 2> /dev/null; do
    if [ "$SECONDS" -ge "$last" ]; then
      echo 'INCOMPLETE the machine did not come to its last turn. What it has written until now is in traps.new'
      timeout 20 vx machine exec "$machine" -- cat /traps.new > "$1/traps.new" 2> "$1/exec.txt" || cat "$1/exec.txt"
      left "$1"
    fi
    sleep 2
  done
  python3 -I "$here/traps.py" across "$1/traps.txt" "$crashed" > "$1/said.txt" || code=$?
  cat "$1/said.txt"
  # Python ends with 1 as well when it breaks.
  case $code-$(grep -o -m 1 '^RIGHT\|^WRONG' "$1/said.txt") in 0-RIGHT | 1-WRONG) ;; *) left "$1" ;; esac
  away "$1" || echo "Not all of what the start made could be taken away: $(xargs < "$1/made.txt")"
  return "$code"
}

case ${1:-}-$# in
  start-3 | start-4) shift; start "$@" ;;
  end-2) end "$2" ;;
  away-2) away "$2" ;;
  *) usage ;;
esac
