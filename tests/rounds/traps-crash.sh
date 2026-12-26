#!/usr/bin/env bash
# Does a machine miss traps of a hardware breakpoint from the crash of its server on? It runs on the server itself, as root,
# with our build in force, and in two parts, because the server crashes between them. It orders no crash: that is for whoever
# has the server. Only the machines that the first part makes are touched. Needs vx and jq, and a disk with python in it.
#
#   traps-crash.sh start <disk> <folder> [<turns>] [<machines>]
#       makes a machine with two processors, a network and a disk of its own, in which traps.py makes so many turns (3000).
#       10 ms of a turn are rest and a few are work, so these take about 50 seconds. It ends when the machine is protected.
#       The crash has to come within a quarter of the turns, and the folder has to be on a disk that keeps it. With more
#       machines than one it makes them one after the other and ends when all of them are protected. Each has a numbered
#       folder of its own in the folder then. They have to leave 1 GiB of the kept region free, or none is made.
#   traps-crash.sh end <folder>
#       after the comeback: waits for the last turn, fetches what the machine wrote on its own disk, and says what became of
#       it (traps.py across). Exit code: 0 no trap missed, 1 some, 2 no answer. Without a line that begins with RIGHT or
#       WRONG there is no answer either. With an answer it takes the machine away, without one it leaves it with its disk
#       and network, to look why. Of more machines it judges each by itself, and the last line is about all of them: it
#       begins with INCOMPLETE and the code is 2 as soon as one of them has no answer.
#   traps-crash.sh away <folder>
#       takes away what `start` made and is still there
#
# The control: with PLANTED=<turn> one write of the machine is left out in this turn, which has to come after the crash. Then
# the answer has to be 1, and to name this turn. Of more machines only the last one gets it, and the answer has to name that
# one alone. WAIT is how many seconds `end` waits for the last turn of all (600).
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/traps-crash.sh" >&2; exit 2; }
module=${MODULE:-/sys/module/virtax_host}
kept=$module/parameters/crash_kept
wakes=${WAKES:-/keep/raise/wakes.jsonl}
memory=512 # MiB of a machine

make() { # make <name> <disk> <folder> <turns> <turn with a write left out>
  local disk net machine
  net=$(vx network create --name "$1" --json | jq -r .id)
  disk=$(vx disk copy "$2" --json | jq -r .id)
  vx disk wait "$disk" > /dev/null
  # shellcheck disable=SC2016 # the machine's own shell reads this
  machine=$(vx machine create "$disk" --name "$1" --cpus 2 --memory "${memory}M" --net "eth0=$net" --wait --json -- sh -c \
    'python -I -c "$1" count "$2" "$3" > /traps.new && mv /traps.new /traps.txt; exec sleep infinity' across \
    "$(cat "$here/traps.py")" "$4" "$5" |
    jq -r .id)
  printf '%s\n' "$machine" "$disk" "$net" > "$3/made.txt"
}

start() {
  local at left all=${4:-1} planted=0
  [[ $all =~ ^[1-9][0-9]?$ ]] || usage
  [ "$(cat "${LOADED:-/sys/kernel/kexec_crash_loaded}")" = 1 ] || { echo 'no second Linux is loaded here' >&2; exit 2; }
  ! grep -q . "$kept" || { echo 'there are machines on this server' >&2; exit 2; }
  if [ "$all" -gt 1 ]; then
    left=$(raise status --json | jq -er '.region.left / 1048576 | floor') ||
      { echo 'raise status does not say yes, or not how much of the kept region is free' >&2; exit 2; }
    [ "$left" -ge $((all * memory + 1024)) ] || {
      echo "$all machines take $((all * memory)) MiB of the kept region and have to leave 1024 MiB free, and $left MiB are free" >&2
      exit 2
    }
  fi
  mkdir "$2"
  {
    uname -r
    sed -n 's/^model name.*: //p' /proc/cpuinfo | head -1
    echo "a hypervisor below this server: $(grep -c -m 1 '^flags.* hypervisor' /proc/cpuinfo || true)" # ignored: none is 0
    cat /proc/sys/kernel/random/boot_id
    echo "virtax_host $(cat "$module/srcversion")"
    sha256sum "$(command -v virtax-worker)" "$(command -v virtax-vmm)"
  } > "$2/where.txt"
  if [ "$all" = 1 ]; then
    make across "$1" "$2" "${3:-3000}" "${PLANTED:-0}"
  else
    for at in $(seq "$all"); do
      mkdir "$2/$at"
      [ "$at" != "$all" ] || planted=${PLANTED:-0}
      make "across-$at" "$1" "$2/$at" "${3:-3000}" "$planted"
    done
  fi
  for _ in $(seq 60); do
    # A machine per line, with how many of its processors a crash would write down.
    if [ "$(grep -c ' 2$' "$kept" || true)" = "$all" ]; then # ignored: none is 0
      cat "$kept" > "$2/kept.txt"
      # A file that is young when the server crashes is empty afterwards, this script too: then `end` would say nothing.
      sync
      if [ "$all" = 1 ]; then echo "$(names "$2") is protected: $(cat "$2/kept.txt")"; else
        echo "$all machines are protected: $(names "$2")"
      fi
      return
    fi
    sleep 0.5
  done
  echo "not all of this is protected: $(names "$2")" >&2
  exit 2
}

# The folders of the machines. One machine alone has none of its own.
places() {
  if [ -e "$1/made.txt" ]; then echo "$1"; else find "$1" -mindepth 2 -maxdepth 2 -name made.txt -printf '%h\n' | sort -V; fi
}

names() { local at; for at in $(places "$1"); do head -n 1 "$at/made.txt"; done | xargs; }

away() { # away <folder of a machine>
  local machine disk net
  { read -r machine; read -r disk; read -r net; } < "$1/made.txt"
  vx machine stop "$machine" --wait > /dev/null && vx machine remove "$machine" > /dev/null &&
    vx disk remove "$disk" > /dev/null && vx network remove "$net" > /dev/null && : > "$1/away"
}

all_away() {
  local at code=0
  for at in $(places "$1"); do [ -e "$at/away" ] || away "$at" || code=1; done
  return "$code"
}

left() { # left <folder>: there was no answer, and what is there may say why
  echo "The machine is left as it is, with its disk and its network. This takes them away: traps-crash.sh away $1"
  return 2
}

# What became of one machine, by <its folder> <the folder of all> <when the server crashed> <until when it is waited for>.
# It is called where a failure does not end the script, so each step here has to see to its own.
judged() {
  local machine code=0
  read -r machine < "$1/made.txt"
  # A machine that does not answer at all would hold the order for ever.
  until timeout 20 vx machine exec "$machine" -- cat /traps.txt > "$1/traps.txt" 2> /dev/null; do
    if [ "$SECONDS" -ge "$4" ]; then
      echo 'INCOMPLETE the machine did not come to its last turn. What it has written until now is in traps.new'
      timeout 20 vx machine exec "$machine" -- cat /traps.new > "$1/traps.new" 2> "$1/exec.txt" || cat "$1/exec.txt"
      left "$2"
      return
    fi
    sleep 2
  done
  python3 -I "$here/traps.py" across "$1/traps.txt" "$3" > "$1/said.txt" || code=$?
  cat "$1/said.txt"
  # Python ends with 1 as well when it breaks.
  case $code-$(grep -o -m 1 '^RIGHT\|^WRONG' "$1/said.txt") in 0-RIGHT | 1-WRONG) ;; *) left "$2"; return ;; esac
  away "$1" || echo "Not all of what the start made could be taken away: $(xargs < "$1/made.txt")"
  return "$code"
}

listed() { [ $# = 0 ] || printf '; %s' "$@"; }

end() {
  local at was crashed all one missed=() silent=() code last=$((SECONDS + ${WAIT:-600}))
  was=$(sed -n 4p "$1/where.txt")
  crashed=$(jq -r --arg was "$was" 'select(.boot == $was and .went_on) | .utc' "$wakes")
  jq -c --arg was "$was" 'select(.boot == $was)' "$wakes" > "$1/wake.jsonl"
  [ -n "$crashed" ] || { echo "INCOMPLETE nothing went on after a crash of the Linux $was"; left "$1"; return; }
  mapfile -t all < <(places "$1")
  for at in "${all[@]}"; do
    code=0 one="machine ${at##*/}, $(head -n 1 "$at/made.txt")"
    [ ${#all[@]} = 1 ] || echo "$one"
    judged "$at" "$1" "$crashed" "$last" || code=$?
    case $code in
      0) ;;
      1) missed+=("$one, in turn $(sed -n 's/^WRONG .* turn //p' "$at/said.txt" | sort -nu | xargs)") ;;
      *) silent+=("$one") ;;
    esac
  done
  [ ${#all[@]} != 1 ] || return "$code"
  one="${#missed[@]} of ${#all[@]} machines missed something$(listed "${missed[@]}")"
  if [ ${#silent[@]} != 0 ]; then
    echo "INCOMPLETE ${#silent[@]} of ${#all[@]} machines gave no answer$(listed "${silent[@]}"). $one"
    return 2
  fi
  [ ${#missed[@]} != 0 ] || { echo "RIGHT none of ${#all[@]} machines missed anything"; return; }
  echo "WRONG $one"
  return 1
}

case ${1:-}-$# in
  start-3 | start-4 | start-5) shift; start "$@" ;;
  end-2) end "$2" ;;
  away-2) all_away "$2" ;;
  *) usage ;;
esac
