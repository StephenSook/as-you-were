#!/usr/bin/env bash
# Only on this branch. What does it cost a machine that its server stands guard, and which part of the guard is it? The same
# fixed work in the same machine again and again, on one computer: with virtax alone, with our build and no machine kept, with
# one kept, with the parts that look around stopped one by one, and after a crash.
#
#   guard.sh <build> <folder>      the servers 1 and 2 of tests/qemu/server.sh; the folder is new
#
# TURNS is how often each state does its work (2). The programs of the measurement are in guard/.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
build=$1 out=$2 up=${AYW_UP_SECONDS:-300} turns=${TURNS:-2}
mkdir "$out"
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" | tee -a "$out/log.txt"; }

# make <server> <name>: a machine with the work in it. Prints its id, and sets the words that measure.py wants for it.
declare -A words
make() {
  local n=$1 name=$2 made machine address port pid began=$SECONDS
  # shellcheck disable=SC2016 # the server puts these in
  made=$(server ssh "$n" "name=$name up=$up"'
    set -e -o pipefail
    program=$(cat)
    disk=$(timeout "$up" vx disk copy "$(cat /root/python.disk)" --json | jq -r .id)
    net=$(timeout 60 vx network create --name "$name" --json | jq -r .id)
    machine=$(timeout "$up" vx machine create "$disk" --name "$name" --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -u -I -c "$program" | jq -r .id)
    timeout 60 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address) \(.port)\""' < "$here/guard/inside.py")
  read -r machine address port <<< "$made"
  # The first answer: its program needs a moment until it listens.
  timeout "$up" python3 -I -c '
import socket, sys, time
while True:
    try:
        with socket.create_connection((sys.argv[1], int(sys.argv[2])), 5) as s:
            s.sendall(b".\n")
            if s.recv(2) == b".\n": break
    except OSError: time.sleep(0.2)' "$address" "$port"
  say "$name is $machine, and answers $((SECONDS - began)) s after it was asked for"
  # shellcheck disable=SC2016
  pid=$(server ssh "$n" "machine=$machine"'
    for d in /sys/kernel/debug/kvm/[0-9]*; do d=${d##*/}; pid=${d%-*}; echo "$pid $(readlink -f /proc/$pid/exe) $(tr "\0" " " < /proc/$pid/cmdline | cut -c1-200)"; done >&2
    # The newest one: the others were there before it.
    ls -td /sys/kernel/debug/kvm/[0-9]*-* | sed -n "1s#.*/\([0-9]*\)-.*#\1#p"' < /dev/null)
  words[$name]="$name=$address:$port:$pid"
  kept=$(server ssh "$n" "[ -e /keep/machines/$machine ] && echo kept || echo 'not kept'" < /dev/null)
  say "$name: its monitor is process $pid, it is $kept"
}

# state <server> <name of the state> <machine>...: the work, and what each program of the server ran meanwhile
state() {
  local n=$1 what=$2 name all=()
  shift 2
  for name in "$@"; do all+=("${words[$name]}"); done
  # shellcheck disable=SC2016
  local used='for p in /proc/[0-9]*; do read -r s 2> /dev/null < "$p/stat" || continue; r=${s##*) }; set -- $r; echo "$(cat "$p/comm") ${p##*/} ${12} ${13}"; done | awk "{ t[\$1] += \$3 + \$4 } END { for (c in t) if (t[c] > 0) print c, t[c] }"; echo "cpu $(sed -n 1p /proc/stat)"; cat /proc/uptime'
  server ssh "$n" "$used" < /dev/null > "$out/$what-used-a.txt"
  timeout $((60 + turns * 600)) python3 -I "$here/guard/measure.py" "$out/$what" "$turns" "bash ${SERVER:-$here/../qemu/server.sh} ssh $n bash /root/exits.sh" "${all[@]}" ||
    say "$what: broke off with $?"
  server ssh "$n" "$used" < /dev/null > "$out/$what-used-b.txt"
  say "$what: done"
}
ready() { # the tools on the server, and what kind of server it is
  server ssh "$1" 'cat > /root/exits.sh; mountpoint -q /sys/kernel/debug || mount -t debugfs none /sys/kernel/debug' < "$here/guard/exits.sh"
  # shellcheck disable=SC2016
  server ssh "$1" 'cat /proc/cmdline; cat /sys/devices/system/clocksource/clocksource0/current_clocksource; for m in kvm kvm_amd; do (cd /sys/module/$m/parameters && grep . ./*); done; free -m; lscpu; dmesg' < /dev/null > "$out/$2-server.txt"
}

python3 -I "$here/own_clock.py" > "$out/computer.txt" 2>&1 &
clock=$!
trap 'kill $clock 2> /dev/null; server down 1 --hard; server down 2 --hard' EXIT

say "the drive of this computer, before a server runs: $(python3 -I "$here/guard/drive.py" "$out/drive-1" 300 | paste -sd';')"
say 'virtax alone, as its makers publish it'
server up 1 --fresh --virtax release --mem 8448 > "$out/server-1.txt" 2>&1
ready 1 alone
make 1 P1
state 1 alone P1
server ssh 1 dmesg < /dev/null > "$out/alone-dmesg.txt"
server down 1 --hard

say 'our build'
bash "$here/next.sh" ready 2 "$build" > "$out/server-2.txt" 2>&1
ready 2 ours
# A machine that is not kept: its monitor keeps it only when the worker says so when it starts it.
server ssh 2 'mkdir -p /run/systemd/system/virtax-worker.service.d; printf "[Service]\nUnsetEnvironment=VIRTAX_KEEP_MACHINES\n" > /run/systemd/system/virtax-worker.service.d/zz-look.conf
  systemctl daemon-reload; systemctl restart virtax-worker; sleep 5' < /dev/null
make 2 N1
state 2 none-kept N1
server ssh 2 'mv /run/systemd/system/virtax-worker.service.d/zz-look.conf /root/; systemctl daemon-reload; systemctl restart virtax-worker; sleep 5; raise status' < /dev/null | tee "$out/status.txt"
make 2 K1
server ssh 2 'raise status' < /dev/null | tee -a "$out/status.txt"
state 2 one-kept K1 N1
server ssh 2 'systemctl stop raise-watch.timer' < /dev/null
state 2 no-watch K1 N1
server ssh 2 'systemctl stop raise-net' < /dev/null
state 2 no-watch-no-net K1 N1
server ssh 2 'systemctl start raise-watch.timer' < /dev/null
state 2 no-net K1 N1
server ssh 2 'systemctl start raise-net; sleep 5; raise status' < /dev/null | tee -a "$out/status.txt"
state 2 again K1 N1
server ssh 2 'journalctl -b --no-pager -o short-monotonic' < /dev/null | gzip -c > "$out/ours-journal.txt.gz"
server ssh 2 dmesg < /dev/null > "$out/ours-dmesg.txt"

say "the drive, with one server beside it: $(python3 -I "$here/guard/drive.py" "$out/drive-2" 300 | paste -sd';')"

if [ -z "${NO_CRASH:-}" ]; then
  say 'a planted crash of its Linux'
  server crash 2 > "$out/crash.txt"
  server wait 2
  ready 2 raised
  # shellcheck disable=SC2016
  pid=$(server ssh 2 'ls -d /sys/kernel/debug/kvm/[0-9]*-* | sed -n "1s#.*/\([0-9]*\)-.*#\1#p"' < /dev/null)
  words[K1]="${words[K1]%:*}:$pid"
  sleep 30
  state 2 raised K1
  server ssh 2 'journalctl -b --no-pager -o short-monotonic' < /dev/null | gzip -c > "$out/raised-journal.txt.gz"
fi
