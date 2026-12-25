#!/usr/bin/env bash
# Only on this branch. On public computers the machine's own Linux needs longer until its init answers with our build than
# with virtax alone, also when the machine is not kept, where no hook of ours runs. The machine does the same work on both
# sides; each time it is left costs more with ours. Which part of our server is it? Each side on a server of its own, by turns
# on one computer.
#
#   begin.sh <build> <folder> <order>      order as "alone alone-line free kept alone-small"; the folder is new
#
#   alone           virtax as its makers publish it
#   alone-line      virtax alone on a server whose kernel line has the words that our installer adds: the two kept areas and
#                   the room for a second Linux. None of our programs, none of our module.
#   alone-small     virtax alone on a server with as much memory as ours has left for itself
#   word-kho, word-crash, word-reserved, word-pmem, word-panic
#                   virtax alone on a server whose kernel line has ONE of those words: kho=off; crashkernel=1824M;
#                   memmap=1024M$0x100000000 (an area set aside); memmap=1024M!0x140000000 (an area as a drive of memory);
#                   panic=10
#   alone-again     the same as alone, for the other end of a job
#   alone-restarted virtax alone, and the server restarted once before the machine is made, as our installer restarts it
#   ours-bare       our worker and our monitor on a server of virtax alone: the makers' module, none of raise's units,
#                   no /keep, no words of ours on the kernel line
#   ours-bare-module
#                   as ours-bare, with our module too: the three programs of our build of virtax on a server of virtax
#                   alone. Nothing of raise's installer: no kernel line of ours, no /keep, no unit, no second Linux.
#   their-monitor   as free, with the makers' monitor in the place of ours: our worker, our module with its region,
#                   raise's units, /keep, our kernel line. (The makers' worker cannot be laid in so: it refuses our module.)
#   ours-quiet      our build as installed, with the units of raise that run stopped before the machine is made
#   free            our build, a machine made while the worker is not told to keep machines
#   free-noregion   as free, on a server of ours whose module is not given the kept region, so that a machine's pages are
#                   ordinary memory. SUCH A SERVER KEEPS NO MACHINE THROUGH A CRASH; it is here to measure.
#   free-unarmed    as free, with the second Linux taken out of memory again before the machine is made. SUCH A SERVER
#                   IS NOT PROTECTED AGAINST A CRASH; it is here to measure.
#   kept            our build as it is installed
#   nofolder-free, nofolder-kept
#                   as free and kept, with the storage server started again without VIRTAX_KEEP_STORAGE before the machine is
#                   made. SUCH A SERVER WOULD LOSE CONFIRMED WRITES IN A CRASH; these two are here to measure and are no way
#                   to run our build. They are in no order of the workflow: a machine has 9 writes behind it at its first answer.
#
# For each word of the order a new server 2 of tests/qemu/server.sh; with our build it is made ready by next.sh. One machine:
# how long `machine create` took (it comes back when the machine's init answers) and how long its first answer to a caller;
# KVM's own counts for the machine and the ticks of its monitor, in the machine and in the server's kernel, at that answer;
# what the machine's own Linux has counted for its disks; the same for the server's drives, the server's processor ticks by
# kind and each unit's processor time, from the order to the first answer; in which sizes the server's own memory is mapped,
# and its kernel line; how often the machine's program was started; the worker's own lines of the start.
# A side that breaks off before its machine is there says what the server had by then: the worker's lines for the machine,
# what vx says it waits for, each monitor's log, the monitor's threads, whether KVM still enters the machine, the kernel's log.
# One line for each as soon as it is known: MADE|..., so that a job that is cut off leaves what it has. With LAST, a number of
# seconds, no side begins later than that. Nothing is judged here.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
build=$1 out=$2 order=$3 up=${AYW_UP_SECONDS:-900} latest=${LAST:-0}
mkdir "$out"
echo "$order" > "$out/order.txt"
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" | tee -a "$out/log.txt"; }
trap 'server down 2 --hard' EXIT

asks() { # asks <address:port> <line>: one line to the machine's program, its answer; tried until it comes
  timeout "$up" python3 -I -c '
import socket, sys, time
address, port = sys.argv[1].rsplit(":", 1)
while True:
    try:
        with socket.create_connection((address, int(port)), 5) as s:
            s.sendall(sys.argv[2].encode() + b"\n")
            said = s.makefile("rb").readline()
            if said:
                print(said.decode().strip())
                break
    except OSError: time.sleep(0.2)' "$1" "$2"
}
seconds() { python3 -I -c 'import sys; print(round(float(sys.argv[2]) - float(sys.argv[1]), 1))' "$1" "$2"; }

make() { # make <number> <side>: one machine, and what was read of its start
  local to=$out/$1-$2 made machine address before after first began starts below
  # How the computer below holds the server's memory, before the machine is made: all of it, and what of it lies in large pages.
  below=$(awk '/^Rss:/ {rss = $2} /^AnonHugePages:/ {huge = $2} END {print "below Rss " rss " kB, of it in large pages " huge " kB"}' \
    "/proc/$(server show 2 | sed -n 's/^pid=//p')/smaps_rollup" 2> /dev/null || true) # ignored: a look for the record
  # shellcheck disable=SC2016 # the server puts these in
  made=$(server ssh 2 "up=$up"'
    set -e -o pipefail
    program=$(cat)
    python3 -I -B /root/server_numbers.py <<< "-" > /root/before.json
    disk=$(timeout "$up" vx disk copy "$(cat /root/python.disk)" --json | jq -r .id)
    net=$(timeout 60 vx network create --name first --json | jq -r .id)
    # Before the first machine KVM has no folder, and that is no fault.
    monitors() { for folder in /sys/kernel/debug/kvm/[0-9]*-*; do [ ! -d "$folder" ] || echo "$folder"; done | sed "s#.*/\([0-9]*\)-.*#\1#" | sort; }
    had=$(monitors)
    before=$(date +%s.%N)
    machine=$(timeout "$up" vx machine create "$disk" --name first --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -u -I -c "$program" | jq -r .id)
    after=$(date +%s.%N)
    comm -13 <(echo "$had") <(monitors) | head -n 1 > /root/monitor
    said=$(timeout 60 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address):\(.port)\"")
    echo "$said $before $after"' < "$here/begin/inside.py")
  read -r machine address before after <<< "$made"
  began=$(date +%s.%N)
  asks "$address" . > /dev/null
  first=$(python3 -I -c 'import sys, time; print(round(time.time() - float(sys.argv[1]), 1))' "$began")
  asks "$address" 'disks 0' > "$to-disks.json"
  # shellcheck disable=SC2016 # the server puts these in
  server ssh 2 "machine=$machine"'
    python3 -I -B /root/server_numbers.py < /root/monitor > /root/after.json
    cat /root/before.json /root/after.json
    echo "starts $(timeout 20 vx machine logs "$machine" 2> /dev/null | grep -c listening)"
    echo "folders of it in /keep/machines: $(ls -d "/keep/machines/$machine" 2> /dev/null | wc -l); in /keep/storage: $(ls /keep/storage 2> /dev/null | wc -l) names"
    echo "storage $(tr "\0" " " < "/proc/$(systemctl show --property MainPID --value virtax-storage.service)/environ" | grep -o "VIRTAX_KEEP_STORAGE=[^ ]*" || echo "without VIRTAX_KEEP_STORAGE")"
    echo "hooked $(grep -c "\[kvm" /sys/kernel/tracing/enabled_functions 2> /dev/null)"
    # The ticks of the monitor: in its code, which is nearly all the machine itself, in the kernel of the server, and what of the first the kernel counts as the machine.
    echo "monitor $(awk "{print \$14, \$15, \$43}" "/proc/$(awk "/^Tgid:/ {print \$2}" "/proc/$(cat /root/monitor)/status")/stat")"
    echo "mapped $(grep DirectMap /proc/meminfo | tr -s " " | paste -sd" "); MemTotal $(awk "/^MemTotal:/ {print \$2}" /proc/meminfo) kB"
    echo "line $(cat /proc/cmdline)"
    echo "programs vmm $(sha256sum < /usr/local/bin/virtax-vmm | cut -c1-12) worker $(sha256sum < "/proc/$(systemctl show --property MainPID --value virtax-worker.service)/exe" | cut -c1-12) module $(cat /sys/module/virtax_host/parameters/abi 2> /dev/null) $(cat /sys/module/virtax_host/parameters/keep_state 2> /dev/null || echo "no region"); units of raise that run: $(systemctl list-units --state=running --no-legend --plain "raise*" | cut -d" " -f1 | xargs)"
    ps -eo cputimes,comm --sort=-cputimes | head -n 16 | xargs -n 2 echo top
    journalctl -u virtax-worker -b --no-pager -o short-monotonic | grep "$machine" | grep -E "tap carries its net|the machine runs|init began|init d" | sed "s/\x1b\[[0-9;]*m//g" | cut -c1-260' \
    < /dev/null > "$to-first.txt" 2>&1 || true # ignored: a look for the record; what is missing shows in the line below
  starts=$(sed -n 's/^starts //p' "$to-first.txt")
  say "MADE|$1|$2|machine create $(seconds "$before" "$after") s|first answer $first s after the order for its port had come back|$(python3 -I "$here/begin/between.py" "$to-first.txt" "$to-disks.json")|its program was started ${starts:-?} times|$(grep -E '^(folders|storage|hooked|monitor|mapped|line|programs) ' "$to-first.txt" | paste -sd';');${below:-below not read}"
}

one() { # one <number> <side>
  local to=$out/$1-$2 word theirs boot now
  server down 2 --hard > /dev/null 2>&1 || true # ignored: there may be none
  if [ "$2" = alone ] || [ "$2" = alone-again ] || [ "$2" = alone-restarted ]; then
    # As much memory as the one with our build is given.
    server up 2 --fresh --virtax release --mem 8448 > "$to-up.txt" 2>&1
    if [ "$2" = alone-restarted ]; then
      boot=$(server ssh 2 'cat /proc/sys/kernel/random/boot_id' < /dev/null)
      server ssh 2 'systemctl reboot' < /dev/null || true # ignored: the connection ends with the server, and the next line waits for it
      for _ in $(seq 240); do
        now=$(server ssh 2 'cat /proc/sys/kernel/random/boot_id' < /dev/null 2> /dev/null || true) # ignored: asked again
        [ -z "$now" ] || [ "$now" = "$boot" ] || break
        sleep 1
      done
      server wait 2 >> "$to-up.txt" 2>&1
      [ "$(server ssh 2 'cat /proc/sys/kernel/random/boot_id' < /dev/null)" != "$boot" ] || { echo 'the server was not restarted' >> "$to-up.txt"; exit 2; }
    fi
  elif [ "$2" = alone-small ]; then
    # As much as the one with our build has left when the kept areas and the room for the second Linux are taken off.
    server up 2 --fresh --virtax release --mem 4364 > "$to-up.txt" 2>&1
  elif [[ $2 == word-* ]]; then
    # shellcheck disable=SC2016 # the dollar sign is a word of the kernel line
    case $2 in
      word-kho) word='kho=off' ;;
      word-crash) word='crashkernel=1824M' ;;
      word-reserved) word='memmap=1024M$0x100000000' ;;
      word-pmem) word='memmap=1024M!0x140000000' ;;
      word-panic) word='panic=10' ;;
      *) echo "no such side: $2" >&2; exit 2 ;;
    esac
    server up 2 --fresh --virtax release --mem 8448 --append "$word" > "$to-up.txt" 2>&1
  elif [ "$2" = ours-bare ] || [ "$2" = ours-bare-module ]; then
    mkdir "$to-laid"
    cp "$build/virtax-vmm" "$build/virtax-worker" "$to-laid/"
    [ "$2" = ours-bare ] || cp "$build"/virtax-host-dkms_*_all.deb "$to-laid/"
    server up 2 --fresh --virtax "$to-laid" --mem 8448 > "$to-up.txt" 2>&1
  elif [ "$2" = alone-line ]; then
    # shellcheck disable=SC2016 # the dollar sign is a word of the kernel line
    server up 2 --fresh --virtax release --mem 8448 --append 'memmap=1024M$0x100000000 memmap=1024M!0x140000000 crashkernel=1824M kho=off' > "$to-up.txt" 2>&1
  else
    bash "$here/next.sh" ready 2 "$build" > "$to-up.txt" 2>&1
    if [ "$2" = their-monitor ]; then
      # The makers' monitor, out of the release that the server with virtax alone is made from.
      theirs=$(find "${AYW_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/as-you-were}" -path "*/releases/$(sed -n 's/^version //p' "$here/../qemu/virtax.txt")/virtax-server-linux-x86_64.tar.gz" | head -n 1)
      [ -n "$theirs" ] || { echo 'the makers release is not in the cache' >> "$to-up.txt"; exit 2; }
      tar -xzOf "$theirs" ./bin/virtax-vmm | server ssh 2 'cat > /root/theirs-virtax-vmm'
    fi
    # A look of raise-watch takes seconds here, and none may fall into one start and not into the other.
    # shellcheck disable=SC2016 # the server puts these in
    server ssh 2 "side=$2"'
      set -e
      systemctl stop raise-watch.timer
      for _ in $(seq 180); do /root/raise/programs/raise loaded > /dev/null 2>&1 && break; sleep 1; done
      answers() { for _ in $(seq 240); do ! timeout 5 vx machine list > /dev/null 2>&1 || return 0; sleep 0.5; done; return 1; }
      case $side in their-monitor)
        sha256sum /usr/local/bin/virtax-vmm /root/theirs-virtax-vmm
        install -m 755 /root/theirs-virtax-vmm /usr/local/bin/virtax-vmm ;;
      esac
      case $side in ours-quiet)
        for unit in $(systemctl list-units --state=running,waiting --no-legend --plain "raise*" | cut -d" " -f1); do echo "stopped $unit"; systemctl stop "$unit"; done ;;
      esac
      case $side in free-unarmed)
        kexec -p -u; echo "second Linux loaded: $(cat /sys/kernel/kexec_crash_loaded)" ;;
      esac
      case $side in free-noregion)
        # The module is told where the region is by this file as it is loaded; without it a page is ordinary memory.
        mv /etc/modprobe.d/raise.conf /root/raise.conf.away
        update-initramfs -u > /dev/null 2>&1 || true # ignored: where the module is not in it there is nothing to renew
        mkdir -p /etc/systemd/system/virtax-worker.service.d
        printf "[Service]\nUnsetEnvironment=VIRTAX_KEEP_MACHINES\n" > /etc/systemd/system/virtax-worker.service.d/zz-look.conf
        sync; systemctl reboot; exit 0 ;;
      esac
      case $side in nofolder-*)
        mkdir -p /run/systemd/system/virtax-storage.service.d
        printf "[Service]\nUnsetEnvironment=VIRTAX_KEEP_STORAGE VIRTAX_STORAGE_TAKES_OVER\n" > /run/systemd/system/virtax-storage.service.d/zz-look.conf
        systemctl daemon-reload; systemctl restart virtax-storage; sleep 2; systemctl restart virtax-worker; answers ;;
      esac
      case $side in *free | their-monitor | free-unarmed)
        mkdir -p /run/systemd/system/virtax-worker.service.d
        printf "[Service]\nUnsetEnvironment=VIRTAX_KEEP_MACHINES\n" > /run/systemd/system/virtax-worker.service.d/zz-look.conf
        systemctl daemon-reload; systemctl restart virtax-worker; answers ;;
      esac
      vx version | head -n 1; raise status 2>&1 | head -n 4' < /dev/null > "$to-set.txt" 2>&1 || [ "$2" = free-noregion ]
    if [ "$2" = free-noregion ]; then
      sleep 20
      server wait 2 >> "$to-set.txt" 2>&1
      # shellcheck disable=SC2016 # the server puts these in
      server ssh 2 'systemctl stop raise-watch.timer; for _ in $(seq 240); do ! timeout 5 vx machine list > /dev/null 2>&1 || break; sleep 0.5; done
        echo "the region: $(cat /sys/module/virtax_host/parameters/keep_state 2>&1)"; dmesg | grep virtax_host | tail -n 3' < /dev/null >> "$to-set.txt" 2>&1
    fi
  fi
  server ssh 2 'cat > /root/server_numbers.py; mountpoint -q /sys/kernel/debug || mount -t debugfs none /sys/kernel/debug' < "$here/begin/server_numbers.py"
  make "$1" "$2"
  server ssh 2 'journalctl -b --no-pager -o short-monotonic' < /dev/null | gzip -c > "$to-journal.txt.gz"
  server down 2 --hard
}

number=0
for side in $order; do
  [ "$latest" = 0 ] || [ "$SECONDS" -lt "$latest" ] || { say "NO SIDE AFTER $latest s|$number of $(wc -w <<< "$order") were begun"; break; }
  number=$((number + 1))
  # A side that broke off says so, and the next one is played.
  set +e
  (set -e; one "$number" "$side")
  code=$?
  set -e
  if [ "$code" != 0 ]; then
    # What the server has of a machine that did not come, before the next side takes the server down.
    # shellcheck disable=SC2016 # the server puts these in
    timeout 120 bash "${SERVER:-$here/../qemu/server.sh}" ssh 2 '
      echo "== vx machine list"; timeout 20 vx machine list 2>&1
      echo "== the worker on machines"; journalctl -u virtax-worker -b --no-pager -o short-monotonic | grep -E "mch_|inside" | sed "s/\x1b\[[0-9;]*m//g" | cut -c1-330 | tail -n 60
      echo "== monitors"; for log in /run/virtax/vmm/*.log; do echo "-- $log"; tail -n 25 "$log" | sed "s/\x1b\[[0-9;]*m//g" | cut -c1-300; done
      mountpoint -q /sys/kernel/debug || mount -t debugfs none /sys/kernel/debug
      for folder in /sys/kernel/debug/kvm/[0-9]*-*; do
        [ -d "$folder" ] || continue
        pid=${folder##*/}; pid=${pid%%-*}
        echo "== KVM has a machine of process $pid: exits $(cat "$folder/exits"), halts $(cat "$folder/halt_exits"); 5 s later: $(sleep 5; cat "$folder/exits"), $(cat "$folder/halt_exits")"
        for task in /proc/"$pid"/task/*; do echo "   thread $(cat "$task/comm"): $(awk "{print \$3}" "$task/stat") $(cat "$task/wchan" 2> /dev/null), ticks $(awk "{print \$14, \$15}" "$task/stat")"; done
      done
      echo "== kernel"; dmesg | tail -n 30 | cut -c1-200' < /dev/null > "$out/$number-$side-broke.txt" 2>&1 || true # ignored: a look for the record
  fi
  [ "$code" = 0 ] || say "BROKE OFF|$number|$side|ended with $code|$(tail -n 2 "$out/$number-$side-up.txt" "$out/$number-$side-set.txt" 2> /dev/null | paste -sd' ' | cut -c1-300)"
done
