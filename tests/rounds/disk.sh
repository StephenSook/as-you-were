#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Crashes the Linux under a real storage server again and again, and counts what a machine of it
# was told is written and is not there in the next life.
#
#   disk.sh [--broken NAME] SCENARIO...
#   disk.sh latency                     how long one write of a machine takes, on this server and
#                                       with no crash: with a folder that is kept, and without
#   disk.sh handover                    how long a machine that writes all the time has no disk when
#                                       the storage server of the unit takes over, RUNS times (20);
#                                       with --broken NAME before it, how long it is then
#
# With forget- before its name a scenario runs on two drives of drive.py, one for the server's own files
# and one for the pool. A flush takes DATA_FLUSH seconds on the first, and POOL_FLUSH on the second, as with
# a pool that is far away: so a cut finds writes that are not flushed yet. At a power cut the drives lose
# all that was not flushed. With some-SEED- they keep a part of that, in any order, by the chance of SEED,
# and with keep- all of it. Without these, one drive has both, it is a file, and it keeps all that the
# server gave it. probe asks from in the server what a drive keeps.
#
# With --broken the code is built with disk-broken/NAME.patch, and the run passes only if something
# goes wrong: a scenario that finds nothing there finds nothing at all. storm-used-index is a
# control too: in it the list of open requests is thrown away at the crash. So is each cut-...-plain.
# disk_judge.py says what a round has shown, from what each of its lives said. With RESULTS=FOLDER,
# a new one, that is put there with its sums, and disk_judge.py FOLDER says it again.
# Every crash is in a virtual server of this script. Needs KVM, QEMU, a static BusyBox and a kernel
# with virtio-blk and ext4 built in. What a crash must not lose is on a disk in the server's own
# memory (memmap=SIZE!AT) with DAX, which QEMU keeps in a file from one life to the next.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
virtax=$(cd "$here/../../virtax" && pwd)
broken=''
if [[ ${1:-} == --broken ]]; then broken=${2:?a name}; shift 2; fi
(( $# )) || { sed -n '3,20p' "$0"; exit 2; }
if [[ -n ${RESULTS:-} ]]; then mkdir "$RESULTS"; fi

# A scenario without the name of the drive it runs on.
bare() { if [[ $1 =~ ^(forget|keep|some-[0-9]+)-(.+)$ ]]; then echo "${BASH_REMATCH[2]}"; else echo "$1"; fi; }
# Each line is one life. Without "worker" no worker runs in it: the disk is served from what was kept.
lives() {
  set -- "$(bare "$1")"
  case $1 in
    # Blocks written and flushed one by one.
    written) echo "server,worker,attach,write:0:20000:1,panic
server,worker,attach,check:0:20000:1" ;;
    # The store as a server left it that was killed and had written nothing through; then a little
    # more is written behind it, too little for a checkpoint, which would sync what is before it.
    unsynced) echo "server,worker,attach,write:0:4000:1,unsynced,server,worker,attach,write:4000:4020:1,panic
server,worker,attach,check:0:4020:1" ;;
    # The disk grows and is written behind its old end; the later lives have no worker.
    grown) echo "server,worker,attach,write:0:2000:1,grow:2,write:262144:264144:1,panic
server,attach,size:2,check:0:2000:1,check:262144:264144:1,write:0:1000:2,write:264144:284144:1,panic
server,attach,size:2,check:0:1000:2,check:1000:2000:1,check:262144:284144:1" ;;
    # Two layers freeze, the older whole in the pool and the younger not yet; blocks of both are
    # written again in the live one.
    frozen) echo "server,worker,attach,write:0:3000:1,freeze,write:2000:4000:2,freeze-only,write:3500:4500:3,panic
server,attach,check:0:2000:1,check:2000:3500:2,check:3500:4500:3,write:0:500:4,write:5000:25000:4,panic
server,attach,check:0:500:4,check:500:2000:1,check:2000:3500:2,check:3500:4500:3,check:5000:25000:4" ;;
    # The worker comes back to a disk opened without it, and the next life is without it again.
    back) echo "server,worker,attach,write:0:2000:1,panic
server,attach,check:0:2000:1,worker,write:2000:22000:1,panic
server,attach,check:0:22000:1" ;;
    # While this server was down its disk went to another server. The worker says so when it is
    # back; the next life must not serve the disk.
    elsewhere) echo "server,worker,attach,write:0:2000:1,panic
server,attach,check:0:2000:1,elsewhere,worker,cut-off,panic
server,attach" ;;
    # The pool's file is gone, as where its drive is not mounted; it lost its end; another is there.
    no-pool | short-pool | other-pool) echo "server,worker,attach,write:0:20000:1,panic
$1,server,attach,check:0:20000:1" ;;
    # The end of the log is gone from this server's drive, or all of it, and the pool has it not.
    short-log | no-log) echo "server,worker,attach,write:0:2000:1,panic
$1,server,attach,check:0:2000:1" ;;
    # cut-SECONDS-MICROSECONDS: the server's power is cut so long after the first of numbered writes,
    # one after each such pause and each flushed. With -plain, a control, the storage server keeps
    # nothing, as virtax runs it. With -own-end the next life is told to open the disk with the log that
    # the server's drive has, also where the pool has more of it and it would be refused.
    cut-*-*) local how=${1#cut-} plain='' end=''
      if [[ $how == *-plain ]]; then plain=plain, how=${how%-plain}; fi
      if [[ $how == *-own-end ]]; then end=own-end, how=${how%-own-end}; fi
      echo "${plain}server,worker,attach,pace:${how#*-}
${plain}${end}power,server,worker,attach,check:0:CONFIRMED:1" ;;
    # The bare drive: 1 MiB is written and flushed, 1 MiB is written twice and not flushed, and the power is cut.
    probe) echo "probe:write
probe:read" ;;
    # The kept disk is refused at the next start, and that life has ordinary memory in its place, as
    # its system says. Then a plain start with the kept disk again, as an older life left it.
    refused-kept) echo "server,worker,attach,write:0:2000:1,panic
unprotected,plain-start,server,worker,attach,check:0:2000:1,write:1000:21000:2,panic
plain-start,server,worker,attach,check:0:1000:1,check:1000:21000:2" ;;
    # Many requests at once on two rings; the crash comes in the middle of them, twice.
    storm) echo "server,worker,attach,storm:$((2000 + RANDOM % 2000))
server,attach-again,settle,storm:$((1000 + RANDOM % 2000))
server,attach-again,settle" ;;
    # The control of storm: the list of open requests is thrown away and only the used index is left.
    storm-used-index) echo "server,worker,attach,storm:$((2000 + RANDOM % 2000))
server,forget-open,attach-again,settle" ;;
    *) echo "no scenario $1" >&2; exit 2 ;;
  esac
}
[[ $1 == latency || $1 == handover ]] || for scenario; do lives "$scenario" > /dev/null; done

out=$(mktemp -d "${CARGO_TARGET_DIR:-/tmp}/disk.XXXXXXXX")
echo "results in $out"
if [[ -n $broken ]]; then
  mkdir "$out/broken"
  tar -C "$virtax" --exclude=./target -cf - . | tar -C "$out/broken" -xf -
  # One that no longer fits breaks nothing, or another thing than it says.
  if ! patch -s --fuzz=0 -d "$out/broken" -p2 < "$here/disk-broken/$broken.patch"; then
    echo "FAIL: $broken.patch does not fit the source, so this control shows nothing" >&2
    exit 1
  fi
  virtax=$out/broken
  # Cargo takes both trees for the same one and looks at the times of the files alone: never may
  # it take what it built of one for the other.
  export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$virtax/target}/broken
  find "$virtax/worker/storage" -type f -exec touch {} +
fi
# What a write takes is asked of the code as it is delivered; a round wants its checks too.
fast=''
if [[ $1 == latency || $1 == handover ]]; then fast=--release; fi
(cd "$virtax" && cargo test --locked ${fast:+"$fast"} -p virtax-storage --test server --no-run --message-format=json-render-diagnostics) > "$out/build"
exe=$(python3 -I - "$out/build" <<'PY'
import json, sys
with open(sys.argv[1]) as f:
    binary, = [x["executable"] for x in map(json.loads, f)
               if x.get("executable") and x["target"]["name"] == "server"]
print(binary)
PY
)

seal() {
  (cd "$RESULTS" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum) > "$out/sums"
  cp "$out/sums" "$RESULTS/SHA256SUMS"
}

built() {
  local commit
  commit=$(git -C "$here" rev-parse HEAD)
  if [[ -n $(git -C "$here" status --porcelain -- "$here/../../virtax/worker/storage" "$here") ]]; then commit="$commit with changes"; fi
  echo "$commit"
}
# Where and when a time was measured.
place() {
  echo "kernel $(uname -r)"
  echo "processor $(sed -n 's/^model name.*: //p' /proc/cpuinfo | sed -n 1p)"
  echo "file system $(findmnt -no FSTYPE -T "$out")"
  echo "drive $(lsblk -sno MODEL "$(findmnt -no SOURCE -T "$out")" | awk 'NF && !seen { print; seen = 1 }')"
  echo "load before and after $(sed 's/.*load average: //' "$out/load" | paste -sd'|' | sed 's/|/ | /')"
}

if [[ $1 == handover ]]; then
  uptime > "$out/load"
  for (( run = 1; run <= ${RUNS:-20}; run++ )); do
    TMPDIR="$out" "$exe" --nocapture --exact \
      handover::a_storage_server_takes_over_from_the_one_of_the_comeback_with_writes_open > "$out/handover-$run" 2>&1
    grep -o 'AWAY_NS [0-9]* OPEN [0-9]*' "$out/handover-$run" | tee -a "$out/away"
  done
  uptime >> "$out/load"
  python3 -I - "$out/away" "$(built)" "$broken" > "$out/facts" <<'PY'
import json, sys
from pathlib import Path
broken = sys.argv[3]
times = sorted(int(line.split()[1]) for line in Path(sys.argv[1]).read_text().splitlines())
fact = {'id': 'disk-away-at-takeover' + (broken and '-broken-' + broken),
        'value': round(times[(len(times) - 1) // 2] / 1e6, 1), 'unit': 'milliseconds',
        'n': len(times), 'worst': round(times[-1] / 1e6, 1), 'commit': sys.argv[2],
        'run': f'bash tests/rounds/disk.sh {broken and "--broken " + broken + " "}handover'}
print('FACT', json.dumps(fact))
PY
  {
    echo 'A storage server that was started after a crash serves a disk whose machine writes all the time.'
    echo 'The one of the unit takes over. AWAY_NS: from the moment the machine loses its disk to the moment'
    echo 'it has it again, in nanoseconds; it tries every 5 ms. OPEN: its requests that wait then. Each is'
    echo 'answered once, and what was confirmed is read back. Both servers are processes here: there is no'
    echo 'systemd and no crash, and the machine is a program of the test.'
    echo "broken by ${broken:-nothing}"
    place
    cat "$out/away" "$out/facts"
  } > "$out/handover.txt"
  tail -n +7 "$out/handover.txt"
  if [[ -n ${RESULTS:-} ]]; then cp "$out/handover.txt" "$RESULTS/"; seal; fi
  exit 0
fi
if [[ $1 == latency ]]; then
  # In turn, so that what else this server does falls on both. A run is long enough for two
  # changes of the log's file, which is where a write can wait.
  runs=3
  mkdir "$out/times"
  memory=$(mktemp -d /dev/shm/disk.XXXXXXXX)
  trap 'rm -r -- "$memory"' EXIT
  uptime > "$out/load"
  for (( run = 1; run <= runs; run++ )); do
    for how in plain kept; do
      folder=''
      if [[ $how == kept ]]; then folder=$memory/$run; mkdir -m 700 "$folder"; fi
      env ${folder:+"VIRTAX_KEEP_STORAGE=$folder" VIRTAX_TEST_KEEP_ON_A_DRIVE=1} TMPDIR="$out" ROUND_TIMES="$out/times/$how-$run" \
        ROUND_LIFE="server,worker,attach,latency:${BLOCKS:-20000}" \
        "$exe" --ignored --exact durability::disk_round --nocapture > "$out/$how-$run" 2>&1
      echo "$how $run: $(grep -o 'WRITE_NS .*' "$out/$how-$run")"
    done
  done
  uptime >> "$out/load"
  python3 -I - "$out/times" "$runs" "$(built)" > "$out/facts" <<'PY'
import json, sys
from pathlib import Path
folder, runs, commit = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
for how in ('plain', 'kept'):
    times = sorted(int(line) for run in range(1, runs + 1) for line in (folder / f'{how}-{run}').read_text().split())
    at = {'median': (len(times) - 1) // 2, 'p99': (99 * len(times) + 99) // 100 - 1}
    for name, index in at.items():
        fact = {'id': f'disk-write-{how}-{name}', 'value': round(times[index] / 1000, 1), 'unit': 'microseconds',
                'n': len(times), 'worst': round(times[-1] / 1000, 1), 'commit': commit,
                'run': 'bash tests/rounds/disk.sh latency'}
        print('FACT', json.dumps(fact))
PY
  {
    echo 'One machine writes blocks of 4 KiB one after another, each when the one before is answered,'
    echo 'so with one request open. plain: the storage server without a folder that is kept, as virtax'
    echo 'runs it. kept: with one, so that each write is on the drive before its answer. That folder is'
    echo 'in the memory of this Linux here (tmpfs), and not in memory that outlives it.'
    echo "$runs runs of each, in turn. The times of each write, in nanoseconds, are in times/."
    place
    cat "$out/facts"
  } > "$out/latency.txt"
  cat "$out/latency.txt"
  if [[ -n ${RESULTS:-} ]]; then cp -R "$out/times" "$out/latency.txt" "$RESULTS/"; seal; fi
  exit 0
fi

kernel=${KERNEL:-/boot/vmlinuz-$(uname -r)}
version=${kernel##*/vmlinuz-}
root=$out/initramfs
mkdir -p "$root"/{dev,proc,sys,tmp,data,keep,bin,modules}
cp "$(command -v busybox)" "$root/bin/busybox"
ln -s busybox "$root/bin/sh"
strip -o "$root/round" "$exe"
ldd "$exe" > "$out/links"
awk '/=> \// {print $3} /^[[:space:]]*\// {print $1}' "$out/links" > "$out/libs"
while read -r lib; do cp -L --parents "$lib" "$root"; done < "$out/libs"
modprobe -S "$version" --show-depends nd_pmem > "$out/modules"
while read -r what module _; do
  [[ $what == insmod ]] || continue
  name=$(basename "$module" .zst)
  if [[ $module == *.zst ]]; then zstd -qdf "$module" -o "$root/modules/$name"; else cp "$module" "$root/modules/"; fi
  echo "$name" >> "$root/modules/order"
done < "$out/modules"
cat > "$root/init" <<'INIT'
#!/bin/sh
set -eu
/bin/busybox --install -s /bin
export PATH=/bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
grep -qw disk_round_guest /proc/cmdline
test "$$" = 1
# Each dd goes past the memory of this Linux. fsync has the drive flush, and nothing else here does.
sectors() { dd if=/dev/vda bs=1M skip="$1" count=1 iflag=direct 2> /dev/null | tr -cd "$2" | wc -c | awk '{print $1 / 512}'; }
case $ROUND_LIFE in
  probe:write)
    for letter in A B C; do dd if=/dev/zero bs=1M count=1 2> /dev/null | tr '\0' "$letter" > "/$letter"; done
    dd if=/A of=/dev/vda bs=1M seek=8 count=1 oflag=direct conv=notrunc,fsync 2> /dev/null
    for letter in B C; do dd if="/$letter" of=/dev/vda bs=1M seek=16 count=1 oflag=direct conv=notrunc 2> /dev/null; done
    echo "PROBE wrote flushed=$(sectors 8 A) unflushed=$(sectors 16 C) cache=$(cat /sys/block/vda/queue/write_cache)"
    echo PACED
    sleep 300 ;;
  probe:read)
    echo "PROBE read flushed=$(sectors 8 A) unflushed=$(sectors 16 C) older=$(sectors 16 B)"
    echo "LIFE ended" ;;
esac
case $ROUND_LIFE in probe:*) poweroff -f ;; esac
# Nothing reaches the drive by the kernel's own clock or for want of room: only what is synced is
# there after a crash.
echo 0 > /proc/sys/vm/dirty_writeback_centisecs
echo 95 > /proc/sys/vm/dirty_ratio
echo 90 > /proc/sys/vm/dirty_background_ratio
case $ROUND_LIFE in
  *pace:* | *power,*) # As a server has it.
    echo 500 > /proc/sys/vm/dirty_writeback_centisecs
    echo 20 > /proc/sys/vm/dirty_ratio
    echo 10 > /proc/sys/vm/dirty_background_ratio
    mount -t ext4 /dev/vda /data ;;
  *) mount -t ext4 -o commit=3600 /dev/vda /data ;;
esac
if [ -e /dev/vdb ]; then
  mkdir /pool
  mount -t ext4 /dev/vdb /pool
  [ -L /data/pool ] || ln -s /pool/pool /data/pool
fi
while read -r module; do insmod "/modules/$module"; done < /modules/order
case $ROUND_LIFE in
  unprotected,*) mount -t tmpfs -o size=256M tmpfs /keep; export ROUND_UNPROTECTED=1 ROUND_LIFE=${ROUND_LIFE#unprotected,} ;;
  *) mount -t ext4 -o dax=always,sync /dev/pmem0 /keep ;;
esac
mkdir -p -m 700 /keep/storage
export ROUND_ROOT=/data VIRTAX_KEEP_STORAGE=/keep/storage ROUND_MEMORY=/keep/memory
case $ROUND_LIFE in
  plain,*) unset VIRTAX_KEEP_STORAGE; export ROUND_LIFE=${ROUND_LIFE#plain,} ;;
  own-end,*) for layer in /data/local/layers/*; do touch "$layer/own-end"; done; export ROUND_LIFE=${ROUND_LIFE#own-end,} ;;
esac
/round --ignored --exact durability::disk_round --nocapture || echo "LIFE failed"
poweroff -f
INIT
chmod 755 "$root/init"
(cd "$root" && find . -print0 | cpio --null -o -H newc --quiet) > "$out/initrd"

# The drives of the next life, for the scenario $1 in the folder $2.
drive() {
  local which socket
  drives=() drive_pids=() keeps=''
  case $1 in
    forget-*) keeps=none ;;
    keep-*) keeps=all ;;
    some-*) keeps=${1#some-} keeps=${keeps%%-*} ;;
    *) drives=(-drive "file=$2/data.raw,format=raw,if=virtio,cache=writeback"); return 0 ;;
  esac
  for which in data pool; do
    if [[ ! -e $2/$which.raw ]]; then
      truncate -s 24G "$2/$which.raw"
      mkfs.ext4 -q -F "$2/$which.raw"
    fi
    socket=$(mktemp -u "$2/$which.XXXXXXXX")
    python3 -I "$here/drive.py" "$2/$which.raw" "$socket" "$2/$which.unflushed" "$keeps" \
      "$(if [[ $which == pool ]]; then echo "${POOL_FLUSH:-0.05}"; else echo "${DATA_FLUSH:-0.002}"; fi)" \
      > "$2/$which.drive" 2>&1 &
    drive_pids+=($!)
    for _ in {1..100}; do
      if [[ -S $socket ]]; then break; fi
      sleep 0.1
    done
    drives+=(-drive "file=nbd:unix:$socket,format=raw,if=virtio,cache=writeback")
  done
}
# A life is steps for the server that is told so.
life() {
  # Each write waits for the drive, and other work on it makes that several times slower.
  timeout 300 qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m 2G -machine memory-backend=ram \
    -object "memory-backend-file,id=ram,share=on,mem-path=$1/memory,size=2G" -nodefaults \
    -display none -no-reboot -serial stdio -nic none -kernel "$kernel" -initrd "$out/initrd" \
    -append "console=ttyS0 quiet panic=1 nousershstk disk_round_guest memmap=256M!1G ROUND_LIFE=$2" \
    "${drives[@]}" -pidfile "$1/pid"
}
# As life, and SECONDS after its first write its QEMU is killed, a power cut by the hypervisor:
# what its Linux had not given to the drive yet is lost, and what was in its memory. A drive that
# forgets loses its power with it, never later: SIGKILL, or the word to keep a part and end.
cut_life() {
  life "$1" "$2" &
  local ended=$! began='' pid='' cut='' which
  for _ in {1..600}; do
    if grep -aq '^PACED' "$1/1"; then began=yes; break; fi
    sleep 0.1
  done
  if [[ -n $began ]]; then sleep "$3"; fi
  pid=$(cat "$1/pid") || true # ignored: a server that ended by itself has none, and was not cut
  case $keeps in
    '') ;;
    none) kill -KILL "${drive_pids[@]}" || true ;; # ignored: a server that ended by itself had its drives end
    *) kill -TERM "${drive_pids[@]}" || true ;; # ignored: the same
  esac
  if [[ -n $pid ]] && kill -KILL "$pid"; then cut=yes; fi
  wait "$ended" || true # ignored: it was killed a line above
  empty_memory "$1/memory"
  # What it said last can be half a line.
  if [[ -n $began && -n $cut ]]; then printf '\nCUT after %s s\n' "$3" >> "$1/1"; fi
  if [[ -z $keeps ]]; then return; fi
  wait "${drive_pids[@]}" || true # ignored: they were killed as well
  for which in data pool; do
    if [[ $keeps == none ]]; then echo "unflushed=$((10#$(cat "$1/$which.unflushed"))) kept=0 kept-older=0" > "$1/$which.drive"; fi
    echo "DRIVE $which $(cat "$1/$which.drive")" >> "$1/1"
  done
}
empty_memory() {
  rm -f "$1"
  truncate -s 2G "$1"
  mkfs.ext4 -q -F -b 4096 -E offset=$((1 << 30)) "$1" $((256 << 10))k
}

{
  echo "kernel $version"
  echo "processor $(sed -n 's/^model name.*: //p' /proc/cpuinfo | sed -n 1p)"
  echo "began $(date -u +%FT%TZ)"
  echo "tree $(git -C "$here" rev-parse 'HEAD^{tree}')"
  if [[ -n $(git -C "$here" status --porcelain -- "$here/../../virtax/worker/storage" "$here") ]]; then echo "with changes that are in no commit"; fi
  echo "scenarios $*"
  echo "broken by ${broken:-nothing}"
} > "$out/meta"
round=0
for scenario; do
  round=$((round + 1))
  dir=$out/$round-$scenario
  mkdir "$dir"
  truncate -s 24G "$dir/data.raw"
  mkfs.ext4 -q -F "$dir/data.raw"
  empty_memory "$dir/memory"
  lives "$scenario" > "$dir/lives"
  mapfile -t plan < "$dir/lives"
  number=0 confirmed=0
  for steps in "${plan[@]}"; do
    number=$((number + 1))
    drive "$scenario" "$dir"
    if [[ $steps == probe:write ]]; then
      : > "$dir/$number"
      cut_life "$dir" "$steps" 1 >> "$dir/$number" 2>&1
      continue
    fi
    if [[ $steps == *pace:* ]]; then
      seconds=$(bare "$scenario") seconds=${seconds#cut-}
      : > "$dir/$number"
      cut_life "$dir" "$steps" "${seconds%%-*}" >> "$dir/$number" 2>&1
      confirmed=$(grep -aoE '^CONFIRMED [0-9]+\.' "$dir/$number" | tail -n 1 | tr -dc 0-9) || confirmed=0
      if (( confirmed == 0 )); then break; fi
      continue
    fi
    life "$dir" "${steps/CONFIRMED/$confirmed}" > "$dir/$number" 2>&1 || echo "QEMU ended with $?" >> "$dir/$number"
    for pid in "${drive_pids[@]}"; do wait "$pid" || echo "a drive ended with $?" >> "$dir/$number"; done
    # After a life that did not come to its crash the next one would show nothing.
    if (( number < ${#plan[@]} )) && ! grep -aqE 'Kernel panic.*sysrq' "$dir/$number"; then break; fi
  done
  rm -f "$dir/data.raw" "$dir/pool.raw" "$dir/memory" "$dir/pid"
  python3 -I "$here/disk_judge.py" "$dir"
done
judged=0
python3 -I "$here/disk_judge.py" "$out" > "$out/verdicts" || judged=$?
tail -n +$(( $# + 1 )) "$out/verdicts"

if [[ -n ${RESULTS:-} ]]; then
  cp "$out/meta" "$out/verdicts" "$RESULTS/"
  for dir in "$out"/[0-9]*-*/; do
    mkdir "$RESULTS/$(basename "$dir")"
    # Without the second line end that the console adds.
    for file in "$dir"lives "$dir"[0-9]*; do tr -d '\r' < "$file" > "$RESULTS/$(basename "$dir")/${file##*/}"; done
  done
  seal
fi

exit "$judged"
