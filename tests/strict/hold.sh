#!/usr/bin/env bash
# The gate of a strict machine, seen from outside on a running machine: frames wait, and leave in order when it opens.
#
#   hold.sh build <folder>                   builds virtax-vmm as it lies here and the asker; the monitor goes into <folder>
#   hold.sh run <n> <folder> <out>           one round on server n of tests/qemu/server.sh with the monitor from <folder>:
#                                            every machine of that server is strict (docs/HOLD.md), nothing ties the gate
#                                            to a save: an asker opens it. Raw lines into the new folder <out>.
#                                            Ends with 1 when a step says NOT, and with 75 when the round was not
#                                            played: no first answer of the machine within a minute, or a step that
#                                            stayed undecided.
#   hold.sh run <n> <folder> <out> --not-strict
#                                            the control: the same round with a machine that has no gate. It has to end
#                                            with 1 at the step "no echo leaves".
#   NO_STAND_IN=1 hold.sh run <n> <folder> <out>
#                                            the control of the round itself: no stand-in is started. It has to end
#                                            with 75 after about a minute, and with no step.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
# shellcheck source=tests/strict/which_monitor.sh
. "$here/which_monitor.sh"
target=${CARGO_TARGET_DIR:-$here/../../virtax/target}

build() {
  local into=$1
  mkdir -p "$into"
  (cd "$here/../../virtax" && cargo build --release --locked -p virtax-vmm)
  (cd "$here/save-cost" && cargo build --release --locked)
  cp "$target/release/virtax-vmm" "$into/virtax-vmm"
  ls -la "$into/virtax-vmm" "$target/release/save-cost"
}

run() {
  local n=$1 build=$2 out=$3 mode=${4:-} address machine tcp udp over sums code=0 shown try line undecided why
  mkdir "$out"
  which_monitor "$build/virtax-vmm" "$out"
  # What is laid over the server's files before it starts: the one line that makes its machines strict.
  over=$out/over
  mkdir -p "$over/etc/systemd/system/virtax-worker.service.d"
  if [ "$mode" != --not-strict ]; then
    printf '[Service]\nEnvironment=VIRTAX_STRICT_OWNER=1\n' > "$over/etc/systemd/system/virtax-worker.service.d/10-strict.conf"
  fi
  server down "$n"
  server up "$n" --fresh --virtax "$build" --files "$over"
  address=$(server show "$n" | sed -n 's/^address=//p')
  server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "$target/release/save-cost"
  server ssh "$n" 'systemctl show virtax-worker -p Environment' > "$out/worker-environment.txt"
  # shellcheck disable=SC2016
  read -r machine tcp udp <<< "$(server ssh "$n" 'set -e
    program=$(cat)
    net=$(vx network create --name hold --json | jq -r .id)
    machine=$(vx machine create "$(cat /root/python.disk)" --name hold --cpus 1 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    tcp=$(vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r .port)
    udp=$(vx port allocate ports udp --to "$machine:eth0:8081" --json | jq -r .port)
    echo "$machine $tcp $udp"' < "$here/hold_guest.py")"
  [ -n "$udp" ] || { echo 'the machine or its ports are not there' >&2; exit 2; }
  # The stand-in for a saver until the round takes the gate: each monitor's gate is opened to wherever frames wait.
  # It starts when the machine is there. The worker makes monitors as it needs them, and one that was made after
  # the stand-ins has none: its machine then answers nothing, for a reason that is not the monitor's.
  # shellcheck disable=SC2016 # the server puts these in
  [ -n "${NO_STAND_IN:-}" ] || server ssh "$n" 'for s in /run/virtax/vmm/*.sock; do nohup /root/save-cost pump "$s" 1 1000 > /dev/null 2>&1 & done; sleep 0.3'
  python3 -I "$here/hold.py" "$address" "$tcp" "$udp" "$out" -- bash "$here/../qemu/server.sh" ssh "$n" | tee "$out/steps.txt" || code=$?
  if [ "$mode" != --not-strict ] && [ "$code" = 0 ]; then
    # What the monitor writes into the machine's memory when frames leave has to be in the module's list of written
    # pages, or a save taken after it would be wrong without a sign. Ten echoes wait; then the machine stands still,
    # the list is emptied, the memory copied, the gate opened, the memory copied again and compared byte by byte.
    # A page that changed and is not in the list is a fault in every try, and so is a frame that was opened and did
    # not leave. The rest of the step counts only when the machine stood still to the end: the worker lets a machine
    # run again that it finds paused, and then pages change that no frame wrote. Such a try is undecided and is
    # played again, three times at most; the last line of the step says how many there were. A resume that was
    # refused for any other reason than that the machine ran already is a fault, with the reason.
    shown=undecided undecided=0 why=
    for try in 1 2 3; do
      python3 -I -c 'import socket, sys
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
for number in range(10):
    s.sendto(b"w%d" % number, (sys.argv[1], int(sys.argv[2])))' "$address" "$udp"
      sleep 1
      # shellcheck disable=SC2016
      server ssh "$n" 'set -e
        monitor=$(/root/save-cost busy /run/virtax/vmm/*.sock | cut -d" " -f1)
        read -r region size <<< "$(/root/save-cost regions | awk "\$3 == \"mapped=true\" { print \$1, \$2 }" | sed -n 1p)"
        /root/save-cost shown "$monitor" "$region" "$size" 1' | tee -a "$out/shown.jsonl"
      line=$(tail -n 1 "$out/shown.jsonl")
      if ! jq -e '.changed_and_not_told == 0' <<< "$line" > /dev/null; then shown=not why='a page changed that is not in the list'; break; fi
      if ! jq -e '.frames_left == 0' <<< "$line" > /dev/null; then shown=not why='a frame that was opened did not leave'; break; fi
      if jq -e '.stood_still_to_the_end' <<< "$line" > /dev/null; then
        shown=not why='no frame waited, or no page changed: the step showed nothing'
        if jq -e '.frames_waiting > 0 and .pages_changed > 0' <<< "$line" > /dev/null; then shown=ok; fi
        break
      fi
      if ! jq -e '.the_resume_said | contains("phase it is in")' <<< "$line" > /dev/null; then
        shown=not why="the machine was not let run again: $(jq -r .the_resume_said <<< "$line")"
        break
      fi
      undecided=$((undecided + 1))
      echo "     try $try is undecided: the machine was let run again before the step was over"
    done
    case $shown in
      ok) echo "ok   every page the monitor wrote is in the list of written pages, after $undecided undecided tries" | tee -a "$out/steps.txt" ;;
      not) echo "NOT  every page the monitor wrote is in the list of written pages: $why" | tee -a "$out/steps.txt"; code=1 ;;
      *) echo "INCOMPLETE  the machine was let run again in each of $undecided tries of this step: nothing is said of it" | tee -a "$out/steps.txt"; code=75 ;;
    esac
  fi
  server ssh "$n" "vx machine get $machine --json | jq -c '{phase, cpus, memory}'" > "$out/machine-after.json" || true # ignored: a look for the record, not a step
  server ssh "$n" 'uname -r; vx version | head -1; cut -d" " -f1-3 /proc/loadavg' > "$out/server.txt" || true # ignored: a look for the record, not a step
  { date -u +%FT%TZ; echo "load of the computer under the server: $(cut -d' ' -f1-3 /proc/loadavg)"; echo "mode: ${mode:-strict}"; } >> "$out/server.txt"
  server down "$n"
  server faults "$n" > "$out/faults.txt" || [ $? = 3 ]
  sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
  printf '%s\n' "$sums" > "$out/SHA256SUMS"
  return "$code"
}

case ${1:-}:$# in
  build:2) build "$2" ;;
  run:4 | run:5) shift; run "$@" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/hold.sh" >&2; exit 2 ;;
esac
