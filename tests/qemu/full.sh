#!/usr/bin/env bash
# Do machines go on after a crash of a server whose kept disk is full to the last block? The file that waits there to be
# deleted makes the room for what is written first. The control has no such file, and there no machine may go on.
#
#   full.sh <n> [<result folder>]
#
# n is a server of server.sh on which a second Linux waits: place/restarts.sh <n> 1 makes one.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# -ge 1 && $1 =~ ^[1-9]$ ]] || { sed -n '5s/^# *//p' "$0" >&2; exit 2; }
n=$1 out=${2:-$(mktemp -d)} passed=0 bad=0 spare=/keep/raise/spare
mkdir -p "$out"
# A quarter of an hour is longer than all that is asked here takes. Without it one call that never comes back holds the test.
on() { timeout 900 bash "${SERVER:-$here/server.sh}" ssh "$n" "$1" < /dev/null; }
check() { # check <what> <wanted> <got>: two empty answers are no agreement
  if [ -n "$2" ] && [ "$2" = "$3" ]; then echo "ok    $1"; passed=$((passed + 1)); else echo "FAIL  $1: wanted $2, got $3"; bad=$((bad + 1)); fi
}
boot() { on 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null; }
until_true() { # until_true <seconds> <command...>
  local end=$((SECONDS + $1))
  shift
  until "$@"; do [ "$SECONDS" -lt "$end" ] || return 1; sleep 1; done
}
another() { local now; now=$(boot); [ -n "$now" ] && [ "$now" != "$was" ]; }
leaves() { # leaves <how>: this Linux of the server ends and another one answers
  was=$(boot)
  timeout 10 bash "${SERVER:-$here/server.sh}" ssh "$n" "$1" < /dev/null > /dev/null 2>&1
  until_true 240 another || { echo 'the server does not answer any more'; exit 1; }
}
crash() { echo "PLANTED: a panic, $1"; leaves "taskset -c 1 sh -c 'echo c > /proc/sysrq-trigger'"; }
inside() { on "vx machine exec $1 -- cat /proc/sys/kernel/random/boot_id" 2> /dev/null; }
starts() { local at; for at in "${machines[@]}"; do inside "$at" || echo none; done | xargs; }
run() { [[ " $(starts) " != *" none "* ]]; }
is_protected() { on 'raise loaded > /dev/null'; }
status() { # status <name>: how it ends, and its first line
  on 'raise status > status; echo $? >> status; cat status' > "$out/$1.txt"
  echo "$(tail -1 "$out/$1.txt") $(sed -n '1s/.*: //p' "$out/$1.txt")"
}
# The first program speaks to the consoles alone.
said() { bash "${SERVER:-$here/server.sh}" console "$n" | grep -ac -- "$1"; }
says() { grep -c -- "$2" "$out/$1.txt"; } # says <name> <what>
# The last blocks one by one, by root, who may take what is set aside for root as well.
fill() { on "dd if=/dev/zero of=/keep/full bs=1M status=none; dd if=/dev/zero bs=4096 status=none >> /keep/full; df -k /keep | tail -1"; }

until_true 180 is_protected || { echo "no second Linux waits on server $n"; exit 2; }
machines=()
for _ in 1 2 3; do
  # shellcheck disable=SC2016 # for the server's own shell
  machines+=("$(on 'set -e; [ -s net ] || vx network create --json | jq -r .id > net
    disk=$(vx disk copy $(cat /root/python.disk) --json | jq -r .id)
    vx disk wait $disk > /dev/null 2>&1
    vx machine create $disk --cpus 1 --memory 256M --net eth0=$(cat net) --wait --json -- sleep infinity | jq -r .id')")
done
until_true 120 run || { echo "server $n does not run three machines"; exit 2; }
sleep 6
check 'three machines are kept, and the spare file has its room' "0 yes 32768" "$(status before) $(on "du -k $spare" | cut -f1)"

# shellcheck disable=SC2016 # for the server's own shell
on 'fallocate -l $(($(stat -f -c "%a * %S" /keep) - (12 << 20))) /keep/most'
check 'with 12 MiB left the server is not protected and says why' '1 no 1' \
  "$(status low) $(says low '^NOT PROTECTED: /keep has 1[012] MiB left, and with less than 16 the disk of one more machine is not kept$')"
on 'rm /keep/most'
check 'with room again it is' '0 yes' "$(status room)"

fill
begun=$(starts) room=$(said ' 32 MiB of the kept disk are free for what is written now')
check 'three starts are seen' 3 "$(wc -w <<< "$begun")"
crash 'with a kept disk that is full'
until_true 120 run
check 'the second Linux of the one that died answers' 1 "$(on "grep -c ' raise.boot=$was' /proc/cmdline")"
check 'all three machines are the same start' "$begun" "$(starts)"
on 'cat /run/raise/steps.txt; dmesg' > "$out/comeback.txt"
check 'its first program has made the room' $((room + 1)) "$(said ' 32 MiB of the kept disk are free for what is written now')"
check 'the program that brings them back was the last to be ended for memory' 1 "$(says comeback '^ *[0-9]* ms .*ended when memory runs out: -999$')"
# shellcheck disable=SC2016 # for the server's own shell
on 'for of in /proc/[0-9]*; do
    [ "$(cat "$of/oom_score_adj" 2> /dev/null || echo 0)" != -999 ] || tr "\0" "\n" < "$of/cmdline" | head -1
  done | sort | uniq -c' | tee "$out/last.txt"
check 'nothing but the machines keeps that place' '3 /usr/local/bin/virtax-vmm' "$(xargs < "$out/last.txt")"

echo '== the control: no spare file'
on 'rm /keep/full'
leaves 'systemctl reboot'
until_true 180 is_protected || echo 'no second Linux waits any more'
until_true 120 run
sleep 6
check 'the usual start made the spare file again' '0 yes 32768' "$(status again) $(on "du -k $spare" | cut -f1)"
on "systemctl stop raise-watch.timer; rm $spare"
check 'without it the server is not protected and says why' '1 no 1' "$(status missing) $(says missing "^NOT PROTECTED: $spare, which makes room .* is not there: ")"
fill
begun=$(starts)
crash 'with a kept disk that is full and no spare file'
until_true 120 run
check 'then the server starts again' 0 "$(on 'grep -c raise.boot= /proc/cmdline')"
check 'and the reason is known' 1 "$(on 'cat /var/lib/virtax/raised/last.json' | tee "$out/last.json" | grep -c 'No space left on device')"
now=$(starts)
check 'no machine is the same start' 0 "$(tr ' ' '\n' <<< "$now" | grep -cxF "$(tr ' ' '\n' <<< "$begun")")"
on 'rm -f /keep/full'
echo "$passed right, $bad failed"
[ "$bad" = 0 ]
