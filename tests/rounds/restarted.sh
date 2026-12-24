#!/usr/bin/env bash
# A server is restarted in the usual way, its machines start again from their disks, and then it crashes. Each machine has
# to go on in the second Linux, and virtax's worker has to have it again. Server <n> is one of tests/rounds/next.sh, ready
# and without machines.
#
#   restarted.sh <n> <folder> <times> [<machines>]   so many restarts, each with a crash after it. The folder is made here,
#                                                    and without a word there are 3 machines, made once
#
# Machines start side by side, in another order each time. So the worker's record of their memory is judged too: a wrong one
# may do no harm in this crash and end two machines in the next (next/restarted.py). What the kept region has is read before
# each crash. No crash is ordered when the machines do not fit in there twice: a full region is another question.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/restarted.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }
on() { server ssh "$n" "$@"; }
[ $# -ge 3 ] || usage
n=$1 out=$2 times=$3 machines=${4:-3}
mkdir "$out"
echo "$times $machines" > "$out/wanted"

say "$machines machines"
# shellcheck disable=SC2016 # this shell is on the server
on 'for number in $(seq '"$machines"'); do
    disk=$(vx disk copy "$(cat /root/python.disk)" --json | jq -r .id); vx disk wait "$disk" >&2
    vx machine create "$disk" --name "again-$number" --cpus 1 --memory 256M --wait --json -- sleep infinity | jq -r .id
  done; sync' > "$out/machines"
[ "$(grep -c '^mch_[a-zA-Z0-9]*$' "$out/machines")" = "$machines" ] || { echo "there are not $machines machines" >&2; exit 2; }

other() { # other <boot id>: waits until another Linux than this one answers, and says which
  local now
  for _ in $(seq 480); do
    # ignored: no answer comes while the server starts, and it is asked again.
    now=$(on cat /proc/sys/kernel/random/boot_id 2> /dev/null || true)
    [ -z "$now" ] || [ "$now" = "$1" ] || { echo "$now"; return; }
    sleep 0.5
  done
  echo "no other Linux than $1 answers" >&2
  exit 1
}

look() { # look <file>: this Linux, the one that died before it, the start of each machine, and what virtax has of them
  # shellcheck disable=SC2016 # this shell is on the server
  on 'starts=$(for id in '"$(xargs < "$out/machines")"'; do
      jq -n --arg id "$id" --arg start "$(timeout 5 vx machine exec "$id" -- cat /proc/sys/kernel/random/boot_id 2> /dev/null)" "{(\$id): \$start}"
    done | jq -s add)
    jq -n --arg boot "$(cat /proc/sys/kernel/random/boot_id)" --arg died "$(grep -o "raise[.]boot=[^ ]*" /proc/cmdline | cut -d= -f2)" \
      --argjson starts "$starts" --argjson held "$(cat /var/lib/virtax/worker/held.json)" \
      --arg waits "$(ls /keep/worker)" --arg loaded "$(/usr/lib/raise/raise loaded > /dev/null 2>&1; echo $?)" \
      "{\$boot, \$died, \$starts, held: (\$held | map_values([.regions[].name])), waits: (\$waits | split(\"\\n\")), \$loaded}"' \
    > "$1.new" 2> "$1.said" < /dev/null && mv "$1.new" "$1"
}

settled() { # settled <file> <what jq asks>: looks until that is so, or until the time is over. The last look is what counts
  local end=$((SECONDS + 150))
  while true; do
    if look "$1" && jq -e "$2" "$1" > /dev/null; then return; fi
    [ "$SECONDS" -lt "$end" ] || return 0
    sleep 1
  done
}

boot=$(on cat /proc/sys/kernel/random/boot_id)
for time in $(seq "$times"); do
  say "restart $time"
  on 'systemctl reboot' || true # ignored: the connection ends with the server
  other "$boot" > /dev/null
  server wait "$n" >&2
  # A start that found no room for a second Linux is done again, as an ordinary restart like this one.
  bash "$here/next.sh" placed "$n" >> "$out/placed.txt" || { echo 'NOT A RESULT: the server has no second Linux again' >&2; exit 2; }
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  # shellcheck disable=SC2016 # jq reads this
  settled "$out/before-$time.json" '.loaded == "0" and all(.starts[]; . != "")'
  on 'python3 -I -' < "$here/next/region.py" > "$out/region-$time.json"
  python3 -I "$here/next/restarted.py" fits "$out/region-$time.json" || { echo 'NOT A RESULT: no crash was ordered' >&2; exit 2; }
  say "crash $time"
  server crash "$n" > "$out/crash-$time.txt"
  boot=$(other "$boot")
  settled "$out/after-$time.json" 'all(.starts[]; . != "") and .waits == []'
  # ignored: it is only kept with the rest.
  on 'journalctl -b -o cat -u virtax-worker | grep -i "take it back\|worker.s again"' > "$out/worker-$time.txt" || true
done
python3 -I "$here/next/restarted.py" "$out"
