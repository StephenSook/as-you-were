#!/usr/bin/env bash
# How long machines and their callers wait while the second Linux takes the dead one's memory (raise grow), beside a second
# Linux that does not. Server <n> is one of tests/rounds/next.sh, ready. After each crash it is started again.
#
#   waits.sh <n> <folder> <rounds> [<machines>]   in each round one crash of either kind, the second round the other way
#                                                 round. Without a word there are 3 machines, new ones for each crash
#
# After each crash it removes every machine on that server with its disks, also one that it did not make. So take a server
# with nothing else on it.
#
# Each machine writes down when it stood still (next/stood.py), and a caller of each asks it every 5 ms on one old
# connection (next/often.py). What both saw is in the folder, which is made here, and next/waits.py makes the sums. The
# limits stand there too. They were set before the first run, and fewer than five rounds decide nothing: it ends with 1.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/waits.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }
on() { server ssh "$n" "$@"; }

[ $# -ge 3 ] || usage
n=$1 out=$2 rounds=$3 machines=${4:-3} callers=()
mkdir "$out"
echo "$rounds" > "$out/rounds"
echo "$machines" > "$out/machines"
# ignored: they may have ended already.
trap '[ ${#callers[@]} = 0 ] || kill "${callers[@]}" 2> /dev/null || true' EXIT
address=$(server show "$n" | sed -n 's/^address=//p')

cat "$here/next/stood.py" "$here/next/talk.py" | on 'cat > /root/program'

make() { # make <file>: the machines, a line each
  # shellcheck disable=SC2016 # this shell is on the server
  on 'net=$(vx network create --name waits --json | jq -r .id)
    for number in $(seq '"$machines"'); do
      disk=$(vx disk copy "$(cat /root/python.disk)" --json | jq -r .id); vx disk wait "$disk" >&2
      id=$(vx machine create "$disk" --name "waits-$number" --cpus 2 --memory 256M --net "eth0=$net" --wait --json \
        -- python -I -c "$(cat /root/program)" | jq -r .id)
      echo "$id $(vx port allocate ports tcp --to "$id:eth0:8080" --json | jq -r .port) $(vx port allocate ports tcp --to "$id:eth0:8081" --json | jq -r .port)"
    done; sync' > "$1"
  [ "$(grep -cE '^mch_[a-zA-Z0-9]+ [0-9]+ [0-9]+$' "$1")" = "$machines" ] || { echo "there are not $machines machines with two ports each" >&2; exit 2; }
}

away() { # away: the server has no machine and no network of these any more
  # shellcheck disable=SC2016 # this shell is on the server
  on 'for id in $(vx machine list --json | jq -r ".machines[].id"); do
      vx machine stop "$id" --force --wait; vx machine remove "$id" --disks all
    done >&2
    vx network remove "$(vx network list --json | jq -r ".networks[] | select(.name == \"waits\").id")" >&2
    [ "$(vx machine list --json | jq ".machines | length")" = 0 ]' || { echo 'a machine of the last crash is still there' >&2; exit 2; }
}

answers() { # answers <file>: every machine in it does, and the next second Linux is loaded
  local port
  for _ in $(seq 240); do
    if on '/usr/lib/raise/raise loaded' > /dev/null 2>&1; then
      while read -r _ _ port; do
        timeout 5 python3 -I "$here/next/waits.py" ask "$address" "$port" > /dev/null 2>&1 || continue 2
      done < "$1"
      return 0
    fi
    sleep 0.5
  done
  echo 'the server or a machine is not ready' >&2
  exit 1
}

crash() { # crash <kind> <folder>
  local port stood number=0 boot now
  mkdir "$2"
  make "$2/machines"
  answers "$2/machines"
  # Then nothing can take the memory, and raise-next says so. The second Linux that waits is loaded already.
  [ "$1" = grows ] || on 'mv /usr/lib/raise/raise /usr/lib/raise/raise.away; sync'
  callers=()
  while read -r _ port _; do
    number=$((number + 1))
    python3 -I "$here/next/often.py" "$address" "$port" "$2/asked-$number.jsonl" & callers+=($!)
  done < "$2/machines"
  sleep 5
  uptime > "$2/load.txt"
  python3 -I "$here/next/waits.py" clocks > "$2/clocks.json"
  server crash "$n" > "$2/crash.txt"
  sleep 25
  # ignored: they end by this signal, and waits.py reads what they asked.
  kill -TERM "${callers[@]}"; wait "${callers[@]}" || true
  callers=()
  number=0
  while read -r _ _ stood; do
    number=$((number + 1))
    # ignored: an empty file is no answer, and waits.py counts it as that.
    timeout 10 python3 -I "$here/next/waits.py" ask "$address" "$stood" > "$2/stood-$number.json" || true
  done < "$2/machines"
  # In the control that program is away, so this does not end with 0.
  on 'cat /run/raise/steps.txt; free -m; nproc; uptime; /usr/lib/raise/raise loaded 2>&1; echo "loaded ends with $?"' > "$2/steps.txt"
  away
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  [ "$1" = grows ] || on 'mv /usr/lib/raise/raise.away /usr/lib/raise/raise; sync'
  on 'systemctl reboot' || true # ignored: the connection ends with the server
  for _ in $(seq 240); do
    now=$(on cat /proc/sys/kernel/random/boot_id 2> /dev/null || true) # ignored: it is asked again
    [ -z "$now" ] || [ "$now" = "$boot" ] || break
    sleep 0.5
  done
  server wait "$n"
}

for round in $(seq "$rounds"); do
  order=(grows CONTROL-stays)
  [ $((round % 2)) = 1 ] || order=(CONTROL-stays grows)
  for kind in "${order[@]}"; do
    say "round $round, $kind"
    crash "$kind" "$out/$kind-$round"
  done
done
python3 -I "$here/next/waits.py" sum "$out"
