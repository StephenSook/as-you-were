#!/usr/bin/env bash
# Only on this branch. On public computers one machine of our build answers slower than one of virtax alone. Is it that it is
# kept, that it is not alone on its server, or the hooks that our module has in KVM while a machine is kept? The same machine
# does the same fixed work in each of these states, on one computer:
#
#                          alone on the server          with a second machine beside it that does nothing
#   it is not kept         A                            B  (that one is not kept either)
#   it is kept             C                            D  (that one is not kept)
#   kept, without hooks    E  (C, a moment later)       G  (D, a moment later)
#   and with them again    F  (E, a moment later)
#
#   P and Q: with virtax alone, as its makers publish it, before all others and after them
#
#   square.sh <build> <folder> <order>      as "A B C E F D G"; E has to stand behind C, F behind E and G behind D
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
make() { # make <server> <name>: a machine with the work in it
  local made
  # shellcheck disable=SC2016 # the server puts these in
  made=$(server ssh "$1" "name=$2 up=$up"'
    set -e -o pipefail
    program=$(cat)
    disk=$(timeout "$up" vx disk copy "$(cat /root/python.disk)" --json | jq -r .id)
    net=$(timeout 60 vx network create --name "$name" --json | jq -r .id)
    machine=$(timeout "$up" vx machine create "$disk" --name "$name" --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -u -I -c "$program" | jq -r .id)
    timeout 60 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address):\(.port)\""' < "$here/guard/inside.py")
  id[$2]=${made% *} address[$2]=${made#* }
}

# The machines that run on server 2 now and whether they are kept, as "M=kept N=free".
runs=''
have() { # have <what runs>: each other one is stopped, and one that has to be of another kind is started anew
  local one said
  [ "$1" != "$runs" ] || return 0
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
    [ ! -e "$drop" ] || with' < /dev/null | sort)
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
make 2 N
ready 2
for what in $order; do
  case $what in
    A) have 'M=free' ;;
    B) have 'M=free N=free' ;;
    C) have 'M=kept' ;;
    D) have 'M=kept N=free' ;;
  esac
  case $what in E | G) off=1 ;; *) off=0 ;; esac
  server ssh 2 "echo $off > /sys/module/virtax_host/parameters/hooks_off" < /dev/null
  sleep 5
  case $what in D | G) state "$what" 2 M N ;; *) state "$what" 2 M ;; esac
done
server ssh 2 'raise status; journalctl -b --no-pager -o short-monotonic' < /dev/null | gzip -c > "$out/journal.txt.gz"
server down 2 --hard

say 'virtax alone again'
server up 1 --virtax release --mem 8448 >> "$out/up-1.txt" 2>&1
# A machine does not start by itself when its server was off.
# shellcheck disable=SC2016
server ssh 1 "up=$up machine=${id[V]}"' ; [ "$(vx machine get "$machine" --json | jq -r .phase)" = running ] || timeout "$up" vx machine start "$machine" --wait' < /dev/null >> "$out/up-1.txt" 2>&1
alone Q
