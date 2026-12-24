#!/usr/bin/env python3
# results/facts.json holds every measured number that a public text may name. It is made from the
# result files and never typed. A fact comes from one of two places:
#   a line "FACT {json}" in a file under results/, but not in results/early/ (what throwaway programs
#   gave) and not in results/superseded/ (what was set aside);
#   the recorded rounds in results/witness-checks/, which both judges in tests/rounds/ read again.
#   facts.py          writes results/facts.json again, and the run that it names beside it
#   facts.py check    fails when one of them differs from what the result files say, and when a table of
#                     facts in README.md or docs/ is not what facts.py would write
#   facts.py table    writes those tables again, between the two marks of each page that has them
import hashlib, json, subprocess, sys, tempfile
from pathlib import Path

WANTED = ('id', 'value', 'unit', 'n', 'worst', 'commit', 'run')
ROOT, TARGET = Path('results'), Path('results/facts.json')
ROUNDS = Path(__file__).with_name('rounds')


def read():
    found = {}
    for path in sorted(ROOT.rglob('*')):
        if not path.is_file() or path.name == 'facts.json' or {'early', 'superseded'} & set(path.parts):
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


MARKS = '<!-- made by tests/facts.py table -->', '<!-- end of what facts.py made -->'


def table():
    rows = ['| Fact | Value | Of how many | Worst | What ran |', '|---|---|---|---|---|']
    for name, fact in sorted(json.loads(TARGET.read_text(encoding='utf-8')).items()):
        cells = [name, f'{fact["value"]} {fact["unit"]}', fact['n'], '-' if fact['worst'] is None else fact['worst'], fact['run']]
        rows.append('| ' + ' | '.join(str(c).replace('|', '\\|') for c in cells) + ' |')
    return '\n'.join(rows)


def tables(check):
    """The blocks of the pages that carry the marks: compared, or written again."""
    for page in [Path('README.md'), *sorted(Path('docs').glob('*.md'))]:
        if not page.is_file():
            continue
        text = page.read_bytes().decode('utf-8').replace('\r\n', '\n')
        lines = text.split('\n')
        starts = [i for i, line in enumerate(lines) if line == MARKS[0]]
        ends = [i for i, line in enumerate(lines) if line == MARKS[1]]
        if not starts and not ends:
            continue
        if len(starts) != 1 or len(ends) != 1 or starts[0] > ends[0]:
            sys.exit(f'{page.as_posix()}: a table of facts needs its two marks, each once and in this order')
        new = '\n'.join([*lines[:starts[0] + 1], table(), *lines[ends[0]:]])
        if new == text:
            continue
        if check:
            sys.exit(f'{page.as_posix()}: its table of facts is not what facts.py writes: python3 tests/facts.py table')
        page.write_bytes(new.encode('utf-8'))


def main(check):
    lines = read()
    for kept in sorted({run.parents[1] for run in ROOT.glob('*/*/judged')} - {ROOT / 'superseded'}):
        if not (kept / 'again.txt').is_file():
            sys.exit(f'{kept.as_posix()} has crashes and no again.txt: python3 tests/rounds/again.py {kept.as_posix()}')
    if ROUNDS.is_dir():
        # By its full name, because the rounds use a part of tests/qemu.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from tests.rounds import record
        for made in sorted(ROOT.glob('bench-*/meta.json')):
            subprocess.run([sys.executable, ROUNDS / 'bench.py', '--check', '--run', made.parent.name],
                           check=True, timeout=30)
        # The lines of kept crashes say what the judges say, so both judges are asked again.
        for made in sorted(ROOT.glob('*/again.txt')):
            subprocess.run([sys.executable, ROUNDS / 'again.py', made.parent, '--check'],
                           check=True, timeout=180, stdout=subprocess.DEVNULL)
        with tempfile.TemporaryDirectory() as d:
            try:
                record.facts(ROOT, record.build(Path(d) / 'recheck'), lines, check)
            except (ValueError, OSError) as error:
                sys.exit(f'{error}: python3 tests/facts.py')
        return
    # selftest.sh tries this script in a repository without any rounds.
    if TARGET.is_file() and 'control-plain' in json.loads(TARGET.read_text(encoding='utf-8')):
        sys.exit('results/facts.json has facts of rounds, and tests/rounds is not there')
    text = json.dumps(lines, indent=2, sort_keys=True) + '\n'
    if check:
        if not TARGET.is_file() or TARGET.read_text(encoding='utf-8') != text:
            sys.exit('results/facts.json differs from the result files: python3 tests/facts.py')
        print(f'facts: {len(lines)} facts, as the result files say')
    else:
        TARGET.write_text(text, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['check'], ['table']):
        sys.exit('facts.py [check | table]')
    if sys.argv[1:] == ['table']:
        tables(False)
    else:
        main(bool(sys.argv[1:]))
        tables(bool(sys.argv[1:]))
