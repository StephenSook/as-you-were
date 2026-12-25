#!/usr/bin/env bash
# Only on this branch. No crash is planted here. In normal service a machine of our build made pauses of seconds on some
# public computers, each 70 seconds, and that is how often raise-watch looks (run 51684849275, jobs 11 and 15). Is it that?
# One caller stays on one connection to one machine while beat_in.py takes parts of our build out and in again.
#
#   beat.sh <build> <folder> <word>...   the folder is new. Words: alone = a server with virtax as its makers publish it,
#                                        before or after ours; the others are the states of beat_in.py, for our build
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
build=$1 out=$2 up=${AYW_UP_SECONDS:-300} n=${SERVER_NUMBER:-1}
shift 2
mkdir "$out"
out=$(cd "$out" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" | tee -a "$out/log.txt"; }
# How often each processor of the server moves to another real one, each 30 seconds until the server ends (moves.py).
moves() {
  local process folder
  process=$(server show "$n" | sed -n 's/^pid=//p') folder=$(server show "$n" | sed -n 's/^folder=//p')
  while kill -0 "$process" 2> /dev/null; do python3 -I "$here/moves.py" count "$process" "$folder/qmp"; sleep 30; done
}
helpers=()
# shellcheck disable=SC2329 # traps call it
ends() {
  local one
  for one in "${helpers[@]}"; do kill "$one" 2> /dev/null || true; done # ignored: it may have ended by itself
  helpers=()
}
trap 'ends; [ -z "${clock:-}" ] || kill "$clock"; server down "$n" --hard' EXIT
python3 -I "$here/own_clock.py" > "$out/computer.txt" 2>&1 &
clock=$!

kind() { # kind <name> <state>...
  local what=$1 to=$out/$1 made machine address port value began=$SECONDS
  shift
  mkdir "$to"
  server down "$n" --hard > /dev/null 2>&1 || true # ignored: there may be none
  if [ "$what" = alone ]; then server up "$n" --fresh --virtax release --mem 8448 > "$to/server.txt" 2>&1
  else bash "$here/next.sh" ready "$n" "$build" > "$to/server.txt" 2>&1; fi
  address=$(server show "$n" | sed -n 's/^address=//p')
  value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  say "$what: the server is ready after $((SECONDS - began)) s, a machine is asked for"
  began=$SECONDS
  # shellcheck disable=SC2016 # the server puts these in
  made=$(server ssh "$n" "up=$up"'
    set -e -o pipefail
    program=$(cat)
    net=$(timeout 60 vx network create --name plain --json | jq -r .id)
    machine=$(timeout "$up" vx machine create "$(cat /root/python.disk)" --name plain --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    timeout 60 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address) \(.port)\""' < "$here/plain_guest.py" 2>> "$to/server.txt") || {
    say "$what: NO MACHINE within $up s"
    return 1
  }
  read -r machine address port <<< "$made"
  python3 -I "$here/plain.py" ask "$address" "$port" "$up" "$to/start.jsonl" "$value" --again || {
    say "$what: NO ANSWER of its program within $up s more"
    return 1
  }
  say "$what: first answer after $((SECONDS - began)) s"
  moves > "$to/moves.txt" 2>&1 &
  helpers+=($!)
  python3 -I "$here/plain.py" ask "$address" "$port" 7200 "$to/caller.jsonl" "$value" &
  helpers+=($!)
  # It logs in only at a silence of 15 seconds.
  ONLY_SILENT=yes bash "$here/silent.sh" "$n" "$machine" "$to/caller.jsonl" 7200 "$to" "$address" "$port" silence > "$to/silent.txt" 2>&1 &
  helpers+=($!)
  if [ "$what" = alone ]; then
    # The same login with nothing to do, so that the clock's lines and the login itself are there too.
    # shellcheck disable=SC2016 # for the server's own shell
    server ssh "$n" 'python3 -I -u -c "
import time
print(f\"{time.monotonic():.4f} STATE alone\")
for _ in range(240): print(f\"{time.monotonic():.4f} U 0 0 0\"); time.sleep(1)
print(f\"{time.monotonic():.4f} END alone\")"' < /dev/null
  else
    server ssh "$n" "BEAT_SCALE=${BEAT_SCALE:-1} python3 -I -u -c \"\$(cat)\" $*" < "$here/beat_in.py"
  fi 2> "$to/inside-errors.txt" | python3 -I -u -c '
import sys, time
for line in sys.stdin: print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW), line, end="", flush=True)' > "$to/inside.txt"
  say "$what: done after $((SECONDS - began)) s"
}

words=() code=0
for word in "$@"; do [ "$word" = alone ] || words+=("$word"); done
one() { # not "kind || ...": then the shell would go on after a line of it that failed
  set +e
  (set -e; trap ends EXIT; kind "$@")
  local rc=$?
  set -e
  [ "$rc" = 0 ] || { code=1; say "$1 BROKE OFF with $rc. The last lines of its server:"; tail -n 20 "$out/$1/server.txt" "$out/$1/inside-errors.txt" | tee -a "$out/log.txt"; }
}
[ "$1" != alone ] || one alone
one ours "${words[@]}"
[ "${*: -1}" != alone ] || one alone
exit "$code"
