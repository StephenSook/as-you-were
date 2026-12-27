#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# How often a machine's access to a device is made when its monitor ends in the middle of it. The monitor is stopped
# at exactly one of two places: when KVM has given it the access, or when it has made the access and KVM has not gone
# on. It ends there, a new one goes on, and the test counts what the device got. The same is done with a new monitor
# that is not told how KVM left the processors, and with one that does not know of the old one's own mark.
#
#   stops.sh [stops of each kind]     (20; a control has 3)
#   stops.sh table <folder>           the table of what is counted in <folder>/stops.txt
#
# It needs root, KVM, bpftrace and what builds virtax's worker.
# OUT       where the counts and the log go; a new folder otherwise
# KEPT      the test program kept, where another computer built it; otherwise cargo builds it here
# A crash of the server's Linux is not what happens here: a debugger stops the monitor.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
table() {
  python3 -I - "$1/stops.txt" "${@:2}" << 'PY'
import collections, sys
ACCESS = {
    "PortWrite": "OUT to a register that is read back",
    "Sent": "OUT of a byte to the serial port",
    "MemoryWrite": "a write to a register in memory that is read back",
    "SentOfSeven": "OUT of seven bytes by one instruction",
    "Received": "IN of a byte from the serial port",
}
PLACE = {"Given": "KVM has given it the access", "CarriedOut": "it has made the access, KVM has not gone on"}
TOLD = {"Nothing": "with the notes", "Exits": "without `Exit`", "Marks": "without the monitor's mark"}
made = collections.defaultdict(collections.Counter)
for line in open(sys.argv[1]):
    _, access, place, without, _, _, times = line.split()
    made[place, access, without][int(times)] += 1
# Each access was stopped at each place, as often as every other one, and each control three times.
notes = {made[place, access, "Nothing"].total() for place in PLACE for access in ACCESS}
controls = {made[place, access, told].total() for place in PLACE for access in ACCESS for told in list(TOLD)[1:]}
if len(notes) != 1 or 0 in notes or controls != {3} or len(made) != len(PLACE) * len(ACCESS) * len(TOLD):
    sys.exit(f"{sys.argv[1]}: stops are missing: {sorted(notes)} of each kind, {sorted(controls)} of each control")
if len(sys.argv) > 2 and notes != {int(sys.argv[2])}:
    sys.exit(f"{sys.argv[1]}: {notes.pop()} stops of each kind, and {sys.argv[2]} were asked for")
print("| the monitor ends when | access |", " | ".join(TOLD.values()), "|")
print("|---" * (2 + len(TOLD)) + "|")
for place, where in PLACE.items():
    for access, what in ACCESS.items():
        cells = [", ".join(f"{stops} stops: {times}" for times, stops in sorted(made[place, access, told].items())) or "none"
                 for told in TOLD]
        print(f"| {where} | {what} |", " | ".join(cells), "|")
        where = ""
PY
}
if [ "${1:-}" = table ]; then
  table "${2:?stops.sh table needs a folder}"
  exit
fi
stops=${1:-20}
[[ "$stops" =~ ^[1-9][0-9]*$ ]] || { sed -n '3,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
[ "$(id -u)" = 0 ] || { echo 'stops.sh: it needs root, for KVM and to read its memory' >&2; exit 2; }
command -v bpftrace > /dev/null || { echo 'stops.sh: there is no bpftrace' >&2; exit 2; }
out=${OUT:-$(mktemp -d "${TMPDIR:-/tmp}/stops.XXXXXX")}
mkdir -p "$out"
echo "stops.sh: everything is written to $out"

{
  echo "kernel $(uname -r)"
  echo "processor $(sed -n 's/^model name[^:]*: //p' /proc/cpuinfo | head -n 1)"
  echo "began $(date -u +%FT%TZ)"
  echo "tree ${TREE:-$(git -C "$here" rev-parse 'HEAD^{tree}')}"
  echo "command tests/rounds/stops.sh $stops"
  if [ -n "${KEPT:-}" ]; then echo "program $(sha256sum < "$KEPT" | cut -d' ' -f1)"; fi
} > "$out/meta"
program=(cargo test --locked -p virtax-vmm --test kept --)
if [ -n "${KEPT:-}" ]; then program=("$KEPT"); fi
cd "$here/../../virtax"
code=0
VIRTAX_TRY_ROUNDS=$stops "${program[@]}" --ignored --nocapture --test-threads=1 _once_where_kvm_would_ \
  > "$out/stops.log" 2>&1 || code=$?
grep -aoE 'stopped [A-Za-z]+ [A-Za-z]+ [A-Za-z]+ [0-9]+ made [0-9]+$' "$out/stops.log" > "$out/stops.txt" || [ $? = 1 ]
grep -aE '^test result|panicked' "$out/stops.log" || [ $? = 1 ]
echo "$(wc -l < "$out/stops.txt") stops"
table "$out" "$stops" || code=1
exit "$code"
