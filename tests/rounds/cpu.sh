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
# instruction of KVM when the server crashes: cpu/places has them all, and cpu/places-6.17 for that kernel. With
# -at-interrupt the processor of the server that panics is itself at work on the machine's, and the panic comes out of its
# own timer's interrupt. With -late, a processor of
# the server that runs one of the machine's gets no time until the machine is being written down, and the machine must not go
# on. With -odd the machine has no Linux: it holds a value that no system uses in every register that it may write, and names
# those that come back changed (cpu/odd/odd.c); with -odd-calls it calls its monitor all the while. These two go before the
# endings -nmi and -at-<name>. The KVM of 6.17 gives nothing back of the last branches of a processor. The machine of -odd
# leaves them alone there, and with -odd-unlisted it does not: then it must not go on. cpu/count.py says what has to go on, and measures each processor by itself. Six controls have to go wrong, each for its
# own reason: CONTROL-timer, CONTROL-registers, CONTROL-clock, CONTROL-notes-at-gone-timer, CONTROL-panicked-at-interrupt and CONTROL-odd.
# In them the second Linux changes one thing of what it has read (Plant in cpu/src/main.rs). cpu/cpu_count_test.py tests the
# judge alone. cpu/installed.sh plays the machine of odd/ on a server on which a release is installed.
#
# Exit code: 0 all as it has to be, 1 it is not, 2 a round is not complete or not valid.
# HOST_MODULE names a kernel module that is built already, and PROGRAMS a folder with virtax-vmm and virtax-worker;
# without them zig, cargo and go have to be on the PATH. REGION is the size of the kept region in GiB (1). With LOOSE the
# processors of the test server are not held apart (see apart), and a machine misses some traps of its breakpoint. With SEED the
# rounds have this seed and the next ones, which can be written down before; without it each one is drawn. LINUX is a folder
# with the packages of another kernel of Ubuntu 24.04 (image, modules and headers), which the test server then runs. With STOP
# no further round is made after one that is not as it has to be. With DRY nothing crashes and no round is judged: the run ends
# where the first crash would come, with 0 if the machine is protected there. With LOOKS=<times> as well, QEMU is given orders
# at that place while a machine of odd/ runs: so many times to say the server's registers, and so many interrupts like that of -nmi, which the
# server's Linux then survives. cpu/looked.py says which registers of the machine changed by that alone. MEM is the memory of
# the test server in MiB without the kept region (7168).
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
  local to=$1 image=$1/image name
  mkdir -p "$image/cpu" "$image/bin" "$to/install"
  cp -R "$repo/virtax/worker/kernel" "$to/kernel"
  if [ -n "${HOST_MODULE:-}" ]; then
    cp "$HOST_MODULE" "$to/virtax_host.ko"
  else
    # shellcheck disable=SC2046 # the file is a list of words
    (cd "$to/kernel" && zig $(grep -v '^#' zig-as-c) -femit-bin=host.c zig/host.zig) > "$to/zig.txt" 2>&1 ||
      { tail -5 "$to/zig.txt" >&2; exit 2; }
  fi
  for name in $(planted); do cp -R "$here/cpu/$name" "$to/$name"; done
  if [ -n "${PROGRAMS:-}" ]; then
    cp "$PROGRAMS/virtax-vmm" "$PROGRAMS/virtax-worker" "$to/"
  else
    (cd "$repo/virtax" && made "$to" -p virtax-vmm -p virtax-worker)
  fi
  (cd "$repo/raise" && made "$to" --bins)
  (cd "$here/cpu" && made "$to")
  "${CC:-cc}" -O2 -Wall -Wextra -Werror -static -pthread -o "$to/guest" "$here/cpu/guest.c"
  bash "$here/cpu/odd/build.sh" "$to/odd"
  # The installer takes some files from beside its own folder.
  (cd "$repo" && cp -R --parents raise/install raise/image raise/net/image.sh raise/net/raise-net.service \
    virtax/worker/storage/systemd/keep.conf "$to/install/")
  cp "$here/still/server.sh" "$here/cpu/kernel.sh" "$to/"
  # What the steps of server.sh that are taken here ask for.
  mkdir "$to/plant"
  cp "$here/still/grown.py" "$here/still/door.py" "$to/plant/"

  # The second Linux: what goes on with the machine, with its libraries. What it needs of the kernel comes with kernel.sh.
  cp "$to/cpu-round" "$image/next"
  # raise takes no image without it. This program finds the disk by itself.
  mkdir "$image/raise"
  echo '{"mounts": [{"at": "/"}], "cards": [], "drivers": []}' > "$image/raise/next.json"
  cp "$to/virtax-vmm" "$to/virtax-worker" "$image/cpu/"
  cp "$(command -v ip)" "$image/bin/ip"
  with_libraries "$image" "$image/next" "$image/cpu/virtax-vmm" "$image/cpu/virtax-worker" "$image/bin/ip"
  # shellcheck disable=SC2046 # names, or none
  [ -n "${LINUX:-}" ] || bash "$to/kernel.sh" "$to" $(planted)
}

another() { # the test server gets the kernel of LINUX and runs it from now on, and what is made for a kernel is made there
  local boot release words
  # ignored: without the word grep finds nothing, and then there is none after the new kernel either
  words=$(on "grep -ow nousershstk /proc/cmdline || true")
  tar -C "$LINUX" -c . -C "$here" another.sh | on 'mkdir /root/linux && tar -x --no-same-owner -C /root/linux'
  release=$(on 'bash /root/linux/another.sh /root/linux')
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  on 'systemctl reboot' || true # ignored: the connection ends with the server, and the next line looks whether it came back
  back "$boot"
  [ "$(on uname -r)" = "$release" ] || { echo "the server runs $(on uname -r), and not $release" >&2; exit 2; }
  # ignored: an empty answer is compared like any other
  [ "$(on "grep -ow nousershstk /proc/cmdline || true")" = "$words" ] || { echo "with $release the server has lost the word $words on its kernel line" >&2; exit 2; }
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

places_of() { # sets steps to the file whose places are those of the KVM of this server, told by what the linker called it
  local file module ids id same
  for file in "$here"/cpu/places*; do
    same=0
    while read -r _ module ids; do
      id=$(on "tail -c 20 /sys/module/$module/notes/.note.gnu.build-id | od -An -tx1 | tr -d ' \n'" < /dev/null)
      [ "${#id}" = 40 ] && [[ " $ids " == *" $id "* ]] || continue 2
      same=$((same + 1))
    done < <(grep '^module ' "$file")
    [ "$same" = 2 ] || continue
    steps=$file
    return
  done
  echo "none of $(cd "$here" && echo cpu/places*) has the places of this server's KVM" >&2
  exit 2
}

planted() { # the modules of this test that its kinds need
  ! stands || echo stand
  case "${kinds[*]} " in *'-late '*) echo late ;; esac
}

setup() { # a new server with our areas in force and virtax's own services switched off
  local boot
  # virtax writes nothing more to a disk with less than 20 GiB free. The file has holes and stays small.
  truncate -s 40G "$work/pool.img"
  server down "$n"
  server up "$n" --fresh --virtax release --mem $((${MEM:-7168} + region * 1024)) --cpus 4 \
    --qemu "-drive file=$work/pool.img,if=none,id=pool,format=raw -device nvme,serial=1,drive=pool"
  [ -n "${LOOSE:-}" ] || apart
  # shellcheck disable=SC2046 # names, or none
  if [ -n "${LINUX:-}" ]; then
    another
    tar -C "$work" -c install server.sh plant kernel.sh kernel image virtax-vmm virtax-worker cpu-round raise-first raise raise-state \
      guest odd $(planted) | on 'mkdir -p /root/cpu && tar -x -C /root/cpu'
    on "bash /root/cpu/kernel.sh /root/cpu $(planted | xargs)"
    # What they are is written down at the end, from here.
    on "tar -C /root/cpu -c virtax_host.ko second.img $(planted | sed 's/$/.ko/' | xargs)" | tar -x -C "$work"
  else
    tar -C "$work" -c install server.sh plant virtax_host.ko virtax-vmm virtax-worker cpu-round raise raise-state guest odd second.img \
      $(planted | sed 's/$/.ko/') | on 'mkdir -p /root/cpu && tar -x -C /root/cpu'
  fi
  on 'cp /usr/share/virtax/guest/bzImage /root/cpu/guest-kernel'
  on "bash /root/cpu/install/raise/install/install.sh --region $region --keep 1" > "$out/install.txt"
  # What this test starts has to be the only thing that uses the module and the kept memory.
  on 'bash /root/cpu/server.sh alone'
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  on 'systemctl reboot' || true # ignored: the connection ends with the server, and the next line looks whether it came back
  back "$boot"
  on 'findmnt -n /keep' > /dev/null || { echo '/keep is not mounted after the installation' >&2; exit 2; }
  ! stands || places_of
  address=$(server show "$n" | sed -n 's/^address=\(.*\)\.[0-9]*$/\1.200/p')
}

stand() { # stand <name> <processor> <file> <time> <ms>: this processor of the server panics when one of the machine's comes to the place
  # for this time, counted when so many ms have gone by
  local function offset vector=0
  read -r _ function offset _ < <(grep "^$1 " "$steps")
  [ "$function" != - ] || function=
  [[ $offset != */* ]] || { vector=${offset#*/}; offset=${offset%/*}; }
  # The login may end in order or with the server.
  timeout 5 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" "insmod /root/cpu/stand.ko place=$1 function=$function \
    offset=$offset vector=$vector after=$4 later=$5 on=$2" > "$3" 2>&1 < /dev/null || true # ignored: the caller looks whether another Linux came
}

late() { # late <file>: processor 0 of the server panics while its processor 3 gets no time, for longer than Linux waits for it
  local pid
  pid=$(server show "$n" | sed -n 's/^pid=//p')
  { on 'insmod /root/cpu/late.ko on=0 late=3' && python3 -I "$here/cpu/hold.py" "$pid" 3 3000; } > "$1" 2>&1 ||
    true # ignored: the caller looks whether another Linux came, and count.py whether that processor was late
}

listed() { # does the KVM of this server list the last branches as part of a machine (raise/state/src/msrs.rs, BRANCHES)?
  local said
  said=$(on '/root/cpu/raise-state places' | sed -n 's/^msrs \(.*\)/ \1 /p')
  [ -n "$said" ] || { echo 'the reader does not say what KVM lists' >&2; exit 2; }
  [[ $said == *' 1d9 '* ]]
}

put_on() { # put_on <processor>: what the server's shell has to do to keep the machine's processor 0 there
  # shellcheck disable=SC2016 # the server's shell reads this
  echo 'for task in /proc/[0-9]*/task/*; do
    [ "$(cat "$task/comm" 2> /dev/null)" != virtax-cpu-0 ] || taskset -pc '"$1"' "${task##*/}" > /dev/null; done'
}

round() { # round <kind> <number>
  local kind=$1 to=$out/$1-$2 crash=$(($2 % 4)) processors=${1%%-*} busy=0 plant=- clock='' moved=true
  local boot from far='' faults=0 notifiers kept seed=$((SRANDOM % 32768)) times ms
  if [ -n "${SEED:-}" ]; then seed=$SEED SEED=$((SEED + 1)); fi
  RANDOM=$seed
  mkdir "$to"
  places before > "$to/apart.txt"
  case $kind in
    CONTROL-odd) plant=odd processors=1 ;;
    CONTROL-*-at-interrupt) plant=${kind#*-} plant=${plant%-at-*} processors=1 busy=1 ;;
    CONTROL-*) plant=${kind#*-} plant=${plant%-at-*} processors=2 busy=1 ;;
    *-busy | *-busy-*) busy=1 ;;
  esac
  [ "$kind" = "${kind%-kvmclock}" ] || clock=clocksource=kvm-clock
  case $kind in
    # It has no connection either.
    *-odd-calls*) clock="odd=$seed odd-calls" far=none ;;
    *-odd | *-odd-*) clock="odd=$seed" far=none ;;
  esac
  # shellcheck disable=SC2016 # the server's shell reads this
  [ "$kind" = "${kind%-moved}" ] || moved='for irq in /sys/class/net/*/device/../msi_irqs/*; do
    echo '$(((crash + 1) % 4))' > "/proc/irq/${irq##*/}/smp_affinity_list"; done'
  # shellcheck disable=SC2016 # the server's shell reads this
  case $kind in
    *-nmi) crash=0 ;;&
    *-nmi | *-at-interrupt) moved=$(put_on "$crash") ;;
    # This machine never sleeps, so Linux leaves it where it is. On the processor that waits for it, it would never be seen.
    *-odd-at-* | *-odd-calls-at-*) moved=$(put_on $(((crash + 1) % 4))) ;;
    # The machine's processor 1 is where late.ko looks. The server's processor 1 has none: its name is asked for before.
    *-late) crash=0; moved='for task in /proc/[0-9]*/task/*; do
      case $(cat "$task/comm" 2> /dev/null) in
        virtax-cpu-0) taskset -pc 2 "${task##*/}" ;;
        virtax-cpu-1) taskset -pc 3 "${task##*/}" ;;
      esac; done > /dev/null' ;;
  esac
  # A machine and a disk of its own for each round.
  on "rm -rf /keep/machines /keep/disks /keep/cpu.json /root/cpu/start.txt && blkdiscard -f -z /dev/nvme0n1 2> /dev/null && mkfs.ext4 -q /dev/nvme0n1"
  on 'bash /root/cpu/server.sh module && /root/cpu/raise-state arm' > "$to/arm.txt"
  on '/root/cpu/raise arm --image /root/cpu/second.img' >> "$to/arm.txt"
  case $kind in
    *-odd-unlisted) ! listed || { echo "$kind: the KVM of this server lists everything that the machine holds" >&2; exit 2; } ;;
    *-odd | *-odd-*) listed || clock+=' odd-listed' ;;
  esac
  on "systemd-run --quiet --unit cpu-round --property StandardOutput=append:/root/cpu/start.txt \
    --property StandardError=append:/root/cpu/start.txt --setenv VIRTAX_LOG=warn \
    /root/cpu/cpu-round start $address $port /dev/nvme0n1 $processors 256 $busy ${AFTER:-12} $plant $clock"
  if [ -z "$far" ]; then
    python3 -I "$here/cpu/far.py" "$address" "$port" "$to/far.txt" &
    far=$!
  fi
  # The crash comes only when the machine is protected; the count says when it never was.
  # shellcheck disable=SC2016 # the server's shell counts
  on 'for _ in $(seq 120); do grep -q "^round: \(kept\|FAILED\)" /root/cpu/start.txt && exit; sleep 0.5; done' || true # ignored: the count says when it never was protected
  on "$moved"
  sleep $((4 + RANDOM % 4)).$((RANDOM % 1000))
  # What is on the server's own disk may be lost with the crash.
  on 'cat /root/cpu/start.txt' > "$to/start.txt"
  kept=$(sed -n 's/^round: kept //p' "$to/start.txt")
  if [ -n "${DRY:-}" ]; then
    [ "$far" = none ] || kill "$far" 2> /dev/null || true # ignored: it may have ended by itself
    if [ -z "$kept" ] || ! grep -q 'machines can be kept' "$to/arm.txt"; then
      say "the machine is not protected: $(tail -n 1 "$to/start.txt")"
      dry=2
    elif [ -n "${LOOKS:-}" ]; then
      looked "$to" "$LOOKS" || dry=$?
    fi
    stopped=1
    return
  fi
  notifiers=$(on cat /sys/module/kernel/parameters/crash_kexec_post_notifiers)
  on python3 -I - < "$here/cpu/vectors.py" > "$to/vectors.txt"
  on cat /sys/class/net/cpu0/address > "$to/tap.txt"
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  from=$(server console "$n" --size)
  if [ "$kind" != "${kind%-at-*}" ]; then
    # The odd machine calls KVM again and again between two of its turns, and is seldom interrupted while it holds its registers.
    # So a moment is drawn for it, and not a number of times.
    times=$((1 + RANDOM % 200)) ms=0
    case $kind in
      *-at-interrupt) ;;
      *-odd-at-* | *-odd-calls-at-*) ms=$times times=1 ;;
    esac
    stand "${kind##*-at-}" "$crash" "$to/stand.txt" "$times" "$ms"
    ! grep -q 'could not insert' "$to/stand.txt" || { echo "nothing can stand at ${kind##*-at-}: $(tail -n 1 "$to/stand.txt")" >&2; exit 2; }
  elif [ "$kind" != "${kind%-nmi}" ]; then
    server crash "$n" --by nmi > /dev/null
  elif [ "$kind" != "${kind%-late}" ]; then
    late "$to/late.txt"
  else
    # The login never ends in order: its server is gone.
    timeout 5 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" "taskset -c $crash sh -c 'echo c > /proc/sysrq-trigger'" \
      > /dev/null 2>&1 < /dev/null || true # ignored: it is the crash, and the next line looks whether another Linux came
  fi
  back "$boot"
  [ "$far" = none ] || kill "$far" 2> /dev/null || true # ignored: it may have ended by itself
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
  # A round that is wrong is written down, and the next one is made all the same, but not with STOP.
  python3 -I "$here/cpu/count.py" "$to" || [ $? != 1 ] || [ -z "${STOP:-}" ] || { say 'stopped at a wrong round'; stopped=1; }
}

order() { # order <word>: QEMU reads the registers of all of the server's processors for either order, and writes them back
  python3 -I - "$(server show "$n" | sed -n 's/^folder=//p')/qmp" "$1" << 'PY'
import json, socket, sys
orders = {"registers": {"execute": "human-monitor-command", "arguments": {"command-line": "info registers -a"}},
          "interrupt": {"execute": "inject-nmi"}}
s = socket.socket(socket.AF_UNIX)
s.settimeout(10)
s.connect(sys.argv[1])
f = s.makefile("rw")
f.readline()
for ask in {"execute": "qmp_capabilities"}, orders[sys.argv[2]]:
    f.write(json.dumps(ask) + "\n")
    f.flush()
    while "return" not in (said := json.loads(f.readline() or '{"error": "the connection ended"}')):
        if "error" in said:
            sys.exit(f"qemu: {said['error']}")
PY
}

looked() { # looked <folder> <times>: no crash
  local to=$1 word i from
  # The server's Linux says a word about such an interrupt then, and goes on.
  on 'sysctl -qw kernel.panic_on_unrecovered_nmi=0 kernel.unknown_nmi_panic=0'
  from=$(server console "$n" --size)
  on 'cat /root/cpu/start.txt' > "$to/before.txt"
  for word in registers interrupt; do
    for i in $(seq "$2"); do
      order "$word"
      sleep 2
      on 'cat /root/cpu/start.txt' > "$to/$word-$i.txt"
    done
  done
  server console "$n" --from "$from" | tr -d '\r' > "$to/console.txt"
  { "${QEMU:-qemu-system-x86_64}" --version | head -n 1; on 'uname -r'; echo "tree $tree"; } > "$to/where.txt"
  python3 -I "$here/cpu/looked.py" "$to" | tee "$to/looked.txt"
}

finish() { # what ran, and the hashes of everything that is kept
  { on 'uname -r; sed -n "s/^model name.*: //p" /proc/cpuinfo | head -1; grep -H . /sys/module/kvm_amd/parameters/avic'
    echo "tree $tree, a kept region of $region GiB, the server's processors ${LOOSE:+not }held apart"
    # shellcheck disable=SC2046 # names, or none
    (cd "$work" && sha256sum virtax_host.ko virtax-vmm virtax-worker cpu-round raise-first raise raise-state guest odd \
      $(planted | sed 's/$/.ko/')); } > "$out/where.txt"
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
      [ -z "${stopped:-}" ] || break 2
    done
  done
  if [ -n "${DRY:-}" ]; then
    server down "$n"
    say 'here the first crash would come'
    exit "${dry:-0}"
  fi
  finish
  check "$out"
}

check() {
  (cd "$1" && sha256sum --check --quiet SHA256SUMS) || { echo "INCOMPLETE $1: a file was changed"; exit 2; }
  python3 -I "$here/cpu/count.py" "$1"/*-*/
}

case ${1:-} in
  run) shift; run "$@" ;;
  check) [ $# = 2 ] || usage; check "$2" ;;
  *) usage ;;
esac
