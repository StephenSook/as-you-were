#!/usr/bin/env bash
# Only on this branch. How often does a machine fall silent for good soon after its start, with virtax alone and with our
# build? No crash is planted. Each start has a server and a machine of its own, made as ./try makes them, and one caller on one
# connection for 75 seconds from its first answer on. The two sides take turns on one computer: alone ours, ours alone, and so on.
#
#   starts.sh <build> <folder> <starts of each side> <alone|ours: which comes first> [control]
#
# With SERVICE, a number of seconds, the caller goes on for so long and not for 75.
# With LAST, a number of seconds, it begins no start later than that, so that none is cut off in the middle.
# Silent for good: 180 seconds without an answer to an open question. A machine that answers again within them has paused.
# After 20 seconds the server is looked at in a way that touches nothing (starts/look.sh quiet). All that could wake a machine,
# such as a probe, a ping or an order to QEMU, waits until those 180 seconds are over: so nothing that we do ends a silence that
# would have stayed. Did the server itself still answer? That is the first line of what is said then.
#
# COUNT=1 also counts under which numbers the server's processors run (starts/numbers.py). With "control" one more start of
# virtax alone comes at the end, with these processors moved about on purpose (starts/mover.py): there the count has to see
# something.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
build=$1 out=$(cd "$2" && pwd) starts=$3 first=$4 control=${5:-}
up=${AYW_UP_SECONDS:-300} service=${SERVICE:-75} silent=180 latest=${LAST:-0} count=${COUNT:-} # seconds. The first one is that of ./try
server() { bash "$here/../qemu/server.sh" "$@"; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" | tee -a "$out/log.txt"; }
counter='' mover='' caller=''
ends() {
  [ -z "$caller" ] || kill "$caller" 2> /dev/null || true # ignored: it may have ended by itself
  [ -z "$counter" ] || sudo kill "$counter" 2> /dev/null || true # ignored: as above
  [ -z "$mover" ] || sudo kill "$mover" 2> /dev/null || true # ignored: as above
  counter='' mover='' caller=''
}
trap 'ends; server down 1 --hard; server down 2 --hard' EXIT

answers() { python3 -I "$here/starts/age.py" "$1/caller.jsonl" | cut -d' ' -f1; }

silence() { # silence <number> <side> <folder> <server> <answers so far>: it is over, and what follows may wake whom it asks
  local before=$5
  if timeout 30 bash "$here/../qemu/server.sh" ssh "$4" true < /dev/null > /dev/null 2>&1; then
    who='THE MACHINE, its server answers'
  else
    who='THE SERVER, no login either'
  fi
  say "SILENT|$1|$2|$who"
  if [ "$who" = 'THE SERVER, no login either' ]; then
    timeout 180 python3 -I "$here/starts/outside.py" "$(server show "$4" | sed -n 's/^folder=//p')" > "$3/outside.txt" 2>&1 ||
      echo "it ended with $?" >> "$3/outside.txt"
  else
    timeout 60 bash "$here/../qemu/server.sh" ssh "$4" 'bash -s quiet' < "$here/starts/look.sh" > "$3/quiet-at-the-end.txt" 2>&1 ||
      echo "it ended with $?" >> "$3/quiet-at-the-end.txt"
    say "$1 $2: after the look that touches nothing $(($(answers "$3") - before)) more answers"
    server ssh "$4" 'cat > /root/still.py' < "$here/starts/still.py"
    timeout 130 bash "$here/../qemu/server.sh" ssh "$4" 'timeout 100 python3 -I /root/still.py 8' < /dev/null > "$3/still.txt" 2>&1 ||
      echo "it ended with $?" >> "$3/still.txt"
    say "$1 $2: after the probes and the ping $(($(answers "$3") - before)) more answers"
    timeout 240 bash "$here/../qemu/server.sh" ssh "$4" 'bash -s more' < "$here/starts/look.sh" > "$3/more.txt" 2>&1 ||
      echo "it ended with $?" >> "$3/more.txt"
  fi
  say "$1 $2: after all that was asked $(($(answers "$3") - before)) more answers"
}

count() { # count <folder>: from before the server starts until it is down
  local how=--threads
  [ -z "$count" ] || how=
  # shellcheck disable=SC2024,SC2086 # what it says is written as this user; one word or none
  sudo python3 -I "$here/starts/numbers.py" 3600 "$1/numbers.jsonl" $how > "$1/numbers.txt" 2>&1 &
  for _ in $(seq 60); do
    if grep -q ready "$1/numbers.jsonl" 2> /dev/null; then break; fi
    sleep 1
  done
  counter=$(sed -n 's/.*"process": \([0-9]*\).*/\1/p;q' "$1/numbers.jsonl")
}

start() { # start <number> <alone|ours|control>
  local side=$2 to=$out/$1-$2 n=1 made machine address port value began answers=0 age=0 since=0 last=0 longest=0 taken='' end='' heard who=''
  mkdir "$to"
  [ "$side" != control ] || count=1
  count "$to"
  began=$SECONDS
  if [ "$side" = ours ]; then
    n=2
    bash "$here/next.sh" ready "$n" "$build" > "$to/server.txt" 2>&1
    # The same words that stood before the silent machines of ./try: it kept machines before the first one was made.
    grep -q "server $n is ready and keeps machines" "$to/server.txt"
  else
    # As much memory as the one with our build has, so that only the build is another one.
    server up "$n" --fresh --virtax release --mem 8448 --cpus 4 > "$to/server.txt" 2>&1
  fi
  address=$(server show "$n" | sed -n 's/^address=//p')
  heard="the server took $((SECONDS - began)) s"
  [ "$side" != ours ] || heard="$heard and said that it is ready and keeps machines"
  if [ "$side" = control ]; then
    # shellcheck disable=SC2024 # as above
    sudo python3 -I "$here/starts/mover.py" 1200 > "$to/mover.txt" 2>&1 &
    sleep 1
    mover=$(pgrep -f "^python3 -I $here/starts/mover.py" | head -n 1)
  fi
  began=$SECONDS
  # shellcheck disable=SC2016 # the server puts these in
  made=$(server ssh "$n" "up=$up"'
    set -e -o pipefail
    program=$(cat)
    net=$(timeout 30 vx network create --name plain --json | jq -r .id)
    machine=$(timeout "$up" vx machine create "$(cat /root/python.disk)" --name plain --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    timeout 30 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address) \(.port)\""' \
    < "$here/plain_guest.py" 2>> "$to/server.txt") || end='NO MACHINE'
  if [ -z "$end" ]; then
    read -r machine address port <<< "$made"
    echo "$machine" > "$to/machine.txt"
    heard="$heard, the machine $((SECONDS - began)) s"
    began=$SECONDS value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
    # The login that ./try makes here too. The magic keys are for a server that no login reaches any more.
    server ssh "$n" 'sysctl -qw kernel.sysrq=1; cat /proc/sys/kernel/random/boot_id' > "$to/boot.txt" < /dev/null
    python3 -I "$here/plain.py" ask "$address" "$port" "$up" "$to/start.jsonl" "$value" --again || end='NO FIRST ANSWER'
    heard="$heard, its first answer $((SECONDS - began)) s"
  fi
  if [ -z "$end" ]; then
    # shellcheck disable=SC2016 # the server puts this in
    server ssh "$n" 'machine=$(cat); timeout 900 setsid vx machine logs "$machine" --follow < /dev/null > /root/followed.txt 2>&1 &' <<< "$machine"
    python3 -I "$here/plain.py" ask "$address" "$port" $((service + silent + 300)) "$to/caller.jsonl" "$value" &
    caller=$! began=$SECONDS
    while [ -z "$end" ]; do
      sleep 1
      [ -s "$to/caller.jsonl" ] || continue
      read -r answers age since last longest < <(python3 -I "$here/starts/age.py" "$to/caller.jsonl")
      [ "$answers" != 0 ] || age=$((SECONDS - began))
      if [ "$age" -ge "$silent" ]; then end='SILENT FOR GOOD'
      elif ! kill -0 "$caller" 2> /dev/null; then end='THE CONNECTION ENDED'
      elif [ "$age" -lt 2 ] && [ "$since" -ge "$service" ]; then end='answered to the end'; fi
      if [ -z "$taken" ] && [ "$age" -ge 20 ]; then
        taken=yes
        say "$1 $side: no answer for $age s, after $answers answers in $last s"
        ss -tinom "dst $address and dport = :$port" > "$to/caller-connection.txt" 2>&1 || true # ignored: its file says it
        timeout 60 bash "$here/../qemu/server.sh" ssh "$n" 'bash -s quiet' < "$here/starts/look.sh" > "$to/quiet.txt" 2>&1 ||
          say "$1 $side: the login to its server ended with $?"
        ss -tinom "dst $address and dport = :$port" >> "$to/caller-connection.txt" 2>&1 || true # ignored: as above
      fi
    done
    [ "$end" != 'SILENT FOR GOOD' ] || silence "$1" "$side" "$to" "$n" "$answers"
    kill "$caller" 2> /dev/null || true # ignored: it may have ended by itself
    wait "$caller" || true # ignored: its file says how it ended
    caller=''
  fi
  # What it cost, once and only now: nothing in the server was asked before the start was judged, on neither side.
  timeout 150 bash "$here/../qemu/server.sh" ssh "$n" 'bash -s' < "$here/starts/cost.sh" > "$to/cost.txt" 2>&1 || echo "it ended with $?" >> "$to/cost.txt"
  server console "$n" > "$to/console.txt" 2>&1 || true # ignored: its file says it
  sudo kill "$counter"
  for _ in $(seq 30); do
    if grep -q '"ended"' "$to/numbers.jsonl"; then break; fi
    sleep 1
  done
  [ -z "$mover" ] || sudo kill "$mover"
  mover='' counter=''
  server down "$n" --hard >> "$to/server.txt" 2>&1
  say "START|$1|$side|${PROCESSOR:-}|$end|$who|$answers answers in $last s, longest time between two $longest ms|$heard|$(python3 -I "$here/starts/sum.py" "$to/numbers.jsonl")"
}

one() { # one <number> <side>: a start that broke off says so, and the next one is played
  local code
  set +e
  (set -e; trap ends EXIT; start "$@")
  code=$?
  set -e
  [ "$code" = 0 ] || {
    say "START|$1|$2|${PROCESSOR:-}|BROKE OFF with $code|$(tail -n 2 "$out/$1-$2/server.txt" | paste -sd' ')"
    server down 1 --hard > /dev/null 2>&1 || true # ignored: the next start takes it down too, and says when it cannot
    server down 2 --hard > /dev/null 2>&1 || true # ignored: as above
  }
}

if [ "$first" = alone ]; then second=ours; else second=alone; fi
number=0
for turn in $(seq "$starts"); do
  if [ $((turn % 2)) = 1 ]; then pair="$first $second"; else pair="$second $first"; fi
  for side in $pair; do
    [ "$latest" = 0 ] || [ "$SECONDS" -lt "$latest" ] || { say "no start after $latest s: $number of $((2 * starts)) were begun"; break 2; }
    number=$((number + 1))
    one "$number" "$side"
  done
done
[ -z "$control" ] || one $((number + 1)) control
