#!/usr/bin/env bash
# Does a machine go on when its server's Linux crashes? One machine runs under virtax's own monitor and storage server,
# its server crashes for real, and a new monitor in the second Linux takes it up from what was kept. A program at the
# far end of the machine's one connection and the machine's own checks (cpu/guest.c) say what became of it.
#
#   cpu.sh run <n> <folder> [<rounds> [<kind>...]]   rounds of each kind (default 1) on server n of tests/qemu/server.sh,
#                                                    raw output into the new folder. The server's disk is thrown away.
#   cpu.sh check <folder>                            what the raw output shows, counted again from the files
#
# The kinds are <processors>-quiet and <processors>-busy: in a busy one every processor of the machine always has work
# and its disk is never idle. 2of4 are the processors of a machine that has 2, and may get 4. With -kvmclock behind it, the machine takes its date from KVM's clock.
# With -moved, the interrupts of the server's own network cards are moved away from the processor that crashes.
# With -nmi, an interrupt from outside makes processor 0 panic wherever it is, and the machine's processor 0 is put there:
# so a busy machine is most often hit while its own code runs. With -at-<name>, a processor of the machine is at one
# instruction of KVM when the server crashes: cpu/places has them all. cpu/count.py says what has to go on, and measures
# each processor by itself. Four controls have to go wrong, each for its own reason: CONTROL-timer, CONTROL-registers,
# CONTROL-clock and CONTROL-notes-at-gone. In them the second Linux changes one thing of what it has read (Plant in
# cpu/src/main.rs). cpu/cpu_count_test.py tests the judge alone.
#
# Exit code: 0 all as it has to be, 1 it is not, 2 a round is not complete or not valid.
# HOST_MODULE names a kernel module that is built already, and PROGRAMS a folder with virtax-vmm and virtax-worker;
# without them zig, cargo and go have to be on the PATH. REGION is the size of the kept region in GiB (1).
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
  if [ -n "${BUILT:-}" ]; then
    cp -R "$BUILT/." "$to/"
    return
  fi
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

}

second() { # second <folder>: in the server, whose kernel it is for
  local to=$1 image=$1/image kind path name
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
  bash "$to/install/raise/image/build.sh" --first "$to/raise-first" --out "$to/second.img" --module "$to/virtax_host.ko" \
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

stands() { # is there a kind in which a processor stands at one instruction?
  case " ${kinds[*]}" in *-at-*) ;; *) return 1 ;; esac
}

setup() { # a new server with our areas in force and virtax's own services switched off
  local boot module id
  # virtax writes nothing more to a disk with less than 20 GiB free. The file has holes and stays small.
  truncate -s 40G "$work/pool.img"
  server down "$n"
  server up "$n" --fresh --virtax release --mem $((7168 + region * 1024)) --cpus 4 \
    --qemu "-drive file=$work/pool.img,if=none,id=pool,format=raw -device nvme,serial=1,drive=pool"
  # shellcheck disable=SC2046 # a name, or none
  tar -C "$work" -c install server.sh virtax_host.ko virtax-vmm virtax-worker cpu-round raise raise-first raise-state guest \
    $(stands && echo stand.ko) |
    on 'mkdir -p /root/cpu && tar -x -C /root/cpu && cp /usr/share/virtax/guest/bzImage /root/cpu/guest-kernel'
  { echo 'set -euo pipefail'; declare -f with_libraries second; echo 'mkdir -p /root/cpu/image/cpu /root/cpu/image/bin; second /root/cpu'; } | on 'bash -s'
  on "bash /root/cpu/install/raise/install/install.sh --region $region --keep 1" > "$out/install.txt"
  # What this test starts has to be the only thing that uses the module and the kept memory.
  on 'bash /root/cpu/server.sh alone'
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  on 'systemctl reboot' || true # ignored: the connection ends with the server, and the next line looks whether it came back
  back "$boot"
  on 'findmnt -n /keep' > /dev/null || { echo '/keep is not mounted after the installation' >&2; exit 2; }
  ! stands || while read -r _ module id; do
    [ "$(on "tail -c 20 /sys/module/$module/notes/.note.gnu.build-id | od -An -tx1 | tr -d ' \n'" < /dev/null)" = "$id" ] ||
      { echo "the places of cpu/places are not those of this server's $module" >&2; exit 2; }
  done < <(grep '^module ' "$here/cpu/places")
  address=$(server show "$n" | sed -n 's/^address=\(.*\)\.[0-9]*$/\1.200/p')
}

unmade() { # unmade <new folder>: only on this branch: a busy machine with no kernel module of virtax or of us in the server
  local far turns=0 to=$1
  mkdir "$to"
  on 'rmmod virtax_host; lsmod | grep virtax || echo "no module of virtax"' > "$to/modules.txt" 2>&1 || true
  on "rm -rf /keep/machines /keep/disks /keep/cpu.json /root/cpu/unmade.txt; blkdiscard -f -z /dev/nvme0n1 2> /dev/null; mkfs.ext4 -q -F /dev/nvme0n1"
  on "systemd-run --quiet --unit cpu-unmade --property StandardOutput=append:/root/cpu/unmade.txt \
    --property StandardError=append:/root/cpu/unmade.txt --setenv VIRTAX_LOG=warn \
    /root/cpu/cpu-round start $address $port /dev/nvme0n1 2 256 1 12 plain"
  python3 -I "$here/cpu/far.py" "$address" "$port" "$to/far.txt" &
  far=$!
  # By turns and not by time: a server that loses a trap in some hundred turns shows nothing in fewer.
  for _ in $(seq 60); do
    sleep 10
    turns=$(($(grep -o ' work=[0-9,]*' "$to/far.txt" | tail -n 1 | tr -dc '0-9,' | tr ',' '+' || true) + 0))
    [ "$turns" -lt 1300 ] || break
  done
  on 'lsmod | grep virtax || echo "no module of virtax"; systemctl kill --signal=KILL cpu-unmade; cat /root/cpu/unmade.txt' > "$to/start.txt" 2>&1 || true
  on dmesg --level=emerg,alert,crit,err,warn | cleaned > "$to/first.txt" || true
  kill "$far" 2> /dev/null || true
  say "without a module: $turns turns, $(tail -n 1 "$to/far.txt" | cut -c1-20), $(grep -o 'bad_traps=[0-9]*' "$to/far.txt" | tail -n 1) $(grep -o 'odd=[0-9]*' "$to/far.txt" | tail -n 1)"
}

stand() { # stand <name> <processor> <file>: this processor of the server panics when one of the machine's is at the place
  local function offset
  read -r _ function offset _ < <(grep "^$1 " "$here/cpu/places")
  # The login may end in order or with the server.
  timeout 5 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" "insmod /root/cpu/stand.ko place=$1 function=$function \
    offset=$offset after=$((1 + RANDOM % 200)) on=$2" > "$3" 2>&1 < /dev/null || true # ignored: the caller looks whether another Linux came
}

# Addresses and hashes of public certificates look like secrets to a scanner, and Ubuntu's list of programs with a profile
# of their own says nothing here. Apart from that a kernel's lines are kept as they came.
cleaned() {
  sed -E "s/([0-9]{1,3}\.){3}[0-9]{1,3}/(address)/g; s/(X\.509 cert '.*: )[0-9a-f]{40}'/\1(hash)'/; /operation=.profile_load./d"
}

round() { # round <kind> <number>
  local kind=$1 to=$out/$1-$2 crash=$(($2 % 4)) processors=${1%%-*} busy=0 plant=- clock='' moved=true
  local boot from far faults=0 notifiers kept wire
  mkdir "$to"
  case $kind in
    CONTROL-*) plant=${kind#*-} plant=${plant%-at-*} processors=2 busy=1 ;;
    *-busy | *-busy-*) busy=1 ;;
  esac
  [ "$kind" = "${kind%-kvmclock}" ] || clock=clocksource=kvm-clock
  # Only on this branch: a machine whose program uses no breakpoint, and one that has one processor of the second Linux.
  case $kind in *-unwatched*) clock=unwatched=1 ;; esac
  case $kind in *-one*) on 'touch /keep/cpu-one' ;; *) on 'rm -f /keep/cpu-one' ;; esac
  # shellcheck disable=SC2016 # the server's shell reads this
  [ "$kind" = "${kind%-moved}" ] || moved='for irq in /sys/class/net/*/device/../msi_irqs/*; do
    echo '$(((crash + 1) % 4))' > "/proc/irq/${irq##*/}/smp_affinity_list"; done'
  # shellcheck disable=SC2016 # the server's shell reads this
  [ "$kind" = "${kind%-nmi}" ] || { crash=0; moved='for task in /proc/[0-9]*/task/*; do
    [ "$(cat "$task/comm" 2> /dev/null)" != virtax-cpu-0 ] || taskset -pc 0 "${task##*/}" > /dev/null; done'; }
  # A machine and a disk of its own for each round.
  on "rm -rf /keep/machines /keep/disks /keep/cpu.json /root/cpu/start.txt && blkdiscard -f -z /dev/nvme0n1 2> /dev/null && mkfs.ext4 -q /dev/nvme0n1"
  on 'bash /root/cpu/server.sh module && /root/cpu/raise-state arm' > "$to/arm.txt"
  on '/root/cpu/raise arm --image /root/cpu/second.img' >> "$to/arm.txt"
  on "systemd-run --quiet --unit cpu-round --property StandardOutput=append:/root/cpu/start.txt \
    --property StandardError=append:/root/cpu/start.txt --setenv VIRTAX_LOG=warn \
    /root/cpu/cpu-round start $address $port /dev/nvme0n1 $processors 256 $busy ${AFTER:-12} $plant $clock"
  python3 -I "$here/cpu/far.py" "$address" "$port" "$to/far.txt" &
  far=$!
  # The crash comes only when the machine is protected; the count says when it never was.
  # shellcheck disable=SC2016 # the server's shell counts
  on 'for _ in $(seq 120); do grep -q "^round: \(kept\|FAILED\)" /root/cpu/start.txt && exit; sleep 0.5; done' || true # ignored: the count says when it never was protected
  # A Linux in a virtual computer that is in another one itself can take half a minute.
  for _ in $(seq 240); do [ ! -s "$to/far.txt" ] || break; sleep 0.5; done
  on "$moved" > "$to/moved.txt" 2>&1 || true
  sleep $((4 + RANDOM % 4)).$((RANDOM % 1000))
  # What is on the server's own disk may be lost with the crash.
  on 'cat /root/cpu/start.txt' > "$to/start.txt"
  kept=$(sed -n 's/^round: kept //p' "$to/start.txt")
  notifiers=$(on cat /sys/module/kernel/parameters/crash_kexec_post_notifiers)
  on python3 -I - < "$here/cpu/vectors.py" > "$to/vectors.txt"
  on cat /sys/class/net/cpu0/address > "$to/tap.txt"
  # What the first Linux complains about by itself, before anything has crashed.
  on dmesg --level=emerg,alert,crit,err,warn | cleaned > "$to/first.txt"
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  from=$(server console "$n" --size)
  # Only on this branch: what goes over the wire, seen from this computer.
  sudo -n tcpdump -Z root -l -i any -n -tt -s 96 host "$address" > "$to/wire.txt" 2>&1 &
  wire=$!
  sleep 1
  if [ "$kind" != "${kind%-at-*}" ]; then
    stand "${kind##*-at-}" "$crash" "$to/stand.txt"
  elif [ "$kind" != "${kind%-nmi}" ]; then
    server crash "$n" --by nmi > /dev/null
  else
    # The login never ends in order: its server is gone.
    timeout 5 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" "taskset -c $crash sh -c 'echo c > /proc/sysrq-trigger'" \
      > /dev/null 2>&1 < /dev/null || true # ignored: it is the crash, and the next line looks whether another Linux came
  fi
  back "$boot"
  kill "$far" 2> /dev/null || true # ignored: it may have ended by itself
  sudo -n kill "$wire" 2> /dev/null || true
  server console "$n" --from "$from" | tr -d '\r' | cleaned > "$to/console.txt"
  server faults "$n" --from "$from" > "$to/faults.txt" || faults=$?
  on "grep -F '$boot' /keep/raise/wakes.jsonl" > "$to/wake.jsonl" || true # ignored: an empty file is counted as no answer
  on 'gzip -c /keep/cpu-room; rm -f /keep/cpu-room' > "$to/room.gz" || true
  printf '{"kind":"%s","processors":%s,"most":%s,"crash":%s,"boot":"%s","notifiers":"%s","kept":"%s","faults":%s,"utc":"%s"}\n' \
    "$kind" "${processors%of*}" "${processors#*of}" "$crash" "$boot" "$notifiers" "$kept" "$faults" "$(date -u +%FT%TZ)" > "$to/round.json"
  python3 -I "$here/cpu/count.py" "$to" || true # ignored: a round that is wrong is written down, and the next one is made all the same
}

finish() { # what ran, and the hashes of everything that is kept
  { on 'uname -r; sed -n "s/^model name.*: //p" /proc/cpuinfo | head -1; grep -H . /sys/module/kvm_*/parameters/*'
    echo "tree $tree, a kept region of $region GiB"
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
  if [ -n "${UNMADE:-}" ]; then
    unmade "$out/unmade" || say "the control without a module ended with $?"
    from=$(on cat /proc/sys/kernel/random/boot_id)
    on 'systemctl reboot' || true # ignored: the connection ends with the server, and the next line looks whether it came back
    back "$from"
  fi
  for number in $(seq "$rounds"); do
    for kind in "${kinds[@]}"; do
      # Only on this branch: <kind>:<most rounds of it>
      [[ $kind != *:* ]] || { [ "$number" -le "${kind#*:}" ] || continue; kind=${kind%:*}; }
      say "$kind $number"
      round "$kind" "$number"
    done
  done
  [ -z "${UNMADE:-}" ] || unmade "$out/unmade2" || say "the second one ended with $?"
  finish
  check "$out"
}

check() {
  (cd "$1" && sha256sum --check --quiet SHA256SUMS) || { echo "INCOMPLETE $1: a file was changed"; exit 2; }
  python3 -I "$here/cpu/count.py" "$1"/*-*/
}

case ${1:-} in
  build) mkdir "$2"; build "$2" ;;
  run) shift; run "$@" ;;
  check) [ $# = 2 ] || usage; check "$2" ;;
  *) usage ;;
esac
