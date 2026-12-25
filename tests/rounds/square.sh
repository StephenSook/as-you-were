#!/usr/bin/env bash
# Only on this branch. On public computers a machine of our build needs two to three times as long from the order for it to
# its first answer as one of virtax alone, and a program in it starts several times slower. Which part of our build is it? The
# same work is done in each of these states, on one computer:
#
#   P and Q   virtax alone, as its makers publish it, before all others and after them: machine V
#   A         our build on the server, and a machine that is NOT kept: machine L, made while the worker is not told to keep
#   C         our build, a machine that is kept: machine M
#   E         C a moment later, without the hooks of our module in KVM
#   F         E a moment later, with them again
#   S         C, while every program of our units raise* stands still (SIGSTOP, and SIGCONT after it)
#   B D G     as in the look before this one, with a second machine N beside it
#
#   square.sh <build> <folder> <order>      as "A C E F S"; E has to stand behind C, F behind E and G behind D
#
# P against A says what our server costs with all that runs on it; A against C what being kept costs; C against E the hooks;
# C against S our own programs beside the machine. A state that cannot be set up is told as NOT PLAYED and the next one is played.
# For each machine the log says how long `machine create` took and how long its first answer.
#
# Servers 1 and 2 of tests/qemu/server.sh; the folder is new. TURNS is how often each state does its work (3). SUDO is what makes
# a program root on this computer. The module is ours with one switch more (square/switch.py), in all states of our build.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
build=$1 out=$2 order=$3 up=${AYW_UP_SECONDS:-300} turns=${TURNS:-3}
[[ " $order " != *" E "* || " $order " == *" C E "* ]] && [[ " $order " != *" F "* || " $order " == *" E F "* ]] &&
  [[ " $order " != *" G "* || " $order " == *" D G "* ]] || { echo "not a right order: $order" >&2; exit 2; }
mkdir "$out"
echo "$order" > "$out/order.txt"
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" | tee -a "$out/log.txt"; }

declare -A id address pid
make() { # make <server> <name> [free]: a machine with the work in it; free: made while the worker is not told to keep machines
  local made began before after first folder starts
  # shellcheck disable=SC2016 # the server puts these in
  made=$(server ssh "$1" "name=$2 up=$up kind=${3:-}"'
    set -e -o pipefail
    program=$(cat)
    worker() { systemctl daemon-reload; systemctl restart virtax-worker; for _ in $(seq 120); do ! timeout 5 vx machine list > /dev/null 2>&1 || return 0; sleep 0.5; done; exit 1; }
    drop=/run/systemd/system/virtax-worker.service.d/zz-look.conf
    if [ "$kind" = free ]; then mkdir -p "${drop%/*}"; printf "[Service]\nUnsetEnvironment=VIRTAX_KEEP_MACHINES\n" > "$drop"; worker; fi
    disk=$(timeout "$up" vx disk copy "$(cat /root/python.disk)" --json | jq -r .id)
    net=$(timeout 60 vx network create --name "$name" --json | jq -r .id)
    before=$(date +%s.%N)
    machine=$(timeout "$up" vx machine create "$disk" --name "$name" --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -u -I -c "$program" | jq -r .id)
    after=$(date +%s.%N)
    said=$(timeout 60 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address):\(.port)\"")
    echo "$said $before $after $(ls -d "/keep/machines/$machine" 2> /dev/null | wc -l)"' < "$here/guard/inside.py")
  read -r "id[$2]" "address[$2]" before after folder <<< "$made"
  # Its first answer, asked from here as a caller would, before anything else is done to the server.
  began=$(date +%s.%N)
  answers "$2"
  first=$(python3 -I -c 'import sys, time; print(round(time.time() - float(sys.argv[1]), 1))' "$began")
  # How often its program was started: it says "listening" once each time. More than once is a start that was tried again.
  starts=$(server ssh "$1" "timeout 20 vx machine logs ${id[$2]} 2> /dev/null | grep -c listening" < /dev/null 2> /dev/null || true) # ignored: a count for the record, "?" when it did not come
  if [ "${3:-}" = free ]; then
    # shellcheck disable=SC2016 # the server puts these in
    server ssh "$1" 'rm /run/systemd/system/virtax-worker.service.d/zz-look.conf; systemctl daemon-reload; systemctl restart virtax-worker
      for _ in $(seq 120); do ! timeout 5 vx machine list > /dev/null 2>&1 || exit 0; sleep 0.5; done; exit 1' < /dev/null
  fi
  say "MADE|$2|${3:-as the server makes them}|machine create $(python3 -I -c 'import sys; print(round(float(sys.argv[2]) - float(sys.argv[1]), 1))' "$before" "$after") s|first answer $first s after the order for its port had come back|folders of it in /keep/machines: $folder|its program was started ${starts:-?} times"
}

# The machines that run on server 2 now and whether they are kept, as "M=kept N=free".
runs=''
have() { # have <what runs>: each other one is stopped, and one that has to be of another kind is started anew
  local one said
  [ "$1" != "$runs" ] || return 0
  runs=unknown
  # shellcheck disable=SC2016
  said=$(server ssh 2 "up=$up all='$(for one in $1; do echo "${one#*=}:${id[${one%=*}]}:${one%=*}"; done | sort | xargs)'"'
    set -e
    worker() { systemctl daemon-reload; systemctl restart virtax-worker; for _ in $(seq 120); do ! timeout 5 vx machine list > /dev/null 2>&1 || return 0; sleep 0.5; done; exit 1; }
    monitors() { ls -d /sys/kernel/debug/kvm/[0-9]*-* 2> /dev/null | sed "s#.*/\([0-9]*\)-.*#\1#" | sort; }
    drop=/run/systemd/system/virtax-worker.service.d/zz-look.conf
    with() { rm "$drop"; worker; }
    mkdir -p "${drop%/*}"
    for m in $(vx machine list --json | jq -r ".machines[] | select(.phase == \"running\") | .id"); do timeout 120 vx machine stop "$m" --force --wait > /dev/null; done
    for one in $all; do
      IFS=: read -r kind machine name <<< "$one"
      # Its monitor keeps a machine only when the worker says so as it starts it. In all states the worker is the usual one again.
      if [ "$kind" = free ]; then [ -e "$drop" ] || { printf "[Service]\nUnsetEnvironment=VIRTAX_KEEP_MACHINES\n" > "$drop"; worker; }
      elif [ -e "$drop" ]; then with; fi
      before=$(monitors)
      timeout "$up" vx machine start "$machine" --wait > /dev/null
      is=free; [ ! -e "/keep/machines/$machine" ] || is=kept
      echo "$name $is $(comm -13 <(echo "$before") <(monitors) | xargs)"
    done
    [ ! -e "$drop" ] || with' < /dev/null | sort) || return 1
  runs=''
  while read -r name is process; do
    runs+="${runs:+ }$name=$is"
    [[ $process =~ ^[0-9]+$ ]] || { say "which process has $name? '$process'"; return 1; }
    pid[$name]=$process
  done <<< "$said"
  [ "$runs" = "$1" ] || { say "there runs $runs, and should $1"; return 1; }
}
answers() { # answers <name>: until its program does. The first time it needs a moment until it listens
  timeout "$up" python3 -I -c '
import socket, sys, time
while True:
    try:
        with socket.create_connection((sys.argv[1], int(sys.argv[2])), 5) as s:
            s.sendall(b".\n")
            if s.recv(2) == b".\n": break
    except OSError: time.sleep(0.2)' "${address[$1]%:*}" "${address[$1]#*:}"
}
state() { # state <letter> <server> <machine to measure>...
  local what=$1 n=$2 name words=() process folder began=$SECONDS
  shift 2
  for name in "$@"; do
    answers "$name"
    words+=("$name=${address[$name]}:${pid[$name]}")
  done
  process=$(server show "$n" | sed -n 's/^pid=//p') folder=$(server show "$n" | sed -n 's/^folder=//p')
  # What the switch has done, by the kernel's own list: a hook of ours is a function there with a program of ours.
  # shellcheck disable=SC2016
  say "$what: ${runs:-virtax alone}; $(server ssh "$n" 'echo "hooks_off=$(cat /sys/module/virtax_host/parameters/hooks_off 2> /dev/null || echo none), functions of KVM with a program at them: $(grep -c "\[kvm" /sys/kernel/tracing/enabled_functions)"' < /dev/null)"
  timeout $((120 + turns * 600)) python3 -B "$here/square/measure.py" "$out/$what" "$turns" \
    "bash ${SERVER:-$here/../qemu/server.sh} ssh $n python3 -I -B /root/server_numbers.py" \
    "${SUDO-sudo} python3 -I -B $here/square/traced.py $process $folder/qmp" "${words[@]}"
  say "$what: done after $((SECONDS - began)) s"
}
ready() { # the reader on the server, and what kind of server it is
  server ssh "$1" 'cat > /root/server_numbers.py; mountpoint -q /sys/kernel/debug || mount -t debugfs none /sys/kernel/debug' < "$here/square/server_numbers.py"
  # shellcheck disable=SC2016
  server ssh "$1" 'cat /proc/cmdline; cat /sys/devices/system/clocksource/clocksource0/current_clocksource; for m in kvm kvm_amd; do (cd /sys/module/$m/parameters && grep . ./*); done; free -m; lscpu; dmesg' < /dev/null > "$out/server-$1.txt"
}
alone() { # alone <letter>
  ready 1
  # shellcheck disable=SC2016
  pid[V]=$(server ssh 1 'ls -d /sys/kernel/debug/kvm/[0-9]*-* | sed "s#.*/\([0-9]*\)-.*#\1#"' < /dev/null)
  runs='' state "$1" 1 V
  server down 1 --hard
}

python3 -I "$here/own_clock.py" > "$out/computer.txt" 2>&1 &
clock=$!
trap 'kill $clock 2> /dev/null; server down 1 --hard; server down 2 --hard' EXIT

say 'virtax alone, as its makers publish it'
server up 1 --fresh --virtax release --mem 8448 > "$out/up-1.txt" 2>&1
make 1 V
alone P

say "our build, in this order: $order"
bash "$here/next.sh" ready 2 "$build" > "$out/up-2.txt" 2>&1
server ssh 2 'cat > /root/switch.py' < "$here/square/switch.py"
# shellcheck disable=SC2016
server ssh 2 'set -e -o pipefail; d=$(echo /usr/src/virtax-host-*); v=${d#/usr/src/virtax-host-}
  python3 -I /root/switch.py "$d/c/crash.c"
  dkms build -m virtax-host -v "$v" --force; dkms install -m virtax-host -v "$v" --force; sync' < /dev/null > "$out/switch.txt" 2>&1
boot=$(server ssh 2 'cat /proc/sys/kernel/random/boot_id' < /dev/null)
server ssh 2 'systemctl reboot' < /dev/null || true # ignored: the connection ends with the server, and the next line waits for it
for _ in $(seq 240); do
  now=$(server ssh 2 'cat /proc/sys/kernel/random/boot_id' < /dev/null 2> /dev/null || true) # ignored: asked again
  [ -z "$now" ] || [ "$now" = "$boot" ] || break
  sleep 1
done
server wait 2
# A look of raise-watch takes seconds here (look/beat), and none may fall into one state and not into the other.
server ssh 2 'systemctl stop raise-watch.timer; cat /sys/module/virtax_host/parameters/hooks_off' < /dev/null
make 2 M
[[ " $order " != *" A "* ]] || make 2 L free
[[ " $order " != *[BDG]* ]] || make 2 N
ready 2
# Which units are ours, and what runs in them: read here, and named again in the log before S stops them.
# shellcheck disable=SC2016
server ssh 2 'systemctl list-units --all --no-legend --plain "raise*" | cut -c1-110; systemctl list-timers --all --no-legend | cut -c1-140' < /dev/null > "$out/ours.txt" 2>&1
for what in $order; do
  set=0
  case $what in
    A) have 'L=free' || set=$? ;;
    B) have 'M=free N=free' || set=$? ;;
    C | S) have 'M=kept' || set=$? ;;
    D) have 'M=kept N=free' || set=$? ;;
  esac
  if [ "$set" != 0 ]; then
    say "$what: NOT PLAYED, the state could not be set up (ended with $set)"
    runs=unknown
    continue
  fi
  case $what in E | G) off=1 ;; *) off=0 ;; esac
  server ssh 2 "echo $off > /sys/module/virtax_host/parameters/hooks_off" < /dev/null
  stopped=''
  if [ "$what" = S ]; then
    # The ids are read in one login and stopped in the next, by their numbers and by nothing else.
    # shellcheck disable=SC2016
    stopped=$(server ssh 2 'for unit in $(systemctl list-units --type=service --state=running --no-legend --plain "raise*" | cut -d" " -f1); do
      for process in $(cat "/sys/fs/cgroup/system.slice/$unit/cgroup.procs"); do echo "$process:$unit:$(cat "/proc/$process/comm")" >&2; echo "$process"; done; done' < /dev/null 2>> "$out/stopped.txt" | xargs)
    say "S: these stand still now: $(paste -sd' ' "$out/stopped.txt")"
    [ -z "$stopped" ] || server ssh 2 "kill -STOP $stopped" < /dev/null
  fi
  sleep 5
  played=0
  case $what in
    A) state "$what" 2 L || played=$? ;;
    D | G) state "$what" 2 M N || played=$? ;;
    *) state "$what" 2 M || played=$? ;;
  esac
  [ -z "$stopped" ] || server ssh 2 "kill -CONT $stopped" < /dev/null
  [ "$played" = 0 ] || say "$what: NOT PLAYED to its end (ended with $played)"
done
server ssh 2 'raise status; journalctl -b --no-pager -o short-monotonic' < /dev/null | gzip -c > "$out/journal.txt.gz"
server down 2 --hard

say 'virtax alone again'
server up 1 --virtax release --mem 8448 >> "$out/up-1.txt" 2>&1
# A machine does not start by itself when its server was off, and for a while the server may still call it running. So it
# is asked until KVM has a machine: one that is not called running is started, one that is called so for half a minute
# without being there is stopped first.
# shellcheck disable=SC2016
server ssh 1 "up=$up machine=${id[V]}"'
  mountpoint -q /sys/kernel/debug || mount -t debugfs none /sys/kernel/debug
  for turn in $(seq 90); do
    if ls -d /sys/kernel/debug/kvm/[0-9]*-* > /dev/null 2>&1; then exit 0; fi
    phase=$(timeout 20 vx machine get "$machine" --json | jq -r .phase) || phase=unknown
    echo "turn $turn: the server calls it $phase"
    if [ "$phase" = running ] && [ "$turn" -ge 15 ] && [ $((turn % 15)) = 0 ]; then
      timeout 120 vx machine stop "$machine" --force --wait || true # ignored: the next line starts it, and the next turn looks again
      phase=stopped
    fi
    if [ "$phase" != running ] && [ "$phase" != unknown ]; then
      timeout "$up" vx machine start "$machine" --wait || true # ignored: the next turn looks whether KVM has it
    fi
    sleep 2
  done
  exit 1' < /dev/null >> "$out/up-1.txt" 2>&1 || say 'Q: the machine of virtax alone did not come back'
alone Q
