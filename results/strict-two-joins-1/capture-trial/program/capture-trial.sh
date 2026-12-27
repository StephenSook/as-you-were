#!/bin/bash
# shellcheck disable=SC2016 # what stands in single quotes is read by the server
# capture-trial.sh <folder> [words of a round]: a TRIAL of lane strict, and no round that counts.
# Three test servers of one cluster with our build and a second Linux. On worker-2 two machines each write a line to
# their disk and wait for each (fsync). The Linux of worker-2 panics. While that server is away, ONE
# `vx machine capture` of the first machine is ordered at the desk. The second machine is the control: the same,
# without a capture. Then, of each machine:
#   went on       does it confirm writes again, and how long after the server answered a ping again
#   longest       the longest wait of one write for its confirmation, as the machine measured it
#   on the disk   it is stopped and started: is every line there that it said was confirmed
# and of the first one:
#   capture       did the point become ready
#   in the capture   a machine made from the point: its file from 1 without a hole, at least the count told before the
#                 crash. virtax's own open issue says that a point accepted while a storage server starts can become
#                 ready without the last flushed writes; so lines missing here are counted apart from the two above.
# and of worker-2: how often its storage server said "attaches again" since the comeback, and the monitors their lines
# of a lost disk. Without "attaches again" a trial says nothing about two joins at once; it still counts for the
# question whether an ordered capture hurts.
# A machine that does not write again within 150 s: the threads, files and lines of the monitors are saved, then the
# storage server of worker-2 is started anew, and it is waited 180 s more.
set -u
f=$1; mkdir -p "$f"
src=${STRICT_SRC:?the tree with tests/qemu}; at=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$src/tests/qemu/server.sh" "$@"; }
desk() { server ssh 63 "$@"; }
w2() { server ssh 61 "$@"; }
say() { echo "$(date -u +%T) $*" | tee -a "$f/trial.txt"; }
ms() { echo $(( ($(date +%s%N) - $1) / 1000000 )); }
not_played() { say "NOT PLAYED: $*"; echo TRIAL-ENDED; exit 3; }
phase() { desk "vx machine get $1 --json | jq -r .phase" 2> /dev/null; }
until_phase() { for _ in $(seq 1 "$3"); do [ "$(phase "$1")" = "$2" ] && return 0; sleep 1; done; return 1; }
ask() { desk "/root/ask.sh $1 $2" 2> /dev/null | tail -1; }
fresh() { local ago; ago=$(echo "$1" | cut -d" " -f3); case "$ago" in ''|*[!0-9.]*) return 1 ;; esac; awk "BEGIN{exit !($ago < 500)}"; }
for file in ask.sh lines.sh; do desk "cat > /root/$file && chmod 700 /root/$file" < "$at/$file"; done
a=$(server show 61 | sed -n 's/^address=//p')
ping -c1 -W2 "$a" > /dev/null 2>&1 || not_played "worker-2 does not answer a ping before anything was done"
w2 'for i in $(seq 90); do /root/raise/programs/raise loaded > /dev/null 2>&1 && break; sleep 2; done; /root/raise/programs/raise loaded > /dev/null 2>&1 && [ "$(cat /sys/kernel/kexec_crash_loaded)" = 1 ]' || not_played "worker-2 has no second Linux loaded"
desk 'vx version | head -1; vx node list 2>&1 | head -8' > "$f/cluster.txt" 2>&1

made=$(desk 'set -e
  program=$(cat)
  net=$(vx network create --name "strict-trial-$RANDOM" --json | jq -er .id)
  for which in captured control; do
    own=$(vx disk copy "$(cat /root/python.disk)" --name "strict-trial-$RANDOM" --json | jq -er .id)
    for i in $(seq 120); do [ "$(vx disk get "$own" --json | jq -r .ready)" = true ] && break; sleep 1; done
    vx machine create "$own" --name "strict-$which-$RANDOM" --cpus 1 --memory 512M --net "eth0=$net" --on worker-2 --json -- python -I -c "$program" | jq -er .id
  done
  echo "$net"' < "$at/guest.py" 2> "$f/make.err" | tr '\n' ' ')
# shellcheck disable=SC2086 # two machines and their network
set -- $made
[ $# = 3 ] || not_played "the machines were not made: $made $(tail -2 "$f/make.err" | tr '\n' ' ')"
id=$1 idc=$2 net=$3
for m in "$id" "$idc"; do until_phase "$m" running 90 || not_played "machine $m does not run"; done
sleep 8
for m in "$id" "$idc"; do
  ok=no; for _ in $(seq 1 60); do fresh "$(ask "$m" look)" && { ok=yes; break; }; sleep 1; done
  [ $ok = yes ] || not_played "machine $m confirms no writes before the crash"
  [ "$(desk "vx machine get $m --json | jq -r .on")" = worker-2 ] || not_played "machine $m is not on worker-2"
done
before=$(ask "$id" reset); beforec=$(ask "$idc" reset)
say "captured machine $id and control $idc on worker-2 confirm writes; they say (count, longest ms, ago ms, slow): $before | $beforec"

# The crash, and the one capture while the server is away.
t0=$(date +%s%N)
bash "$src/tests/qemu/cluster.sh" crash 2 > "$f/crash.jsonl" 2> "$f/crash.err" &
crash=$!
away=no
for _ in $(seq 1 900); do
  if ! timeout 0.25 ping -c1 -W1 "$a" > /dev/null 2>&1 && ! timeout 0.25 ping -c1 -W1 "$a" > /dev/null 2>&1; then away=yes; break; fi
  sleep 0.05
done
[ $away = yes ] || { wait $crash; not_played "worker-2 never stopped to answer a ping ($(tail -1 "$f/crash.err"))"; }
t_away=$(date +%s%N)
desk "timeout 900 vx machine capture $id --label strict=trial --json" > "$f/capture.json" 2> "$f/capture.err" &
capture=$!
t_order=$(date +%s%N)
t_back=; ended_first=no
for _ in $(seq 1 3000); do
  if timeout 0.25 ping -c1 -W1 "$a" > /dev/null 2>&1; then t_back=$(date +%s%N); break; fi
  sleep 0.05
done
[ -n "$t_back" ] || { say "worker-2 answered no ping for minutes after its crash"; t_back=$(date +%s%N); }
kill -0 $capture 2> /dev/null || ended_first=yes
say "seen away $(( (t_away - t0) / 1000000 )) ms after the order to crash; the capture was ordered $(( (t_order - t_away) / 1000000 )) ms after that, and $(( (t_back - t_order) / 1000000 )) ms before worker-2 answered a ping again; the command had ended by then: $ended_first"
wait $crash; say "the crash command ended $?: $(jq -c 'select(.server) | {server, back}' "$f/crash.jsonl" 2> /dev/null | tr '\n' ' ' | cut -c1-200)"
for _ in $(seq 1 120); do w2 true 2> /dev/null && break; sleep 1; done

# Do both write again? Asked in turns, each with its own time.
on=no onc=no t_on='' t_onc='' way=by-itself
end=$((SECONDS + 150))
while [ $SECONDS -lt $end ] && { [ $on = no ] || [ $onc = no ]; }; do
  [ $on = yes ] || { fresh "$(ask "$id" look)" && { on=yes; t_on=$(ms "$t_back"); }; }
  [ $onc = yes ] || { fresh "$(ask "$idc" look)" && { onc=yes; t_onc=$(ms "$t_back"); }; }
  sleep 0.3
done
if [ $on = no ] || [ $onc = no ]; then
  say "A MACHINE DOES NOT WRITE 150 s after the comeback (captured: $on, control: $onc); they say: $(ask "$id" look) | $(ask "$idc" look). Saving, then a new storage server."
  w2 'k=/root/kept; mkdir -p $k; date -u +%T > $k/when.txt
    for p in $(pgrep -x virtax-vmm); do
      ps -o pid,ppid,stat,etimes,nlwp,args -p $p > $k/ps-$p.txt 2>&1
      for t in /proc/$p/task/*; do echo "== $(basename $t) $(cat $t/comm) state $(awk "{print \$3}" $t/stat) wchan $(cat $t/wchan 2> /dev/null)"; cat $t/stack 2>&1; echo "-- syscall: $(cat $t/syscall 2>&1)"; done > $k/stacks-$p.txt 2>&1
      ls -l /proc/$p/fd > $k/fds-$p.txt 2>&1
      ss -xp 2> /dev/null | grep "pid=$p," > $k/sockets-$p.txt
      cp "$(readlink /proc/$p/fd/2)" $k/monitor-$p.log 2> /dev/null
    done
    journalctl --no-pager -o short-precise -b > $k/journal.txt 2>&1
    tar czf /root/kept.tgz -C /root kept'
  w2 'cat /root/kept.tgz' > "$f/kept.tgz" 2> /dev/null
  for m in "$id" "$idc"; do desk "vx machine get $m --json" > "$f/machine-hung-$m.json" 2>&1; done
  r=$(date +%s%N)
  w2 'systemctl restart virtax-storage'
  way=after-a-new-storage-server
  end=$((SECONDS + 180))
  while [ $SECONDS -lt $end ] && { [ $on = no ] || [ $onc = no ]; }; do
    [ $on = yes ] || { fresh "$(ask "$id" look)" && { on=yes; t_on="$(ms "$r") after the new storage server:"; }; }
    [ $onc = yes ] || { fresh "$(ask "$idc" look)" && { onc=yes; t_onc="$(ms "$r") after the new storage server:"; }; }
    sleep 0.3
  done
fi
say "captured machine went on: $on, ${t_on:-never} ms after worker-2 answered a ping again; it says (count, longest ms, ago ms, slow count:ms): $(ask "$id" look); phase $(phase "$id")"
say "control machine went on: $onc, ${t_onc:-never} ms after worker-2 answered a ping again; it says: $(ask "$idc" look); phase $(phase "$idc"); way: $way"

w2 'j=$(journalctl -b --no-pager 2> /dev/null); m=$(cat /run/virtax/vmm/*.log 2> /dev/null)
  for w in "attaches again" "came to be held" "cannot be had" "did not answer the detach" "is joined again at its resume" "a block is joined to the storage server"; do
    echo "\"$w\": $(echo "$j" | grep -c "$w") in the journal, $(echo "$m" | grep -c "$w") in the monitors files"; done; echo "monitor files: $(ls /run/virtax/vmm/ | grep -c log)"; echo "since: $(uptime -s)"' > "$f/lines.txt" 2>&1
say "lines on worker-2 since its comeback: $(tr '\n' ';' < "$f/lines.txt" | cut -c1-700)"
w2 'journalctl -b --no-pager -o short-precise | gzip' > "$f/journal-worker-2.txt.gz" 2> /dev/null
w2 'tar czf - /run/virtax/vmm/*.log 2> /dev/null' > "$f/monitor-logs.tgz" 2> /dev/null

# The capture.
wait $capture; rc=$?
point=$(jq -r '.id // empty' "$f/capture.json" 2> /dev/null)
ready=no
if [ -n "$point" ]; then
  desk "timeout 300 vx point wait $point" > "$f/point-wait.txt" 2>&1 && ready=yes
  desk "vx point get $point --json" > "$f/point.json" 2>&1
fi
say "the capture command ended $rc ($(tail -1 "$f/capture.err" | cut -c1-160)); point ${point:-none}; became ready: $ready ($(tail -1 "$f/point-wait.txt" 2> /dev/null | cut -c1-120))"

# Is every confirmed line on each machine's own disk, and in the capture?
told=$(ask "$id" look | cut -d" " -f1); toldc=$(ask "$idc" look | cut -d" " -f1)
for m in "$id" "$idc"; do desk "timeout 240 vx machine stop $m --wait" > "$f/stop-$m.txt" 2>&1; done
for m in "$id" "$idc"; do until_phase "$m" stopped 120 || say "machine $m did not stop: phase $(phase "$m")"; done
in_capture="no point"
if [ "$ready" = yes ]; then
  pm=$(desk 'set -e
    boot=$(vx point get '"$point"' --json | jq -er ".disks[] | select(.name == \"boot\") | .disk")
    copy=$(vx disk copy "$boot" --name "strict-point-$RANDOM" --json | jq -er .id)
    for i in $(seq 120); do [ "$(vx disk get "$copy" --json | jq -r .ready)" = true ] && break; sleep 1; done
    vx machine create "$copy" --point '"$point"' --net "eth0='"$net"'" --on worker-2 --json | jq -er .id' 2> "$f/from-point.err") || pm=
  if [ -n "$pm" ] && until_phase "$pm" running 120; then
    sleep 4
    in_capture="$(desk "/root/lines.sh $pm" 2>&1 | tail -1); the machine from the point says: $(ask "$pm" look)"
    desk "timeout 60 vx machine stop $pm --force" > /dev/null 2>&1
    until_phase "$pm" stopped 60
  else
    in_capture="no machine could be made from the point: $(tail -1 "$f/from-point.err" | cut -c1-160)"
  fi
fi
for m in "$id" "$idc"; do
  desk "timeout 240 vx machine start $m --wait" > "$f/start-$m.txt" 2>&1
  on_disk="it did not start again: phase $(phase "$m")"
  if until_phase "$m" running 120; then sleep 5; on_disk=$(desk "/root/lines.sh $m" 2>&1 | tail -1); fi
  desk "timeout 60 vx machine stop $m --force" > /dev/null 2>&1
  if [ "$m" = "$id" ]; then say "captured machine: count told before the crash $(echo "$before" | cut -d" " -f1), last count told before the stop $told; on its disk after stop and start: $on_disk"
  else say "control machine: count told before the crash $(echo "$beforec" | cut -d" " -f1), last count told before the stop $toldc; on its disk after stop and start: $on_disk"; fi
done
say "in the capture (counted apart): $in_capture"
echo TRIAL-ENDED
[ $on = yes ] && [ $onc = yes ] && [ $way = by-itself ]
