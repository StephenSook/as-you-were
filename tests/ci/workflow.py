#!/usr/bin/env python3
# Reads the workflow itself and says where it and our lists part. Run at the root of the repository.
#   jobs     tests/ci/jobs.txt, which merge-ok.sh asks for, names every job of the workflow, each part of
#            a matrix on its own, and nothing else.
#   commit   a job that builds or tests takes what GitHub would merge (no "ref:" for its checkout). Only
#            the jobs that read the commits of the branch take the branch's own tip.
#   facts    results/facts.json is read where main is in it: a branch can hold other facts than what GitHub would merge.
#   others   another workflow is left alone when no merge waits for all of it: it runs on no pull request and
#            no push to main, or only for its own paths (merge-ok.sh refuses its red checks when it ran).
#   secrets  secrets.yml has the search for keys that ci.yml has, job by job, for every other push and for each day. When both files run,
#            and which of their runs ends another one, stands here once more, word for word: who changes it has to change it twice.
#   tip      each job that reads the commits of the branch takes them at the commit of its run, and the search for keys has no condition.
# It reads the few shapes that ci.yml uses and refuses any other, so that nothing is passed over.
import re, sys
from itertools import zip_longest
from pathlib import Path

BEGINS = {'ci.yml': '''
name: ci
on:
  push:
    branches: [main, 'suite/**']
  pull_request:
permissions:
  contents: read
concurrency:
  group: ci-${{ github.ref == 'refs/heads/main' && 'main-' || '' }}${{ github.event_name == 'push' && github.sha || github.ref }}
  cancel-in-progress: true
env:
  COMMIT: ${{ github.event.pull_request.head.sha || github.sha }}
''', 'secrets.yml': '''
name: branch secrets
on:
  push:
    branches: ['**', '!main', '!suite/**']
    tags: ['**']
  schedule:
    - cron: '23 4 * * *'
permissions:
  contents: read
concurrency:
  group: branch-secrets-${{ github.ref }}-${{ github.sha }}
  cancel-in-progress: false
env:
  COMMIT: ${{ github.sha }}
'''}
HISTORY = {'history', 'secrets', 'secrets-part', 'secrets-tips', 'papers'}
folder = Path('.github/workflows')
others = sorted(p.name for p in folder.iterdir() if p.name != 'ci.yml')
for other in others:
    lines = (folder / other).read_text(encoding='utf-8').splitlines()
    if 'on:' not in lines:
        sys.exit(f'workflow: {other} has no line "on:" that this check can read')
    events, event = {}, None
    for line in lines[lines.index('on:') + 1:]:
        if line and not line.startswith(' ') and not line.startswith('#'):
            break
        found = re.fullmatch(r'  ([\w_]+):(.*)', line)
        if found:
            event = found.group(1)
            events[event] = found.group(2)
        elif event:
            events[event] += '\n' + line
    if 'pull_request' in events and not re.search(r'^\s+paths:', events['pull_request'], re.M):
        sys.exit(f'workflow: {other} runs on every pull request, and tests/ci/jobs.txt covers only ci.yml')
    push = events.get('push')
    if push is not None and not re.search(r'^\s+paths:', push, re.M):
        branches = re.search(r'branches: \[([^\]]*)\]', push)
        on_main = not branches
        for name in branches.group(1).split(',') if branches else []:
            # GitHub goes by the last word that fits.
            name = name.strip(' \'"')
            on_main = name in ('main', '*', '**') or on_main and name != '!main'
        if on_main:
            sys.exit(f'workflow: {other} runs on every push to main, and tests/ci/jobs.txt covers only ci.yml')


def jobs_of(file):
    lines = (folder / file).read_text(encoding='utf-8').splitlines()
    try:
        start = lines.index('jobs:')
    except ValueError:
        sys.exit(f'workflow: no line "jobs:" in {file}')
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
    begins = [line for line in lines[:start] if line.strip() and not line.lstrip().startswith('#')]
    for has, wants in zip_longest(begins, BEGINS[file].split('\n')[1:-1]):
        if has != wants:
            bad.append(f'workflow: {file} begins otherwise than this check wants: "{(has or "nothing").strip()}" and not "{(wants or "nothing").strip()}"')
            break
    return jobs


names, bad = [], []
jobs = jobs_of('ci.yml')
if 'secrets.yml' not in others:
    sys.exit('workflow: secrets.yml is gone, so no push to a branch has its search for keys')
search = jobs_of('secrets.yml')
for key in sorted({k for k in jobs if k.startswith('secrets')} | set(search)):
    if [line for line in jobs.get(key, []) if not line.startswith('    name:')] != [line for line in search.get(key, []) if not line.startswith('    name:')]:
        bad.append(f'workflow: the job {key} in secrets.yml is not the one of ci.yml')
    if any(re.match(r'    (if|env):|\s+-? ?(if|continue-on-error):', line) and line != '    if: always()' for line in jobs.get(key, [])):
        bad.append(f'workflow: the job {key} has a condition, may fail, or changes what its steps are told')
for key in sorted(HISTORY & set(jobs)):
    if sum('uses: actions/checkout@' in line for line in jobs[key]) != jobs[key].count('          ref: ${{ env.COMMIT }}'):
        bad.append(f'workflow: the job {key} does not read the commit of its run')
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
    if key in HISTORY and 'facts.json' in text:
        bad.append(f'workflow: job {key} reads facts.json of the tip of the branch, not of what would be merged')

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
beside = f'; beside ci.yml: {", ".join(others)}' if others else ''
print(f'workflow: {len(names)} jobs, all in tests/ci/jobs.txt; {", ".join(sorted(HISTORY))} read the branch tip{beside}')
