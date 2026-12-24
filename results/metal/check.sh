#!/usr/bin/env bash
# Works out again, from the raw files here, what the pages in these folders say of each round. It needs only Python.
# check.txt is what it said when the pages were written.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
python=$(command -v python3 || command -v python)
room=$(mktemp -d)
trap 'rm -r -- "$room"' EXIT
for file in "$here"/rig/*.py.txt; do
  name=${file##*/}
  cp "$file" "$room/${name%.txt}"
done
cd "$here"
for set in bus-master orders-under-way drive-times missed-note hangs avic; do
  echo "== $set: did every processor of the machine go on by itself after the crash?"
  "$python" "$room/strict.py" "$set"
done
echo '== orders-under-way: what was open, and what still came into the memory'
"$python" "$room/undersum.py" orders-under-way | tee "$room/orders.txt"
echo '== bus-master: which devices could still write, and what changed'
"$python" "$room/dmasum.py" bus-master
echo '== avic: what the machine sent, and how much of it twice'
for file in avic/*/server-a/k2/v.log; do
  echo "$file: $(grep '^COUNT' "$file" | tail -n 1)"
done
echo '== the card, from the lines above'
"$python" - "$room/orders.txt" << 'PY'
import json, re, sys
text = open(sys.argv[1], encoding='utf-8').read()
seen = {True: [], False: []}
for part in text.split('=== ')[1:]:
    found = re.search(r'got its error ([\d.]+) s after the panic; speed after the panic (\d+) to (\d+) MB/s', part)
    seen['CONTROL' in part.splitlines()[0]].append([float(word) for word in found.groups()])
def fact(name, values, worst, unit):
    print('FACT ' + json.dumps({'id': name, 'value': sorted(values)[len(values) // 2], 'unit': unit, 'n': len(values), 'worst': worst,
                                'commit': 'none, the programs are in results/metal/rig', 'run': 'bash results/metal/check.sh'}))
left, taken = seen[True], seen[False]
fact('dead-card-takes-data-for', [row[0] for row in left], max(row[0] for row in left), 's')
fact('dead-card-takes-data-at', [row[2] for row in left], max(row[2] for row in left), 'MB/s')
fact('stopped-card-takes-data-for', [row[0] for row in taken], max(row[0] for row in taken), 's')
PY
echo '== shut-way: where the packets of the callers went'
"$python" "$room/shutway.py" shut-way
echo '== long-stay: what the server is after a comeback'
"$python" "$room/stay.py" long-stay/stay-1
echo '== cloud-init: who took the route away'
"$python" "$room/cloudinit.py" cloud-init
echo '== storage-memory: what the storage server keeps, and who asks for it'
"$python" "$room/storagememory.py" storage-memory
echo '== age: machines that had worked for hours when their server crashed'
"$python" "$room/age.py" age
echo '== login-again: when ssh answered again after a crash'
"$python" "$room/login.py" login-again
echo '== console-module: how three ordinary restarts ended'
"$python" "$room/restarts.py" console-module
