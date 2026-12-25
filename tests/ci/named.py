#!/usr/bin/env python3
# Each name in docs/DESIGN.md and docs/SECURITY.md has to be in the tree. A name is a word in backquotes:
#   path            a file or a folder. A folder of results/ must have a file in it.
#   path::name      a function, constant, type or test that this file defines, or one of the kinds and cases of a test
#   some_name       a word with a low line and no path: some file of code has to have it as a whole word
# Links to files of the tree are names as well. Everything else in backquotes (commands, places on a server) is not looked at.
# A paper with fewer names than its floor fails: then either the names or this reading of them are gone.
#   named.py [<root of the repository>]
import os, re, subprocess, sys
from pathlib import Path

FLOORS = {'docs/DESIGN.md': 90, 'docs/SECURITY.md': 60}
NOT_CODE = ('.md', '.txt', '.json', '.jsonl', '.log', '.html')
SPAN = re.compile(r'`([^`\n]+)`')
LINK = re.compile(r'\]\(([^)#\s]+)(?:#[^)\s]*)?\)')
WORD = re.compile(r'[A-Za-z]\w*_\w*\Z')
RUST = (r'^\s*(?:pub(?:\([\w: ]+\))?\s+)?(?:(?:default|const|async|unsafe|export|inline|extern(?:\s+"C")?)\s+)*'
        r'(?:fn|struct|enum|union|trait|type|const|static|mod)\s+(?:mut\s+)?{}\b')
DEFINED = {
    '.rs': RUST,
    '.zig': r'^\s*(?:pub\s+)?(?:(?:export|inline)\s+)*(?:fn|const|var)\s+{}\b',
    # A definition starts in the first column and does not end there, as a mere announcement does.
    '.c': r'^(?:#define\s+{0}\b|(?!\s|//|/\*|\*|#|typedef)[^;\n]*\b{0}\([^;\n]*$)',
    '.py': r'^\s*(?:async\s+)?(?:def|class)\s+{0}\b|^{0}\s*=',
    '.go': r'^func\s+(?:\([^)]*\)\s*)?{}\b',
    '.sh': r'^{0}\(\)|^\s*(?:[\w*-]+ ?\| ?)*{0}(?: ?\| ?[\w*-]+)*\)',
}
KINDS = re.compile(r'^\s*(?:\[[^\n]*\|\| )?kinds\+?=\(([^)]*)\)', re.M)
bad = []


def files():
    out = subprocess.run(['git', '-c', 'core.quotePath=false', 'ls-files', '--cached', '--others', '--exclude-standard'],
                         check=True, capture_output=True)
    return [path for path in out.stdout.decode('utf-8').splitlines() if Path(path).is_file()]


def read(path):
    return Path(path).read_text(encoding='utf-8', errors='replace')


def defines(path, name):
    text, kind = read(path), Path(path).suffix
    if '-' in name and kind in ('.rs', '.c'):
        # The name of a case or of a planted stop: a string, and not one in a comment.
        return re.search(r'^(?!\s*(?://|\*|/\*)).*"' + re.escape(name) + '"', text, re.M) is not None
    if kind == '.sh' and any(name in words.split() for words in KINDS.findall(text)):
        return True
    return kind in DEFINED and re.search(DEFINED[kind].format(re.escape(name)), text, re.M) is not None


def main():
    os.chdir(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[2])
    known = files()
    tops = {path.split('/')[0] for path in known if '/' in path}
    folders = {str(parent).replace('\\', '/') for path in known for parent in Path(path).parents}
    known = set(known)
    words = set()
    for path in known:
        if not path.endswith(NOT_CODE) and not path.startswith('results/'):
            words.update(re.findall(r'\b[A-Za-z]\w*_\w*', read(path)))

    for paper, floor in FLOORS.items():
        if paper not in known:
            bad.append(f'{paper} is not there')
            continue
        seen = {'path': set(), 'name in a file': set(), 'word': set()}
        for number, line in enumerate(read(paper).splitlines(), 1):
            where = f'{paper}:{number}'
            for link in LINK.findall(line):
                if '://' not in link:
                    target = os.path.normpath(os.path.join(os.path.dirname(paper), link)).replace('\\', '/')
                    seen['path'].add(target)
                    if target not in known and target not in folders:
                        bad.append(f'{where}: the link {link} leads to nothing')
            for span in SPAN.findall(line):
                path, both, name = span.partition('::')
                path = path.rstrip('/')
                if path.split('/')[0] in tops and re.fullmatch(r'[\w./@-]+', path) and ('/' in path or both):
                    seen['name in a file' if both else 'path'].add(span.rstrip('/'))
                    if path not in known and (both or path not in folders):
                        bad.append(f'{where}: there is no {path}')
                    elif both and not defines(path, name):
                        bad.append(f'{where}: {path} does not define {name}')
                elif WORD.match(span):
                    seen['word'].add(span)
                    if span not in words:
                        bad.append(f'{where}: no file of code has the word {span}')
        count = sum(map(len, seen.values()))
        print(f'named: {paper}: ' + ', '.join(f'{len(names)} x {kind}' for kind, names in seen.items()) + f', {count} in all')
        if count < floor:
            bad.append(f'{paper}: only {count} names found, there were at least {floor}')

    for line in bad:
        print(line)
    print(f'named: {len(bad)} wrong')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
