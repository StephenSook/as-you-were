#!/usr/bin/env bash
# Crashes of a server on which no machine was ever made. Server <n> is one of tests/rounds/next.sh, ready. Its second Linux
# has nothing to bring back but its own system, and it still has to write the crash down: a server that dies again and
# again without a machine on it is one that somebody has to look at.
#
#   nobody.sh <n> <folder> <crashes>   that many crashes in a row. The folder is made here. It ends with 0 when each one
#                                      was written down, for no machine, and the next second Linux waited after it.
# Whether the server had its memory back each time is for whole.sh to say, around this.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/nobody.sh" >&2; exit 2; }
on() { server ssh "$n" "$@"; }
[ $# = 3 ] || usage
n=$1 out=$2 crashes=$3
mkdir "$out"

ready() { # ready <boot id>: another Linux than this one runs, and the next one waits behind it
  local now
  for _ in $(seq 240); do
    # ignored: no answer comes while the server crashes, and it is asked again.
    now=$(on cat /proc/sys/kernel/random/boot_id 2> /dev/null || true)
    if [ -n "$now" ] && [ "$now" != "$1" ] && on '/usr/lib/raise/raise loaded' > /dev/null 2>&1; then
      boot=$now
      return
    fi
    sleep 0.5
  done
  echo "nothing waits for the next crash after $1" >&2
  exit 1
}

on 'vx machine list --json' > "$out/machines.json"
python3 -I -c 'import sys; sys.exit("mch_" in open(sys.argv[1]).read())' "$out/machines.json" ||
  { echo 'there are machines on this server' >&2; exit 2; }
ready none
for number in $(seq "$crashes"); do
  echo "$boot" >> "$out/died"
  server crash "$n" > "$out/crash-$number.txt"
  ready "$boot"
  on 'cat /run/raise/steps.txt; /usr/lib/raise/raise status; echo "status ends with $?"' > "$out/steps-$number.txt"
done
# ignored: without that file the comparison below says what is missing.
on 'cat /keep/raise/crashes.jsonl' > "$out/crashes.jsonl" || true
python3 -I - "$out" << 'JUDGE'
import json, pathlib, sys
folder = pathlib.Path(sys.argv[1])
died = (folder / "died").read_text().split()
written = [json.loads(line) for line in (folder / "crashes.jsonl").read_text().splitlines()]
found = [(crash["boot"], crash["machine"]) for crash in written]
wanted = [(boot, None) for boot in died]
print(f"{len(died)} crashes without a machine, {len(found)} written down: {'as it has to be' if found == wanted else f'WRONG, {found}'}")
sys.exit(found != wanted)
JUDGE
