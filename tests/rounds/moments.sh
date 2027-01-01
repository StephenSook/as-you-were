#!/usr/bin/env bash
# The server's Linux crashes in one of two moments, with our build and one machine on the server of tests/qemu/server.sh. What a round is
# worth stands in moments.py. results/moments/README.md says how a series of them was played, and where its plan is.
#
#   start   while the machine starts its program for the first time: its init has the order, and the worker has waited 20 s for the
#           answer, and AFTER seconds more. So that this lasts long enough to be met, QEMU lets the server read only SLOW bytes a
#           second from its drive, from before the machine is ordered until STILL seconds after the crash: 800,000, as in
#           results/started-twice, and 20. A drive that is slow does not get fast because its server crashed
#   back    a second time, while the second Linux is on its way back with the machine: it has started the storage server AFTER seconds
#           ago, and the machine does not run yet. No second Linux is loaded then
#
#   moments.sh run <n> <folder> start|back <build> [--no-crash]   one round on server <n>, raw output into the new folder. The server's
#                              disk is thrown away and starts from the installed state. The build is "release" for the one that
#                              release.txt in tests/qemu names, or a folder with what release.sh packs, unpacked. With --no-crash
#                              nothing is planted, for "start" only: then the round has no verdict, and its files show a usual start
#   moments.sh check <folder>...   what the raw output of these rounds shows, counted again from the files
#
# Exit code: 0 the machine went on and its program was started once, 1 not, 2 the round has no verdict.
set -euo pipefail

after=${AFTER:-0}
up=${AYW_UP_SECONDS:-900} # how long a machine may take until it runs or answers, in seconds, before a crash and after it
slow=${SLOW:-800000}      # bytes a second
still=${STILL:-20}
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=/dev/null
. "$here/../qemu/common.sh"
server() { bash "$here/../qemu/server.sh" "$@"; }
moments() { python3 -I "$here/moments.py" "$@"; }
trap '' PIPE # whoever reads this may be gone, and the server is taken down all the same
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2 || true; } # ignored: as above
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/moments.sh" >&2; exit 2; }
ahead() { # ahead <n>: how many seconds the clock of the server is before the one here
  python3 -I -c 'import subprocess, sys, time
with subprocess.Popen(sys.argv[1:], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as asks:
    print(round(float(asks.stdout.readline()) - time.time(), 3))' bash "$here/../qemu/server.sh" ssh "$1" date +%s.%N
}
nanoseconds() { python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))'; }
known='{}' # what is known of a round, for its meta.json. "broke_off" is in it as long as it is not over
# shellcheck disable=SC2016 # jq puts these in
knows() { known=$(jq -c --arg key "$1" --arg value "$2" '. + {($key): $value}' <<< "$known"); }
# shellcheck disable=SC2016 # as above
counts() { known=$(jq -c --arg key "$1" --argjson value "$2" '. + {($key): $value}' <<< "$known"); } # the same with a value in JSON
forgets() { known=$(jq -c "del(.$1)" <<< "$known"); }
others=() # what runs beside the round

ends() { # ends <n> <folder> <from byte>: every round ends here, also one that broke off
  local code=0 one
  trap - EXIT
  exec 5>&-
  for one in "${others[@]}"; do kill "$one" 2> /dev/null || true; done # ignored: it may have ended by itself
  server down "$1" --hard || say "server $1 could not be taken down, it still runs"
  for one in "${others[@]}"; do wait "$one" || true; done # ignored: how it ended is in its file
  # Taken out as plain.sh does it: the hashes of Linux' own certificates and the names of the programs with a profile.
  server console "$1" --from "$3" 2> /dev/null |
    sed -E "s/(X\.509 cert '.*: )[0-9a-f]{40}'/\1(hash)'/; s/(operation=\"profile_load\".* name=)\"[^\"]*\"/\1\"(name)\"/" \
      > "$2/console-1.txt" || true # ignored: a server that never ran has none, and the round has no verdict then
  for one in console-1 worker program; do
    [ ! -f "$2/$one.txt" ] || { clean < "$2/$one.txt" > "$2/clean" && mv "$2/clean" "$2/$one.txt"; }
  done
  server faults "$1" --from "$3" > "$2/faults.txt" 2> /dev/null || true # ignored: what it found is in the file
  jq . <<< "$known" > "$2/meta.json"
  (cd "$2" && shopt -s nullglob && sha256sum -- *.jsonl *.txt meta.json > SHA256SUMS)
  moments check "$2" || code=$?
  exit "$code"
}

clean() { # without addresses, without colours and without the \r of a serial line
  sed -E 's/\x1b\[[0-9;]*m//g; s/\r//g; s/([0-9]{1,3}\.){3}[0-9]{1,3}/(address)/g; s/\b([0-9a-f]{2}:){5}[0-9a-f]{2}\b/(address)/gI
    s/\b([0-9a-f]{1,4}:){7}[0-9a-f]{1,4}\b/(address)/gI; s/\b([0-9a-f]{1,4}:){1,6}(:[0-9a-f]{1,4}){1,6}\b/(address)/gI'
}
of_server() { # of_server <n> <seconds> <commands>: what they say. A server that does not answer any more says how the login ended
  { timeout -k 5 "$2" bash "$here/../qemu/server.sh" ssh "$1" "$3" 2>&1 < /dev/null || echo "--- it ended with $?"; } | clean
}
phase() { of_server "$1" 30 "vx machine get $2 --json | jq -r .phase"; } # phase <n> <machine>

run() {
  [ -n "${AYW_SESSION:-}" ] || exec bash "$here/../qemu/server.sh" session "$1" bash "$here/moments.sh" run "$@"
  local n=$1 out=$2 kind=$3 build=$4 calm=${5:-} from address folder made machine port before booted value said asked='' ours virtax asks wait crash
  case $kind:$calm in start: | back: | start:--no-crash) ;; *) usage ;; esac
  [ "$build" = release ] || [ -f "$build/manifest.json" ] || { echo "$build has no manifest.json, so it is no build of release.sh" >&2; exit 2; }
  trap '[ $? = 0 ] || exit 2' EXIT
  mkdir "$out"
  server down "$n"
  from=$(server console "$n" --size 2> /dev/null || echo 0)
  knows kind "$kind"
  counts up_seconds "$up"
  knows utc "$(date -u +%FT%TZ)"
  knows tree "$(bash "$here/which-tree.sh")"
  knows processor "$(sed -n '/^model name/ {s/^[^:]*: //p;q}' /proc/cpuinfo)"
  knows broke_off 'the server was not made, or virtax did not start on it'
  # shellcheck disable=SC2064 # these very values
  trap "$(printf '%q ' ends "$n" "$out" "$from")" EXIT
  [ "$build" != release ] || build=$(bash "$here/../qemu/image.sh" ours)
  ours=$(jq -c --arg sum "$(sha256sum < "$build/manifest.json" | cut -d' ' -f1)" '{commit, manifest_sha256: $sum}' "$build/manifest.json")
  counts ours "$ours"
  bash "$here/next.sh" ready "$n" "$build"
  address=$(server show "$n" | sed -n 's/^address=//p') folder=$(server show "$n" | sed -n 's/^folder=//p')

  before=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id)
  # The clock of the machine is that of its server, and the crash is ordered by the one of this computer.
  counts clock_ahead "$(ahead "$n")"
  counts after "$after"
  value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  knows server_boot_before "$before"
  knows value "$value"
  knows broke_off 'virtax did not make the network, the machine or its port'
  # From before the machine is ordered: what the worker says is read here while it says it, or the crash would take the end of it.
  bash "$here/../qemu/server.sh" ssh "$n" 'journalctl -f -n 0 -u virtax-worker -o short-monotonic --no-pager' > "$out/worker.txt" 2> /dev/null < /dev/null &
  others+=($!)
  if [ "$kind" = start ]; then
    # A login takes seconds while the drive is held, so the one that crashes the server is there before that, and waits for a line.
    mkfifo "$folder/go-$$"
    if [ -z "$calm" ]; then
      bash "$here/../qemu/server.sh" ssh "$n" 'echo ready; read -r _ && echo c > /proc/sysrq-trigger' < "$folder/go-$$" > "$folder/ready-$$" 2> /dev/null &
      others+=($!)
      exec 5> "$folder/go-$$" # as long as this is open the login goes on waiting
      for _ in $(seq 60); do ! grep -q ready "$folder/ready-$$" || break; sleep 0.5; done
      grep -q ready "$folder/ready-$$"
    fi
    say "from now on the server reads $slow bytes a second from its drive"
    moments hold "$folder" "$slow"
    counts bytes_a_second "$slow"
    counts slow_after_the_crash "$still"
  fi
  # shellcheck disable=SC2016 # the server puts these in
  made=$(server ssh "$n" '
    set -e -o pipefail
    program=$(cat)
    net=$(timeout 60 vx network create --name moments --json | jq -r .id)
    machine=$(timeout 120 vx machine create "$(cat /root/python.disk)" --name moments --cpus 2 --memory 512M --net "eth0=$net" --json \
      -- python -I -c "$program" | jq -r .id)
    port=$(timeout 60 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r .port)
    echo "$machine $port $(vx version | head -1)"' < "$here/moments_guest.py")
  read -r machine port virtax <<< "$made"
  say "machine $machine is ordered"
  knows machine "$machine"
  knows virtax "$virtax"

  if [ "$kind" = start ]; then
    knows broke_off "the worker said nothing of the order to the machine's init"
    said=0 crash=()
    [ -n "$calm" ] || crash=("$folder" "$(server console "$n" --size)" "$folder/go-$$")
    moments late "$out/worker.txt" "$machine" "$up" "$after" "$out/late.jsonl" "${crash[@]}" || said=$?
    [ "$said" != 1 ] || { knows not_hit "init had answered before the worker had waited 20 s and $after s more"; forgets broke_off; exit; }
    [ "$said" != 3 ] || knows broke_off 'the server did not panic as it was ordered to'
    [ "$said" = 0 ] || exit 2
    asked=$(sed -n 's/^{"ns": \([0-9]*\),.*"ordered".*/\1/p' "$out/late.jsonl")
    [ -z "$asked" ] || say "planted crash: init had the order to start the program, and had not answered it for 20 s and $after s more"
  else
    # Its program needs a moment until it listens. This connection hands no value over.
    knows broke_off "the machine gave no answer within $up seconds"
    python3 -I "$here/plain.py" ask "$address" "$port" "$up" "$out/start.jsonl" "$value" --again
    knows broke_off 'the machine did not go on answering before the crash'
    python3 -I "$here/plain.py" ask "$address" "$port" $((2 * up + 300)) "$out/caller.jsonl" "$value" &
    others+=($!)
    python3 -I "$here/plain.py" wait "$out/caller.jsonl" "$value" "$up" 40
    say 'the caller is connected, and the machine writes each of its questions on its disk before it answers'
    moments second "$folder" "$(server console "$n" --size)" 120 "$after" "$out/second.jsonl" &
    others+=($!)
    knows broke_off 'the server did not panic as it was ordered to'
    said=$(server crash "$n" --boot "$before")
    asked=$(sed -n 's/^asked_ns=//p' <<< "$said")
    say 'planted crash'
  fi
  counts planted "$([ -n "$calm" ] && echo 0 || echo 1)"
  counts crash_ns "${asked:-$(nanoseconds)}"
  if [ "$kind" = start ]; then
    if [ -z "$calm" ]; then
      { sleep "$still"; moments hold "$folder" 0; } &
      others+=($!)
    fi
  else
    knows not_hit 'the second panic did not come: second.jsonl says what was seen'
    forgets broke_off
    wait "${others[-1]}" || exit
    forgets not_hit
    say 'a second crash, before the machine ran again'
  fi

  knows broke_off 'it broke off after the crash'
  sleep 2 # for a moment the dying Linux still answers, see plain.py
  python3 -I "$here/plain.py" ask "$address" "$port" "$up" "$out/after.jsonl" "$value" --again &
  asks=$!
  others+=("$asks")
  # A server that gives no login any more is no gap in the round. Then the caller's file says what became of the machine.
  booted=''
  if server wait "$n"; then booted=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id) || true; fi # ignored: it stays empty then
  knows server_boot_after "$booted"
  # What the machine's program writes, from now on: when it ends, the machine ends too, and virtax has no log of it any more.
  bash "$here/../qemu/server.sh" ssh "$n" "until timeout 1800 vx machine logs $machine --follow; do sleep 1; done" > "$out/program.txt" 2>&1 < /dev/null &
  others+=($!)
  if [ "$kind" = start ]; then
    # A second start of the program comes with the worker's next order to init, so that one has to be over.
    # shellcheck disable=SC2016 # the server puts these in
    of_server "$n" $((up + 30)) "up=$up machine=$machine"'
      until journalctl -b -u virtax-worker --no-pager | grep -q "init began what the machine runs.*$machine"; do
        [ "$SECONDS" -lt "$up" ] || break
        sleep 2
      done'
    [ -z "$calm" ] || moments hold "$folder" 0
    # A machine that has ended does not answer any more, and nobody has to wait for that.
    while kill -0 "$asks" 2> /dev/null && [ "$(phase "$n" "$machine")" != stopped ]; do sleep 5; done
    kill "$asks" 2> /dev/null || true # ignored: it may have ended by itself
    wait "$asks" || true # ignored: what it heard is in its file
    say 'a second start needs a moment until it finds the port taken'
    sleep 60
    wait=$up
    [ "$(phase "$n" "$machine")" = running ] || wait=20
    python3 -I "$here/plain.py" ask "$address" "$port" "$wait" "$out/end.jsonl" "$value" --again || say 'at the end the machine gives no answer'
  else
    wait "$asks" || say "no new connection was answered within $up seconds"
    # As plain.sh: mostly the old connection is reset by now. Else this waits for as long as its silence has to be.
    for _ in $(seq 125); do
      kill -0 "${others[1]}" 2> /dev/null || break
      sleep 1
    done
  fi
  knows phase "$(phase "$n" "$machine")"
  # shellcheck disable=SC2016 # the server puts these in
  of_server "$n" 300 "machine=$machine"'; v() { printf "\n=== %s\n" "$*"; timeout 40 "$@" 2>&1 || echo "--- ended with $?"; }
    v uname -r
    v cat /proc/cmdline
    v vx machine get "$machine"
    for log in /run/raise/steps.txt /run/raise/why /keep/raise/wakes.jsonl /keep/raise/went.json /var/lib/virtax/worker/ended.json /var/lib/virtax/raised/last.json; do
      [ ! -e "$log" ] || v tail -c 20000 "$log"
    done
    v journalctl -b -u virtax-worker -o short-monotonic --no-pager -n 400
    for log in /run/virtax/vmm/*.log; do v tail -c 20000 "$log"; done
    v vx machine exec "$machine" --no-terminal -- dmesg
    v /usr/lib/raise/raise status' > "$out/server.txt"
  if [ "$kind" = start ] && ! grep -q '"end": "answered"' "$out/end.jsonl"; then
    say 'the machine is started again by hand, so that its disk can say how often the program was started before'
    of_server "$n" 60 "vx machine start $machine" >> "$out/server.txt"
    python3 -I "$here/plain.py" ask "$address" "$port" "$up" "$out/again.jsonl" "$value" --again || say 'it does not answer'
  fi
  forgets broke_off
}

case ${1:-}:$# in
  run:5 | run:6) shift; run "$@" ;;
  check:1) usage ;;
  check:*) shift; moments check "$@" || exit ;;
  *) usage ;;
esac
