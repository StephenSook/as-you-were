#!/usr/bin/env python3
# Looks through every workflow for a step that can end green although something in it failed. Run at the
# root of the repository. It finds:
#   continue-on-error          anything but false
#   || true, || :, || exit 0, || echo, || printf      the failure is replaced by a success
#   set +e                     failures no longer end the step
#   0 | 2 | 3) in a case       more than one exit code is treated the same way
#   exit 0                     the step says success whatever came before
#   a | b                      in a step without "set -o pipefail" or "shell: bash", the code of a is lost
# tests/ci/green-allowed.txt names what is right: file, part of the line, why in three words or more.
# Tab separated.
import re, sys
from pathlib import Path

FOLDER = Path('.github/workflows')
ALLOWED = Path('tests/ci/green-allowed.txt')
IN_RUN = [
    (re.compile(r'\|\|\s*(?:true\b|:(?=\s|;|\)|$)|exit\s+0\b|echo\b|printf\b)'), 'a failure becomes a success'),
    (re.compile(r'\bset\s+\+[a-z]*e'), 'failures no longer end the step'),
    (re.compile(r'(?:^|\bin\s|;;)\s*\(?\s*\d+\s*(?:\|\s*\d+\s*)+\)'), 'several exit codes are treated the same way'),
    (re.compile(r'^\s*exit\s+0\s*$|[;&]\s*exit\s+0\b'), 'the step says success whatever came before'),
]
PIPE = re.compile(r'(?<![|>])\|(?![|&])')
STRINGS = re.compile(r"'[^']*'|\"[^\"]*\"")


def defaults(lines, indent):
    """The shell that "defaults: run: shell:" names at this indent among these lines, or none."""
    pattern = rf'^ {{{indent}}}defaults:\n {{{indent + 2}}}run:\n(?: {{{indent + 4},}}.*\n)*? {{{indent + 4}}}shell:\s*(\S+)'
    found = re.search(pattern, '\n'.join(lines) + '\n', re.M)
    return found.group(1) if found else None


def job_of(lines, at):
    """The lines of the job that holds line "at"."""
    heads = [i for i, l in enumerate(lines) if re.match(r'^  [\w-]+:\s*$', l)]
    start = max((i for i in heads if i < at), default=0)
    end = min((i for i in heads if i > at), default=len(lines))
    return lines[start:end]


def steps(lines):
    """Each run of a workflow: (whether its shell has pipefail, [(line number, text)])."""
    at = 0
    while at < len(lines):
        found = re.match(r'^(\s*)(- )?run:\s*(.*)$', lines[at])
        if not found:
            at += 1
            continue
        indent = len(found.group(1)) + len(found.group(2) or '')
        # "shell:" may stand before or after "run:" in the same step.
        first, last = at, at + 1
        while first > 0 and not lines[first].lstrip().startswith('- ') and lines[first].strip():
            first -= 1
        body = []
        if found.group(3).strip() in ('|', '|-', '>', '>-'):
            while last < len(lines) and (not lines[last].strip() or len(lines[last]) - len(lines[last].lstrip()) > indent):
                body.append((last + 1, lines[last]))
                last += 1
        else:
            body.append((at + 1, found.group(3)))
        end = last
        while end < len(lines) and lines[end].strip() and not lines[end].lstrip().startswith('- ') \
                and len(lines[end]) - len(lines[end].lstrip()) >= indent:
            end += 1
        own = [m.group(1) for l in lines[first:at] + lines[last:end]
               if (m := re.match(r'^\s*(?:- )?shell:\s*(.+?)\s*$', l))]
        shell = own[0] if own else defaults(job_of(lines, at), 4) or defaults(lines, 0)
        yield shell == 'bash', body
        at = last


files = sorted(FOLDER.glob('*.y*ml'))
if not files:
    sys.exit('green: no workflow, so the check would prove nothing')
allowed = []
for line in ALLOWED.read_text(encoding='utf-8').splitlines():
    if line and not line.startswith('#'):
        cells = line.split('\t')
        if len(cells) != 3 or not all(cells) or len(cells[2].split()) < 3:
            sys.exit(f'{ALLOWED.as_posix()}: a line is file, part of the line and why in three words or more: {line}')
        allowed.append(cells)
used, bad, seen = set(), [], 0


def report(path, number, line, why):
    fits = [i for i, (name, part, _) in enumerate(allowed) if name == path.name and part in line]
    if fits:
        used.update(fits)
    else:
        bad.append(f'{path.as_posix()}:{number}: {why}: {line.strip()}')


for path in files:
    lines = path.read_text(encoding='utf-8').splitlines()
    for number, line in enumerate(lines, 1):
        if re.match(r'^\s*(- )?continue-on-error:(?!\s*false\s*$)', line):
            report(path, number, line, 'a failed step counts as passed')
    for bash, body in steps(lines):
        seen += 1
        strict = bash or any(re.search(r'\bset\s+-[a-z]*o\s+pipefail', text) for _, text in body)
        for number, line in body:
            if line.lstrip().startswith('#'):
                continue
            bare = re.sub(r'=~\s*\S+', '=~', STRINGS.sub('""', line))
            for pattern, why in IN_RUN:
                if pattern.search(bare):
                    report(path, number, line, why)
            # "0 | 2)" is a pattern of a case, not a pipe.
            if not strict and PIPE.search(IN_RUN[2][0].sub('', bare)):
                report(path, number, line, 'the code of the program before the pipe is lost')

bad += [f'{ALLOWED.as_posix()}: "{part}" of {name} allows nothing' for i, (name, part, _) in enumerate(allowed)
        if i not in used and (FOLDER / name).is_file()]
if not seen:
    bad.append('green: no step with "run:" was found')
if bad:
    sys.exit('\n'.join(bad))
print(f'green: {len(files)} workflows, {seen} run steps, {len(used)} allowed lines')
