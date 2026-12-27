#!/usr/bin/env bash
# raise-watch looks at a server each minute. What does that cost the server, and does it still see what it has to see? After
# each look its answer is held against that of raise loaded, which looks at everything and is asked right after it.
#
#   quiet.sh <n> [<minutes>]
#
# n is a server of server.sh without a machine on which a second Linux waits: tests/rounds/next.sh ready <n> <release> makes
# one. At the end its timer goes on alone for <minutes> (10), and then no look may have been a whole one. COMMIT names the
# commit that is installed there, for the lines with the results, and SUFFIX is put behind the name of each: two builds can
# be measured beside each other.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# -le 2 && ${1:-} =~ ^[1-9]$ && ${2:-10} =~ ^[1-9][0-9]*$ ]] || { sed -n '4s/^# *//p' "$0" >&2; exit 2; }
minutes=${2:-10}
commit=${COMMIT:-$(git -C "$here" rev-parse HEAD 2> /dev/null || echo unknown)}
# One call that never comes back must not hold the test: all but the wait at the end takes some minutes.
timeout $((2400 + minutes * 60)) bash "${SERVER:-$here/server.sh}" ssh "$1" "bash -s $minutes $commit ${SUFFIX:-}" << 'EOS'
set -uo pipefail
minutes=$1 commit=$2 suffix=${3:-} bad=0 looked=/run/raise/looked.json lib=/usr/lib/raise
check() { # check <what> <wanted> <got>
  if [ "$2" = "$3" ]; then echo "ok    $1"; return; fi
  echo "FAIL  $1: wanted $2, got $3 (the last look at everything was because ${why:-?})"
  bad=$((bad + 1))
}
below() { # below <what> <most> <got>
  if [ "$3" -le "$2" ]; then echo "ok    $1: $3, and at most $2 are right"; else echo "FAIL  $1: $3, and at most $2 are right"; bad=$((bad + 1)); fi
}
fact() { # fact <id> <unit> <number>...: the middle one, and the worst
  local id=$1 unit=$2 all
  shift 2
  mapfile -t all < <(printf '%s\n' "$@" | sort -n)
  printf 'FACT {"id": "%s", "value": %s, "unit": "%s", "n": %s, "worst": %s, "commit": "%s", "run": "bash tests/qemu/quiet.sh <server>"}\n' \
    "$id$suffix" "${all[$#/2]}" "$unit" "$#" "${all[-1]}" "$commit"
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
subprocess.run(sys.argv[1:], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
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

boot=$(cat /proc/sys/kernel/random/boot_id)
# A program from before this file was there has no such count. One that does not read ends this test.
whole() { if [ -e "$looked" ]; then jq -e .looks.whole "$looked" || echo unreadable; else echo 0; fi; }
answers() { # what the last look left for the worker and how it ended, held against raise loaded. That one leaves its own
  local rc=0 all told
  told=$(jq -r --arg boot "$boot" 'if .boot == $boot and .at_ms > 0 then .lacks[] else error("of another start") end' \
    /run/raise/server.json | sort) || { echo 'what the worker is told does not read'; return; }
  all=$(raise loaded 2>&1) || rc=$?
  all=$(sed -n 's/^NOT PROTECTED: //p' <<< "$all" | sort)
  if [ "$1 $told" = "$rc $all" ]; then echo same; else echo "the look ended with $1 and said \"$told\", raise loaded ended with $rc and said \"$all\""; fi
}
held=0
look() { # one look as the timer makes it: how it ended, how many whole ones that was, and in $said what it wrote down
  local from rc=0 before agrees
  before=$(whole) from=$(date +%s.%6N)
  # systemd lets nobody start a service more than five times in ten seconds, and here a look takes some hundredths of one.
  systemctl reset-failed raise-watch.service 2> /dev/null
  systemctl start raise-watch.service > /dev/null 2>&1 || rc=$?
  journalctl --sync
  said=$(journalctl -b -o cat -u raise-watch.service --since "@$from" | grep '^NOT PROTECTED: ')
  ended="$rc $(($(whole) - before))"
  why=$(jq -r .looks.because "$looked")
  # raise loaded tells the worker too, and then the next look has another answer before it than its own.
  [ "${wanted:-same}" != unasked ] || return 0
  agrees=$(answers "$rc")
  held=$((held + 1))
  [ "$agrees" = "${wanted:-same}" ] || [[ ${wanted:-same} = other && $agrees != same ]] || check "  this look and raise loaded say the same" same "$agrees"
}
settled() { # a whole look that has changed something itself, as when it made an image, is followed by another one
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
# In the middle: what others start on this server meanwhile is counted too.
below 'programs that a quiet look starts' 3 "$(printf '%s\n' "${programs[@]}" | sort -n | sed -n 3p)"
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
begin() { # begins a look and does not wait for it
  systemctl reset-failed raise-watch.service 2> /dev/null
  systemctl start --no-block raise-watch.service
}
dies_at_image() { # the one who makes the image is ended before it has begun, and the look goes on without it
  comes_to 'bash /usr/lib/raise/arm.sh now'
  comes_to 'flock 9'
  pkill -KILL -fx 'bash /usr/lib/raise/arm.sh now' || check 'who makes the image can be ended' yes no
  ends
  flock -u 9
}
stop_at_lock() { # stops one in the middle: its marks are there, and arm.sh has not asked anything yet
  exec 7> /run/raise/remember.lock
  flock 7
  begin
  comes_to 'flock -w 20 8'
}
comes_to() { # until this program runs
  for _ in {1..300}; do ! pgrep -fx "$1" > /dev/null || return 0; sleep 0.1; done
  check "the look comes to its $1" yes no
}
goes_on() { # lets it go on, and waits for its end
  flock -u 7
  ends
}
ends() {
  for _ in {1..600}; do
    case $(systemctl show --property ActiveState --value raise-watch.service) in inactive | failed) return 0 ;; esac
    sleep 0.1
  done
  check 'the look comes to its end' yes no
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
worker=/usr/local/bin/virtax-worker monitor=/usr/local/bin/virtax-vmm
other() { # other <file>: a copy in $PWD/planted with another last byte, as long and as old
  cp -p "$1" planted
  printf x | dd of=planted bs=1 seek=$(($(stat -c %s planted) - 1)) conv=notrunc status=none
  touch -r "$1" planted
}
under() { other "$1"; mount --bind planted "$1"; }
plant 'a program of virtax with one other byte' "$worker on the drive is of another build" "under $worker" "umount $worker; rm planted"
place() { # the other one takes its name, as an update does it, and the one from before is kept
  other "$1"
  cp -p "$1" /usr/local/was
  mv planted /usr/local/next
  mv /usr/local/next "$1"
}
# A program that runs shows by itself that its file is another one. The worker keeps monitors ready for the next machines,
# and its storage server is the worker's program too.
systemctl stop virtax-worker virtax-storage
pkill -x virtax-vmm
for _ in {1..50}; do pgrep -x virtax-vmm > /dev/null || break; sleep 0.1; done
check 'no worker and no monitor runs' '' "$(pgrep -x 'virtax-vmm|virtax-worker')"
settled
# As a raise status that had judged before the change, and writes that down after this look has found it.
place "$monitor"
# Where arm.sh reads and writes the last reasons it stands still as long as nobody is at the other end.
rm -f /run/raise/told
mkfifo -m 600 /run/raise/told
begin
comes_to 'cat /run/raise/told'
check 'a look finds that another program lies in the place of ours' yes \
  "$(jq -r 'if any(.lacks[]; startswith("'"$monitor"' on the drive is of another build")) then "yes" else .lacks end' /run/raise/server.json)"
jq -n -c --arg boot "$boot" --argjson at "$(awk '{ printf "%d", $1 * 1000 }' /proc/uptime)" '{boot: $boot, at_ms: $at, lacks: []}' > late
mv late /run/raise/server.json
timeout 20 bash -c 'echo others > /run/raise/told; cat /run/raise/told > /dev/null' || check 'the look goes on' yes no
ends
check 'planted: somebody else says after that that all is right, before the look has ended' '1 []' \
  "$(systemctl show --property ExecMainStatus --value raise-watch.service) $(jq -c .lacks /run/raise/server.json)"
rm /run/raise/told
look
check '  and the next look does not take that for the answer of the last one' '1 named' \
  "${ended% *} $(jq -r 'if any(.lacks[]; startswith("'"$monitor"' on the drive is of another build")) then "named" else .lacks end' /run/raise/server.json)"
mv /usr/local/was "$monitor"
settled
for file in "$monitor" "$worker"; do
  plant "another ${file##*/} under its name, and none runs" "$file on the drive is of another build" "place $file" "mv /usr/local/was $file"
done
systemctl start virtax-storage virtax-worker
for _ in {1..100}; do ! pgrep -x virtax-vmm > /dev/null || break; sleep 0.1; done
sleep 1
settled
plant 'another virtax-worker under its name, and the worker runs' "$worker on the drive is of another build" "place $worker" \
  "mv /usr/local/was $worker"
record=/var/lib/virtax/installed-server-version-worker
plant 'the record of the installed worker is empty' "virtax-worker.service is loaded here, and there is no $record" \
  "cp -p $record planted; : > $record" "mv planted $record"
plant 'something without a drive lies over a folder that the own system needs' '.*raise-next' \
  'mount -t tmpfs none /usr/share/virtax' 'umount /usr/share/virtax; rm /run/raise/tried'
# The worker takes such folders away, because no monitor holds them.
plant 'more machines than the second Linux has memory for' 'the second Linux has [0-9]* MiB, and with 4[0-9]* machines' \
  'systemctl kill --signal STOP virtax-worker; mkdir -p /keep/machines/planted-{1..400}; touch /keep/machines/planted-{1..400}/order' \
  'rm -r /keep/machines/planted-*; systemctl kill --signal CONT virtax-worker'
# What was loaded can lie anywhere when the server has none of its own.
image=$lib/second-$(uname -r).img
cp -p "$image" /usr/local/own.img
mv "$image" /usr/local/was
raise arm --image /usr/local/own.img > /dev/null || check 'an image from another place is loaded' yes no
settled
check 'an image from another place is loaded, and a look at that is a quiet one' '0 0' "$ended"
other /usr/local/own.img
mv planted /usr/local/own.img
look
check 'planted: another one takes its name, and the next look makes one of this server and loads that' '0 1 1' \
  "$ended $([ -e "$image" ] && cat /sys/kernel/kexec_crash_loaded)"
rm /usr/local/own.img /usr/local/was
settled

echo '== what changes while a look is made'
sysctl -q kernel.panic_on_oops=0
stop_at_lock
sysctl -q kernel.panic_on_oops=1
goes_on
check 'planted: a switch was off right before the look, and on when it was asked' '[]' "$(jq -c .lacks /run/raise/server.json)"
sysctl -q kernel.panic_on_oops=0
look
check '  and when it is off again the next look names it' '1 named' \
  "${ended% *} $(grep -q '^NOT PROTECTED: kernel.panic_on_oops is off' <<< "$said" && echo named || echo "$said")"
sysctl -q kernel.panic_on_oops=1
settled
systemctl kill --signal STOP virtax-worker
many() { mkdir -p /keep/machines/planted-{1..400}; touch /keep/machines/planted-{1..400}/order; }
many
stop_at_lock
rm -r /keep/machines/planted-*
goes_on
check 'planted: too many machines right before the look, and fewer when they were counted' '[]' "$(jq -c .lacks /run/raise/server.json)"
many
look
check '  and when they are back the next look names it' '1 named' \
  "${ended% *} $(grep -q '^NOT PROTECTED: the second Linux has [0-9]* MiB, and with 4' <<< "$said" && echo named || echo "$said")"
rm -r /keep/machines/planted-*
systemctl kill --signal CONT virtax-worker
settled

echo '== what the next look puts right by itself'
right() { # right <what> <do it>
  eval "$2"
  look
  check "planted: $1" '0 1 0' "${ended% *} $(cat /sys/kernel/kexec_crash_loaded) $(raise loaded > /dev/null; echo $?)"
  why_right=$why
  settled
}
right 'the second Linux was taken out' 'kexec -p -u'
right 'KVM was loaded anew' 'modprobe -r kvm_amd; modprobe kvm_amd'
polls=/sys/module/kvm/parameters/halt_poll_ns
right 'KVM has another setting' "echo $(($(cat "$polls") + 1)) > $polls"
check 'that look says why it was made' yes "$([[ $why_right = 'something changed in '* ]] && echo yes || echo "$why_right")"
check 'raise status says it of the last one' 1 "$(raise status | grep -cxF "whole looks of raise-watch since then: $(whole), the last one because $why")"

echo '== what comes and goes with each machine'
systemctl kill --signal STOP virtax-worker
plant 'a machine runs, and a crash would write none down' '1 machines run, and nothing would write' \
  'mkdir /keep/machines/planted && touch /keep/machines/planted/order' 'rm -r /keep/machines/planted'
# One that stays down: its folder is there, and a crash has nothing to write down of it.
mkdir -p /keep/machines/planted /keep/worker
echo '{"why": "planted"}' > /keep/worker/planted.json
touch /keep/machines/planted/order
look
check 'one more machine is no reason to look at everything' '0 0' "$ended"
rm -r /keep/machines/planted
look
check 'and one less neither' '0 0' "$ended"
rm /keep/worker/planted.json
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

echo '== what is known of crashes is on the drive too'
history=/var/lib/raise/wakes.jsonl
check 'no crash is known here yet' no "$([ -e "$history" ] && echo yes || echo no)"
(umask 077; echo '{}' > "$history")
settled
before=$(whole)
for _ in 1 2 3 4 5 6; do look; done
check 'planted: a copy of that with the right mode, and six looks are quiet ones' 0 "$(($(whole) - before))"
rm "$history"
settled

echo '== answers that are too old, and what an image was made from'
sleep "$(awk '{ print $1 < 302 ? 302 - $1 : 0 }' /proc/uptime)"
jq -c '.at_ms = 1' /run/raise/server.json > planted && cat planted > /run/raise/server.json
look
check 'planted: nobody has looked for longer than the worker waits, and then everything is looked at' '0 1' "$ended"
settled
# As after a start: the image is there, and nobody knows from what.
touch /run/raise/tried
mv "$looked" planted
look
check 'the first look does not say from what the image was made' '""' "$(jq -c .made "$looked")"
settled
rm planted
# From here on nothing changes, and three times the last image is an hour old.
before=$(whole) images=0
for hour in 1 2 3; do
  touch -d '61 minutes ago' /run/raise/tried
  look
  [ "$hour" != 1 ] || check '  and an hour after it was made everything is looked at' '0 1' "$ended"
  for _ in 1 2 3; do look; done
  [ -z "$(find /run/raise/tried -mmin -5)" ] || images=$((images + 1))
done
check 'three hours in which nothing changes: one look at everything, and one new image to compare' '1 1' "$(($(whole) - before)) $images"
real=$(jq -c .made "$looked")
others() { # as if this server had got other drives since the image was made, an hour ago
  jq -c '.made = "others"' "$looked" > planted && cat planted > "$looked"
  rm planted
  touch -d '61 minutes ago' /run/raise/tried
}
others
exec 9> /run/raise/arm.lock
flock 9
begin
dies_at_image
check 'planted: other drives, and who makes the new image is ended. It does not count as made' '"others"' "$(jq -c .made "$looked")"
look
check '  so the next look makes it' "0 1 $real" "$ended $(jq -c .made "$looked")"
settled
# As on a drive that is full: a command of it fails, and nobody has written a reason down.
others
chattr +i "$lib"
look
check 'planted: other drives, and no image can be written. The look says so' "1 1 named" \
  "$ended $(grep -q "^NOT PROTECTED: the second Linux' image was not made anew: " <<< "$said" && echo named || echo "$said")"
check '  and that it was made is nowhere' '"others"' "$(jq -c .made "$looked")"
settled
check '  the looks after it are quiet ones and say the same' '1 0' "$ended"
chattr -i "$lib"
touch -d '11 minutes ago' /run/raise/tried
jq -c '.again_ms = 1' "$looked" > planted && cat planted > "$looked"
rm planted
look
check '  and ten minutes after it, when there is room again, it is made' "0 1 $real" "$ended $(jq -c .made "$looked")"
settled
moment=$(jq .due_ms "$looked")
touch "$lib/release"
look
check 'planted: a file of ours was written to, and that look is a whole one' '0 1' "$ended"
settled
check '  and the look of each day comes no later because of it' "$moment" "$(jq .due_ms "$looked")"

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
# The last three of them: the bytes of all that is loaded, a new image, and that there are no more.
from() { # from <how many before the last>: the look of each day goes on there with the next look
  jq -c ".due_ms = 1 | .parts = $((all - 1 - $1))" "$looked" > planted && cat planted > "$looked"
  rm planted
}
all=$parts
from 1
exec 9> /run/raise/arm.lock
flock 9
look
check 'while somebody else makes an image the new one is not compared, and that part is asked again' "0 0 $((all - 2))" "$ended $(jq .parts "$looked")"
flock -u 9
look
check '  and it is when he is done' "0 0 $((all - 1))" "$ended $(jq .parts "$looked")"
look
spoil() { # A drive that lost what is in a block of a file: the file system does not know it. Written past it, to the drive.
  local drive was block
  sync "$image"
  drive=$(findmnt -n -o SOURCE -T "$image") before=$(sha256sum < "$image") was=$(stat -c '%i %s %y %z' "$image")
  block=$(filefrag -b4096 -v "$image" | awk '$1 == "0:" { print $4 + 0 }')
  dd if=/dev/urandom of="$drive" bs=4096 seek="$((block + 1))" count=1 conv=notrunc,fsync status=none
  echo 1 > /proc/sys/vm/drop_caches
  check 'planted: the image on the drive is another one, and its size, times and number are the same' 'other same' \
    "$([ "$(sha256sum < "$image")" = "$before" ] || echo other) $([ "$(stat -c '%i %s %y %z' "$image")" != "$was" ] || echo same)"
}
spoil
from 2
stop_at_lock
pkill -KILL -fx 'bash /usr/lib/raise/arm.sh watch'
goes_on
check 'when the look of each day finds it, and is ended before it has looked at everything, the worker is told all the same' yes \
  "$(jq -r 'if any(.lacks[]; startswith("the second Linux was loaded from another image than ")) then "yes" else .lacks end' /run/raise/server.json)"
look
check '  and the next look is a whole one and makes a new image' '0 1' "$ended"
check '  which is the right one again' "$before" "$(sha256sum < "$image")"
settled
# The part that found it is asked again, as the look that it had called for did not come to its end.
for _ in {1..5}; do
  [ "$(jq .due_ms "$looked")" = 1 ] || break
  look
done
check '  and the look of each day goes on where it was, and comes to its end' '0 0' "$ended"
spoil
wanted=other
look
check 'a quiet look does not see that' '0 0' "$ended"
# raise loaded was asked by this test, and has told the worker. On a server where nobody asks there is only the daily look.
jq -c '.lacks = []' /run/raise/server.json > planted && cat planted > /run/raise/server.json
wanted=unasked
daily
wanted=
check 'the look of each day does, and a new one is made and loaded' '0 1 1 0' "$ended $(cat /sys/kernel/kexec_crash_loaded) $(raise loaded > /dev/null; echo $?)"
check 'raise status says how that was found' 1 "$(raise status | grep -c 'the last one because the look of each day found this: the second Linux was loaded from another image than ')"
check 'and the image is the right one again' "$before" "$(sha256sum < "$image")"
settled
# It goes into the image, and an update of the server brings another one some day. It works as before.
tool=$(realpath "$(command -v nft)")
cp -p "$tool" tool
cp -p "$tool" "$tool.next"
echo >> "$tool.next"
mv "$tool.next" "$tool"
look
check 'planted: another program of the server that the image has too, and a quiet look does not see that' '0 0' "$ended"
from 1
stop_at_lock
check '  the look of each day does, and as long as no new image is loaded nobody is told that this server is not protected' '[]' \
  "$(jq -c .lacks /run/raise/server.json)"
exec 9> /run/raise/arm.lock
flock 9
flock -u 7
comes_to 'flock 9'
pkill -KILL -fx 'bash /usr/lib/raise/arm.sh (watch|now)' || check 'arm.sh can be ended' yes no
goes_on
flock -u 9
look
check '  when it is ended after its first answer, before the new image, the next look is a whole one and makes that' '0 1 other' \
  "$ended $([ "$before" = "$(sha256sum < "$image")" ] || echo other)"
mv tool "$tool.next"
mv "$tool.next" "$tool"
touch -d '61 minutes ago' /run/raise/tried
settled
daily
settled
cp -p "$tool" tool
cp -p "$tool" "$tool.next"
echo >> "$tool.next"
mv "$tool.next" "$tool"
settled
daily
check 'the look of each day does, and a new image is made and loaded, though the last one is not an hour old' '0 1 1 0 other' \
  "$ended $(cat /sys/kernel/kexec_crash_loaded) $(raise loaded > /dev/null; echo $?) $([ "$before" = "$(sha256sum < "$image")" ] || echo other)"
mv tool "$tool.next"
mv "$tool.next" "$tool"
settled
from 1
stop_at_lock
exec 9> /run/raise/arm.lock
flock 9
flock -u 7
dies_at_image
check '  the old one is back, and who makes the image for it is ended. Nobody knows from what it was made then' '"" other' \
  "$(jq -c .made "$looked") $([ "$before" = "$(sha256sum < "$image")" ] || echo other)"
look
check '  and the next look makes it' "0 1 $before" "$ended $(sha256sum < "$image")"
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
echo "$held looks were held against raise loaded"
echo "$bad failed"
[ "$bad" = 0 ]
EOS
