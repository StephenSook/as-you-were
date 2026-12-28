#!/usr/bin/env python3
"""theirs.py [commit]: how many of virtax's own Rust tests stand unchanged in our tree, and which do not.

It reads virtax/ at the import commit that docs/VIRTAX-IMPORT.md names and at the commit given (HEAD without one). A test
is a function with an attribute such as #[test] or #[tokio::test]. It is the same when its text is the same in the same
crate, apart from spaces. It ends with 1 when a test of virtax is gone, and with 2 when one of the two commits is not in
this clone. It says nothing of how the tests end."""
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEST = re.compile(r'^([ \t]*)#\[(?:\w+::)*test\b[^\n]*\]\s*\n(?:[ \t]*(?:#\[|//)[^\n]*\n)*[ \t]*(?:pub(?:\([^)]*\))?\s+)?'
                  r'(?:(?:async|unsafe)\s+)*fn\s+(\w+)', re.M)


def git(root, *words, given=None):
    return subprocess.run(['git', '-C', str(root), *words], input=given, stdout=subprocess.PIPE, check=True).stdout


def is_here(root, commit):
    """A clone made with --depth does not have the commit in which virtax came in."""
    return subprocess.run(['git', '-C', str(root), 'cat-file', '-e', f'{commit}^{{commit}}'], stderr=subprocess.DEVNULL).returncode == 0


def tests(text):
    """The name and the text of each test in a file, up to the brace that closes it."""
    for start in TEST.finditer(text):
        end = re.compile(rf'^{start[1]}\}}', re.M).search(text, start.end())
        yield start[2], ' '.join(text[start.start():end.end() if end else start.end()].split())


def crate(path):
    parts = path.split('/')
    return '/'.join(parts[1:3] if parts[1] in ('worker', 'control', 'ingress') else parts[1:2])


def every(root, commit):
    """(crate, name) -> [(file, text of the test)] of virtax/ at a commit."""
    names = git(root, 'ls-tree', '-r', '--name-only', commit, '--', 'virtax').decode().splitlines()
    names = [name for name in names if name.endswith('.rs')]
    data = git(root, 'cat-file', '--batch', given=''.join(f'{commit}:{name}\n' for name in names).encode())
    found, at = defaultdict(list), 0
    for name in names:
        head = data.index(b'\n', at)
        size = int(data[at:head].split()[2])
        for test, text in tests(data[head + 1:head + 1 + size].decode('utf-8', 'replace')):
            found[crate(name), test].append((name, text))
        at = head + size + 2
    return found


def main(argv, root=ROOT):
    commit = argv[0] if argv else 'HEAD'
    page = (root / 'docs/VIRTAX-IMPORT.md').read_text(encoding='utf-8')
    first = re.search(r'^Import commit: `([0-9a-f]{40})`', page, re.M)[1]
    for one in (first, commit):
        if not is_here(root, one):
            shallow = git(root, 'rev-parse', '--is-shallow-repository').strip() == b'true'
            print('theirs: this needs the full history: git fetch --unshallow' if shallow else f'theirs: there is no commit {one} here')
            return 2
    theirs = every(root, first)
    ours = every(root, commit)
    count, lines = Counter(), []
    for (where, test), copies in sorted(theirs.items()):
        now = [text for _, text in ours.get((where, test), [])]
        for path, text in copies:
            state = 'unchanged' if text in now else 'changed' if now else 'gone'
            count[state] += 1
            if state != 'unchanged':
                lines.append(f'{state}: {path}::{test}')
    print(*lines, sep='\n')
    total = sum(count.values())
    print(f"theirs: {total} Rust tests of virtax, {count['unchanged']} unchanged, {count['changed']} changed, "
          f"{count['gone']} gone; {sum(map(len, ours.values()))} in our tree")
    return 1 if count['gone'] or not total else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
