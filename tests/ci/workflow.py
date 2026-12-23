#!/usr/bin/env python3
# Reads the workflow itself and says where it and our lists part. Run at the root of the repository.
#   jobs     tests/ci/jobs.txt, which merge-ok.sh asks for, names every job of the workflow, each part of
#            a matrix on its own, and nothing else.
#   commit   a job that builds or tests takes what GitHub would merge (no "ref:" for its checkout). Only
#            the jobs that read the commits of the branch take the branch's own tip.
# It reads the few shapes that ci.yml uses and refuses any other, so that nothing is passed over.
import re, sys
from pathlib import Path

HISTORY = {'history', 'secrets', 'papers'}
folder = Path('.github/workflows')
files = sorted(p.name for p in folder.iterdir())
if files != ['ci.yml']:
    sys.exit(f'workflow: only ci.yml is read here, and {folder.as_posix()} holds {", ".join(files)}')
lines = (folder / 'ci.yml').read_text(encoding='utf-8').splitlines()
try:
    start = lines.index('jobs:')
except ValueError:
    sys.exit('workflow: no line "jobs:"')

jobs, key = {}, None
for line in lines[start + 1:]:
    found = re.fullmatch(r'  ([\w-]+):', line)
    if found:
        key = found.group(1)
        jobs[key] = []
    elif line.strip() and not line.lstrip().startswith('#'):
        if key is None or not line.startswith('    '):
            sys.exit(f'workflow: a line under "jobs:" that this check cannot read: {line.strip()}')
        jobs[key].append(line)

names, bad = [], []
for key, body in jobs.items():
    text = '\n'.join(body)
    if re.search(r'^    uses:|^\s+(include|exclude):', text, re.M):
        sys.exit(f'workflow: job {key} has a shape that this check cannot read')
    name = re.search(r'^    name: (.+)$', text, re.M)
    name = name.group(1).strip() if name else key
    matrix = re.search(r'^      matrix:\n((?:        .+\n?)+)', text, re.M)
    if re.search(r'^\s+matrix:', text, re.M):
        rows = matrix.group(1).splitlines() if matrix else []
        parts = re.fullmatch(r'        ([\w-]+): \[([^\]]+)\]', rows[0]) if len(rows) == 1 else None
        if not parts or f'${{{{ matrix.{parts.group(1)} }}}}' not in name:
            sys.exit(f'workflow: job {key} has a matrix that this check cannot read')
        word = f'${{{{ matrix.{parts.group(1)} }}}}'
        names += [name.replace(word, value.strip()) for value in parts.group(2).split(',')]
    else:
        names.append(name)
    if key not in HISTORY and re.search(r'^\s+ref:', text, re.M):
        bad.append(f'workflow: job {key} takes the tip of the branch, not what would be merged')

listed = [l.strip() for l in Path('tests/ci/jobs.txt').read_text(encoding='utf-8').splitlines()]
listed = [l for l in listed if l and not l.startswith('#')]
bad += [f'workflow: tests/ci/jobs.txt does not name the job {n}' for n in names if n not in listed]
bad += [f'workflow: tests/ci/jobs.txt names {n}, which is no job' for n in listed if n not in names]
if len(set(listed)) != len(listed):
    bad.append('workflow: tests/ci/jobs.txt names a job twice')
if not names:
    bad.append('workflow: no job was found')
if bad:
    sys.exit('\n'.join(bad))
print(f'workflow: {len(names)} jobs, all in tests/ci/jobs.txt; {", ".join(sorted(HISTORY))} read the branch tip')
