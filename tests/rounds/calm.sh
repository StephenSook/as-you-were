#!/usr/bin/env bash
# Only on this branch. No crash is planted here. On some public computers a machine of our build was silent for seconds in
# normal service, and one for good. When is that so, and with which part of our build? One caller stays on one connection to
# one machine, and a new connection comes every five seconds, on one computer with one kind of server after the other:
#
#   alone      virtax as its makers publish it, on a server with as much memory as the one with our build has
#   small      the same with 4096 MiB, as ./try makes it
#   ours       our build: 300 s as it is, 150 s without raise-net, 150 s without raise-watch, 150 s as it is again
#   unkept     our build, and its worker is told to keep no machine: then no note of the module is made
#   unsafe     our build, and the server's drive says that all is written before it is: no write waits for the drive
#
#   calm.sh <build> <folder> <kind>...     the folder is new. Server 1 of tests/qemu/server.sh, made anew for each kind
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
build=$1 out=$2 up=${AYW_UP_SECONDS:-300} long=${LONG:-300} short=${SHORT:-150} n=${SERVER_NUMBER:-1}
shift 2
mkdir "$out"
out=$(cd "$out" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" | tee -a "$out/log.txt"; }
nanoseconds() { python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))'; }
helpers=()
ends() {
  local one
  for one in "${helpers[@]}"; do kill "$one" 2> /dev/null || true; done # ignored: it may have ended by itself
  helpers=()
}
trap 'ends; [ -z "${clock:-}" ] || kill "$clock"; server down "$n" --hard' EXIT
python3 -I "$here/own_clock.py" > "$out/computer.txt" 2>&1 &
clock=$!

kind() { # kind <name>
  local what=$1 to=$out/$1 made machine address port value began began_ns
  mkdir "$to"
  server down "$n" --hard > /dev/null 2>&1 || true # ignored: there may be none
  unset AYW_LOOK_CACHE
  [ "$what" != unsafe ] || export AYW_LOOK_CACHE=unsafe
  if [ "$what" = alone ]; then server up "$n" --fresh --virtax release --mem 8448 > "$to/server.txt" 2>&1
  elif [ "$what" = small ]; then server up "$n" --fresh --virtax release --mem 4096 > "$to/server.txt" 2>&1
  else bash "$here/next.sh" ready "$n" "$build" > "$to/server.txt" 2>&1; fi
  if [ "$what" = unkept ]; then
    server ssh "$n" 'mkdir -p /run/systemd/system/virtax-worker.service.d
      printf "[Service]\nUnsetEnvironment=VIRTAX_KEEP_MACHINES\n" > /run/systemd/system/virtax-worker.service.d/zz-look.conf
      systemctl daemon-reload; systemctl restart virtax-worker; sleep 5' < /dev/null
  fi
  bash "$here/beside.sh" lay "$n" >> "$to/server.txt" 2>&1 || say "$what: nothing is written down beside it: $?"
  bash "$here/silent.sh" "$n" late $((up / 3)) "$to" > "$to/late.txt" 2>&1 &
  helpers+=($!)
  address=$(server show "$n" | sed -n 's/^address=//p')
  value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  say "$what: the server is ready, a machine is asked for"
  began=$SECONDS began_ns=$(nanoseconds)
  # shellcheck disable=SC2016 # the server puts these in
  made=$(server ssh "$n" "up=$up"'
    set -e -o pipefail
    program=$(cat)
    net=$(timeout 60 vx network create --name plain --json | jq -r .id)
    machine=$(timeout "$up" vx machine create "$(cat /root/python.disk)" --name plain --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    timeout 60 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address) \(.port)\""' < "$here/plain_guest.py" 2>> "$to/server.txt") || {
    say "$what: NO MACHINE within $up s"
    ends
    return 1
  }
  read -r machine address port <<< "$made"
  say "$what: $machine is up after $((SECONDS - began)) s"
  python3 -I "$here/plain.py" ask "$address" "$port" "$up" "$to/start.jsonl" "$value" --again || {
    say "$what: NO ANSWER of its program within $up s more"
    ends
    return 1
  }
  say "$what: first answer after $((SECONDS - began)) s"
  echo "$began_ns $(nanoseconds)" > "$to/start-ns.txt"
  python3 -I "$here/plain.py" ask "$address" "$port" 7200 "$to/caller.jsonl" "$value" &
  helpers+=($!)
  bash "$here/often.sh" "$address" "$port" "$value" > "$to/new.txt" 2>&1 &
  helpers+=($!)
  watched() { # watched <seconds> <name>
    echo "$(nanoseconds) $2" >> "$to/states.txt"
    bash "$here/silent.sh" "$n" "$machine" "$to/caller.jsonl" "$1" "$to" "$address" "$port" "$2" || say "$what, $2: the look ended with $?"
    echo "$(nanoseconds) end" >> "$to/states.txt"
    say "$what, $2: $(tail -n 1 "$to/notes.txt")"
  }
  watched "$long" "$what"
  if [ "$what" = ours ]; then
    server ssh "$n" 'raise status; vx machine list' < /dev/null > "$to/status.txt" 2>&1 || true # ignored: status ends with 1 when it says no
    server ssh "$n" 'systemctl stop raise-net' < /dev/null
    ONLY_SILENT=yes watched "$short" no-net
    server ssh "$n" 'systemctl start raise-net; systemctl stop raise-watch.timer' < /dev/null
    ONLY_SILENT=yes watched "$short" no-watch
    server ssh "$n" 'systemctl start raise-watch.timer' < /dev/null
    watched "$short" again
  fi
  ends
}

# Not "kind || ...": then the shell would go on after a line of it that failed.
for one in "$@"; do
  set +e
  (set -e; trap ends EXIT; kind "$one")
  code=$?
  set -e
  ends
  [ "$code" = 0 ] || { say "$one BROKE OFF with $code. The last lines of its server:"; tail -n 20 "$out/$one/server.txt" | tee -a "$out/log.txt"; }
done
