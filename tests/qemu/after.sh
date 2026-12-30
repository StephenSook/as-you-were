#!/usr/bin/env bash
# What does a server look like some minutes after a crash? Its Linux dies of a planted panic with a machine of virtax in
# it. Minutes later the machine has to be the same start as before, no service of the second Linux may have failed, the
# next second Linux has to wait, and `raise status` has to say what a person should know there.
#
#   after.sh <n> <minutes> [<result folder>]
#
# n is a server of server.sh on which a second Linux waits: place/restarts.sh <n> 1 makes one. The panic comes on processor
# ON (1). With 0 it comes on the one that the server started with, and then no processor stays out.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# -ge 2 && $1 =~ ^[1-9]$ && $2 =~ ^[1-9][0-9]*$ && ${ON:-1} =~ ^[0-9]+$ ]] || { sed -n '6s/^# *//p' "$0" >&2; exit 2; }
n=$1 minutes=$2 out=${3:-$(mktemp -d)} bad=0
mkdir -p "$out"
# As long as the server is let run, and a quarter of an hour: longer than all that is asked here takes. Without it one call
# that never comes back holds the test.
on() { timeout $((minutes * 60 + 900)) bash "${SERVER:-$here/server.sh}" ssh "$n" "$@" < /dev/null; }
boot() { on 'cat /proc/sys/kernel/random/boot_id'; }
inside() { on "vx machine exec $machine -- cat /proc/sys/kernel/random/boot_id"; }
check() { # check <what> <wanted> <got>
  if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1: wanted $2, got $3"; bad=$((bad + 1)); fi
}

on 'raise loaded' || { echo "no second Linux waits on server $n"; exit 2; }
# shellcheck disable=SC2016 # for the server's own shell
machine=$(on 'set -e
  net=$(vx network create --json | jq -r .id)
  vx machine create $(cat /root/python.disk) --cpus 1 --memory 512M --net eth0=$net --wait --json -- sleep infinity | jq -r .id')
[ -n "$machine" ] || { echo "server $n makes no machine"; exit 2; }
of=$(on nproc) was=$(boot) start=$(inside)
[ -n "$start" ] || { echo 'the machine does not say which start it is'; exit 2; }
echo "PLANTED: a panic on processor ${ON:-1} of $of"
timeout 5 bash "${SERVER:-$here/server.sh}" ssh "$n" "taskset -c ${ON:-1} sh -c 'echo c > /proc/sysrq-trigger'" \
  < /dev/null > "$out/crash.txt" 2>&1 || true # ignored: the connection dies with the server
now=''
for _ in $(seq 120); do
  now=$(boot 2> /dev/null) || now=''
  [ -z "$now" ] || [ "$now" = "$was" ] || break
  sleep 1
done
[ -n "$now" ] && [ "$now" != "$was" ] || { echo 'the server does not answer any more'; exit 1; }
check 'the second Linux of the one that died answers' 1 "$(on "grep -c ' raise.boot=$was' /proc/cmdline" || true)" # ignored: 0 is an answer
# It goes on before virtax's worker is there, which alone passes on what is asked of it.
got=''
for _ in $(seq 60); do
  got=$(inside 2> /dev/null) || got=''
  [ -z "$got" ] || break
  sleep 1
done
check 'the machine is the same start' "$start" "$got"
echo "and now $minutes minutes"
on "sleep \$(($minutes * 60 - \$(cut -d. -f1 /proc/uptime)))"

check 'the machine still is' "$start" "$(inside || true)" # ignored: no answer is a wrong one
# This server has a SATA card. Whether one wakes its drives in turn shows on a real card alone, but not whether it may.
check 'a SATA card looks at all its ports at once' 1 "$(on 'cat /sys/module/libahci/parameters/ignore_sss')"
check 'no service failed' '' "$(on 'systemctl --failed --plain --no-legend' | cut -d' ' -f1 | xargs)"
check 'and systemd has ended the start' running "$(on 'systemctl is-system-running' || true)" # ignored: another word is an answer
rc=0
on 'raise status' > "$out/status.txt" || rc=$?
on 'journalctl -b -o cat -u raise-watch' > "$out/watch.txt"
for file in steps net; do on "cat /run/raise/$file.txt" > "$out/$file.txt"; done
check 'raise status says that the next second Linux waits' '0 1' "$rc $(grep -c "^protected against a crash of this server's Linux: yes" "$out/status.txt" || true)" # ignored: 0 is an answer
check 'the minute timer found nothing wrong' '' "$(grep 'NOT PROTECTED' "$out/watch.txt" || true)" # ignored: nothing is the right answer
# The first one of a start is one, and what the server's own system still did then can ask for another.
looks=$(on 'jq -r .looks.whole /run/raise/looked.json')
check 'raise-watch has looked at everything three times at most' yes "$([ "$looks" -le 3 ] && echo yes || echo "$looks times")"
check 'it says what stays away until the next start' 1 "$(grep -cE "^note: until the next start this server's drives and cards take fewer requests at a time, and [1-9][0-9]* MiB of its memory stay away" "$out/status.txt" || true)" # ignored: 0 is an answer
if [ "${ON:-1}" = 0 ]; then
  check 'all processors run' "$of" "$(on nproc)"
else
  check 'the processor that stays out is named' 1 "$(grep -c "^note: $((of - 1)) of $of processors run: " "$out/status.txt" || true)" # ignored: 0 is an answer
fi
# The memory of the dead Linux is there only once, and whoever calls it again must not take it a second time.
there='sha256sum /run/raise/left.json /run/raise/load.json /proc/iomem; cat /sys/kernel/kexec_crash_loaded /proc/sys/kernel/random/boot_id'
before=$(on "$there")
# shellcheck disable=SC2016 # for the server's own shell
codes=$(on 'raise grow > /dev/null & one=$!; raise grow > /dev/null & two=$!
  systemctl start raise-watch.service; look=$?; wait $one; one=$?; wait $two; echo "$one $? $look"')
check 'two more calls of raise grow at once, beside a look, change nothing' "0 0 0 $before" "$codes $(on "$there")"
cat "$out/status.txt"
echo "$bad failed"
[ "$bad" = 0 ]
