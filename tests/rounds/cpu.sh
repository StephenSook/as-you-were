#!/usr/bin/env bash
# Does a machine go on when its server's Linux crashes? One machine runs under virtax's own monitor and storage server,
# its server crashes for real, and a new monitor in the second Linux takes it up from what was kept. A program at the
# far end of the machine's one connection and the machine's own checks (cpu/guest.c) say what became of it.
#
#   cpu.sh run <n> <folder> [<rounds> [<kind>...]]   rounds of each kind (default 1) on server n of tests/qemu/server.sh,
#                                                    raw output into the new folder. The server's disk is thrown away.
#   cpu.sh check <folder>                            what the raw output shows, counted again from the files
#   cpu.sh calm <n> <folder> <machines>              the same machine without a crash, in turn on server n with our build
#                                                    and on server n + 1 with virtax as published and nothing of ours:
#                                                    how often does it miss a trap by itself? cpu/losses.py counts
#
# The kinds are <processors>-quiet and <processors>-busy: in a busy one every processor of the machine always has work
# and its disk is never idle. 2of4 are the processors of a machine that has 2, and may get 4. With -kvmclock behind it, the machine takes its date from KVM's clock.
# With -moved, the interrupts of the server's own network cards are moved away from the processor that crashes.
# With -nmi, an interrupt from outside makes processor 0 panic wherever it is, and the machine's processor 0 is put there:
# so a busy machine is most often hit while its own code runs. With -at-<name>, a processor of the machine is at one
# instruction of KVM when the server crashes: cpu/places has them all. With -at-interrupt the processor of the server that
# panics is itself at work on the machine's, and the panic comes out of its own timer's interrupt. cpu/count.py says what has
# to go on, and measures each processor by itself. Five controls have to go wrong, each for its own reason: CONTROL-timer,
# CONTROL-registers, CONTROL-clock, CONTROL-notes-at-gone-timer and CONTROL-panicked-at-interrupt. In them the second Linux
# changes one thing of what it has read (Plant in cpu/src/main.rs). cpu/cpu_count_test.py tests the judge alone.
#
# Exit code: 0 all as it has to be, 1 it is not, 2 a round is not complete or not valid.
# HOST_MODULE names a kernel module that is built already, and PROGRAMS a folder with virtax-vmm and virtax-worker;
# without them zig, cargo and go have to be on the PATH. REGION is the size of the kept region in GiB (1). With LOOSE the
# processors of the test server are not held apart (see apart), and a machine misses some traps of its breakpoint.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
kinds=(1-quiet)
port=7000
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/cpu.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }
on() { server ssh "$n" "$@"; }

made() { # made <folder> <cargo's words>...: builds, and puts the programs that cargo says it made into the folder
  local to=$1
  shift
  "${CARGO:-cargo}" build --release --locked --quiet --message-format=json "$@" > "$to/made.json"
  python3 -I -c '
import json, shutil, sys
for said in map(json.loads, open(sys.argv[1] + "/made.json")):
    if said.get("executable"):
        shutil.copy(said["executable"], sys.argv[1])' "$to"
  rm -- "$to/made.json"
}

with_libraries() { # with_libraries <tree> <program>...: the shared libraries that they need, at the same paths
  local tree=$1
  shift
  ldd "$@" | grep -o '/[^ ]*' | grep -v ':$' | sort -u | while read -r library; do
    install -D -m 755 "$library" "$tree/$library"
  done
}

build() { # build <folder>: everything the server gets, made from this tree
  local to=$1 image=$1/image kind path name
  mkdir -p "$image/cpu" "$image/bin" "$to/install"
  if [ -n "${HOST_MODULE:-}" ]; then
    cp "$HOST_MODULE" "$to/virtax_host.ko"
  else
    cp -R "$repo/virtax/worker/kernel" "$to/kernel"
    # shellcheck disable=SC2046 # the file is a list of words
    (cd "$to/kernel" && zig $(grep -v '^#' zig-as-c) -femit-bin=host.c zig/host.zig && make) > "$to/module.txt" 2>&1 ||
      { tail -5 "$to/module.txt" >&2; exit 2; }
    cp "$to/kernel/virtax_host.ko" "$to/"
  fi
  if stands; then
    path=/lib/modules/$(uname -r)/build
    cp -R "$here/cpu/stand" "$to/stand"
    # shellcheck disable=SC2046 # the words are a list
    make -C "$path" "M=$to/stand" $(sh "$repo/virtax/worker/kernel/compiler" "$path") modules > "$to/stand.txt" 2>&1 ||
      { tail -5 "$to/stand.txt" >&2; exit 2; }
    cp "$to/stand/stand.ko" "$to/"
  fi
  if [ -n "${PROGRAMS:-}" ]; then
    cp "$PROGRAMS/virtax-vmm" "$PROGRAMS/virtax-worker" "$to/"
  else
    (cd "$repo/virtax" && made "$to" -p virtax-vmm -p virtax-worker)
  fi
  (cd "$repo/raise" && made "$to" --bins)
  (cd "$here/cpu" && made "$to")
  "${CC:-cc}" -O2 -Wall -Wextra -Werror -static -pthread -o "$to/guest" "$here/cpu/guest.c"
  # The installer takes some files from beside its own folder.
  (cd "$repo" && cp -R --parents raise/install raise/image raise/net/image.sh raise/net/raise-net.service \
    virtax/worker/storage/systemd/keep.conf "$to/install/")
  cp "$here/still/server.sh" "$to/"

  # The second Linux: what goes on with the machine, with its libraries, the drivers of the server's
  # disk and what the machine's network card needs of the kernel.
  cp "$to/cpu-round" "$image/next"
  cp "$to/virtax-vmm" "$to/virtax-worker" "$image/cpu/"
  cp "$(command -v ip)" "$image/bin/ip"
  with_libraries "$image" "$image/next" "$image/cpu/virtax-vmm" "$image/cpu/virtax-worker" "$image/bin/ip"
  modprobe --show-depends --ignore-install --all nvme vhost_net | while read -r kind path _; do
    [ "$kind" = insmod ] || continue
    name=$(basename "${path%%.ko*}").ko
    zstd -q -d -o "$image/cpu/$name" "$path"
    echo "$name" >> "$image/cpu/modules"
  done
  bash "$repo/raise/image/build.sh" --first "$to/raise-first" --out "$to/second.img" --module "$to/virtax_host.ko" \
    --add "$image" > "$to/image.txt"
}

back() { # back <boot id>: wait until another Linux than this one can be logged in to
  local id
  for _ in $(seq 240); do
    id=$(on cat /proc/sys/kernel/random/boot_id 2> /dev/null || true) # ignored: no answer is asked again, up to the end of the loop
    [ -z "$id" ] || [ "$id" = "$1" ] || return 0
    sleep 0.5
  done
  echo 'the server did not come back' >&2
  exit 2
}

# KVM below the test server leaves the addresses of a machine's breakpoints in the processor. When it moves the thread of a
# test server's processor to where another one has just run, the machine traps at that one's addresses until its server
# loads them again, and misses its own. So each thread stays on a processor of its own.
apart() {
  local threads cores at
  mapfile -t threads < <(threads)
  mapfile -t cores < <(python3 -I -c 'import os, sys; print(*sorted(os.sched_getaffinity(int(sys.argv[1]))), sep="\n")' "${threads[0]}")
  [ "${#threads[@]}" = 4 ] && [ "${#cores[@]}" -ge 4 ] ||
    { echo "${#threads[@]} threads of the test server's processors and ${#cores[@]} processors for them" >&2; exit 2; }
  for at in 0 1 2 3; do taskset -pc "${cores[at]}" "${threads[at]}" > /dev/null; done
}

threads() { # the threads of the test server's processors, by their number on the real server
  local pid
  pid=$(server show "$n" | sed -n 's/^pid=//p')
  cat "/sys/kernel/debug/kvm/$pid"-*/vcpu*/pid
}

places() { # places <word>: where each of these threads may run right now, read back from the kernel
  local thread
  printf %s "$1"
  for thread in $(threads); do printf ' %s:%s' "$thread" "$(sed -n 's/^Cpus_allowed_list:[[:space:]]*//p' "/proc/$thread/status")"; done
  echo
}

stands() { # is there a kind in which a processor stands at one instruction?
  case " ${kinds[*]}" in *-at-*) ;; *) return 1 ;; esac
}

setup() { # a new server with our areas in force and virtax's own services switched off
  local boot module id
  # virtax writes nothing more to a disk with less than 20 GiB free. The file has holes and stays small.
  truncate -s 40G "$work/pool-$n.img"
  server down "$n"
  server up "$n" --fresh --virtax release --mem $((7168 + region * 1024)) --cpus 4 \
    --qemu "-drive file=$work/pool-$n.img,if=none,id=pool,format=raw -device nvme,serial=1,drive=pool"
  [ -n "${LOOSE:-}" ] || apart
  # shellcheck disable=SC2046 # a name, or none
  tar -C "$work" -c install server.sh virtax_host.ko virtax-vmm virtax-worker cpu-round raise raise-state guest second.img \
    $(stands && echo stand.ko) |
    on 'mkdir -p /root/cpu && tar -x -C /root/cpu && cp /usr/share/virtax/guest/bzImage /root/cpu/guest-kernel'
  if [ "${1:-ours}" = plain ]; then
    # shellcheck disable=SC2016 # the server's shell reads this
    on 'cp "$(command -v virtax-vmm)" "$(command -v virtax-worker)" /root/cpu/ && rm /root/cpu/virtax_host.ko'
  else
    on "bash /root/cpu/install/raise/install/install.sh --region $region --keep 1" > "$out/install.txt"
  fi
  # What this test starts has to be the only thing that uses the module and the kept memory.
  on 'bash /root/cpu/server.sh alone'
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  on 'systemctl reboot' || true # ignored: the connection ends with the server, and the next line looks whether it came back
  back "$boot"
  address=$(server show "$n" | sed -n 's/^address=\(.*\)\.[0-9]*$/\1.200/p')
  [ "${1:-ours}" = ours ] || return 0
  on 'findmnt -n /keep' > /dev/null || { echo '/keep is not mounted after the installation' >&2; exit 2; }
  ! stands || while read -r _ module id; do
    [ "$(on "tail -c 20 /sys/module/$module/notes/.note.gnu.build-id | od -An -tx1 | tr -d ' \n'" < /dev/null)" = "$id" ] ||
      { echo "the places of cpu/places are not those of this server's $module" >&2; exit 2; }
  done < <(grep '^module ' "$here/cpu/places")
}

anew() { # a machine and a disk of its own for each round
  on "rm -rf /keep/machines /keep/disks /keep/cpu.json /root/cpu/start.txt && blkdiscard -f -z /dev/nvme0n1 2> /dev/null && mkfs.ext4 -q /dev/nvme0n1"
}

start() { # start <processors> <busy> <plant> [<word for its kernel>]
  on "systemd-run --quiet --unit cpu-round --property StandardOutput=append:/root/cpu/start.txt \
    --property StandardError=append:/root/cpu/start.txt --setenv VIRTAX_LOG=warn \
    /root/cpu/cpu-round start $address $port /dev/nvme0n1 $1 256 $2 ${AFTER:-12} $3 ${4:-}"
}

stand() { # stand <name> <processor> <file>: this processor of the server panics when one of the machine's is at the place
  local function offset vector=0
  read -r _ function offset _ < <(grep "^$1 " "$here/cpu/places")
  [ "$function" != - ] || function=
  [[ $offset != */* ]] || { vector=${offset#*/}; offset=${offset%/*}; }
  # The login may end in order or with the server.
  timeout 5 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" "insmod /root/cpu/stand.ko place=$1 function=$function \
    offset=$offset vector=$vector after=$((1 + RANDOM % 200)) on=$2" > "$3" 2>&1 < /dev/null || true # ignored: the caller looks whether another Linux came
}

round() { # round <kind> <number>
  local kind=$1 to=$out/$1-$2 crash=$(($2 % 4)) processors=${1%%-*} busy=0 plant=- clock='' moved=true
  local boot from far faults=0 notifiers kept seed=$((SRANDOM % 32768))
  RANDOM=$seed
  mkdir "$to"
  places before > "$to/apart.txt"
  case $kind in
    CONTROL-*-at-interrupt) plant=${kind#*-} plant=${plant%-at-*} processors=1 busy=1 ;;
    CONTROL-*) plant=${kind#*-} plant=${plant%-at-*} processors=2 busy=1 ;;
    *-busy | *-busy-*) busy=1 ;;
  esac
  [ "$kind" = "${kind%-kvmclock}" ] || clock=clocksource=kvm-clock
  # shellcheck disable=SC2016 # the server's shell reads this
  [ "$kind" = "${kind%-moved}" ] || moved='for irq in /sys/class/net/*/device/../msi_irqs/*; do
    echo '$(((crash + 1) % 4))' > "/proc/irq/${irq##*/}/smp_affinity_list"; done'
  # shellcheck disable=SC2016 # the server's shell reads this
  case $kind in
    *-nmi) crash=0 ;;&
    *-nmi | *-at-interrupt) moved='for task in /proc/[0-9]*/task/*; do
    [ "$(cat "$task/comm" 2> /dev/null)" != virtax-cpu-0 ] || taskset -pc '$crash' "${task##*/}" > /dev/null; done' ;;
  esac
  anew
  on 'bash /root/cpu/server.sh module && /root/cpu/raise-state arm' > "$to/arm.txt"
  on '/root/cpu/raise arm --image /root/cpu/second.img' >> "$to/arm.txt"
  start "$processors" "$busy" "$plant" "$clock"
  python3 -I "$here/cpu/far.py" "$address" "$port" "$to/far.txt" &
  far=$!
  # The crash comes only when the machine is protected; the count says when it never was.
  # shellcheck disable=SC2016 # the server's shell counts
  on 'for _ in $(seq 120); do grep -q "^round: \(kept\|FAILED\)" /root/cpu/start.txt && exit; sleep 0.5; done' || true # ignored: the count says when it never was protected
  on "$moved"
  sleep $((4 + RANDOM % 4)).$((RANDOM % 1000))
  # What is on the server's own disk may be lost with the crash.
  on 'cat /root/cpu/start.txt' > "$to/start.txt"
  kept=$(sed -n 's/^round: kept //p' "$to/start.txt")
  notifiers=$(on cat /sys/module/kernel/parameters/crash_kexec_post_notifiers)
  on python3 -I - < "$here/cpu/vectors.py" > "$to/vectors.txt"
  on cat /sys/class/net/cpu0/address > "$to/tap.txt"
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  from=$(server console "$n" --size)
  if [ "$kind" != "${kind%-at-*}" ]; then
    stand "${kind##*-at-}" "$crash" "$to/stand.txt"
    ! grep -q 'could not insert' "$to/stand.txt" || { echo "nothing can stand at ${kind##*-at-}: $(tail -n 1 "$to/stand.txt")" >&2; exit 2; }
  elif [ "$kind" != "${kind%-nmi}" ]; then
    server crash "$n" --by nmi > /dev/null
  else
    # The login never ends in order: its server is gone.
    timeout 5 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" "taskset -c $crash sh -c 'echo c > /proc/sysrq-trigger'" \
      > /dev/null 2>&1 < /dev/null || true # ignored: it is the crash, and the next line looks whether another Linux came
  fi
  back "$boot"
  kill "$far" 2> /dev/null || true # ignored: it may have ended by itself
  places after >> "$to/apart.txt"
  [ -z "${LOOSE:-}" ] || echo loose >> "$to/apart.txt"
  # Addresses and hashes of public certificates look like secrets to a scanner, and Ubuntu's list of programs with a
  # profile of their own says nothing here. Apart from that it is kept as it came.
  server console "$n" --from "$from" | tr -d '\r' |
    sed -E "s/([0-9]{1,3}\.){3}[0-9]{1,3}/(address)/g; s/(X\.509 cert '.*: )[0-9a-f]{40}'/\1(hash)'/; /operation=.profile_load./d" > "$to/console.txt"
  server faults "$n" --from "$from" > "$to/faults.txt" || faults=$?
  on "grep -F '$boot' /keep/raise/wakes.jsonl" > "$to/wake.jsonl" || true # ignored: an empty file is counted as no answer
  printf '{"kind":"%s","processors":%s,"most":%s,"crash":%s,"boot":"%s","notifiers":"%s","kept":"%s","faults":%s,"seed":%s,"utc":"%s"}\n' \
    "$kind" "${processors%of*}" "${processors#*of}" "$crash" "$boot" "$notifiers" "$kept" "$faults" "$seed" "$(date -u +%FT%TZ)" > "$to/round.json"
  python3 -I "$here/cpu/count.py" "$to" || true # ignored: a round that is wrong is written down, and the next one is made all the same
}

finish() { # what ran, and the hashes of everything that is kept
  { on 'uname -r; sed -n "s/^model name.*: //p" /proc/cpuinfo | head -1; grep -H . /sys/module/kvm_amd/parameters/avic'
    echo "tree $tree, a kept region of $region GiB, the server's processors ${LOOSE:+not }held apart"
    # shellcheck disable=SC2046 # a name, or none
    (cd "$work" && sha256sum virtax_host.ko virtax-vmm virtax-worker cpu-round raise-first raise raise-state guest \
      $(stands && echo stand.ko)); } > "$out/where.txt"
  server down "$n"
  (cd "$out" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) > "$work/sums"
  mv "$work/sums" "$out/SHA256SUMS"
}

run() {
  local rounds=${3:-1} number kind tree
  [ $# -ge 2 ] || usage
  [ $# -le 3 ] || kinds=("${@:4}")
  # A card's interrupt that is lost is made good by the next one, so only the timer's shows what a missing note does.
  for kind in "${kinds[@]}"; do
    case $kind in
      CONTROL-notes-at-*-timer) ;;
      CONTROL-notes*) echo "$kind is no control: name a place with the timer's interrupt" >&2; exit 2 ;;
    esac
  done
  n=$1 out=$2 region=${REGION:-1}
  mkdir "$out"
  out=$(cd "$out" && pwd)
  work=$(mktemp -d)
  # shellcheck disable=SC2064 # this very folder
  trap "rm -r -- '$work'" EXIT
  tree=$(git -C "$repo" rev-parse 'HEAD^{tree}')
  [ -z "$(git -C "$repo" status --porcelain)" ] || tree="$tree with changes"
  say 'building'
  build "$work"
  say 'a new server'
  setup
  for number in $(seq "$rounds"); do
    for kind in "${kinds[@]}"; do
      say "$kind $number"
      round "$kind" "$number"
    done
  done
  finish
  check "$out"
}

turn_to() { # turn_to ours|plain
  n=$first
  [ "$1" = ours ] || n=$((first + 1))
  address=$(server show "$n" | sed -n 's/^address=\(.*\)\.[0-9]*$/\1.200/p')
}

calm() { # calm <n> <folder> <machines>
  local first=$1 number arm to far
  [ $# = 3 ] || usage
  out=$2 region=${REGION:-1} kinds=(2-busy)
  mkdir "$out"
  out=$(cd "$out" && pwd)
  work=$(mktemp -d)
  # shellcheck disable=SC2064 # this very folder
  trap "rm -r -- '$work'" EXIT
  say 'building'
  build "$work"
  for arm in ours plain; do
    say "a new server: $arm"
    turn_to "$arm"
    setup "$arm"
    # shellcheck disable=SC2016 # the server's shell reads this
    on 'uname -r; sed -n "s/^model name.*: //p" /proc/cpuinfo | head -1; cd /root/cpu; sha256sum virtax-vmm virtax-worker cpu-round guest
      [ -e virtax_host.ko ] && sha256sum virtax_host.ko || modinfo -F srcversion virtax_host' > "$out/where-$arm.txt"
  done
  for number in $(seq "$3"); do
    for arm in ours plain; do
      turn_to "$arm"
      to=$out/calm-$arm-$number
      mkdir "$to"
      places before > "$to/apart.txt"
      anew
      if [ "$arm" = ours ]; then
        on 'bash /root/cpu/server.sh module' > "$to/arm.txt"
        start 2 1 -
      else
        on modprobe virtax_host
        start 2 1 plain
      fi
      python3 -I "$here/cpu/far.py" "$address" "$port" "$to/far.txt" &
      far=$!
      sleep "${CALM:-16}"
      # What it leaves behind is in the way of the next machine. A crash takes it away in the other rounds.
      on 'systemctl stop cpu-round; umount /run/cpu/disk; ip link delete cpu0; rm -r /run/cpu; cat /root/cpu/start.txt' > "$to/start.txt"
      wait "$far"
      places after >> "$to/apart.txt"
      say "$arm $number: $(tail -n 2 "$to/far.txt" | grep -o 'bad_traps=[0-9]*\|work=[0-9,]*' | paste -sd' ')"
    done
  done
  server down "$first"
  server down "$((first + 1))"
  (cd "$out" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) > "$work/sums"
  mv "$work/sums" "$out/SHA256SUMS"
}

check() {
  (cd "$1" && sha256sum --check --quiet SHA256SUMS) || { echo "INCOMPLETE $1: a file was changed"; exit 2; }
  python3 -I "$here/cpu/count.py" "$1"/*-*/
}

case ${1:-} in
  run) shift; run "$@" ;;
  check) [ $# = 2 ] || usage; check "$2" ;;
  calm) shift; calm "$@" ;;
  *) usage ;;
esac
