#!/usr/bin/env bash
# Three things that the gate of a strict machine does only when a machine runs, each with the line that does it taken
# out once: the round that sees it has to be right with the line and has to fail without it, for that reason.
#
#   planted.sh <n> <out>     on server n of tests/qemu/server.sh. It builds the monitor of the commit that lies here
#                            four times in a copy of its own (as it is, and with one line taken out each time), and
#                            runs six rounds. Raw files into the new folder <out>, one line for each round into
#                            <out>/planted.txt. It ends with 0 when each round ended as it has to.
#
#   life     the gate's life begins when the machine is there (orders.rs, `install`). Without it the gate has no life
#            and the machine cannot be reached: hold.sh says so by name.
#   served   a state is answered only when no thread serves a queue (orders/gate.rs, `Gate.Still`). A queue is made to
#            say that it is served for ever (a second line taken out, in both rounds): with the question `Still` gives
#            no state and names the queue; without it, it gives one.
#   quiet    a refusal makes the devices of a machine quiet that an order had paused (orders/gate.rs, `stand_still`).
#            Without it frames that come in change the machine's memory after the refusal: still.sh says so.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
[ $# = 2 ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/planted.sh" >&2; exit 2; }
n=$1 out=$2
mkdir "$out"
work=$out/tree
mkdir "$work"
git -C "$repo" archive HEAD tests virtax | tar -x -C "$work"
git -C "$repo" rev-parse HEAD > "$out/commit.txt"
src=$work/virtax/worker/vmm/src

# take <file under src> <the line as it is> <the line in its place>: the line has to be there once.
take() {
  python3 -I - "$src/$1" "$2" "$3" << 'PY'
import sys
path, was, now = sys.argv[1:]
text = open(path, encoding="utf-8").read()
if text.count(was) != 1:
    sys.exit(f"planted.sh: {path} has the line {was!r} {text.count(was)} times, not once")
open(path, "w", encoding="utf-8", newline="\n").write(text.replace(was, now))
PY
}
whole() { git -C "$repo" archive HEAD virtax/worker/vmm/src | tar -x -C "$work"; }
build() { # build <name>: the monitor of the copy as it lies there, into <out>/built-<name>
  bash "$work/tests/strict/hold.sh" build "$out/built-$1" > "$out/build-$1.txt" 2>&1 ||
    { tail -n 20 "$out/build-$1.txt" >&2; echo "planted.sh: the monitor $1 is not built" >&2; exit 2; }
}
wrong=0
# said <round> <how it has to end> <how it ended, in words> <0 when that is right>
said() {
  local mark=ok
  [ "$4" = 0 ] || { mark=NOT; wrong=1; }
  printf '%s  %s: has to %s; %s\n' "$mark" "$1" "$2" "$3" | tee -a "$out/planted.txt"
}

# The last line of a round's steps that says NOT, or that it has none.
not_of() { grep -m 1 '^NOT' "$1/steps.txt" 2> /dev/null | cut -c1-220 || true; } # ignored: a round without such a line

build whole
take orders.rs '            if let Err(why) = gate.begin_life() {' \
  '            if let Err(why) = Err::<u32, crate::hold::NoLife>(crate::hold::NoLife::NotYet) {'
build no-life
whole
take hold.rs '        self.0.serving.fetch_sub(1, Ordering::AcqRel);' '        drop(self.0.serving.load(Ordering::Acquire));'
build served
take orders/gate.rs '            let taken = taken.and_then(|taken| match hold::still_served(&gate) {' \
  '            let taken = taken.and_then(|taken| match hold::still_served(&gate).filter(|_| false) {'
build served-unasked
whole
take orders/gate.rs '    if let (super::Phase::Paused, Some(vm)) = (held.phase, &held.vm)' \
  '    if let (super::Phase::Paused, Some(vm), true) = (held.phase, &held.vm, false)'
build no-quiet
whole

# life
code=0; bash "$work/tests/strict/hold.sh" run "$n" "$out/built-whole" "$out/life-whole" > "$out/life-whole.txt" 2>&1 || code=$?
said 'life, the monitor as it is' 'end with 0' "it ended with $code $(not_of "$out/life-whole")" "$code"
code=0; bash "$work/tests/strict/hold.sh" run "$n" "$out/built-no-life" "$out/life-planted" > "$out/life-planted.txt" 2>&1 || code=$?
found=$(grep -c "NOT  the machine's program listens within two minutes.*has no life" "$out/life-planted/steps.txt" || true) # ignored: grep ends with 1 when it counts 0
said 'life, the life not begun' 'fail and say that the gate has no life' "it ended with $code, and says so $found times: $(not_of "$out/life-planted")" \
  "$([ "$code" != 0 ] && [ "$found" = 1 ] && echo 0 || echo 1)"

# served: a machine without a stand-in, and one instant asked of its gate.
instant() { # instant <built> <out>: what `Gate.Still` answers, in <out>/still.txt
  local over=$2/over
  mkdir -p "$over/etc/systemd/system/virtax-worker.service.d"
  printf '[Service]\nEnvironment=VIRTAX_STRICT_OWNER=1:new\nEnvironment=VIRTAX_STRICT_OWNERS=/var/lib/virtax-strict-owners\n' > "$over/etc/systemd/system/virtax-worker.service.d/10-strict.conf"
  server down "$n"
  server up "$n" --fresh --virtax "$1" --files "$over"
  server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "${CARGO_TARGET_DIR:-$work/virtax/target}/release/save-cost"
  # shellcheck disable=SC2016 # the server puts these in
  server ssh "$n" 'set -e
    program=$(cat)
    net=$(vx network create --name planted --json | jq -r .id)
    vx machine create "$(cat /root/python.disk)" --name planted --cpus 1 --memory 512M --net "eth0=$net" --wait --json -- python -I -c "$program" > /dev/null
    monitor=$(/root/save-cost busy /run/virtax/vmm/*.sock | cut -d" " -f1)
    /root/save-cost look "$monitor" 2>&1
    echo STILL
    /root/save-cost instant "$monitor" 1 2>&1 || true' < "$work/tests/strict/hold_guest.py" > "$2/still.txt" 2>&1 || true # ignored: what was said is judged below, also when a command failed
  server down "$n"
}
mkdir "$out/served-asked" "$out/served-unasked"
instant "$out/built-served" "$out/served-asked"
refused=$(sed -n '/^STILL$/,$p' "$out/served-asked/still.txt" | grep -c 'still served by its thread.*eth0 queue 0' || true) # ignored: grep ends with 1 when it counts 0
said 'served, the question asked' 'give no state and name the queue' "$(sed -n '/^STILL$/,$p' "$out/served-asked/still.txt" | tail -n 1 | cut -c1-200)" \
  "$([ "$refused" = 1 ] && echo 0 || echo 1)"
instant "$out/built-served-unasked" "$out/served-unasked"
given=$(sed -n '/^STILL$/,$p' "$out/served-unasked/still.txt" | grep -cE '^[0-9]+$' || true) # ignored: grep ends with 1 when it counts 0
said 'served, the question not asked' 'give a state, though a queue says that it is served' "$(sed -n '/^STILL$/,$p' "$out/served-unasked/still.txt" | tail -n 1 | cut -c1-200)" \
  "$([ "$given" = 1 ] && echo 0 || echo 1)"

# quiet
code=0; bash "$work/tests/strict/still.sh" run "$n" "$out/built-whole" "$out/quiet-whole" --paused-first > "$out/quiet-whole.txt" 2>&1 || code=$?
said 'quiet, the monitor as it is' 'end with 0' "it ended with $code $(not_of "$out/quiet-whole")" "$code"
code=0; bash "$work/tests/strict/still.sh" run "$n" "$out/built-no-quiet" "$out/quiet-planted" --paused-first > "$out/quiet-planted.txt" 2>&1 || code=$?
found=$(grep -c '^NOT  its devices are quiet' "$out/quiet-planted/steps.txt" || true) # ignored: grep ends with 1 when it counts 0
others=$(grep -c '^NOT' "$out/quiet-planted/steps.txt" || true) # ignored: as the line before
said 'quiet, the devices not made quiet' 'fail at "its devices are quiet" and nowhere else' "it ended with $code, $found such lines of $others that say NOT: $(not_of "$out/quiet-planted")" \
  "$([ "$code" = 1 ] && [ "$found" = 1 ] && [ "$others" = 1 ] && echo 0 || echo 1)"

find "$out/tree" "$out"/built-* -delete
sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
printf '%s\n' "$sums" > "$out/SHA256SUMS"
exit "$wrong"
