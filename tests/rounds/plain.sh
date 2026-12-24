#!/usr/bin/env bash
# The main control: a machine on unchanged virtax v0.1.18, its server panics for real and starts again in the normal way.
# What has to come out: the caller's connection is reset or stays silent, the machine started from zero, the value in its memory is lost.
#
#   plain.sh run <n> <folder> [--no-crash]   one round on server n of tests/qemu/server.sh, raw output into the new folder.
#                                            The server's disk is thrown away and starts from the installed state.
#                                            With --no-crash nothing is planted: then the check has to say "kept".
#                                            Until it ends nobody else can touch this server.
#   plain.sh check <folder>...               what the raw output of these rounds shows, counted again from the files
#
# Exit code: 0 as it has to be (after a crash everything was lost, without one nothing was), 1 not, 2 a round is not
# complete, 3 a round is invalid: the server died of the computer under it (server.sh faults), which says nothing about
# virtax. The highest one of all rounds is given, and the last line counts them all.
set -euo pipefail
shopt -s inherit_errexit

# How long a machine may take until it runs, and its program until it answers. Usually both are there after 10 seconds. On
# a computer that is a virtual one itself each can take a minute, with a server in it and a machine in that.
up=${AYW_UP_SECONDS:-300}
why=                      # why a round broke off, where that is known
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
# Whoever started this may be gone before it ends. Then nobody reads these lines, and the server is taken down all the same.
trap '' PIPE
say() { printf 'round: %s\n' "$*" >&2 || true; } # try.py goes by the beginning of these lines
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

early() { # early <n> <folder> <from byte>: a round that broke off is kept and counted too
  local code=0
  # First of all the server, or a full disk would leave it running.
  [ -z "${caller:-}" ] || kill "$caller" 2> /dev/null || true
  server down "$1" --hard || true
  if server console "$1" --size > /dev/null 2>&1; then
    console "$1" "$3" "$2/console-1.txt" || true
    server faults "$1" --from "$3" > "$2/faults.txt" || true
  else # it never ran, and what was said before this says why
    : > "$2/console-1.txt"
    : > "$2/faults.txt"
  fi
  jq -n -c --arg why "$why" '{broke_off: (if $why == "" then true else $why end)}' > "$2/meta.json"
  (cd "$2" && sha256sum -- *.txt meta.json > SHA256SUMS)
  check "$2" || code=$?
  exit "$code"
}

run() {
  [ -n "${AYW_SESSION:-}" ] || exec bash "$here/../qemu/server.sh" session "$1" bash "$here/plain.sh" run "$@"
  local n=$1 out=$2 calm=${3:-} address machine at port value before after asked from start planted said made caller seconds=$((3 * up + 200)) tree
  # So long it asks at most: it is told to stop below. Who explains something meanwhile has an hour for it.
  [ -z "${AYW_STEP:-}" ] || seconds=$((seconds + 3600))
  case $calm in '') ;; --no-crash) seconds=15 ;; *) usage ;; esac
  # What ends from here to the next trap is no round, and 1 would say that one was whole.
  trap '[ $? = 0 ] || exit 2' EXIT
  tree=$(bash "$here/which-tree.sh")
  mkdir "$out"
  server down "$n"
  start=$(server console "$n" --size 2> /dev/null || echo 0)
  # shellcheck disable=SC2064 # these very values
  trap "early $n '$out' $start" EXIT
  next 'A server starts, a virtual computer with Linux 7.0 and with virtax as its makers publish it'
  why='the server was not made, or virtax did not start on it'
  server up "$n" --fresh --virtax release
  why=
  address=$(server show "$n" | sed -n 's/^address=//p')
  # Only on this branch: Linux may be asked over the serial line what its processors do.
  server ssh "$n" 'sysctl -qw kernel.sysrq=1'

  next 'virtax starts a machine on it. Its program counts, and answers whoever asks over TCP'
  # Without the limit a machine that never comes up would hold the round for ever.
  # shellcheck disable=SC2016 # the server puts these in
  made=$(server ssh "$n" "up=$up"'
    set -e -o pipefail
    program=$(cat)
    net=$(timeout 30 vx network create --name plain --json | jq -r .id)
    machine=$(timeout "$up" vx machine create "$(cat /root/python.disk)" --name plain --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id) || { [ $? != 124 ] || exit 90; exit 1; }
    timeout 30 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address) \(.port)\""' \
    < "$here/plain_guest.py") || {
    case $? in
      90) why="the machine was not up after $up seconds" ;;
      *) why='virtax did not make the network, the machine or the port' ;;
    esac
    exit 2
  }
  read -r machine at port <<< "$made"
  [ "$at" = "$address" ] || { echo 'the public port is at another address than the server' >&2; exit 2; }

  value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  before=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id)
  # Its program needs a moment until it listens. This connection hands no value over.
  why="the machine runs, but its program gave no answer within $up seconds"
  python3 -I "$here/plain.py" ask "$address" "$port" "$up" "$out/start.jsonl" "$value" --again
  why=
  next 'A caller outside opens one connection to the machine, and gives it a value that is kept in memory only'
  why='the machine did not go on answering before the crash'
  python3 -I "$here/plain.py" ask "$address" "$port" "$seconds" "$out/caller.jsonl" "$value" &
  caller=$!
  python3 -I "$here/plain.py" wait "$out/caller.jsonl" "$value" "$up"
  say 'the caller is connected, and hands over a value that the machine keeps in memory only'
  sleep 4
  python3 -I "$here/plain.py" wait "$out/caller.jsonl" "$value" "$up" 40
  why=
  if [ -n "$calm" ]; then
    planted=0 asked=$(nanoseconds) from=$(server console "$n" --size)
    sleep 5
  else
    next "The server's Linux panics, for real. Nothing helps it up but its own restart"
    planted=1 said=$(server crash "$n" --restart 2)
    asked=$(sed -n 's/^asked_ns=//p' <<< "$said") from=$(sed -n 's/^console_from=//p' <<< "$said")
    say "planted crash: $(server console "$n" --from "$from" | tr -d '\r' | sed -n 's/.*\(Kernel panic.*\)/\1/p' | sed -n 1p)"
    sleep 2 # for a moment it still answers, see plain.py
  fi
  why="no new connection was answered within $((2 * up)) seconds after the crash"
  python3 -I "$here/plain.py" ask "$address" "$port" $((2 * up)) "$out/after.jsonl" "$value" --again
  why=
  say 'a new connection is answered'
  # Only on this branch, to see why the old connection is not reset on some computers: what goes over every card in the server.
  server ssh "$n" "uptime; ip -br addr; ip netns; ip route; nft list ruleset; nstat -az | grep -E 'OutRsts|Drop|EstabResets'" > "$LOOK/server-1.txt" 2>&1 || true
  for space in host $(server ssh "$n" 'ip netns list' | cut -d' ' -f1); do
    enter="ip netns exec $space"
    [ "$space" != host ] || enter=
    server ssh "$n" "timeout 390 $enter tcpdump -i any -nn -tt -l 'tcp port 8080 or tcp port $port'" > "$LOOK/inside-$space.txt" 2> "$LOOK/inside-$space.err" &
  done
  # Mostly the old one is reset by now. Where it is not, this waits for as long as its silence has to be (plain.py, SILENCE).
  for _ in $(seq 125); do
    kill -0 "$caller" 2> /dev/null || break
    sleep 1
  done
  kill "$caller" 2> /dev/null || true
  wait "$caller"
  say 'the old connection has ended'
  server ssh "$n" "uptime; nstat -az | grep -E 'OutRsts|Drop|EstabResets'" > "$LOOK/server-2.txt" 2>&1 || true
  server wait "$n"
  after=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id)

  [ "$(bash "$here/which-tree.sh")" = "$tree" ] || tree="$tree, and it changed during the round"
  console "$n" "$from" "$out/console-1.txt"
  server faults "$n" --from "$start" > "$out/faults.txt" || [ $? = 3 ]
  server ssh "$n" "jq -n --arg kernel \"\$(uname -r)\" --arg virtax \"\$(vx version | head -1)\" \
    --arg processor \"\$(lscpu | sed -n 's/^Model name: *//p')\" --argjson machine \"\$(vx machine get $machine --json)\" \
    '{kernel: \$kernel, virtax: \$virtax, processor: \$processor, phase_after: \$machine.phase}'" |
    jq --arg value "$value" --argjson crash "$asked" --argjson planted "$planted" --arg before "$before" --arg after "$after" \
      --arg utc "$(date -u +%FT%TZ)" --arg tree "$tree" '. + {utc: $utc, tree: $tree, planted: $planted, crash_ns: $crash, value: $value,
      server_boot_before: $before, server_boot_after: $after}' > "$out/meta.json"
  (cd "$out" && sha256sum -- *.jsonl *.txt meta.json > SHA256SUMS)
  # The round is complete. What is left to do is only the server, also when this is stopped while it goes down.
  # shellcheck disable=SC2064
  trap "server down $n --hard" EXIT
  server down "$n"
  trap - EXIT
  next 'What became of the connection, of the machine and of the value'
  check "$out"
}

check() {
  python3 -I "$here/plain.py" check "$@"
}

case ${1:-}:$# in
  run:3 | run:4) shift; run "$@" ;;
  check:1) usage ;;
  check:*) shift; check "$@" ;;
  *) usage ;;
esac
