#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# What it costs that a machine's monitor keeps the machine: how long a processor waits for an access to a device, and
# how long a machine takes to start, with a machine that is kept, with one that is not, and in virtax's monitor as it
# was; and how often what is kept is written while a machine starts, in ten seconds of its disk and its connection, and
# in ten more while someone types.
#
#   cost.sh                   measures
#   cost.sh facts <folder>    the numbers in <folder>, as lines for tests/facts.py
#
# It needs what monitor.sh needs, and a computer with nothing else to do: it takes times.
# BEFORE    virtax-vmm as virtax has it, built with --release
# COMMIT    the commit this tree is of, where there is no git
# BUILT     as for monitor.sh
# OUT       where everything goes; a new folder otherwise
# What is kept lies in /dev/shm here. That is the server's memory, as a kept disk is, and not a kept disk: these
# machines are not protected, and the times are those of memory.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
facts() {
  python3 -I - "$1" << 'PY'
import json, re, statistics, sys
from pathlib import Path

folder = Path(sys.argv[1])
meta = dict(line.split(' ', 1) for line in (folder / 'meta').read_text().splitlines())


def fact(name, value, unit, n, worst):
    print('FACT ' + json.dumps(dict(id=name, value=value, unit=unit, n=n, worst=worst, commit=meta['commit'],
                                    run='bash tests/rounds/cost.sh')))


ACCESS = re.compile(r"kept: (kept|not kept|before): a (port|register)'s (read|write), (\d+) times: ([\d.]+) us in the "
                    r"middle, ([\d.]+) us 99 of 100, [\d.]+ us 999 of 1000, (\d+) us at worst")
seen = 0
for line in (folder / 'accesses.txt').read_text().splitlines():
    build, place, what, times, middle, most, worst = ACCESS.fullmatch(line).groups()
    name = f"access-{place}-{what}-{build.replace(' ', '-')}"
    fact(name, float(middle), 'us, the middle one', int(times), int(worst))
    fact(name + '-99', float(most), 'us, 99 of 100 are no longer', int(times), int(worst))
    seen += 1
if seen != 12:
    sys.exit(f'{seen} of 12 kinds of access were timed')
START = re.compile(r"kept: (kept|not kept|before): a start, (\d+) times: (\d+) us in the middle, (\d+) us 99 of 100, "
                   r"(\d+) us at worst")
started = set()
for line in (folder / 'starts.txt').read_text().splitlines():
    build, times, middle, most, worst = START.fullmatch(line).groups()
    name = f"machine-start-{build.replace(' ', '-')}"
    fact(name, int(middle), 'us, the middle one', int(times), int(worst))
    fact(name + '-99', int(most), 'us, 99 of 100 are no longer', int(times), int(worst))
    started.add(build)
if len(started) != 3:
    sys.exit(f'only the starts of {sorted(started)} were timed')

COST = re.compile(r'cost (.*?): (\d+) accesses, (\d+) disk requests, (.*), records (\d+) in (\d+) ns, '
                  r'the longest until then (\d+) ns')
NAMES = {'of a start': 'start', 'of disk and net': 'busy', 'of typing too': 'typing'}
found = {name: [] for name in NAMES.values()}
for line in (folder / 'rounds.txt').read_text().splitlines():
    if line.startswith('cost '):
        what, accesses, requests, _, records, took, longest = COST.fullmatch(line).groups()
        found[NAMES[what]].append(tuple(map(int, (accesses, requests, records, took, longest))))
for name, runs in found.items():
    if len(runs) < 3:
        sys.exit(f'only {len(runs)} machines were counted for {name}')
    accesses, requests, records, took, longest = zip(*runs)
    for what, values, unit in (('accesses', accesses, 'accesses to devices'), ('requests', requests, 'disk requests'),
                               ('records', records, 'records written')):
        fact(f'kept-{name}-{what}', statistics.median(values), unit, len(values), max(values))
    if sum(records):
        fact(f'kept-{name}-record', round(sum(took) / sum(records) / 1000, 2), 'us for a record, on average',
             sum(records), round(max(longest) / 1000))
PY
}
if [ "${1:-}" = facts ]; then
  facts "${2:?cost.sh facts needs a folder}"
  exit
fi
[ $# = 0 ] || { sed -n '3,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
[ -x "${BEFORE:?cost.sh: BEFORE has to name virtax-vmm as it was}" ] || { echo "cost.sh: $BEFORE cannot be run" >&2; exit 2; }
out=${OUT:-$(mktemp -d "${TMPDIR:-/tmp}/cost.XXXXXX")}
mkdir -p "$out"
work=$(mktemp -d /dev/shm/cost.XXXXXX)
trap 'rm -r "$work"' EXIT
echo "cost.sh: everything is written to $out"

cd "$here/../../virtax"
kept() { TMPDIR=$work VIRTAX_TRY_BEFORE=$BEFORE cargo test --locked --release -p virtax-vmm --test kept "$@"; }
kept --no-run > "$out/build.log" 2>&1 || { tail -20 "$out/build.log" >&2; exit 1; }
{
  echo "commit ${COMMIT:-$(git rev-parse HEAD)}"
  echo "kernel $(uname -r)"
  echo "processor $(sed -n 's/^model name[^:]*: //p' /proc/cpuinfo | head -n 1)"
  echo "before $(sha256sum "$BEFORE" | cut -d' ' -f1)"
  echo "began $(date -u +%FT%TZ), load $(cat /proc/loadavg)"
} > "$out/meta"
kept -- --ignored --nocapture --exact an_access_takes_so_long > "$out/accesses.log" 2>&1 ||
  { tail -20 "$out/accesses.log" >&2; exit 1; }
grep -aoE "kept: (kept|not kept|before): a .*" "$out/accesses.log" > "$out/accesses.txt"
kept -- --ignored --nocapture --exact a_start_takes_so_long > "$out/starts.log" 2>&1 ||
  { tail -20 "$out/starts.log" >&2; exit 1; }
grep -aoE "kept: (kept|not kept|before): a start.*" "$out/starts.log" > "$out/starts.txt"
OUT=$work/rounds ONLY=what_keeping_costs bash "$here/monitor.sh" 1 1 1 > "$out/rounds.log" 2>&1 ||
  { tail -40 "$work/rounds/rounds.log" >&2; exit 1; }
cp "$work/rounds/results.txt" "$out/rounds.txt"
# The programs by their names: the folders are this computer's.
sed 's,  .*/,  ,' "$work/rounds/SHA256SUMS" > "$out/programs"
echo "ended $(date -u +%FT%TZ), load $(cat /proc/loadavg)" >> "$out/meta"
facts "$out" > "$out/facts.txt"
(cd "$out" && sha256sum meta programs accesses.txt starts.txt rounds.txt facts.txt > SHA256SUMS)
cat "$out/facts.txt"
