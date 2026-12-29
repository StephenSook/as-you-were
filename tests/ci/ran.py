#!/usr/bin/env python3
"""ran.py <folder of logs> [commit]: which of virtax's own Rust tests passed in the suite jobs of one CI run, and which did not run.

The logs are those of the jobs "suite (...)", one file each, as GitHub gives them:
  gh api repos/StephenSook/as-you-were/actions/jobs/<id of the job>/logs > <folder>/<part>.log
The commit is the one of the run (HEAD without one). A test is looked up as theirs.py does: by its name, in the same crate.
ran.txt keeps what this said of the run that docs/TESTS.md names."""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import theirs  # noqa: E402

RUNNING = re.compile(r'Running (?:unittests )?\S+ \(target/debug/build/(virtax[\w-]*)/')
CHOSEN = re.compile(r'^suite [\w-]+: ((?:virtax[\w-]* \w+ ?)+)$')
PASSED = re.compile(r'\btest (\S+)(?: - should panic)? \.\.\. ok\b')
IGNORED = re.compile(r'#\[ignore\b')


def passes(text):
    """package -> how often each name of a test passed in one log."""
    found, package = defaultdict(Counter), None
    for line in text.splitlines():
        line = re.sub(r'^\S+Z |\x1b\[[0-9;]*m', '', line)
        if chosen := CHOSEN.match(line):
            package = chosen[1].split()[0]
        elif running := RUNNING.search(line):
            package = running[1]
        for test in PASSED.findall(line):
            found[package][test.split('::')[-1]] += 1
    return found


def folders(root, commit):
    """The package of each Cargo.toml of virtax/ -> its crate, named as theirs.py names it."""
    names = theirs.git(root, 'ls-tree', '-r', '--name-only', commit, '--', 'virtax').decode().splitlines()
    found = {}
    for name in names:
        if name.endswith('/Cargo.toml'):
            text = theirs.git(root, 'show', f'{commit}:{name}').decode()
            if package := re.search(r'^\[package\][^\[]*?^name = "([^"]+)"', text, re.M | re.S):
                found[package[1]] = theirs.crate(name)
    return found


def main(argv, root=theirs.ROOT):
    logs, commit = sorted(Path(argv[0]).glob('*.log')), argv[1] if len(argv) > 1 else 'HEAD'
    crates, seen = folders(root, commit), defaultdict(Counter)
    for log in logs:
        for package, names in passes(log.read_text(encoding='utf-8', errors='replace')).items():
            seen[crates[package]].update(names)
    page = (root / 'docs/VIRTAX-IMPORT.md').read_text(encoding='utf-8')
    every = theirs.every(root, re.search(r'^Import commit: `([0-9a-f]{40})`', page, re.M)[1])
    left = {line.split('\t')[2].split('::')[-1] for line in theirs.git(root, 'show', f'{commit}:tests/ci/left-out.txt').decode().splitlines()
            if line and not line.startswith('#')}
    rows = []
    for (crate, test), copies in every.items():
        for path, text in copies[seen[crate][test]:]:
            rows.append(('left out' if test in left else 'ignored' if IGNORED.search(text) else 'not built', path, test))
    total, why = sum(map(len, every.values())), Counter(row[0] for row in rows)
    print(f'{total - len(rows)} of {total} passed in {len(logs)} logs. {len(rows)} did not run: ' + ', '.join(f'{why[w]} {w}' for w in sorted(why)))
    print(*sorted('\t'.join(row) for row in rows), sep='\n')
    return 0 if logs and len(rows) < total else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
