#!/usr/bin/env bash
# raise-watch looks at a server each minute. What does that cost the server, and does it still see what it has to see?
#
#   quiet.sh <n> [<minutes>]
#
# n is a server of server.sh without a machine on which a second Linux waits: tests/rounds/next.sh ready <n> <release> makes
# one. At the end its timer goes on alone for <minutes> (10), and then no look may have been a whole one. COMMIT names the
# commit that is installed there, for the lines with the results.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# -le 2 && ${1:-} =~ ^[1-9]$ && ${2:-10} =~ ^[1-9][0-9]*$ ]] || { sed -n '4s/^# *//p' "$0" >&2; exit 2; }
minutes=${2:-10}
commit=${COMMIT:-$(git -C "$here" rev-parse HEAD 2> /dev/null || echo unknown)}
# One call that never comes back must not hold the test: all but the wait at the end takes some minutes.
timeout $((1500 + minutes * 60)) bash "${SERVER:-$here/server.sh}" ssh "$1" "bash -s $minutes $commit" << 'EOS'
set -uo pipefail
minutes=$1 commit=$2 bad=0 looked=/run/raise/looked.json lib=/usr/lib/raise
check() { # check <what> <wanted> <got>
  if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1: wanted $2, got $3"; bad=$((bad + 1)); fi
}
below() { # below <what> <most> <got>
  if [ "$3" -le "$2" ]; then echo "ok    $1: $3, and at most $2 are right"; else echo "FAIL  $1: $3, and at most $2 are right"; bad=$((bad + 1)); fi
}
fact() { # fact <id> <unit> <number>...: the middle one, and the worst
  local id=$1 unit=$2 all
  shift 2
  mapfile -t all < <(printf '%s\n' "$@" | sort -n)
  printf 'FACT {"id": "%s", "value": %s, "unit": "%s", "n": %s, "worst": %s, "commit": "%s", "run": "bash tests/qemu/quiet.sh <server>"}\n' \
    "$id" "${all[$#/2]}" "$unit" "$#" "${all[-1]}" "$commit"
}
raise loaded > /dev/null || { echo 'no second Linux waits here'; exit 2; }
systemctl stop raise-watch.timer
trap 'systemctl start raise-watch.timer' EXIT

# This server's own count of the programs that were started on it, and of what one program and all that it waited for have
# read, from a drive or from memory.
started() { awk '$1 == "processes" { print $2 }' /proc/stat; }
cost() { # cost <command>: puts the programs, the KiB and the milliseconds that it took behind those of the calls before
  local one from to
  from=$(started)
  one=$(python3 -I -c 'import subprocess, sys, time
begin = time.monotonic()
subprocess.run(sys.argv[1:], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
took = time.monotonic() - begin
print(dict(line.split(": ") for line in open("/proc/self/io"))["rchar"].strip(), round(took * 1000))' "$@") || { echo "cannot count what $1 costs"; exit 2; }
  to=$(started)
  programs+=("$((to - from - own))") kib+=("$((${one% *} / 1024 - read))") ms+=("${one#* }")
}
fresh() { programs=() kib=() ms=(); }
fresh
# What this way of counting starts and reads by itself. /bin/true is one program and reads next to nothing.
own=0 read=0
for _ in 1 2 3; do cost /bin/true; done
own=$((programs[2] - 1)) read=${kib[2]}
fresh

whole() { jq .looks.whole "$looked" 2> /dev/null || echo 0; }
look() { # one look as the timer makes it: how it ended, how many whole ones that was, and in $said what it wrote down
  local from rc=0 before
  before=$(whole) from=$(date +%s.%6N)
  # systemd lets nobody start a service more than five times in ten seconds, and here a look takes some hundredths of one.
  systemctl reset-failed raise-watch.service 2> /dev/null
  systemctl start raise-watch.service > /dev/null 2>&1 || rc=$?
  journalctl --sync
  said=$(journalctl -b -o cat -u raise-watch.service --since "@$from" | grep '^NOT PROTECTED: ')
  ended="$rc $(($(whole) - before))"
}
settled() { # the marks of a whole look are from before it, so one that has changed something is followed by another one
  for _ in 1 2 3; do
    look
    [ "${ended#* }" != 0 ] || break
  done
}
settled
check 'on a server where all is right and nothing has changed a look is a quiet one' '0 0' "$ended"

echo '== what a look costs'
read -ra command <<< "$(systemctl show --property ExecStart --value raise-watch.service | sed 's/.*argv\[\]=\(.*\) ; ignore_errors.*/\1/')"
echo "      each minute this server calls: ${command[*]}"
for _ in 1 2 3 4 5; do cost "${command[@]}"; done
below 'programs that a quiet look starts' 3 "$(printf '%s\n' "${programs[@]}" | sort -n | tail -1)"
below 'KiB that it reads' 1024 "$(printf '%s\n' "${kib[@]}" | sort -n | tail -1)"
fact quiet-look-programs 'programs that a look of raise-watch starts when nothing has changed, middle' "${programs[@]}"
fact quiet-look-kib 'KiB that a look of raise-watch reads when nothing has changed, middle' "${kib[@]}"
fact quiet-look-ms 'ms that a look of raise-watch takes when nothing has changed, middle' "${ms[@]}"
fresh
for _ in 1 2 3 4 5; do cost bash "$lib/arm.sh" watch; done
fact whole-look-programs 'programs that a look at everything starts, middle' "${programs[@]}"
fact whole-look-kib 'KiB that a look at everything reads, middle' "${kib[@]}"
fact whole-look-ms 'ms that a look at everything takes, middle' "${ms[@]}"

echo '== what goes wrong is named by the next look'
plant() { # plant <what> <how the reason begins> <do it> <take it back>
  eval "$3"
  look
  # It can stand there twice: in what was tried against it and at the end.
  check "planted: $1" '1 named' "${ended% *} $(grep -q "^NOT PROTECTED: $2" <<< "$said" && echo named || echo "$said")"
  settled
  check '  the looks after it are quiet ones and fail too' '1 0' "$ended"
  eval "$4"
  look
  check '  and the next one after it was taken back is right again' 0 "${ended% *}"
  settled
}
plant 'after an error in the kernel this Linux would run on' 'kernel.panic_on_oops is off' \
  'sysctl -q kernel.panic_on_oops=0' 'sysctl -q kernel.panic_on_oops=1'
late=/sys/module/kernel/parameters/crash_kexec_post_notifiers
plant 'other parts of the kernel run first' 'crash_kexec_post_notifiers is on' "echo Y > $late" "echo N > $late"
plant 'others get into /keep' 'others than root get into /keep' 'chmod 755 /keep' 'chmod 700 /keep'
plant 'a file of ours is gone' "$lib/units/virtax-storage.conf is not there" \
  "mv $lib/units/virtax-storage.conf planted" "mv planted $lib/units/virtax-storage.conf"
# Without a list nothing can be loaded, and what was in the way of that is tried again after ten minutes (arm.sh), or at once
# when nobody has tried before.
plant 'nobody looks after the list of the network' '.*raise-net' 'systemctl stop raise-net' 'systemctl start raise-net
  for _ in {1..60}; do ! "$lib/raise-net" status /keep/raise/net.json > /dev/null || break; sleep 1; done; sleep 6; rm /run/raise/tried'
worker=/usr/local/bin/virtax-worker
other() { # the same program with another last byte, as long and as old
  cp -p "$worker" planted
  printf x | dd of=planted bs=1 seek=$(($(stat -c %s planted) - 1)) conv=notrunc status=none
  touch -r "$worker" planted
  mount --bind planted "$worker"
}
plant 'a program of virtax with one other byte' "$worker on the drive is of another build" other "umount $worker; rm planted"
# The worker takes such folders away, because no monitor holds them.
plant 'more machines than the second Linux has memory for' 'the second Linux has [0-9]* MiB, and with 4[0-9]* machines' \
  'systemctl kill --signal STOP virtax-worker; mkdir -p /keep/machines/planted-{1..400}; touch /keep/machines/planted-{1..400}/order' \
  'rm -r /keep/machines/planted-*; systemctl kill --signal CONT virtax-worker'

echo '== what the next look puts right by itself'
right() { # right <what> <do it>
  eval "$2"
  look
  check "planted: $1" '0 1 0' "${ended% *} $(cat /sys/kernel/kexec_crash_loaded) $(raise loaded > /dev/null; echo $?)"
  settled
}
right 'the second Linux was taken out' 'kexec -p -u'
right 'KVM was loaded anew' 'modprobe -r kvm_amd; modprobe kvm_amd'
polls=/sys/module/kvm/parameters/halt_poll_ns
right 'KVM has another setting' "echo $(($(cat "$polls") + 1)) > $polls"
check 'the last whole look says why it was made' 1 "$(raise status | grep -c '^whole looks of raise-watch since then: [0-9]*, the last one because something changed in ')"

echo '== what comes and goes with each machine'
systemctl kill --signal STOP virtax-worker
mkdir /keep/machines/planted
touch /keep/machines/planted/order
look
check 'one more machine is no reason to look at everything' '0 0' "$ended"
rm -r /keep/machines/planted
look
check 'and one less neither' '0 0' "$ended"
systemctl kill --signal CONT virtax-worker

echo '== what changes by itself'
none='^note: raise-watch has looked at everything 5 times in the last '
jq -c '.looks.recent = []' "$looked" > planted && cat planted > "$looked"
check 'raise status says nothing of it as long as nothing does' 0 "$(raise status | grep -c "$none")"
for _ in 1 2 3 4 5; do
  touch "$lib/release"
  look
  check 'planted: a file of ours is another one at each look, and each is a whole one' '0 1' "$ended"
done
check 'raise status says it then, and what it is' 1 \
  "$(raise status | grep -c "$none.* The last time it was because something changed in this program and all beside it$")"
rm planted
settled

echo '== what no mark shows'
daily() { # the look of each day, now: how many looks it takes until it is through or one of them is a whole one
  jq -c '.due_ms = 1 | .parts = 0' "$looked" > planted && cat planted > "$looked"
  rm planted
  longest=0
  for ((parts = 1; parts <= 30; parts++)); do
    local from=${EPOCHREALTIME/./}
    look
    local took=$(((${EPOCHREALTIME/./} - from) / 1000))
    echo "      part $parts: $took ms, ended $ended"
    [ "$took" -le "$longest" ] || longest=$took
    [ "$ended" = '0 0' ] && [ "$(jq .due_ms "$looked")" = 1 ] || break
  done
}
daily
check 'the look of each day comes to its end in quiet looks' '0 0' "$ended"
below 'looks that it is spread over' 15 "$parts"
fact daily-look-part-ms 'ms that the longest part of the look of each day takes' "$longest"
# A drive that lost what is in a block of a file: the file system does not know it. Written past it, to the drive itself.
image=$lib/second-$(uname -r).img
sync "$image"
drive=$(findmnt -n -o SOURCE -T "$image") before=$(sha256sum < "$image") was=$(stat -c '%i %s %y %z' "$image")
block=$(filefrag -b4096 -v "$image" | awk '$1 == "0:" { print $4 + 0 }')
dd if=/dev/urandom of="$drive" bs=4096 seek="$((block + 1))" count=1 conv=notrunc,fsync status=none
echo 1 > /proc/sys/vm/drop_caches
check 'planted: the image on the drive is another one, and its size, times and number are the same' 'other same' \
  "$([ "$(sha256sum < "$image")" = "$before" ] || echo other) $([ "$(stat -c '%i %s %y %z' "$image")" != "$was" ] || echo same)"
look
check 'a quiet look does not see that' '0 0' "$ended"
daily
check 'the look of each day does, and a new one is made and loaded' '0 1 1 0' "$ended $(cat /sys/kernel/kexec_crash_loaded) $(raise loaded > /dev/null; echo $?)"
check 'raise status says how that was found' 1 "$(raise status | grep -c 'the last one because the look of each day found this: ')"
check 'and the image is the right one again' "$before" "$(sha256sum < "$image")"
settled

echo "== the timer alone for $minutes minutes"
before=$(whole) times=0 last=
systemctl start raise-watch.timer
for ((second = 0; second < minutes * 60; second += 5)); do
  sleep 5
  now=$(cat /run/raise/watched)
  [ "$now" = "$last" ] || { times=$((times + 1)) last=$now; }
done
check 'no look was a whole one' 0 "$(($(whole) - before))"
check 'and there was one in each minute or so' yes "$([ "$times" -ge $((minutes * 60 / 75)) ] && echo yes || echo "$times looks")"
check 'this server is protected' 0 "$(raise loaded > /dev/null; echo $?)"
echo "$bad failed"
[ "$bad" = 0 ]
EOS
