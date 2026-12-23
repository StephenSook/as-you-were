#!/usr/bin/env bash
# The licence of each part is the right one. virtax's core stays under its makers' licence also
# where we change it, what runs in the kernel is GPL-2.0-only, and the notice goes along.
set -euo pipefail
cd "${1:-$(dirname "${BASH_SOURCE[0]}")/..}"

python=$(command -v python3 || command -v python)
exec "$python" - <<'PY'
import re, subprocess, sys, tomllib
from pathlib import Path

NOTICE = 'Required Notice: Copyright (c) 2026 Azin Tech Operating Company B.V.'
CORE = 'PolyForm-Noncommercial-1.0.0 AND LicenseRef-Virtax-Small-Company-Exception'
faults = []

def git(*words):
    return subprocess.run(['git', '-c', 'core.quotePath=false', *words], check=True,
                          capture_output=True).stdout.decode('utf-8', 'replace')

def text(path):
    return Path(path).read_text(encoding='utf-8', errors='replace')

found = re.search(r'^Import commit: `([0-9a-f]{40})`', text('docs/VIRTAX-IMPORT.md'), re.M)
if not found:
    sys.exit('docs/VIRTAX-IMPORT.md names no import commit')
start = found.group(1)

for name in ('LICENSE', 'NOTICE'):
    if not Path(name).is_file() or NOTICE not in [line.strip() for line in text(name).splitlines()]:
        faults.append(f'{name} does not hold the line "{NOTICE}"')

# Against the files as they are now, committed or not.
changed = set(git('diff', '--name-only', '--no-renames', '--diff-filter=d', start, '--', 'virtax').splitlines())
changed |= set(git('ls-files', '--others', '--exclude-standard', '--', 'virtax').splitlines())
gone = set(git('diff', '--name-only', '--no-renames', '--diff-filter=D', start, '--', 'virtax').splitlines())
for path in sorted(changed | gone):
    if re.fullmatch(r'virtax/(LICENSE|NOTICE|REUSE\.toml|LICENSES/.*)', path):
        faults.append(f'{path} is changed: the terms of virtax are its makers\' to change')

def glob(pattern):
    out = ''
    for part in re.split(r'(\*\*|\*)', pattern):
        out += {'**': '.*', '*': '[^/]*'}.get(part, re.escape(part))
    return re.compile(out)

table = []
for entry in tomllib.loads(git('show', f'{start}:virtax/REUSE.toml'))['annotations']:
    paths = entry['path'] if isinstance(entry['path'], list) else [entry['path']]
    table.append(([glob(p) for p in paths], entry['SPDX-License-Identifier']))

def expected(path):  # the last entry that matches wins, as REUSE says
    licence = None
    for patterns, value in table:
        if any(p.fullmatch(path) for p in patterns):
            licence = value
    return licence

# Known answers, so that a table that is read wrongly cannot pass everything.
for path, want in (('worker/storage/src/lib.rs', CORE), ('worker/kernel/c/main.c', 'GPL-2.0-only'),
                   ('sdk/rust/src/lib.rs', 'Apache-2.0'), ('worker/kernel/c/abi.h', 'GPL-2.0-only OR MIT')):
    if expected(path) != want:
        faults.append(f'the table of virtax/REUSE.toml gives {path} the licence {expected(path)}, not {want}')

TAG = re.compile(r'SPDX-License-' r'Identifier:\s*([A-Za-z0-9.+() -]+?)\s*(?:\*/|-->|$)', re.M)
core = 0
for path in sorted(changed):
    licence = expected(path.removeprefix('virtax/'))
    core += licence == CORE
    now = set(TAG.findall(text(path)))
    had = subprocess.run(['git', 'show', f'{start}:{path}'], capture_output=True)
    before = set(TAG.findall(had.stdout.decode('utf-8', 'replace'))) if had.returncode == 0 else set()
    allowed = before if had.returncode == 0 else {licence}
    if now - allowed or before - now:
        faults.append(f'{path}: its licence lines say {sorted(now) or "nothing"}, the part it is in is {licence}')

# Ours: what runs in a kernel says GPL-2.0-only in the file, because the table here says Apache-2.0.
KERNEL = re.compile(r'MODULE_LICENSE\s*\(|#include\s*<linux/(module|init)\.h>|^\s*SEC\("|^use aya_ebpf', re.M)
ours = [p for p in git('ls-files', '--cached', '--others', '--exclude-standard', '--', ':!virtax', ':!LICENSES').splitlines()
        if Path(p).is_file()]
low = 0
for path in ours:
    if not re.search(r'\.(c|h|zig|S|rs)$', path):
        continue
    body = text(path)
    head = set(TAG.findall('\n'.join(body.splitlines()[:10])))
    kernel = bool(KERNEL.search(body))
    if not path.endswith('.rs'):
        low += 1
        if not head:
            faults.append(f'{path} has no SPDX licence line in its first 10 lines')
    if kernel and not head & {'GPL-2.0-only', 'GPL-2.0-only OR MIT'}:
        faults.append(f'{path} runs in the kernel and does not say GPL-2.0-only in its first 10 lines')

for path in [p for p in ours if p == 'README.md' or p.startswith(('docs/', 'site/'))]:
    for number, line in enumerate(text(path).splitlines(), 1):
        if re.search(r'open[ -]source', line, re.I):
            faults.append(f'{path}:{number}: virtax\'s core is source-available, not open source')

if len(ours) < 5:
    faults.append(f'only {len(ours)} files of ours seen, the check would prove nothing')

for fault in faults:
    print(fault)
print(f'licences: {len(changed)} changed virtax files ({core} core), {len(ours)} files of ours, {low} of them C, Zig or assembly')
sys.exit(1 if faults else 0)
PY
