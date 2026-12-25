#!/usr/bin/env bash
# Only on this branch. THE SIDE "nohooks" IS A MACHINE THAT A CRASH WOULD NOT CARRY ON: it is here to measure what the hooks cost,
# and it is no faster way to run our build. Two questions about a machine's start on public computers, each side on a server of
# its own, by turns on one computer.
#
# The first kept machine on a server copies the files it was started from into /keep. Until this branch that copy made one
# write for each page, and on /keep each write is on the file system before it returns. Does `machine create` get shorter with
# one write for each run of pages, and does nothing else change?
# And the first answer of a new machine comes later with our build than with virtax alone. Is the machine left more often
# until then, or does each time cost more, and is it the hooks that our module has in KVM while a machine is kept?
#
#   copy.sh <old build> <new build> <folder> <order>     order as "alone old new nohooks"; the folder is new
#
#   alone     virtax as its makers publish it
#   old       our build before this branch
#   new       our build of this branch
#   nohooks   new, with the hooks of our module switched off before the machine is made: nothing is written down of its
#             processors at an exit, so a crash would not carry it on
#
# For each word of the order a new server 2 of tests/qemu/server.sh. With our build it is made ready by next.sh, and its
# module is ours with one switch more (copy/switch.py) on all three sides, so that only the switch's place is another one. On it:
#   - with our build, without a machine: how long 96 MiB take when they are written to /keep in pieces of 4 KiB and of 1 MiB
#   - one machine: how long `machine create` took and how long its first answer to a caller; KVM's own counts for that
#     machine at its first answer, so how often it was left until then and why; who had the server's processors from the
#     order to the first answer, by /proc/stat and by the processor time of each unit; how often its program was started;
#     whether each file in /keep/machines/.assets holds what its name says; and the worker's own lines of the start
# One line for each as soon as it is known: COPY|... and MADE|..., so that a job that is cut off leaves what it has. With LAST,
# a number of seconds, no side begins later than that. Nothing is judged here.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
old=$1 new=$2 out=$3 order=$4 up=${AYW_UP_SECONDS:-900} latest=${LAST:-0}
mkdir "$out"
echo "$order" > "$out/order.txt"
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" | tee -a "$out/log.txt"; }
trap 'server down 2 --hard' EXIT

answers() { # answers <address:port>: until the machine's program does
  timeout "$up" python3 -I -c '
import socket, sys, time
address, port = sys.argv[1].rsplit(":", 1)
while True:
    try:
        with socket.create_connection((address, int(port)), 5) as s:
            s.sendall(b".\n")
            if s.recv(2) == b".\n": break
    except OSError: time.sleep(0.2)' "$1"
}
seconds() { python3 -I -c 'import sys; print(round(float(sys.argv[2]) - float(sys.argv[1]), 1))' "$1" "$2"; }

make() { # make <number> <side> <name>: a kept machine, and what was read of its start
  local to=$out/$1-$2 made machine address before after first began starts
  # shellcheck disable=SC2016 # the server puts these in
  made=$(server ssh 2 "name=$3 up=$up"'
    set -e -o pipefail
    program=$(cat)
    python3 -I -B /root/server_numbers.py <<< "-" > "/root/before-$name.json"
    disk=$(timeout "$up" vx disk copy "$(cat /root/python.disk)" --json | jq -r .id)
    net=$(timeout 60 vx network create --name "$name" --json | jq -r .id)
    # Before the first machine KVM has no folder, and that is no fault.
    monitors() { for folder in /sys/kernel/debug/kvm/[0-9]*-*; do [ ! -d "$folder" ] || echo "$folder"; done | sed "s#.*/\([0-9]*\)-.*#\1#" | sort; }
    had=$(monitors)
    before=$(date +%s.%N)
    machine=$(timeout "$up" vx machine create "$disk" --name "$name" --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -u -I -c "$program" | jq -r .id)
    after=$(date +%s.%N)
    comm -13 <(echo "$had") <(monitors) | head -n 1 > "/root/monitor-$name"
    said=$(timeout 60 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address):\(.port)\"")
    echo "$said $before $after"' < "$here/copy/inside.py")
  read -r machine address before after <<< "$made"
  began=$(date +%s.%N)
  answers "$address"
  first=$(python3 -I -c 'import sys, time; print(round(time.time() - float(sys.argv[1]), 1))' "$began")
  # shellcheck disable=SC2016 # the server puts these in
  server ssh 2 "name=$3 machine=$machine"'
    python3 -I -B /root/server_numbers.py < "/root/monitor-$name" > "/root/after-$name.json"
    cat "/root/before-$name.json" "/root/after-$name.json"
    echo "starts $(timeout 20 vx machine logs "$machine" 2> /dev/null | grep -c listening)"
    echo "in /keep/machines/.assets: $(ls /keep/machines/.assets 2> /dev/null | wc -l) files; of the machine: $(ls "/keep/machines/$machine" 2> /dev/null | xargs)"
    for file in /keep/machines/.assets/*; do [ ! -f "$file" ] || echo "asset ${file##*/} holds $(sha256sum < "$file" | cut -d" " -f1) in $(stat -c %s "$file") bytes and $(stat -c %b "$file") blocks"; done
    echo "hooks_off=$(cat /sys/module/virtax_host/parameters/hooks_off 2> /dev/null || echo none), functions of KVM with a program at them: $(grep -c "\[kvm" /sys/kernel/tracing/enabled_functions 2> /dev/null)"
    ps -eo cputimes,comm --sort=-cputimes | head -n 16 | xargs -n 2 echo top
    journalctl -u virtax-worker -b --no-pager -o short-monotonic | grep "$machine" | grep -E "tap carries its net|the machine runs|init began" | sed "s/\x1b\[[0-9;]*m//g" | cut -c1-260' \
    < /dev/null > "$to-$3.txt" 2>&1 || true # ignored: a look for the record; what is missing shows in the line below
  starts=$(sed -n 's/^starts //p' "$to-$3.txt")
  say "MADE|$1|$2|$3|machine create $(seconds "$before" "$after") s|first answer $first s after the order for its port had come back|$(python3 -I "$here/copy/between.py" "$to-$3.txt")|its program was started ${starts:-?} times|$(grep '^hooks_off' "$to-$3.txt")"
}

one() { # one <number> <side>
  local build=$new to=$out/$1-$2 boot now
  [ "$2" != old ] || build=$old
  server down 2 --hard > /dev/null 2>&1 || true # ignored: there may be none
  if [ "$2" = alone ]; then
    # As much memory as the one with our build has.
    server up 2 --fresh --virtax release --mem 8448 > "$to-up.txt" 2>&1
    server ssh 2 'cat > /root/server_numbers.py; mountpoint -q /sys/kernel/debug || mount -t debugfs none /sys/kernel/debug' < "$here/copy/server_numbers.py"
    say "COPY|$1|$2|$(server ssh 2 'vx version | head -n 1' < /dev/null)|no /keep there"
  else
    bash "$here/next.sh" ready 2 "$build" > "$to-up.txt" 2>&1
    server ssh 2 'cat > /root/switch.py' < "$here/copy/switch.py"
    # shellcheck disable=SC2016 # the server puts these in
    server ssh 2 'set -e -o pipefail; d=$(echo /usr/src/virtax-host-*); v=${d#/usr/src/virtax-host-}
      python3 -I /root/switch.py "$d/c/crash.c"
      dkms build -m virtax-host -v "$v" --force; dkms install -m virtax-host -v "$v" --force; sync' < /dev/null > "$to-switch.txt" 2>&1
    boot=$(server ssh 2 'cat /proc/sys/kernel/random/boot_id' < /dev/null)
    server ssh 2 'systemctl reboot' < /dev/null || true # ignored: the connection ends with the server, and the next line waits for it
    for _ in $(seq 240); do
      now=$(server ssh 2 'cat /proc/sys/kernel/random/boot_id' < /dev/null 2> /dev/null || true) # ignored: asked again
      [ -z "$now" ] || [ "$now" = "$boot" ] || break
      sleep 1
    done
    server wait 2
    server ssh 2 'cat > /root/server_numbers.py; mountpoint -q /sys/kernel/debug || mount -t debugfs none /sys/kernel/debug' < "$here/copy/server_numbers.py"
    # A look of raise-watch takes seconds here, and none may fall into one start and not into the other.
    # shellcheck disable=SC2016 # the server puts these in
    server ssh 2 "off=$([ "$2" = nohooks ] && echo 1 || echo 0)"'
      systemctl stop raise-watch.timer
      for _ in $(seq 180); do /root/raise/programs/raise loaded > /dev/null 2>&1 && break; sleep 1; done
      echo "$off" > /sys/module/virtax_host/parameters/hooks_off
      vx version | head -n 1; sha256sum /usr/local/bin/virtax-vmm; findmnt -n -o OPTIONS /keep
      head -c 100663296 /dev/urandom > /dev/shm/from
      took() { local a b; a=$(date +%s.%N); "$@" 2> /dev/null; b=$(date +%s.%N); echo "$b - $a" | bc; }
      for turn in 1 2; do
        echo "pieces of 4 KiB, turn $turn: $(took dd if=/dev/shm/from of=/keep/look-4k bs=4k) s"; rm /keep/look-4k
        echo "pieces of 1 MiB, turn $turn: $(took dd if=/dev/shm/from of=/keep/look-1m bs=1M) s"; rm /keep/look-1m
      done
      rm /dev/shm/from' < /dev/null > "$to-keep.txt" 2>&1
    say "COPY|$1|$2|$(sed -n 1p "$to-keep.txt")|vmm $(sed -n 2p "$to-keep.txt" | cut -c1-12)|96 MiB to /keep: $(sed -n '4,$p' "$to-keep.txt" | paste -sd';')"
  fi
  make "$1" "$2" first
  server ssh 2 'journalctl -b --no-pager -o short-monotonic' < /dev/null | gzip -c > "$to-journal.txt.gz"
  server down 2 --hard
}

number=0
for side in $order; do
  [ "$latest" = 0 ] || [ "$SECONDS" -lt "$latest" ] || { say "NO SIDE AFTER $latest s|$number of $(wc -w <<< "$order") were begun"; break; }
  number=$((number + 1))
  # A start that broke off says so, and the next one is played.
  set +e
  (set -e; one "$number" "$side")
  code=$?
  set -e
  [ "$code" = 0 ] || say "BROKE OFF|$number|$side|ended with $code|$(tail -n 2 "$out/$number-$side-up.txt" 2> /dev/null | paste -sd' ')"
done
