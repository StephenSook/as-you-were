#!/usr/bin/env bash
# Why are a machine's answers slow while it is stopped and started again and again? One round that takes the way of
# a packet apart: into the machine, and out of it.
#
#   slow.sh run <n> <folder> <out>                server n of tests/qemu/server.sh with the monitor from <folder>
#                                                 (hold.sh build). A strict machine: instants of a save (Gate.Still,
#                                                 Gate.GoOn) at three paces, and for comparison only its processors
#                                                 paused and resumed; one packet that comes in while the machine stands
#                                                 still; and whether the monitor's ping over vsock lands in a machine
#                                                 that stands still. Raw lines into the new folder <out>.
#   slow.sh run <n> <folder> <out> --not-strict   the same questions of a machine that is not strict, whose two rings
#                                                 are both the kernel's: paused, its state taken, resumed.
#
# The server runs inside a virtual computer on a shared lab: the times are for comparing steps with each other.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
target=${CARGO_TARGET_DIR:-$here/../../virtax/target}

run() {
  local n=$1 build=$2 out=$3 kind=${4:-strict} address machine tcp udp over sums code=0
  mkdir "$out"
  over=$out/over
  mkdir -p "$over/etc/systemd/system/virtax-worker.service.d"
  if [ "$kind" = strict ]; then
    printf '[Service]\nEnvironment=VIRTAX_STRICT_OWNER=1:new\nEnvironment=VIRTAX_STRICT_OWNERS=/var/lib/virtax-strict-owners\n' > "$over/etc/systemd/system/virtax-worker.service.d/10-strict.conf"
  fi
  server down "$n"
  server up "$n" --fresh --virtax "$build" --files "$over"
  address=$(server show "$n" | sed -n 's/^address=//p')
  server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "$target/release/save-cost"
  server ssh "$n" 'cat > /root/stand_ins.sh && chmod 700 /root/stand_ins.sh' < "$here/stand_ins.sh"
  server ssh "$n" "echo $kind > /root/kind; cat > /root/slow.sh && chmod 700 /root/slow.sh" <<'ON'
#!/bin/bash
# What stops and starts the machine on this server, and what opens its gate if it has one.
set -eu
cd /root
kind=$(cat kind)
found() {
  monitor=$(./save-cost busy /run/virtax/vmm/*.sock | cut -d" " -f1)
  read -r region size <<< "$(./save-cost regions | awk '$3 == "mapped=true" { print $1, $2 }' | sed -n 1p)"
}
ended() { # ends what runs, each by its own number; a machine left standing goes on
  local pid
  if [ -s running.pid ]; then
    while read -r pid; do kill "$pid" 2> /dev/null || true; done < running.pid # ignored: it may have ended by itself
    : > running.pid
    sleep 0.2
    found
    if [ "$kind" = strict ]; then ./save-cost go-on "$monitor" 1 >> left-standing.txt; fi
    ./save-cost resume "$monitor" >> left-standing.txt
  fi
}
pump() { nohup ./save-cost pump "$monitor" 1 1000 < /dev/null > /dev/null 2>&1 & echo $! >> running.pid; }
case $1 in
  pump-all) # while the machine starts, the monitor that gets it is not known yet
    /root/stand_ins.sh start 1000
    cat pumps.pid >> running.pid ;;
  mode)
    ended
    found
    case $2 in
      nothing) ;;
      pump) # the second word "listed": the list of written pages is asked at each instant, as a saver has to
        if [ "${3:-}" = listed ]; then
          nohup ./save-cost pump "$monitor" 1 1000 mode-pump-listed.jsonl "$region" "$size" < /dev/null > /dev/null 2>&1 & echo $! >> running.pid
        else
          nohup ./save-cost pump "$monitor" 1 1000 mode-pump-.jsonl < /dev/null > /dev/null 2>&1 & echo $! >> running.pid
        fi ;;
      still) # the fourth word "unlisted": without asking the list of written pages
        # shellcheck disable=SC2086 # no fourth word is no word
        nohup ./save-cost still "$monitor" 1 "$region" "$size" 1000000 "$3" ${4:-} < /dev/null > "mode-still-$3${4:-}.jsonl" 2>&1 & echo $! >> running.pid ;;
      paused | saved) # the fourth word "listed": the list of written pages is asked each time too
        if [ "$kind" = strict ]; then pump; fi
        if [ "${4:-}" = listed ]; then
          nohup ./save-cost blink "$monitor" 1000000 "$3" "$2" "$region" "$size" < /dev/null > "mode-$2-$3listed.jsonl" 2>&1 & echo $! >> running.pid
        else
          nohup ./save-cost blink "$monitor" 1000000 "$3" "$2" < /dev/null > "mode-$2-$3.jsonl" 2>&1 & echo $! >> running.pid
        fi ;;
    esac ;;
  counted) # "counted begin" before a mode, "counted end" after it: what KVM dropped and caught meanwhile.
    # Each asking of the list of written pages tells KVM that ranges of the machine's memory are no longer valid;
    # KVM drops its mappings of all of them, and the machine faults each page in again. The ranges are in KVM's own
    # trace, the faults in its counters.
    trace=/sys/kernel/tracing
    faults() { cat /sys/kernel/debug/kvm/*/pf_fixed 2> /dev/null | awk '{ sum += $1 } END { print sum + 0 }'; }
    if [ "$2" = begin ]; then
      echo 65536 > "$trace/buffer_size_kb" || true # ignored: without the trace the counters still say
      echo 1 > "$trace/events/kvm/kvm_unmap_hva_range/enable" || true # ignored: as the line before
      : > "$trace/trace" || true # ignored: as above
      faults > faults-before.txt
    else
      after=$(faults)
      echo 0 > "$trace/events/kvm/kvm_unmap_hva_range/enable" || true # ignored: as above
      ranges=0 pages=0
      while read -r from to; do
        ranges=$((ranges + 1))
        pages=$((pages + (to - from) / 4096))
      done < <(sed -n 's/.*unmap range: \(0x[0-9a-f]*\) -- \(0x[0-9a-f]*\).*/\1 \2/p' "$trace/trace")
      lost=$(grep -c 'LOST' "$trace/trace" || true) # ignored: grep ends with 1 when it counts 0
      printf '{"ranges_dropped": %d, "pages_in_them": %d, "faults_fixed": %d, "trace_lines_lost": %d}\n' \
        "$ranges" "$pages" "$((after - $(cat faults-before.txt)))" "$lost"
    fi ;;
  went) # how the stopping and starting of a mode went, in the last line it wrote: "went still 2000 unlisted"
    shift
    file=mode-$1-${2:-}${3:-}.jsonl
    last=$(tail -n 1 "$file")
    case $last in '{'*) ;; *) last="\"$last\"" ;; esac # a line that is not JSON is given as words
    printf '{"lines": %s, "lines_with_broken": %s, "last": %s}\n' "$(wc -l < "$file")" "$(grep -c '"broken":"' "$file" || true)" "${last:-null}" ;; # ignored: grep ends with 1 when it counts 0
  stand) # the machine stands, and stays so
    found
    if [ "$kind" = strict ]; then ./save-cost leave "$monitor" 1; else ./save-cost quiet "$monitor"; fi ;;
  go)
    found
    if [ "$kind" = strict ]; then ./save-cost go-on "$monitor" 1; else ./save-cost resume "$monitor"; fi ;;
  long) # 11 s: longer than two of the monitor's pings into the machine. The worker is frozen meanwhile, so that
    # its tidy-up of paused machines cannot resume the control. With "call", a call into the machine first: the
    # monitor pings only on a connection that a call has made, and gives it up when a paused machine does not answer.
    ended
    found
    if [ "${3:-}" = call ]; then
      vx machine exec "$(./save-cost busy "$monitor" | cut -d" " -f2)" true < /dev/null > /dev/null 2>&1 || echo "the call before the look failed" >&2
      sleep 0.5
    fi
    worker=$(systemctl show -p MainPID --value virtax-worker)
    kill -STOP "$worker"
    ./save-cost stands "$monitor" "$region" "$size" "$2" 11000 || true # ignored: the worker has to go on in any case
    kill -CONT "$worker" ;;
esac
ON
  if [ "$kind" = strict ]; then server ssh "$n" '/root/slow.sh pump-all; sleep 0.3'; fi
  server ssh "$n" 'systemctl show virtax-worker -p Environment' > "$out/worker-environment.txt"
  # Which memory module the server runs: the makers' own, or one made from this tree (image.sh module).
  # shellcheck disable=SC2016 # the server puts these in
  server ssh "$n" 'dkms status 2> /dev/null | grep -i virtax; for m in /sys/module/virtax*; do echo "$m $(cat "$m/srcversion" 2> /dev/null)"; done; vx version | head -1' > "$out/module.txt" || true # ignored: a look, not a step
  # shellcheck disable=SC2016 # the server puts these in
  read -r machine tcp udp <<< "$(server ssh "$n" 'set -e
    program=$(cat)
    net=$(vx network create --name slow --json | jq -r .id)
    machine=$(vx machine create "$(cat /root/python.disk)" --name slow --cpus 1 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    tcp=$(vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r .port)
    udp=$(vx port allocate ports udp --to "$machine:eth0:8081" --json | jq -r .port)
    echo "$machine $tcp $udp"' < "$here/hold_guest.py")"
  [ -n "$udp" ] || { echo 'the machine or its ports are not there' >&2; exit 2; }
  python3 -I "$here/slow.py" "$address" "$tcp" "$udp" "$out" "$kind" -- bash "$here/../qemu/server.sh" ssh "$n" | tee "$out/steps.txt" || code=$?
  server ssh "$n" 'cat /root/left-standing.txt 2> /dev/null' > "$out/left-standing.txt" || true # ignored: the file is there only when something was ended
  server ssh "$n" "vx machine get $machine --json | jq -c '{phase, cpus, memory}'" > "$out/machine-after.json" || true # ignored: a look, not a step
  server ssh "$n" 'uname -r; vx version | head -1; cut -d" " -f1-3 /proc/loadavg' > "$out/server.txt" || true # ignored: a look, not a step
  { date -u +%FT%TZ; echo "load of the computer under the server: $(cut -d' ' -f1-3 /proc/loadavg)"; echo "kind: $kind"; } >> "$out/server.txt"
  server down "$n"
  server faults "$n" > "$out/faults.txt" || [ $? = 3 ]
  python3 -I "$here/slow.py" facts "$out" "${COMMIT:-$(git -C "$here" rev-parse HEAD)}" "bash tests/strict/slow.sh run $n <folder of the monitor> <out>$([ "$kind" = strict ] || echo ' --not-strict')"
  sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
  printf '%s\n' "$sums" > "$out/SHA256SUMS"
  return "$code"
}

case ${1:-}:$#:${5:-} in
  run:4:) shift; run "$@" ;;
  run:5:--not-strict) run "$2" "$3" "$4" plain ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/slow.sh" >&2; exit 2 ;;
esac
