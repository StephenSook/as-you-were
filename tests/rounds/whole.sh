#!/usr/bin/env bash
# Is the server whole again after each crash of a row? Runs a command that crashes server <n> of tests/qemu/server.sh, and
# meanwhile asks each Linux that runs there what it has (next/whole.py look). The command has to leave the server running.
#
#   whole.sh <n> <folder> <crashes> <command...>   the answers are in the folder, which is made here. It ends with 0 when
#                                                  the command did and every Linux after a crash had what it has to have
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/whole.sh" >&2; exit 2; }

[ $# -ge 4 ] || usage
n=$1 out=$2 crashes=$3
shift 3
mkdir "$out"

look() { # look: one answer, and whether that Linux is ready for the next crash
  local file=$out/new.$BASHPID
  timeout 30 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" python3 -I - look < "$here/next/whole.py" > "$file" 2> /dev/null || return 1
  boot=$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["boot"])' "$file") || return 1
  [[ $boot =~ ^[0-9a-f-]{36}$ ]] || return 1
  mv "$file" "$out/$boot.json"
  python3 -I -c 'import json, sys; one = json.load(open(sys.argv[1])); sys.exit(one["loaded"][0] != 0 or not one["worker"])' "$out/$boot.json"
}

follow() { # follow: asks each Linux until it is ready, and then only which one runs
  local boot='' now
  while true; do
    # ignored: no answer comes while the server crashes, and it is asked again.
    now=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id 2> /dev/null || true)
    if [ -n "$now" ] && [ "$now" != "$boot" ] && ! look; then boot=''; fi
    sleep 1
  done
}

look || { echo "server $n is not ready" >&2; exit 2; }
follow & follower=$!
trap 'kill "$follower" 2> /dev/null || true' EXIT # ignored: it may have ended already
code=0
"$@" || code=$?
for _ in $(seq 60); do look && break; sleep 1; done
kill "$follower"
rm -f -- "$out"/new.*
python3 -I "$here/next/whole.py" judge "$out" "$crashes" || exit
exit "$code"
