#!/usr/bin/env bash
# A pause and a resume of a machine while its monitor joins a disk again: does the machine write on?
#
#   joins.sh run <n> <out> <release|folder> [turns]
#       server n of tests/qemu/server.sh, new, with virtax as its makers publish it (release) or with the build in
#       <folder>, as server.sh takes it. One machine writes a line to its disk and waits for each (fsync). A turn:
#       the storage server is started anew and stopped where it stands (SIGSTOP) as soon as it listens, so that the
#       monitor's question for the disk stays out; `vx machine pause --wait`, `vx machine resume --wait`; the
#       storage server goes on (SIGCONT). In turns with the control: the same without the pause and the resume.
#       A machine that writes no line within 120 s: the threads, open files, sockets and lines of every monitor
#       are saved (with gdb's stacks if the server has gdb: ADD=gdb), then `systemctl restart virtax-storage`,
#       and 180 s more. At the end the machine is stopped and started, and its file is read: is every line there
#       that it said was confirmed. One line for each turn in <out>/plays.txt, the reading in <out>/disk.txt.
#
# The stop of the storage server only makes the time long in which the join is out: with one that answers at once it
# is about a millisecond. A machine on a single test server is not kept (docs/LIMITS.md says what that changes).
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }

run() {
  local n=$1 out=$2 virtax=$3 turns=${4:-5} k arm
  mkdir "$out"
  server down "$n"
  # shellcheck disable=SC2086 # ADD is one word or none
  server up "$n" --fresh --virtax "$virtax" ${ADD:+--add "$ADD"} > "$out/up.txt" 2>&1
  server ssh "$n" 'vx version | head -1' > "$out/version.txt"
  # shellcheck disable=SC2016 # read by the server
  server ssh "$n" 'set -e
    program=$(cat)
    net=$(vx network create --name joins --json | jq -er .id)
    own=$(vx disk copy "$(cat /root/python.disk)" --name joins --json | jq -er .id)
    for i in $(seq 120); do [ "$(vx disk get "$own" --json | jq -r .ready)" = true ] && break; sleep 1; done
    id=$(vx machine create "$own" --name joins --cpus 1 --memory 512M --net "eth0=$net" --wait --json -- python -I -c "$program" | jq -er .id)
    echo "$id" > /root/joins.id' < "$here/joins_guest.py"
  server ssh "$n" 'cat > /root/ask.sh && chmod 700 /root/ask.sh' <<'ASK'
#!/bin/bash
# ask.sh <look|reset>: what the machine's program says (count, longest ms, ms since the last line), asked inside it.
said=$(timeout 12 vx machine exec "$(cat /root/joins.id)" -- python -I -c 'import socket, sys
s = socket.create_connection(("127.0.0.1", 8080), 3); s.sendall(sys.argv[1].encode()); print(s.recv(64).decode().strip())' "$1" 2> /dev/null | tail -n 1)
case "$said" in [0-9]*) echo "$said" ;; *) echo "no answer" ;; esac
ASK
  server ssh "$n" 'cat > /root/turn.sh && chmod 700 /root/turn.sh' <<'ON'
#!/bin/bash
# turn.sh <yes|no> <name>: one turn, with the pause and the resume or without. Prints one line.
set -u
id=$(cat /root/joins.id)
writes() { # waits up to $1 s until the machine confirms lines again
  local until=$((SECONDS + $1)) ago
  while [ $SECONDS -lt $until ]; do
    said=$(/root/ask.sh look); ago=$(echo "$said" | cut -d" " -f3)
    case "$ago" in ''|*[!0-9.]*) ;; *) awk "BEGIN{exit !($ago < 500)}" && return 0 ;; esac
    sleep 0.1
  done
  return 1
}
before=$(/root/ask.sh reset)
since=$(date "+%F %T")
old=$(systemctl show -p MainPID --value virtax-storage)
systemctl restart --no-block virtax-storage
new=
for _ in $(seq 1 2000); do
  new=$(systemctl show -p MainPID --value virtax-storage)
  if [ -n "$new" ] && [ "$new" != 0 ] && [ "$new" != "$old" ] && ss -xlp 2> /dev/null | grep -q "pid=$new,"; then break; fi
  sleep 0.005
done
kill -STOP "$new"
sleep 2.5   # the monitor asks again within 2 s at most: its question is out now
paused=- resumed=-
if [ "$1" = yes ]; then
  paused=$(timeout 60 vx machine pause "$id" --wait > /dev/null 2>&1; echo "ended $?, phase $(vx machine get "$id" --json | jq -r .phase)")
  timeout 400 vx machine resume "$id" --wait > /root/resume.txt 2>&1 &
  sleep 1.8
fi
kill -CONT "$new"
began=$(date +%s%N)
back=no way=by-itself after=
if writes 120; then back=yes; fi
ms=$(( ($(date +%s%N) - began) / 1000000 ))
if [ $back = no ]; then
  k=/root/kept-$2; mkdir -p "$k"
  date -u +%T > "$k/when.txt"
  for p in $(pgrep -x virtax-vmm); do
    for t in /proc/"$p"/task/*; do
      echo "== $(basename "$t") $(cat "$t/comm") state $(awk '{print $3}' "$t/stat") waits in $(cat "$t/wchan" 2> /dev/null)"
      cat "$t/stack" 2>&1
    done > "$k/stacks-$p.txt" 2>&1
    ss -xp 2> /dev/null | grep "pid=$p," > "$k/sockets-$p.txt"
    cp "$(readlink "/proc/$p/fd/2")" "$k/monitor-$p.log" 2> /dev/null
    if command -v gdb > /dev/null; then timeout 90 gdb -p "$p" -batch -ex "set pagination off" -ex "thread apply all bt" > "$k/gdb-$p.txt" 2>&1; fi
  done
  r=$(date +%s%N)
  systemctl restart virtax-storage
  if writes 180; then way=after-a-new-storage-server; back=yes; fi
  after=", and $(( ($(date +%s%N) - r) / 1000000 )) ms after the new storage server"
fi
if [ "$1" = yes ]; then wait; resumed=$(tr "\n" " " < /root/resume.txt | tr -cd "[:print:]" | cut -c1-90); fi
j=$(journalctl --no-pager --since "$since" 2> /dev/null)
echo "turn $2, pause and resume: $1; lines confirmed again: $back ($way) after $ms ms$after; before (count, longest ms, ms since the last): $before; now: $(/root/ask.sh look); the pause $paused; the resume said: $resumed; phase $(vx machine get "$id" --json | jq -r .phase); the storage server said 'attaches again' $(echo "$j" | grep -c "attaches again") times"
ON
  : > "$out/plays.txt"
  for k in $(seq 1 "$turns"); do
    for arm in yes no; do
      server ssh "$n" "/root/turn.sh $arm $k-$arm" >> "$out/plays.txt" 2>&1
      sleep 5
    done
  done
  # shellcheck disable=SC2016 # read by the server
  server ssh "$n" 'id=$(cat /root/joins.id)
    echo "the last count the machine told before its stop: $(/root/ask.sh look | cut -d" " -f1)"
    timeout 180 vx machine stop "$id" --wait > /dev/null 2>&1
    for i in $(seq 1 60); do ph=$(vx machine get "$id" --json | jq -r .phase); [ "$ph" = stopped ] && break; sleep 2; done
    echo "phase after the stop: $ph"
    timeout 180 vx machine start "$id" --wait > /dev/null 2>&1
    for i in $(seq 1 30); do ph=$(vx machine get "$id" --json | jq -r .phase); [ "$ph" = running ] && break; sleep 2; done
    sleep 5; echo "phase after the start: $ph"
    timeout 60 vx machine exec "$id" -- python -I -c "
n=[int(l) for l in open(\"/confirmed.txt\") if l.strip().isdigit()]
bad=sum(1 for l in open(\"/confirmed.txt\") if not l.strip().isdigit())
runs=[]; start=0
for i in range(1,len(n)+1):
    if i==len(n) or n[i]!=n[i-1]+1:
        runs.append((n[start],n[i-1])); start=i
print(\"lines\",len(n),\"not a number\",bad,\"runs of following numbers\",runs[:8])" 2>&1 | tail -n 2
    cd /root; if ls -d kept-* > /dev/null 2>&1; then tar czf /root/kept.tgz kept-*; fi' > "$out/disk.txt" 2>&1
  if server ssh "$n" 'test -e /root/kept.tgz'; then server ssh "$n" 'cat /root/kept.tgz' | tar xzf - -C "$out"; fi
  server down "$n"
  cat "$out/plays.txt" "$out/disk.txt"
}

case ${1:-} in
  run) [ $# -ge 4 ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/joins.sh" >&2; exit 2; }; run "${@:2}" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/joins.sh" >&2; exit 2 ;;
esac
