#!/usr/bin/env python3
# Holds what we say against what the repository holds.
#   CLAIMS.md   each PROVEN claim has its code (file and marker), its test and its result file
#   the texts   a line with a measured number names its fact, <!-- fact: id -->, and the number is that
#               fact's in results/facts.json, in its unit; a sentence of a claim that is not PROVEN
#               stays out of them; a text may say instead <!-- not a result: why -->, why in three words or
#               more, and the report counts both. Such a mark covers the text before it, back to the mark before
#   our code    no stand-in on the path of a real run, no result of a command thrown away without why
# tests/claims-allowed.txt names lines with such a word that are right: path, part of the line, why.
#   claims.py --list <branch or folder>   each line with a measured number that has no right mark yet,
#                                         and the facts that hold the same number. It writes nothing.
import json, os, re, subprocess, sys
from pathlib import Path

STATES = ('PROVEN', 'EARLIER', 'SPIKE', 'CUT')
UNPUBLISHED = 'raw files not published'
# "all", "every", "each" or a number word beside crash, round or server needs a fact in which all n did.
# A measured number: with a unit of measurement, or "N of M".
MEASURED = re.compile(r'(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s?((?:ms|s|seconds?|milliseconds?|microseconds?|nanoseconds?|us|ns|'
                      r'minutes?|hours?|TiB|GiB|MiB|KiB|TB|GB|MB|KB|bytes?|%|rounds?|crashes|times|pages)'
                      r'(?:/[A-Za-z]+)?)(?![\w-])')
# A count of these may be the n of a fact: "over 7 rounds".
COUNTS = ('round', 'crash', 'time', 'page')
SAME = {'second': 's', 'millisecond': 'ms', 'microsecond': 'us', 'nanosecond': 'ns', 'crashe': 'crash'}
NAMES_FACTS = re.compile(r'<!-- fact: ([\w.-]+(?:\s*,\s*[\w.-]+)*) -->')
OF = re.compile(r'(?<![\w.])(\d[\d,]*) of (\d[\d,]*)(?![\w])')
# A claim about how many times, said without a digit: "after all six crashes", "after every crash".
WORDS = 'two three four five six seven eight nine ten eleven twelve'.split()
QUANTIFIED = re.compile(rf'\b(?:(?:all|every|each|{"|".join(WORDS)})\s+)(?:(?:of\s+)?(?:the|our|my|these|those|its|their)\s+|(?<=all\s)of\s+|(?<=each\s)of\s+)?'
                        rf'(?:({"|".join(WORDS)})\s+)?(?:(?:counted|judged|real|recorded|planted)\s+)?'
                        r'(?:crash(?:es)?|rounds?|servers?)(?![\w/-]|\.\w)', re.I)
# A fact with one of these units counts how many of n went well.
COUNTED = re.compile(r'(of|rounds|crashes|jobs|tests) ')
NOT_A_RESULT = re.compile(r'<!-- not a result: (?:[^\s>]+\s+){2,}[^\s>][^>]*-->')
MARK = re.compile(f'{NAMES_FACTS.pattern}|{NOT_A_RESULT.pattern}')
CODE = ('.rs', '.c', '.h', '.zig', '.py', '.sh', '.ts', '.js')
STAND_IN = re.compile(r'\b(mock\w*|fake\w*|stub\w*|fixtures?|dry.?run)\b', re.I)
THROWN = re.compile(r'\blet _ =|\|\| true\b|^(?![^=]*=)(?!\s*return\b).*\.ok\(\);\s*$')
WHY = re.compile(r'(?://|#|/\*)\s*ignored: \S')
bad = []
# A branch or commit to read in place of the files here (--list).
AT = None


def files():
    if AT:
        out = subprocess.run(['git', '-c', 'core.quotePath=false', 'ls-tree', '-r', '--name-only', AT],
                             check=True, capture_output=True)
        return out.stdout.decode('utf-8').splitlines()
    out = subprocess.run(['git', '-c', 'core.quotePath=false', 'ls-files', '--cached', '--others', '--exclude-standard'],
                         check=True, capture_output=True)
    return [p for p in out.stdout.decode('utf-8').splitlines() if Path(p).is_file()]


def read(path):
    if AT:
        out = subprocess.run(['git', 'show', f'{AT}:{path}'], check=True, capture_output=True)
        return out.stdout.decode('utf-8', 'replace')
    return Path(path).read_text(encoding='utf-8', errors='replace')


def claims():
    rows = []
    for number, line in enumerate(read('CLAIMS.md').splitlines(), 1):
        if not line.startswith('|') or re.match(r'\|[\s:|-]+\|$', line):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if cells[0] == 'id':
            continue
        if len(cells) != 7:
            bad.append(f'CLAIMS.md:{number}: {len(cells)} cells, wanted 7')
            continue
        rows.append(dict(zip(('id', 'sentence', 'file', 'marker', 'test', 'result', 'state'), cells), line=number))
    return rows


def check_claim(row):
    where = f'CLAIMS.md:{row["line"]}: claim {row["id"]}'
    state = row['state']
    if state not in STATES:
        bad.append(f'{where}: state "{state}" is none of {", ".join(STATES)}')
        return
    if row['file'] != '-':
        if not Path(row['file']).is_file():
            bad.append(f'{where}: no file {row["file"]}')
        elif row['marker'] == '-' or row['marker'] not in read(row['file']):
            bad.append(f'{where}: the marker "{row["marker"]}" is not in {row["file"]}')
    if row['test'] != '-':
        path, _, name = row['test'].partition('::')
        if not Path(path).is_file() or not name or name not in read(path):
            bad.append(f'{where}: the test {row["test"]} is not there')
    result = row['result']
    if state == 'PROVEN':
        if row['file'] == '-' or row['test'] == '-':
            bad.append(f'{where}: PROVEN needs its code and its test')
        if not (result.startswith('results/') and not result.startswith('results/early/') and Path(result).is_file()):
            bad.append(f'{where}: PROVEN needs a result file under results/, not "{result}"')
    elif state != 'CUT':
        if result != UNPUBLISHED and not (result.startswith('results/early/') and Path(result).is_file()):
            bad.append(f'{where}: a file under results/early/ or "{UNPUBLISHED}", not "{result}"')


def unit_of(word):
    """One name for a unit: "seconds" and "s", "rounds continued" and "rounds"."""
    word = (word.split() or [''])[0]
    if len(word) > 2 and word.endswith('s') and '/' not in word:
        word = word[:-1]
    return SAME.get(word, word)


def digits(value):
    """One spelling for a number: "2,804", "2804" and the 2804.0 of a fact."""
    return str(value).replace(',', '').removesuffix('.0')


def counts(fact):
    return bool(COUNTED.match(fact['unit']))


def check_words(where, text, names, facts):
    """"all", "every", "each" and a number word beside crash, round or server: only where all of them did."""
    for match in QUANTIFIED.finditer(text):
        said = [w.lower() for w in match.group(0).split() if w.lower() in WORDS]
        number = WORDS.index(said[-1]) + 2 if said else None
        if not names:
            bad.append(f'{where}: "{match.group(0)}" names no fact: <!-- fact: id -->')
        elif not any(counts(f) and digits(f['value']) == digits(f['n']) and number in (None, int(f['n']))
                     for f in (facts[n] for n in names if n in facts)):
            bad.append(f'{where}: "{match.group(0)}" is not in the fact {", ".join(names)}: all of its n, '
                       'and that many (results/facts.json)')


def held(line):
    """The line without what its "not a result" marks cover: a number that names its fact is held against it, also beside one."""
    kept, start = [], 0
    for mark in MARK.finditer(line):
        if not NOT_A_RESULT.fullmatch(mark.group(0)):
            kept.append(line[start:mark.end()])
        start = mark.end()
    return ''.join([*kept, line[start:]])


def check_numbers(where, text, facts):
    # The "6 crashes" of "5 of 6 crashes" is part of the share, which is held against the fact as one.
    of = {m.start(2) for m in OF.finditer(text)}
    found = [(m.group(1), m.group(2), None) for m in MEASURED.finditer(text)
             if not (m.start(1) in of and unit_of(m.group(2)) in COUNTS)]
    found += [(m.group(1), None, m.group(2)) for m in OF.finditer(text)]
    # A line may carry a mark behind each number.
    named = NAMES_FACTS.findall(text)
    names = [n.strip() for mark in named for n in mark.split(',')]
    bad.extend(f'{where}: there is no fact {n} in results/facts.json' for n in names if n not in facts)
    check_words(where, text, names, facts)
    # A number of tries that did not all go well is said as "value of n" and in no other way.
    short = [facts[n] for n in names if n in facts and counts(facts[n]) and digits(facts[n]['value']) != digits(facts[n]['n'])]
    for first, unit, whole in found:
        shown = f'{first} of {whole}' if whole else f'{first} {unit}'
        if not named:
            bad.append(f'{where}: the number {shown} names no fact: <!-- fact: id -->')
            continue
        fits = False
        for fact in (facts[n] for n in names if n in facts):
            measured = [digits(fact['value']), digits(fact['worst'])]
            if whole:
                fits |= digits(first) in measured and digits(whole) == digits(fact['n'])
            elif not (unit_of(unit) in COUNTS and any(digits(first) in (digits(f['value']), digits(f['n'])) for f in short)):
                fits |= digits(first) in measured and unit_of(unit) == unit_of(fact['unit'])
                fits |= unit_of(unit) in COUNTS and digits(first) == digits(fact['n'])
        if not fits:
            bad.append(f'{where}: the number {shown} is not in the fact {", ".join(names)} (results/facts.json)')


def texts_of(everything):
    return [p for p in everything if p == 'README.md' or (p.startswith('docs/') and p.endswith('.md'))
            or (p.startswith('site/') and p.endswith('.html') and '/tests/' not in p)]


def show_list(where):
    global AT
    if Path(where).is_dir():
        os.chdir(where)
    else:
        AT = where
    facts = json.loads(read('results/facts.json'))
    count = 0
    for path in texts_of(files()):
        for number, line in enumerate(read(path).splitlines(), 1):
            text = held(line)
            before = len(bad)
            check_numbers('', text, facts)
            if len(bad) == before:
                continue
            count += 1
            print(f'{path}:{number}: {line.strip()}')
            found = [m.group(1) for m in MEASURED.finditer(text)] + [m.group(1) for m in OF.finditer(text)]
            for value in found:
                same = [f'{name} ({fact["unit"]})' for name, fact in facts.items()
                        if digits(value) in (digits(fact['value']), digits(fact['worst']), digits(fact['n']))]
                print(f'    the same number as {value}: {", ".join(same)}' if same else f'    no fact has {value}')
    print(f'claims: {count} lines to mark, in {where}')


if sys.argv[1:2] == ['--list'] and len(sys.argv) == 3:
    show_list(sys.argv[2])
    sys.exit()
if sys.argv[1:]:
    sys.exit('claims.py [--list <branch or folder>]')

everything = files()
rows = claims()
if not rows:
    sys.exit('CLAIMS.md holds no claim, so the check would prove nothing')
ids = [r['id'] for r in rows]
bad += [f'CLAIMS.md: the id {i} is there twice' for i in sorted(set(ids)) if ids.count(i) > 1]
for row in rows:
    check_claim(row)

facts = json.loads(read('results/facts.json'))
texts = texts_of(everything)
if 'README.md' not in texts:
    sys.exit('README.md was not seen, so the check would prove nothing')
named = chosen = 0
for path in texts:
    body = read(path)
    for number, line in enumerate(body.splitlines(), 1):
        chosen += bool(NOT_A_RESULT.search(line))
        text = held(line)
        if NAMES_FACTS.search(text) and (MEASURED.search(text) or OF.search(text)):
            named += 1
        before = len(bad)
        check_numbers(f'{path}:{number}', text, facts)
        if '<!-- not a result' in text and len(bad) > before:
            bad.append(f'{path}:{number}: "not a result" needs a reason of three words or more')
    flat = ' '.join(body.split())
    bad += [f'{path}: says claim {r["id"]}, which is {r["state"]} and not PROVEN'
            for r in rows if r['state'] != 'PROVEN' and ' '.join(r['sentence'].split()) in flat]
for row in rows:
    if row['state'] == 'PROVEN':
        check_numbers(f'CLAIMS.md:{row["line"]}', row['sentence'], facts)

# Our own code on the path of a real run: not virtax's, not a test. The folders under tests/ hold what a
# real run uses (./try starts tests/qemu/try.py), except tests/ci/. The scripts directly in tests/ are the
# repository's own checks. A folder test/ or tests/ further down, and a file named as a test, hold tests.
def is_test(path):
    *folders, name = path.split('/')
    return bool(folders == ['tests'] or folders[:2] == ['tests', 'ci'] or {'test', 'tests'} & set(folders[1:])
                or re.search(r'^test_|_test\.|^conftest\.py$|^selftest\.|^servertest\.|\.(test|spec)\.[tj]s$', name))


ours = [p for p in everything if not p.startswith('virtax/')
        and (p.endswith(CODE) or ('.' not in Path(p).name and read(p).startswith('#!')))
        and not is_test(p)]
ALLOWED = Path('tests/claims-allowed.txt')
allowed = []
for line in ALLOWED.read_text(encoding='utf-8').splitlines() if ALLOWED.is_file() else []:
    if line and not line.startswith('#'):
        cells = line.split('\t')
        if len(cells) != 3 or not all(cells):
            sys.exit(f'{ALLOWED.as_posix()}: a line is path, part of the line and why, with tabs: {line}')
        allowed.append(cells)
used = set()
for path in ours:
    before = ''
    for number, line in enumerate(read(path).splitlines(), 1):
        fits = [i for i, (where, part, _) in enumerate(allowed) if where == path and part in line]
        if STAND_IN.search(line) and fits:
            used.update(fits)
        elif STAND_IN.search(line):
            bad.append(f'{path}:{number}: a stand-in on the path of a real run: {line.strip()}')
        if THROWN.search(line) and not (WHY.search(line) or WHY.search(before)):
            bad.append(f'{path}:{number}: a result is thrown away without "ignored: why": {line.strip()}')
        before = line

# A file that is not here yet (another part of the work) may be named already.
bad += [f'{ALLOWED.as_posix()}: "{part}" of {where} allows nothing' for i, (where, part, _) in enumerate(allowed)
        if i not in used and Path(where).is_file()]

print(f'claims: {named} lines with a number name a fact, {chosen} are marked not a result')
if bad:
    print('\n'.join(bad))
    sys.exit(1)
proven = sum(r['state'] == 'PROVEN' for r in rows)
print(f'claims: {len(rows)} claims, {proven} PROVEN; read {len(texts)} texts and {len(ours)} files of our code')
