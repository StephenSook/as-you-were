#!/usr/bin/env bash
# A processor of a server stops too late in a crash, with an installed release and a machine of virtax. cpu.sh asks the same
# of the monitor and of the reader of the state alone. Here all of it is what an owner has: virtax's own services, the second
# Linux that the installer made, raise-next in it, and what the console and `vx machine get` say afterwards.
#
#   late-release.sh <n> <new folder>
#
# n is a virtual server of tests/qemu/server.sh with four processors, on which the release is installed as docs/INSTALL.md says,
# with no machine on it. It makes one machine with two busy processors and a public port, and calls it from outside with a new
# connection every 50 ms. Then processor 3 of the server, on which the machine's processor 1 runs, gets no time for 3 s
# (cpu/hold.py), and processor 0 panics (cpu/late). So the processor stops while the machine is being written down.
# The answer is the last line, see late_release.py: REFUSED, WENT ON, WRONG, INCOMPLETE or INVALID.
#
# BESIDE       not empty: a second machine runs on processor 1 of the server, which stops in time. A caller has one connection to
#              it that stays open and asks it for a value that is in its memory only (plain_guest.py, plain.py). Then REFUSED
#              means that the first machine alone is refused, and that this one goes on in the second Linux
# UNSEEN       not empty: the processor stops only after the crash path has looked which processors stopped, and before the second
#              Linux reads their answers. So it gets no time for HOLD ms, 1450 when nothing is said. REFUSED is then said for the
#              reason that fits: its registers are not in the record
# AYW_SERVER   the server's driver (tests/qemu/server.sh)
# What the crash wrote down about each processor of the server is read in the second Linux with stops.py, into look.txt.
# It runs on the computer below that server as root, with the same Linux as the server's and what builds a module.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 2 ] || { sed -n '6s/^# *//p' "$0" >&2; exit 2; }
n=$1 server=${AYW_SERVER:-$here/../qemu/server.sh}
mkdir "$2"
out=$(cd "$2" && pwd)
on() { bash "$server" ssh "$n" "$@"; }
say() { echo "$(date -u +%T.%3N) $*" | tee -a "$out/said.txt"; }
of_server() { bash "$server" show "$n" | sed -n "s/^$1=//p"; }

address=$(of_server address) pid=$(of_server pid) console=$(of_server console)
helpers=()
# shellcheck disable=SC2317 # the trap calls it
tidy() { [ ${#helpers[@]} = 0 ] || kill "${helpers[@]}" 2> /dev/null || true; } # ignored: they may have ended by themselves
trap tidy EXIT

cp -R "$here/cpu/late" "$out/module"
make -C "/lib/modules/$(uname -r)/build" "M=$out/module" modules > "$out/module.txt" 2>&1 || { tail -5 "$out/module.txt" >&2; exit 2; }
# shellcheck disable=SC2016 # for the server's own shell
on 'uname -r; sed -n "s/^model name.*: //p" /proc/cpuinfo | head -1; cat /usr/lib/raise/release; raise status; echo "raise status ends with $?"
  sha256sum /usr/local/bin/virtax-worker /usr/local/bin/virtax-vmm /usr/lib/raise/raise-*
  echo "virtax_host $(cat /sys/module/virtax_host/srcversion)"' < /dev/null > "$out/where.txt" 2>&1
on 'raise loaded' < /dev/null > /dev/null || { echo 'the server is not ready for a crash'; exit 2; }
[ -z "$(on 'cat /sys/module/virtax_host/parameters/crash_kept' < /dev/null)" ] || { echo 'there is a machine on this server'; exit 2; }
on 'cat > /root/late.ko' < "$out/module/late.ko"

make_one() { # make_one <name> <processors> <program>: its id and its public port
  # shellcheck disable=SC2016 # for the server's own shell
  on "name=$1 cpus=$2"'; set -e -o pipefail
    net=$(vx network create --json | jq -r .id)
    disk=$(vx disk copy "$(cat /root/python.disk)" --json | jq -r .id)
    vx disk wait "$disk" > /dev/null 2>&1
    machine=$(vx machine create "$disk" --name "$name" --cpus "$cpus" --memory 384M --net "eth0=$net" --wait --json -- python -I -c "$(cat)" | jq -r .id)
    echo "$machine $(vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r .port)"' < "$3"
}
read -r machine port <<< "$(make_one late 2 "$here/late_release_guest.py")"
[ -n "$port" ] || { echo 'no machine or no port'; exit 2; }
say "machine $machine, public port $port"
other='' machines=1
if [ -n "${BESIDE:-}" ]; then
  machines=2 value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  read -r other beside <<< "$(make_one beside 1 "$here/plain_guest.py")"
  [ -n "$beside" ] || { echo 'no second machine or no port'; exit 2; }
  say "beside it machine $other, public port $beside"
  python3 -I "$here/plain.py" ask "$address" "$beside" 60 "$out/beside-first.jsonl" "$value" --again
  python3 -I "$here/plain.py" ask "$address" "$beside" 900 "$out/beside.jsonl" "$value" &
  asker=$!
  helpers+=("$asker")
fi
python3 -I "$here/late_release.py" call "$address" "$port" "$out/caller.jsonl" &
helpers+=($!)
# shellcheck disable=SC2016 # for the server's own shell
on "of=$machines"'; for _ in $(seq 120); do
    [ "$(grep -c . /sys/module/virtax_host/parameters/crash_kept)" = "$of" ] && raise loaded > /dev/null && exit; sleep 0.5; done; exit 1' < /dev/null ||
  { echo 'not every machine is protected'; exit 2; }
# The machine's processor 1 is where cpu/late looks. A machine's monitor has the machine's folder open.
# shellcheck disable=SC2016 # for the server's own shell
on "first=$machine other=$other"'
  each() { # each <machine> <what>
    for monitor in $(pgrep -x virtax-vmm); do
      readlink /proc/"$monitor"/fd/* | grep -qx "/keep/machines/$1\(/.*\)\?" || continue
      for one in /proc/"$monitor"/task/*; do case $(cat "$one/comm" 2> /dev/null) in virtax-cpu-*) "$2" "$one" ;; esac; done
    done
  }
  put() { taskset -pc $(($(sed "s/virtax-cpu-//" "$1/comm") + from)) "${1##*/}" > /dev/null; }
  is() { echo "$who $(cat "$1/comm") on $(sed "s/.*) //" "$1/stat" | cut -d" " -f37), may be on $(sed -n "s/^Cpus_allowed_list:\t//p" "$1/status")"; }
  from=2; each "$first" put
  [ -z "$other" ] || { from=1; each "$other" put; }
  sleep 5
  who=first; each "$first" is
  [ -z "$other" ] || { who=other; each "$other" is; }' < /dev/null > "$out/placed.txt"
placed='first virtax-cpu-0 on 2, may be on 2 first virtax-cpu-1 on 3, may be on 3'
[ -z "$other" ] || placed+=' other virtax-cpu-0 on 1, may be on 1'
[ "$(sort "$out/placed.txt" | xargs)" = "$placed" ] || { cat "$out/placed.txt"; exit 2; }
python3 -I "$here/late_release.py" heard "$out/caller.jsonl" "$(date +%s.%N -d '-2 seconds')" || { echo 'the machine does not answer'; exit 2; }
on "for one in $machine $other; do vx machine get \$one; done; raise status; echo \"raise status ends with \$?\"" < /dev/null > "$out/before.txt" 2>&1

last=$(on 'cat /proc/sys/kernel/random/boot_id' < /dev/null)
echo "$(date -u +%T.%3N) $last" > "$out/boots.txt"
size=$(stat -c %s "$console")
python3 -I "$here/late_release.py" record "$console" "$size" "$out/console.cast" &
helpers+=($!)
sleep 1
hold=3000 waits=1
[ -z "${UNSEEN:-}" ] || { hold=${HOLD:-1450} waits=0; echo "it stops after the look, after $hold ms" > "$out/unseen.txt"; }
say 'processor 3 of the server gets no time now, and processor 0 panics'
# late.ko looks for 20 s whether that processor answers, and once it did not notice that it was held. So this goes on until
# there is a crash.
{ on "insmod /root/late.ko on=0 late=3 waits=$waits" < /dev/null && for _ in 1 2 3 4; do
    python3 -I "$here/cpu/hold.py" "$pid" 3 "$hold" && sleep 1 || break
    ! grep -aq 'Kernel panic' < <(tail -c "+$((size + 1))" "$console") || break
  done; } > "$out/late.txt" 2>&1 ||
  true # ignored: late_release.py says whether that processor was held
# The crash is over by now, and an answer from 5 s later on is one of whatever came after it.
since=$(date +%s) raw=$(python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))')

answered='' end=$((SECONDS + 420))
while [ "$SECONDS" -lt "$end" ]; do
  # A Linux that is there after a crash has the dead one's room, and one that the firmware started has none.
  now=$(timeout 10 bash "$server" ssh "$n" 'cat /proc/sys/kernel/random/boot_id; [ ! -e /run/raise/room ] || echo second' < /dev/null 2> /dev/null | xargs) ||
    true # ignored: no answer is asked again
  if [ -n "$now" ] && [ "${now%% *}" != "$last" ]; then
    last=${now%% *}
    echo "$(date -u +%T.%3N) $now" | tee -a "$out/boots.txt"
  fi
  # After a refusal of the first machine alone only the other one answers.
  if [ -z "$answered" ] && if [ -z "$other" ]; then python3 -I "$here/late_release.py" heard "$out/caller.jsonl" $((since + 5))
    else python3 -I "$here/plain.py" wait "$out/beside.jsonl" "$value" 1 1 $((raw + 5000000000)); fi; then
    answered=$SECONDS
    say 'a machine answers'
  fi
  # What it does then is watched for 20 s.
  [ -z "$answered" ] || [ $((SECONDS - answered)) -lt 20 ] || break
  sleep 1
done
if on '[ -e /run/raise/room ]' < /dev/null; then
  { on 'python3 -I -' < "$here/stops.py" && echo 'ends with 0' || echo "ends with $?"; } > "$out/look.txt" 2>&1
fi
# shellcheck disable=SC2016 # for the server's own shell
[ -z "$other" ] || on "vx machine get $other; echo \"its start: \$(vx machine exec $other -- cat /proc/sys/kernel/random/boot_id)\"" < /dev/null > "$out/beside-machine.txt" 2>&1 ||
  true # ignored: likewise
# shellcheck disable=SC2016 # for the server's own shell
on "machine=$machine"'; vx machine get $machine; vx machine list; vx machine get $machine --json; echo
  echo "its start: $(vx machine exec $machine -- cat /proc/sys/kernel/random/boot_id)"' < /dev/null > "$out/machine.txt" 2>&1 || true # ignored: late_release.py reads it
on "vx machine exec $machine -- cat /beats" < /dev/null > "$out/beats.txt" 2> "$out/beats-errors.txt" || true # ignored: likewise
# shellcheck disable=SC2016 # for the server's own shell
on 'raise status; echo "raise status ends with $?"; tail -n 3 /keep/raise/wakes.jsonl
  for one in /run/raise/steps.txt /run/raise/why; do [ ! -e "$one" ] || { echo "== $one"; cat "$one"; }; done
  journalctl -b --no-pager -o short-precise -u virtax-single-node -u virtax-worker -u raise-watch -u raise-arm | tail -n 200' \
  < /dev/null > "$out/after.txt" 2>&1 || true # ignored: likewise
# This one says within a second how its connection stood.
[ -z "$other" ] || { kill "$asker"; wait "$asker"; } || true # ignored: likewise
sleep 1
kill "${helpers[@]}" 2> /dev/null || true # ignored: one of them may have ended
wait "${helpers[@]}" 2> /dev/null || true # ignored: they were ended just now
helpers=()
python3 -I "$here/late_release.py" judge "$out" | tee "$out/verdict.txt"
