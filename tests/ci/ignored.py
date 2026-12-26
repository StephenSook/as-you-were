#!/usr/bin/env python3
# Every test of virtax that is marked as ignored: what it needs and where it runs here. Run at the root.
#   ignored.py            prints the list
#   ignored.py check      fails when tests/ci/virtax-ignored.txt says something else
# A line: package, file, test, where it runs, the reason that virtax gives. Where it runs is
# "root" or "kvm" (virtax-suite runs it, with root or with /dev/kvm) or "not run".
import re, subprocess, sys
from pathlib import Path

LIST = 'tests/ci/virtax-ignored.txt'
MARK = re.compile(r'#\[ignore(?:\s*=\s*"((?:[^"\\]|\\.)*)")?\s*\]', re.S)
# virtax's own check runs these with sudo, and says so in the reason.
ROOT = 'check runs it with sudo'
KVM = ('needs /dev/kvm', "reads this host's processor: needs KVM")


def files():
    out = subprocess.run(['git', '-c', 'core.quotePath=false', 'ls-files', '--cached', '--others',
                          '--exclude-standard', '--', 'virtax'], check=True, capture_output=True)
    return [Path(p) for p in out.stdout.decode('utf-8').splitlines() if p.endswith('.rs') and Path(p).is_file()]


def package(path):
    for folder in path.parents:
        manifest = folder / 'Cargo.toml'
        if manifest.is_file():
            name = re.search(r'^\[package\][^\[]*?^name\s*=\s*"([^"]+)"', manifest.read_text(encoding='utf-8'),
                             re.M | re.S)
            if name:
                return name.group(1)
    sys.exit(f'{path} belongs to no package')


def names(path, text, at, test):  # the test names behind a name that a macro fills in
    if not test.startswith('$'):
        return [test]
    macro = list(re.finditer(r'macro_rules!\s*(\w+)\s*\{\s*\(([^)]*)\)', text[:at]))
    if not macro:
        sys.exit(f'{path}: an ignored test whose name cannot be read')
    wants = re.findall(r'\$(\w+):', macro[-1].group(2))
    found = []
    for call in re.finditer(rf'^\s*{macro[-1].group(1)}!\s*[(\[{{]', text, re.M):
        words = text[call.end():].split(',')
        word = words[wants.index(test[1:])].strip(' \n)]};')
        if not re.fullmatch(r'\w+', word):
            sys.exit(f'{path}: an ignored test whose name cannot be read: {word!r}')
        found.append(word)
    if not found:
        sys.exit(f'{path}: the macro of an ignored test is never called')
    return found


def rows():
    found = []
    for path in files():
        text = path.read_text(encoding='utf-8')
        for mark in MARK.finditer(text):
            if text[text.rfind('\n', 0, mark.start()) + 1:mark.start()].lstrip().startswith('//'):
                continue
            test = re.compile(r'\bfn\s+(\$?\w+)').search(text, mark.end())
            if not test:
                sys.exit(f'{path}: an ignored test whose name cannot be read')
            reason = ' '.join((mark.group(1) or '').replace('\\\n', ' ').split())
            where = 'root' if ROOT in reason else 'kvm' if reason in KVM else 'not run'
            for name in names(path, text, mark.start(), test.group(1)):
                found.append('\t'.join((package(path), path.as_posix(), name, where,
                                        reason or 'virtax gives no reason')))
    return sorted(found)


# A test that returns early unless it is root says ok in the usual run and has checked nothing. Each one
# is named in tests/ci/as-root.txt (package, cargo's words, full name), and suite.sh runs it as root.
SILENT = re.compile(r'\bif\s+![\w:]*(?:geteuid\(\)\.is_root|\bis_root)\(\)\s*\{\s*return')


def silent():
    found = set()
    for path in files():
        text = path.read_text(encoding='utf-8')
        for early in SILENT.finditer(text):
            before = list(re.finditer(r'\bfn\s+(\w+)', text[:early.start()]))
            if not before:
                sys.exit(f'{path}: an early return for root outside of a function')
            found.add((package(path), before[-1].group(1)))
    return found


now = rows()
if not now:
    sys.exit('no ignored test found, so the list would prove nothing')
if sys.argv[1:] != ['check']:
    print('\n'.join(now))
    sys.exit()
kept = [line for line in Path(LIST).read_text(encoding='utf-8').splitlines() if line and not line.startswith('#')]
if kept != now:
    for line in sorted(set(now) - set(kept)):
        print('not in the list:', line)
    for line in sorted(set(kept) - set(now)):
        print('in the list, but not in virtax:', line)
    sys.exit(f'{LIST} is out of date: python3 tests/ci/ignored.py')
packages = {m.group(1) for p in Path('virtax').rglob('Cargo.toml')
            for m in [re.search(r'^\[package\][^\[]*?^name\s*=\s*"([^"]+)"', p.read_text(encoding='utf-8'), re.M | re.S)] if m}
unknown = [n for n in Path('tests/ci/virtax-no-tests.txt').read_text(encoding='utf-8').split() if n not in packages]
if unknown:
    sys.exit(f'tests/ci/virtax-no-tests.txt names what is no package of virtax: {", ".join(unknown)}')
named = [line.split('\t') for line in Path('tests/ci/as-root.txt').read_text(encoding='utf-8').splitlines()
         if line and not line.startswith('#')]
named = {(row[0], row[-1].split('::')[-1]) for row in named}
for crate, test in sorted(silent() - named):
    print(f'{test} of {crate} returns early unless it is root, and tests/ci/as-root.txt does not name it')
for crate, test in sorted(named - silent()):
    print(f'tests/ci/as-root.txt names {test} of {crate}, which returns early nowhere')
if named != silent():
    sys.exit('tests/ci/as-root.txt is out of date')
count = {where: sum(line.split('\t')[3] == where for line in now) for where in ('root', 'kvm', 'not run')}
print(f'ignored: {len(now)} tests of virtax, {count["root"]} run with root, {count["kvm"]} with /dev/kvm, '
      f'{count["not run"]} not run')
