#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# A second panic while `raise grow` is at work after the first one, with a machine on the server that goes on, and with two
# connections to it. Server <n> is one of tests/rounds/next.sh, ready, and was started since its last crash.
#
#   second-panic.sh <n> <new folder> <program> enough|loaded
#
# <program> is raise/arm, built with the feature control-crash-at: it crashes the server after the step of `raise grow` that it
# is told. It takes the place of `raise grow` once, for the first crash, and all else stays the installed program.
#   enough   the machine runs already, and the next second Linux is not loaded yet. So the server has to restart as any
#            computer does: the start of the machine and both connections are lost, and each line that came to a caller has to
#            be in the machine's file.
#   loaded   the installed `raise grow` has done all of its work, and the next second Linux is loaded. So that one has to wake,
#            and the machine has to go on once more. Both connections are held only when the network's list of this start is there
#            already. Until then the server says that it is not protected. <program> is not used.
# second_panic.py says whether it came so. It ends with 0 then.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
usage() { sed -n '6,/^set -/s/^# \{0,1\}//p' "$here/second-panic.sh" >&2; exit 2; }
[[ $# = 4 && $1 =~ ^[0-9]+$ && ! -e $2 && -f $3 && $4 =~ ^(enough|loaded)$ ]] || usage
n=$1 out=$2 program=$3 step=$4 rc=0
on() { bash "$here/../qemu/server.sh" ssh "$n" "$@"; }

on 'cat > /usr/lib/raise/raise.crash-at && chmod 755 /usr/lib/raise/raise.crash-at' < "$program"
on "bash -s $step" < "$here/plant.sh"
if [ "$step" = enough ]; then what=planted crashes=(); else what=run crashes=(--crashes 1); fi

console=$(bash "$here/../qemu/server.sh" show "$n" | sed -n 's/^console=//p')
[ -f "$console" ] || { echo "server $n has no console" >&2; exit 2; }
python3 -I "$here/../hundred/panics.py" "$out.panics" A="$console" &
looks=$!
trap 'kill "$looks" 2> /dev/null || true' EXIT # ignored: it has ended already
for _ in $(seq 50); do [ ! -e "$out.panics" ] || break; sleep 0.1; done
[ -e "$out.panics" ] || { echo 'the look at the console did not begin' >&2; exit 2; }
python3 -I "$here/chain.py" "$what" "$out" --server "$n" "${crashes[@]}" || rc=$?
kill "$looks"
wait "$looks" || true # ignored: it ends by that signal
mv "$out.panics" "$out/panics.txt"
echo "$rc" > "$out/row-ended-with.txt"
on 'cat /keep/raise/planted.txt' > "$out/planted.txt"
on 'cat /proc/cmdline; cat /sys/kernel/kexec_crash_loaded' > "$out/linux-after.txt"
# ignored: its words are what is wanted, and second_panic.py reads them.
python3 -I "$here/../hundred/count.py" "$out" > "$out/second-count.txt" 2>&1 || true
python3 -I "$here/second_panic.py" "$out" "$step"
