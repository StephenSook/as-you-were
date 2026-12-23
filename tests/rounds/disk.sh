#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Crashes the Linux under a real storage server again and again, and counts what a machine of it
# was told is written and is not there in the next life.
#
#   disk.sh [--broken NAME] SCENARIO...
#   disk.sh latency                     how long one write of a machine takes, on this server and
#                                       with no crash: with a folder that is kept, and without
#
# With --broken the code is built with disk-broken/NAME.patch, and the run passes only if something
# goes wrong: a scenario that finds nothing there finds nothing at all. storm-used-index is a
# control too: in it the list of open requests is thrown away at the crash. So is each cut-...-plain.
# With RESULTS=FOLDER, a new one, what each life said is put there too, with its sums.
# Every crash is in a virtual server of this script. Needs KVM, QEMU, a static BusyBox and a kernel
# with virtio-blk and ext4 built in. What a crash must not lose is on a disk in the server's own
# memory (memmap=SIZE!AT) with DAX, which QEMU keeps in a file from one life to the next.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
virtax=$(cd "$here/../../virtax" && pwd)
broken=''
if [[ ${1:-} == --broken ]]; then broken=${2:?a name}; shift 2; fi
(( $# )) || { sed -n '3,17p' "$0"; exit 2; }
if [[ -n ${RESULTS:-} ]]; then mkdir "$RESULTS"; fi

# Each line is one life. Without "worker" no worker runs in it: the disk is served from what was kept.
lives() {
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
    # nothing, as virtax runs it.
    cut-*-*) local how=${1#cut-} plain=''
      if [[ $how == *-plain ]]; then plain=plain, how=${how%-plain}; fi
      echo "${plain}server,worker,attach,pace:${how#*-}
${plain}power,server,worker,attach,check:0:CONFIRMED:1" ;;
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
# The words of the refusal that such a round has to end in, and nothing where none may come.
refusal() {
  local before="NOT STARTED .* is not what it was before this server's Linux crashed: .*"
  case $1 in
    elsewhere) echo 'REFUSED .*: server w2 has it open' ;;
    short-log | no-log) echo 'REFUSED .*: its log ends after [0-9]+ batches, and [0-9]+ were answered' ;;
    no-pool) echo "$before is not there" ;;
    short-pool) echo "$before has [0-9]+ bytes of [0-9]+" ;;
    other-pool) echo "$before is another file" ;;
  esac
}
[[ $1 == latency ]] || for scenario; do lives "$scenario" > /dev/null; done

out=$(mktemp -d "${CARGO_TARGET_DIR:-/tmp}/disk.XXXXXXXX")
echo "results in $out"
if [[ -n $broken ]]; then
  mkdir "$out/broken"
  tar -C "$virtax" --exclude=./target -cf - . | tar -C "$out/broken" -xf -
  patch -s -d "$out/broken" -p2 < "$here/disk-broken/$broken.patch"
  virtax=$out/broken
  # Cargo takes both trees for the same one and looks at the times of the files alone: never may
  # it take what it built of one for the other.
  export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$virtax/target}/broken
  find "$virtax/worker/storage" -type f -exec touch {} +
fi
# What a write takes is asked of the code as it is delivered; a round wants its checks too.
fast=''
if [[ $1 == latency ]]; then fast=--release; fi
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
  commit=$(git -C "$here" rev-parse HEAD)
  if [[ -n $(git -C "$here" status --porcelain -- "$here/../../virtax/worker/storage" "$here") ]]; then commit="$commit with changes"; fi
  python3 -I - "$out/times" "$runs" "$commit" > "$out/facts" <<'PY'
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
    echo "kernel $(uname -r)"
    echo "processor $(sed -n 's/^model name.*: //p' /proc/cpuinfo | sed -n 1p)"
    echo "file system $(findmnt -no FSTYPE -T "$out")"
    echo "drive $(lsblk -sno MODEL "$(findmnt -no SOURCE -T "$out")" | awk 'NF && !seen { print; seen = 1 }')"
    echo "load before and after $(sed 's/.*load average: //' "$out/load" | paste -sd'|' | sed 's/|/ | /')"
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
while read -r module; do insmod "/modules/$module"; done < /modules/order
mount -t ext4 -o dax=always,sync /dev/pmem0 /keep
mkdir -p -m 700 /keep/storage
export ROUND_ROOT=/data VIRTAX_KEEP_STORAGE=/keep/storage ROUND_MEMORY=/keep/memory
case $ROUND_LIFE in
  plain,*) unset VIRTAX_KEEP_STORAGE; export ROUND_LIFE=${ROUND_LIFE#plain,} ;;
esac
/round --ignored --exact durability::disk_round --nocapture || echo "LIFE failed"
poweroff -f
INIT
chmod 755 "$root/init"
(cd "$root" && find . -print0 | cpio --null -o -H newc --quiet) > "$out/initrd"

# A life is steps for the server that is told so; "sum FILE WORD" adds the numbers after WORD= that
# its checks said, and has no answer when none was said.
sum() { grep -aoE "(CHECK|SETTLE) .*" "$1" | grep -oE "\b$2=[0-9]+" | cut -d= -f2 | awk '{ n += $1; seen = 1 } END { if (!seen) exit 1; print n }'; }
life() {
  # Each write waits for the drive, and other work on it makes that several times slower.
  timeout 300 qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m 2G -machine memory-backend=ram \
    -object "memory-backend-file,id=ram,share=on,mem-path=$1/memory,size=2G" -nodefaults \
    -display none -no-reboot -serial stdio -nic none -kernel "$kernel" -initrd "$out/initrd" \
    -append "console=ttyS0 quiet panic=1 nousershstk disk_round_guest memmap=256M!1G ROUND_LIFE=$2" \
    -drive "file=$1/data.raw,format=raw,if=virtio,cache=writeback" -pidfile "$1/pid"
}
# As life, and SECONDS after its first write it is gone as if its plug was pulled: what its Linux
# had not given to the drive yet is lost, and what was in its memory.
cut_life() {
  life "$1" "$2" &
  local ended=$! began=''
  for _ in {1..600}; do
    if grep -aq '^PACED' "$1/1"; then began=yes; break; fi
    sleep 0.1
  done
  if [[ -n $began ]]; then sleep "$3"; fi
  kill -KILL "$(cat "$1/pid")"
  wait "$ended" || true
  if [[ -n $began ]]; then echo "CUT after $3 s" >> "$1/1"; fi
  empty_memory "$1/memory"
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
  verdict='' number=0
  for steps in "${plan[@]}"; do
    number=$((number + 1)) rc=0
    if [[ $steps == *pace:* ]]; then
      seconds=${scenario#cut-}
      : > "$dir/$number"
      cut_life "$dir" "$steps" "${seconds%%-*}" >> "$dir/$number" 2>&1
      if ! grep -aq '^CUT after' "$dir/$number"; then verdict="life $number wrote nothing"; break; fi
      confirmed=$(grep -aoE '^CONFIRMED [0-9]+\.' "$dir/$number" | tail -n 1 | tr -dc 0-9) || confirmed=0
      echo "confirmed $confirmed" >> "$dir/lives"
      if (( confirmed == 0 )); then verdict="life $number confirmed nothing"; break; fi
      continue
    fi
    life "$dir" "${steps/CONFIRMED/${confirmed:-}}" > "$dir/$number" 2>&1 || rc=$?
    # A life that ended in another way than it should proves nothing about a crash.
    if (( number < ${#plan[@]} )); then
      if ! grep -aq 'planting a panic of this Linux' "$dir/$number" || ! grep -aqE 'Kernel panic.*sysrq' "$dir/$number"; then
        verdict="life $number did not come to its crash (qemu $rc)"; break
      fi
    elif ! grep -aq 'LIFE ended' "$dir/$number"; then
      verdict="life $number did not end (qemu $rc)"
    fi
  done
  cat "$dir"/[0-9]* > "$dir/said"
  # A virtual server that died by itself, seen on this kind of host, says nothing about the disk.
  if grep -aqE 'segfault at .* error (44|46)|exitcode=0x0000008b' "$dir/said"; then verdict=INVALID; fi
  blocks=$(sum "$dir/said" blocks) || blocks=none
  lost=$(sum "$dir/said" lost) || lost=none
  unanswered=$(sum "$dir/said" unanswered) || unanswered=0
  twice=$(sum "$dir/said" twice) || twice=0
  rm -f "$dir/data.raw" "$dir/memory" "$dir/pid"
  wanted=$(refusal "$scenario")
  if [[ -z $verdict && -n $wanted ]]; then
    if grep -aqE "^$wanted" "$dir/$number"; then verdict='refused, as it must be'; else verdict='SERVED, and must not be'; fi
  fi
  if [[ -z $verdict ]] && grep -aq 'REFUSED ' "$dir/said"; then verdict=refused; fi
  if [[ -z $verdict ]] && grep -aq 'NOT SERVED ' "$dir/said"; then verdict='LOST, the whole disk'; fi
  if [[ -z $verdict ]]; then
    if [[ $lost == 0 && $unanswered == 0 && $twice == 0 ]]; then verdict='nothing lost'; else verdict=LOST; fi
  fi
  echo "$round $scenario${broken:+ broken by $broken}: blocks=$blocks lost=$lost unanswered=$unanswered twice=$twice: $verdict"
done | tee "$out/verdicts"

if [[ -n ${RESULTS:-} ]]; then
  cp "$out/meta" "$out/verdicts" "$RESULTS/"
  for dir in "$out"/[0-9]*-*/; do
    mkdir "$RESULTS/$(basename "$dir")"
    # Without the second line end that the console adds.
    for file in "$dir"lives "$dir"[0-9]*; do tr -d '\r' < "$file" > "$RESULTS/$(basename "$dir")/${file##*/}"; done
  done
  seal
fi

invalid=$(grep -c ': INVALID$' "$out/verdicts") || true
valid=$(( $# - invalid ))
if (( invalid )); then echo "$invalid of $# rounds are INVALID: the virtual server died by itself"; fi
# A control has to go wrong: not in each crash, as chance has a say, but in one at least.
if [[ -n $broken || " $* " == *' storm-used-index '* || " $* " == *'-plain '* ]]; then
  found=$(grep -cE ': (LOST|SERVED)' "$out/verdicts") || true
  echo "a control: something went wrong in $found of $valid rounds"
  (( found > 0 ))
else
  good=$(grep -cE ': (nothing lost|refused, as it must be)$' "$out/verdicts") || true
  echo "nothing went wrong in $good of $valid rounds"
  (( valid > 0 && good == valid ))
fi
