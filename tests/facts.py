#!/usr/bin/env python3
# results/facts.json holds every measured number that a public text may name. It is made from the
# result files and never typed: a line "FACT {json}" in a file under results/ (but not results/early/,
# which holds what throwaway programs gave).
#   facts.py          writes results/facts.json again
#   facts.py check    fails when the file differs from what the result files say
import hashlib, json, sys
from pathlib import Path

WANTED = ('id', 'value', 'unit', 'n', 'worst', 'commit', 'run')


def read():
    found = {}
    for path in sorted(Path('results').rglob('*')):
        if not path.is_file() or path.name == 'facts.json' or 'early' in path.parts:
            continue
        text = path.read_text(encoding='utf-8', errors='replace')
        # The whole file, so that a sample that changes under an unchanged FACT line is seen too.
        digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
        for number, line in enumerate(text.splitlines(), 1):
            if not line.startswith('FACT '):
                continue
            where = f'{path.as_posix()}:{number}'
            try:
                fact = json.loads(line[5:])
            except ValueError as error:
                sys.exit(f'{where}: not JSON: {error}')
            if not isinstance(fact, dict) or sorted(fact) != sorted(WANTED):
                sys.exit(f'{where}: a fact has exactly these names: {", ".join(WANTED)}')
            name = fact.pop('id')
            if name in found:
                sys.exit(f'{where}: the fact {name} is already at {found[name]["source_line"]}')
            found[name] = dict(fact, source_line=where, source_sha256=digest)
    return found


text = json.dumps(read(), indent=2, sort_keys=True) + '\n'
target = Path('results/facts.json')
if sys.argv[1:] == ['check']:
    if not target.is_file() or target.read_text(encoding='utf-8') != text:
        sys.exit('results/facts.json differs from the result files: python3 tests/facts.py')
    print(f'facts: {len(json.loads(text))} facts, as the result files say')
else:
    target.write_text(text, encoding='utf-8', newline='\n')
