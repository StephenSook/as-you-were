#!/usr/bin/env bash
# The main control: a machine on unchanged virtax, its server panics for real and starts again in the normal way. Which
# release of virtax: tests/qemu/virtax.txt.
# What has to come out: the caller's connection is reset or stays silent, the machine started from zero, the value in its memory is lost.
# And the same round with our build: the same machine, the same caller and the same crash. There all three have to be kept.
#
#   plain.sh run <n> <folder> [--no-crash]   one round on server n of tests/qemu/server.sh, raw output into the new folder.
#                                            The server's disk is thrown away and starts from the installed state.
#                                            With --no-crash nothing is planted: then the check has to say "kept".
#                                            Until it ends nobody else can touch this server.
#   plain.sh run <n> <folder> --ours <build>   with our build of virtax: "release" for the one that release.txt in
#                                            tests/qemu names, or a folder with what release.sh packs, unpacked
#   plain.sh check <folder>...               what the raw output of these rounds shows, counted again from the files
#
# So that a processor of the machine that stands still is seen, each of them and each queue of its card is asked too (deaf.py):
# before the crash, and 5, 60 and 66 seconds after the machine is back. Other times are in AYW_LOOKS.
#
# With our build the first caller goes on asking for some seconds after the machine is back. With AYW_ASK_SECONDS it does so until
# at least that long after the crash, and the processors are looked at twice more at the end of that. It is judged like any other round.
#
# Exit code: 0 as it has to be (after a crash everything was lost, with our build or without a crash nothing was), 1 not, 2 a
# round is not complete, 3 a round is invalid: the server died of the computer under it (server.sh faults), which says nothing
# about virtax. The highest one of all rounds is given. The last lines count them, those with each release of virtax by themselves.
set -euo pipefail

# How long a machine may take until it runs, and its program until it answers. Usually both are there after 10 seconds. On
# a computer that is a virtual one itself each can take a minute, with a server in it and a machine in that.
up=${AYW_UP_SECONDS:-300}
why=                      # why a round broke off, where that is known
ours=null                 # what our build was made from, in a round with it
known={}                  # what else plain.py has to know of a round that ends early
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=/dev/null
. "$here/../qemu/common.sh"
server() { bash "$here/../qemu/server.sh" "$@"; }
# Whoever started this may be gone before it ends. Then nobody reads these lines, and the server is taken down all the same.
trap '' PIPE
say() { printf 'round: %s\n' "$*" >&2 || true; } # ignored: whoever reads this may be gone. try.py goes by the beginning of these lines
# Whoever shows a round to others goes on by a key: AYW_STEP is the number of a pipe, and each line that comes out is one part.
# When the pipe ends, so does the round.
next() { [ -z "${AYW_STEP:-}" ] || { say "next: $1"; read -r _ <&"$AYW_STEP"; }; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/plain.sh" >&2; exit 2; }
nanoseconds() { python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))'; }

console() { # console <n> <from byte> <file>
  # Addresses are taken out, and the hashes of the certificates in Linux: they are public, but look like keys to a scanner.
  # So are the names of the programs for which Ubuntu loads a profile: they have nothing to do with this.
  # Apart from that the console is kept as it came.
  server console "$1" --from "$2" | tr -d '\r' |
    sed -E "s/([0-9]{1,3}\.){3}[0-9]{1,3}/(address)/g; s/(X\.509 cert '.*: )[0-9a-f]{40}'/\1(hash)'/; s/(operation=\"profile_load\".* name=)\"[^\"]*\"/\1\"(name)\"/" > "$3"
}

# A machine did not go on: one of our build after a crash, or any before one. Its server is still there and knows more than the
# caller, so it is asked before it is taken down. Nothing in here is judged. The server may be slow, or not answer at all, so
# each question has an end. The log of the machine's monitor comes first: whoever asks the machine can change what stands in it.
# shellcheck disable=SC2016 # the server puts in what stands in these
ask_once_more() { # ask_once_more <n> <folder> <machine> <address> <port>
  local each=$((up / 30 + 1))
  local v="each=$each machine=$3"'; v() { printf "\n=== %s\n" "$*"; timeout -k 1 "$each" "$@" 2>&1 || echo "--- ended with $?"; }'
  say 'the machine did not go on as it was. What its server says about it is kept with the round'
  of_server "$1" $((20 * each)) "$v"'
    v cat /proc/uptime /proc/loadavg
    v ip -s link
    for log in /run/virtax/vmm/*.log /run/raise/steps.txt /run/raise/net.txt /run/raise/storage.txt /run/raise/living /run/raise/why \
      /keep/raise/wakes.jsonl /keep/raise/went.json /var/lib/virtax/worker/ended.json /var/lib/virtax/raised/last.json; do
      [ ! -e "$log" ] || v tail -c 200000 "$log"
    done
    for unit in virtax-ingress virtax-worker virtax-storage virtax-control; do
      v journalctl -b -u "$unit" -o short-monotonic --no-pager -n 4000
    done' > "$2/lost-1-server.txt"
  python3 -I "$here/plain.py" ask "$4" "$5" $((each + 10)) "$2/lost-2-caller.jsonl" '' --again || true # ignored: its file says so
  of_server "$1" $((5 * each)) "$v"'
    v cat /proc/sys/kernel/random/boot_id
    v vx machine get "$machine" --json
    v vx machine exec "$machine" -- cat /proc/sys/kernel/random/boot_id
    v vx machine exec "$machine" -- cat /proc/uptime /proc/interrupts' > "$2/lost-3-machine.txt"
}
of_server() { # of_server <n> <seconds> <commands>: what they say, without addresses and without colours
  { timeout -k 5 "$2" bash "$here/../qemu/server.sh" ssh "$1" "$3" 2>&1 < /dev/null || echo "--- the server ended this with $?"; } |
    sed -E 's/\x1b\[[0-9;]*m//g; s/([0-9]{1,3}\.){3}[0-9]{1,3}/(address)/g; s/\b([0-9a-f]{2}:){5}[0-9a-f]{2}\b/(address)/gI
      s/\b([0-9a-f]{1,4}:){7}[0-9a-f]{1,4}\b/(address)/gI; s/\b([0-9a-f]{1,4}:){1,6}(:[0-9a-f]{1,4}){1,6}\b/(address)/gI'
}

early() { # early <n> <folder> <from byte>: a round that broke off is kept and counted too
  local code=0
  # First of all the server, or a full disk would leave it running.
  [ -z "${caller:-}" ] || kill "$caller" ${looker:+"$looker"} 2> /dev/null || true  # ignored: they may have ended by themselves
  server down "$1" --hard || say "the server $1 could not be taken down, it still runs"
  # It says within a second how its connection stood, and without that its file is not whole.
  [ -z "${caller:-}" ] || wait "$caller" || true  # ignored: how it ended is in its file
  if server console "$1" --size > /dev/null 2>&1; then
    console "$1" "$3" "$2/console-1.txt" || true  # ignored: a round that broke off is kept as far as it goes, and check below judges what is there
    server faults "$1" --from "$3" > "$2/faults.txt" || true  # ignored: a round that broke off is kept as far as it goes, and check below judges what is there
  else # it never ran, and what was said before this says why
    : > "$2/console-1.txt"
    : > "$2/faults.txt"
  fi
  jq -n -c --arg why "$why" --argjson ours "$ours" --argjson known "$known" --arg processor "$(sed -n '/^model name/ {s/^[^:]*: //p;q}' /proc/cpuinfo)" \
    '{broke_off: (if $why == "" then true else $why end), processor: $processor} + $known + if $ours == null then {} else {ours: $ours} end' > "$2/meta.json"
  (cd "$2" && shopt -s nullglob && sha256sum -- *.jsonl *.txt meta.json > SHA256SUMS)
  check "$2" || code=$?
  exit "$code"
}

# The caller has to get so many right answers (1) before anything is planted.
before_the_crash() { # before_the_crash <n> <folder> <machine> <address> <port> <value> [<answers>]
  python3 -I "$here/plain.py" wait "$2/caller.jsonl" "$6" "$up" "${7:-1}" && return
  ask_once_more "$1" "$2" "$3" "$4" "$5" || true # ignored: it changes nothing about the round
  exit 2
}

# Whether the first caller goes on getting answers until so long after the crash. Its whole file is read each time, so not often.
goes_on() { # goes_on <file> <value> <crash in ns> <seconds>
  while [ $((($(nanoseconds) - $3) / 1000000000)) -lt "$4" ]; do
    sleep 5
    kill -0 "$caller" 2> /dev/null || return 1
    # A machine that is silent for a while and then goes on is asked to the end. How long it was silent is in the file.
    python3 -I "$here/plain.py" wait "$1" "$2" 125 1 $(($(nanoseconds) - 5000000000)) || return 1
  done
}

run() {
  [ -n "${AYW_SESSION:-}" ] || exec bash "$here/../qemu/server.sh" session "$1" bash "$here/plain.sh" run "$@"
  local n=$1 out=$2 calm='' build='' address machine at port took virtax value before after asked from start planted said made
  local mute='' seconds=$((3 * up + 200)) tree panic=null
  local limit=$((2 * up)) seen=0 second='' code=0 every looks=${AYW_LOOKS:-5 60 66} longer=0
  # So long it asks at most: it is told to stop below. Who explains something meanwhile has an hour for it.
  [ -z "${AYW_STEP:-}" ] || seconds=$((seconds + 3600))
  case ${3:-}:$# in
    :2) ;;
    --no-crash:3) calm=yes seconds=20 looks='0 5' ;;
    --ours:4)
      build=$4
      [ "$build" = release ] || [ -f "$build/manifest.json" ] || { echo "$build has no manifest.json, so it is no build of release.sh" >&2; exit 2; }
      [ "$build" = release ] || build=$(cd "$build" && pwd)
      ;;
    *) usage ;;
  esac
  if [ -n "$build" ] && [ -n "${AYW_ASK_SECONDS:-}" ]; then
    [[ $AYW_ASK_SECONDS =~ ^(0|[1-9][0-9]{0,3})$ ]] || { echo "AYW_ASK_SECONDS is no number of seconds up to 9999: $AYW_ASK_SECONDS" >&2; exit 2; }
    longer=$AYW_ASK_SECONDS
    seconds=$((seconds + longer))
    [ "$longer" -le 72 ] || looks+=" $longer $((longer + 6))"
  fi
  # What ends from here to the next trap is no round, and 1 would say that one was whole.
  trap '[ $? = 0 ] || exit 2' EXIT
  tree=$(bash "$here/which-tree.sh")
  mkdir "$out"
  server down "$n"
  start=$(server console "$n" --size 2> /dev/null || echo 0)
  # shellcheck disable=SC2064 # these very values
  trap "$(printf '%q ' early "$n" "$out" "$start")" EXIT
  why='the server was not made, or virtax did not start on it'
  if [ -n "$build" ]; then
    next 'A server starts, a virtual computer with Linux 7.0 and with our build of virtax. It sets memory aside, and has a second Linux ready in it'
    [ "$build" != release ] || build=$(bash "$here/../qemu/image.sh" ours)
    ours=$(jq -c --arg sum "$(sha256sum < "$build/manifest.json" | cut -d' ' -f1)" '{commit, manifest_sha256: $sum}' "$build/manifest.json")
    bash "$here/next.sh" ready "$n" "$build"
    # An older build is helped by next.sh with a unit of the test, and a round has to say which of the two it was.
    ours=$(jq -c --arg unit "$(server ssh "$n" systemctl show -P FragmentPath raise-arm.service)" '. + {armed_by: $unit}' <<< "$ours")
    limit=300
  else
    next 'A server starts, a virtual computer with Linux 7.0 and with virtax as its makers publish it'
    server up "$n" --fresh --virtax release
  fi
  why=
  address=$(server show "$n" | sed -n 's/^address=//p')

  next 'virtax starts a machine on it. Its program counts, and answers whoever asks over TCP'
  # Without the limit a machine that never comes up would hold the round for ever.
  # shellcheck disable=SC2016 # the server puts these in
  made=$(server ssh "$n" "up=$up"'
    set -e -o pipefail
    program=$(cat)
    net=$(timeout 30 vx network create --name plain --json | jq -r .id)
    read -r from _ < /proc/uptime
    machine=$(timeout "$up" vx machine create "$(cat /root/python.disk)" --name plain --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id) || { [ $? != 124 ] || exit 90; exit 1; }
    read -r to _ < /proc/uptime
    at=$(timeout 30 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"\(.address) \(.port)\"")
    every=$(timeout 30 vx port allocate ports tcp --to "$machine:eth0:8081" --json | jq -r .port)
    echo "$machine $at $every $((10#${to/./} - 10#${from/./})) $(vx version | head -1)"' \
    < <(cat "$here/deaf_guest.py"; echo 'beside(8081)'; cat "$here/plain_guest.py")) || {
    case $? in
      90) why="the machine was not up after $up seconds" ;;
      *) why='virtax did not make the network, the machine or the port' ;;
    esac
    exit 2
  }
  read -r machine at port every took virtax <<< "$made"
  [ "$at" = "$address" ] || { echo 'the public port is at another address than the server' >&2; exit 2; }

  value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  # Here and not shortly before the crash: a login needs the processors that the machine needs for its answers. So the server
  # is told here too that it shall restart after its panic, when nothing else helps it up.
  before=$(server ssh "$n" "$([ -n "$build$calm" ] || echo 'sysctl -qw kernel.panic=2;') cat /proc/sys/kernel/random/boot_id")
  # Its program needs a moment until it listens. This connection hands no value over.
  why="the machine runs, but its program gave no answer within $up seconds"
  python3 -I "$here/plain.py" ask "$address" "$port" "$up" "$out/start.jsonl" "$value" --again
  why=
  next 'A caller outside opens one connection to the machine, and gives it a value that is kept in memory only'
  # From here until the crash is ordered a machine that falls silent does so by itself, and plain.py has a word for that.
  why='the machine did not go on answering before the crash'
  known=$(jq -n -c --arg value "$value" --arg virtax "$virtax" '{no_crash: true, value: $value, virtax: $virtax}')
  python3 -I "$here/plain.py" ask "$address" "$port" "$seconds" "$out/caller.jsonl" "$value" &
  caller=$! # not a local one: early() has to know it, and what is local is gone when a command that failed ends the round
  before_the_crash "$n" "$out" "$machine" "$address" "$port" "$value"
  say 'the caller is connected, and hands over a value that the machine keeps in memory only'
  # What does not go on before the crash is not the crash's. This takes 5 seconds.
  python3 -I "$here/deaf.py" ask "$address" "$every" "$out/deaf.jsonl" 0 5 || mute=yes
  before_the_crash "$n" "$out" "$machine" "$address" "$port" "$value" 40
  if [ -n "$mute" ]; then
    why='the machine answered its caller, and at its other port it answered nothing before the crash'
    exit 2
  fi
  why='' known='{}'
  if [ -n "$calm" ]; then
    planted=0 asked=$(nanoseconds) from=$(server console "$n" --size)
    sleep 5
  else
    if [ -n "$build" ]; then
      next "The server's Linux panics, for real. The second Linux in its memory has to take over"
    else
      next "The server's Linux panics, for real. Nothing helps it up but its own restart"
    fi
    said=$(server crash "$n" --boot "$before")
    planted=1
    asked=$(sed -n 's/^asked_ns=//p' <<< "$said") panic=$(sed -n 's/^panic_after_ns=//p' <<< "$said") from=$(sed -n 's/^console_from=//p' <<< "$said")
    say "planted crash: $(server console "$n" --from "$from" | tr -d '\r' | sed -n 's/.*\(Kernel panic.*\)/\1/p' | sed -n 1p)"
    sleep 2 # for a moment it still answers, see plain.py
  fi
  why="no new connection was answered within $limit seconds after the crash"
  python3 -I "$here/plain.py" ask "$address" "$port" "$limit" "$out/after.jsonl" "$value" --again || {
    # With virtax alone this says nothing: its server may be slow to start. With our build it is what must not happen, and it
    # counts. Not when somebody stopped the caller before its time.
    [ -z "$build" ] || [ $((($(nanoseconds) - asked) / 1000000000)) -lt "$limit" ] ||
      known=$(jq -n -c --arg value "$value" --argjson crash "$asked" --argjson seconds "$limit" '{unanswered: $seconds, crash_ns: $crash, value: $value}')
    [ "$known" = '{}' ] || ask_once_more "$n" "$out" "$machine" "$address" "$port" || true # ignored: it changes nothing about the round
    exit 2
  }
  why=
  say 'a new connection is answered'
  # shellcheck disable=SC2086 # several words. What it finds is in its file, and check reads that
  python3 -I "$here/deaf.py" ask "$address" "$every" "$out/deaf.jsonl" $looks &
  looker=$!
  if [ -n "$build" ]; then
    # Which Linux it is now, and then the old caller goes on for a while. So what it hears from here on comes through this one.
    why='the machine answers after the crash, but nothing can log in to the server'
    server wait "$n"
    second=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id)
    seen=$(nanoseconds)
    why=
    # When it hears nothing, it is treated as the one of the control: see below. On a slow computer it may only hear less, and
    # one that is to be asked for longer is not given up for that.
    if { python3 -I "$here/plain.py" wait "$out/caller.jsonl" "$value" 30 40 "$seen" || [ "$longer" != 0 ]; } &&
      goes_on "$out/caller.jsonl" "$value" "$asked" "$longer"; then kill "$caller"; fi
  fi
  # Mostly the old one is reset by now. Where it is not, this waits for as long as its silence has to be (plain.py, SILENCE).
  for _ in $(seq 125); do
    kill -0 "$caller" 2> /dev/null || break
    sleep 1
  done
  kill "$caller" 2> /dev/null || true # ignored: it may have ended by itself
  wait "$caller"
  say 'the old connection has ended'
  wait "$looker" || true # ignored: a look without an answer is in its file
  server wait "$n"
  after=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id)

  [ "$(bash "$here/which-tree.sh")" = "$tree" ] || tree="$tree, and it changed during the round"
  console "$n" "$from" "$out/console-1.txt"
  server faults "$n" --from "$start" > "$out/faults.txt" || [ $? = 3 ]
  server ssh "$n" "jq -n --arg kernel \"\$(uname -r)\" --arg virtax \"\$(vx version | head -1)\" \
    --arg processor \"\$(lscpu | sed -n 's/^Model name: *//p')\" --argjson machine \"\$(vx machine get $machine --json)\" \
    '{kernel: \$kernel, virtax: \$virtax, processor: \$processor, phase_after: \$machine.phase}'" |
    jq --arg value "$value" --argjson crash "$asked" --argjson panic "$panic" --argjson planted "$planted" --arg before "$before" --arg after "$after" \
      --argjson took "$took" --argjson longer "$longer" --argjson ours "$ours" --argjson seen "$seen" --arg second "$second" --arg utc "$(date -u +%FT%TZ)" --arg tree "$tree" \
      '. + {utc: $utc, tree: $tree, planted: $planted, crash_ns: $crash, value: $value, server_boot_before: $before, server_boot_after: $after, looks: "deaf.jsonl",
         up_seconds: ($took / 100)}
      + if $longer == 0 then {} else {ask_seconds: $longer} end
      + if $panic == null then {} else {panic_after_ns: $panic} end
      + if $ours == null then {} else {ours: $ours, second_boot: $second, second_boot_seen_ns: $seen} end' > "$out/meta.json"
  (cd "$out" && sha256sum -- *.jsonl *.txt meta.json > SHA256SUMS)
  # The round is complete, and stays what it is when this is stopped from here on. Then only the server has to go down.
  # shellcheck disable=SC2064
  trap "server down $n --hard" EXIT
  # 1 is a machine that did not go on: a round that is not complete, or invalid, says nothing about our build.
  check "$out" > /dev/null || code=$?
  if [ -n "$build" ] && [ "$code" = 1 ]; then
    ask_once_more "$n" "$out" "$machine" "$address" "$port" || true # ignored: it changes nothing about the round
    (cd "$out" && sha256sum -- *.jsonl *.txt meta.json > SHA256SUMS)
  fi
  # shellcheck disable=SC2086 # nothing, or one word: after a take-over its disk is thrown away anyhow
  server down "$n" ${build:+--hard}
  trap - EXIT
  next 'What became of the connection, of the machine and of the value'
  check "$out" || exit
}

check() { # its code is what came out, and no failure of this script
  python3 -I "$here/plain.py" check "$@"
}

case ${1:-}:$# in
  run:3 | run:4 | run:5) shift; run "$@" ;;
  check:1) usage ;;
  check:*) shift; check "$@" || exit ;;
  *) usage ;;
esac
