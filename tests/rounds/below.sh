#!/usr/bin/env bash
# Why does a machine on a virtual test server miss traps of its breakpoint? Two test servers with virtax as published, and
# nothing of ours, run tests/rounds/traps.sh at the same time. In turn the threads of their processors run where they like,
# each on a processor of its own, and mixed on purpose (below.py). No crash is ordered.
#
#   below.sh <n> <folder> <runs> [<turns>]   servers n and n + 1 of tests/qemu/server.sh, made anew, and the raw output into
#                                            the new folder. On the real server, as root, with 13 GiB of memory free.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/below.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*"; }
[ $# -ge 3 ] && [ $# -le 4 ] && [ ! -e "$2" ] || usage
first=$1 runs=$3 turns=${4:-650} pids=() mover=''
mkdir "$2"
out=$(cd "$2" && pwd)

away() {
  [ -z "$mover" ] || kill "$mover" 2> /dev/null || true # ignored: it may have ended by itself
  server down "$first"
  server down "$((first + 1))"
}
trap away EXIT

for n in "$first" "$((first + 1))"; do
  server up "$n" --fresh --virtax release --mem 6144 --cpus 4
  pids+=("$(server show "$n" | sed -n 's/^pid=//p')")
  tar -C "$here" -c traps.sh traps.py | server ssh "$n" 'mkdir /root/traps && tar -x --no-same-owner -C /root/traps'
done

one() { # one <server> <how> <run>: how the program in a machine of this server fared
  server ssh "$1" "bash /root/traps/traps.sh \$(cat /root/python.disk) /root/traps/$2-$3 $turns" > /dev/null 2>&1 < /dev/null
  mkdir "$out/$2-$3-$1"
  server ssh "$1" "tar -C /root/traps/$2-$3 -c traps.txt where.txt" < /dev/null | tar -x --no-same-owner -C "$out/$2-$3-$1"
  say "$2 $3, server $1: of $((2 * turns)) busy turns $(grep -c '^lost.*busy' "$out/$2-$3-$1/traps.txt") with a loss"
}

for run in $(seq "$runs"); do
  for how in free apart mixed; do
    # Long enough for any run: it is ended when both have come to their end.
    python3 -I "$here/below.py" "${pids[@]}" "$how" 900 > "$out/$how-$run.txt" & mover=$!
    [ "$how" = mixed ] || { wait "$mover"; mover=''; }
    one "$first" "$how" "$run" & a=$!
    one "$((first + 1))" "$how" "$run" & b=$!
    wait "$a"
    wait "$b"
    [ -z "$mover" ] || { kill "$mover"; mover=''; }
  done
done
(cd "$out" && find . -type f ! -name SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) > "$out.sums"
mv "$out.sums" "$out/SHA256SUMS"
