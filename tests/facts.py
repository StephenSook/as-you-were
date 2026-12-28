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
import hashlib, json, re, subprocess, sys, tempfile
from pathlib import Path

WANTED = ('id', 'value', 'unit', 'n', 'worst', 'commit', 'run')
ROOT, TARGET = Path('results'), Path('results/facts.json')
ROUNDS = Path(__file__).with_name('rounds')
# Who counts the crashes of a folder and writes its again.txt.
COUNTS = {'stock': 'stock_judge.py', 'k3s': 'k3s_judge.py'}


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


def bound(n):
    """After n of n that went well the true failure rate is at most 1 - 0.05^(1/n), here in percent, with 95% confidence."""
    value = float(f'{100 * (1 - 0.05 ** (1 / n)):.2g}')
    return int(value) if value.is_integer() else value


def objects_again(folder):
    """Whether each network object of a round was there again. Where none was seen, none came back."""
    said = (folder / 'counted.txt').read_text().strip()
    return bool(re.match(r'([1-9]\d*) objects before, \1 after, 0 gone, 0 new$', said))


def went_on(folder):
    """Whether each connection of a round in results/net went on. One that did not has the text of its error in "held". Where
    none was held, asked or heard, none went on."""
    text = (folder / 'ends.txt').read_text(encoding='utf-8')
    ends = json.JSONDecoder().raw_decode(text, text.index('{'))[0]
    held, stream = list(ends['held'].values()), ends['stream']
    kinds = [ends[key] if isinstance(ends[key], list) else [ends[key]] for key in ('opened_last', 'udp')]
    if not (held and stream['numbers'] and all(stream['numbers']) and all(sum(row['asked'] for row in rows) for rows in kinds)):
        return False
    return all(one is True for one in held) and not stream['wrong'] and all(
        not row['wrong'] and row['asked'] == row.get('went_on', row.get('answered')) for rows in kinds for row in rows)


def counted(found):
    """The rows of the table "What N of N shows" in docs/DESIGN.md, counted from the raw files of their rounds."""
    def rate(name, n, source, cell=None):
        kept = {k: source[k] for k in ('commit', 'run', 'source_line', 'source_sha256')}
        found[name] = dict(kept, value=bound(n), n=n, worst=bound(cell or n), unit='%')

    def add(name, good, n, what, commit, run, folders, cell=None):
        files = [p for folder in folders for p in sorted(folder.rglob('*')) if p.is_file()]
        digest = hashlib.sha256()
        for path in files:
            for part in (path.as_posix().encode('utf-8'), path.read_bytes()):
                digest.update(len(part).to_bytes(8, 'big') + part)
        source = dict(commit=commit, run=run, source_line=f'{files[0].as_posix()}:1', source_sha256=digest.hexdigest())
        found[name] = dict(source, value=good, n=n, worst=good, unit=what)
        if good == n:
            rate(f'{name}-bound', n, source, cell)

    def judged(words, pattern):
        said = subprocess.run([sys.executable, '-I', *words], capture_output=True, text=True, timeout=180).stdout
        hit = re.search(pattern, said, re.M)
        if not hit:
            sys.exit(f'facts.py: {words[0].as_posix()} does not say what was counted:\n{said}')
        return [int(x) for x in hit.groups()]

    def tree(path):
        hit = re.search(r'\btree"?:? "?([0-9a-f]{40})', path.read_text(encoding='utf-8'))
        return f'tree {hit[1]}' if hit else 'not recorded'

    folders = sorted(ROOT.glob('crash-1/1-quiet-*'))
    n, good = judged([ROUNDS / 'cpu/count.py', *folders], r'^1-quiet: (\d+) rounds, (\d+) as it has to be')
    add('counted-quiet-machine', good, n, 'of the rounds: a quiet machine with one processor went on',
        tree(ROOT / 'crash-1/where.txt'), 'bash tests/rounds/cpu.sh check results/crash-1', folders)

    folders = [ROOT / f'net/network-{i}' for i in (1, 2, 3)]
    add('counted-network-objects', sum(map(objects_again, folders)), len(folders),
        'of the rounds: every network object was there again', 'not recorded', 'bash tests/rounds/network.sh', folders)

    folders = [ROOT / f'net/callers-{i}' for i in (1, 2, 3)]
    add('counted-callers', sum(map(went_on, folders)), len(folders), "of the rounds: callers' connections went on",
        'not recorded', 'results/net/README.md, Connections of callers from outside', folders)

    # The stops with nothing taken away: ten cells, one for a moment and a kind of access.
    cells = {}
    for when, access, taken, made in re.findall(r'^stopped (\w+) (\w+) (\w+) \d+ made (\d+)$',
                                                (ROOT / 'stops/stops.txt').read_text(encoding='utf-8'), re.M):
        if taken == 'Nothing':
            cells.setdefault((when, access), []).append(made == '1')
    if len(cells) != 10 or len({len(cell) for cell in cells.values()}) != 1:
        sys.exit('results/stops/stops.txt: not ten cells of one size')
    every = [made for cell in cells.values() for made in cell]
    add('counted-stops', sum(every), len(every), 'of the stops: the access was made once',
        tree(ROOT / 'stops/meta'), 'bash tests/rounds/stops.sh 20', [ROOT / 'stops'], len(every) // 10)

    # The raw lines of the thousand crashes carry their own fact; only its bound is counted here.
    rate('module-crash-busy-bound', found['module-crash-busy']['n'], found['module-crash-busy'])

    folders = [ROOT / f'state-{i}' for i in (4, 1, 2)]
    good = n = 0
    for folder in folders:
        machines = int(re.search(r'^(\d+) machines, seed ', (folder / 'where.txt').read_text(), re.M)[1])
        total = r'^(\d+) records, \d+ bytes compared, (\d+) differ$'
        records, differ = map(int, re.search(total, (folder / 'compared.txt').read_text(), re.M).groups())
        spoiled = int(re.search(total, (folder / 'CONTROL.txt').read_text(), re.M)[2])
        n += machines
        # Two looks after each of four stops of a machine. The control has to see its changed bytes.
        good += machines if records == machines * 8 and differ == 0 and spoiled > 0 else 0
    add('counted-state', good, n, 'of the machines: our reading was what virtax saved', tree(folders[0] / 'where.txt'),
        'bash tests/rounds/state.sh check results/state-4', folders)

    folders = [ROOT / f'plain-0.1.19-{i}' for i in (1, 2, 3)]
    n, good = judged([ROUNDS / 'plain.py', 'check', *folders],
                     r'^(\d+) rounds with virtax v0\.1\.19: (\d+) lost everything')
    add('counted-plain-0.1.19', good, n, 'of the rounds: unchanged virtax v0.1.19 lost the machine',
        tree(folders[0] / 'meta.json'), 'bash tests/rounds/plain.sh check results/plain-0.1.19-1', folders)

    folders = [*sorted(ROOT.glob('crash-busy-1/2-busy-*')), *sorted(ROOT.glob('crash-controls-1/2-busy-*'))]
    said = subprocess.run([sys.executable, '-I', ROUNDS / 'cpu/count.py', *folders],
                          capture_output=True, text=True, timeout=180).stdout
    # A round in which the machine went on has lines of its program from after the crash.
    good = sum(int(x) > 0 for x in re.findall(r'"lines_after": (\d+)', said))
    add('counted-busy-went-on', good, len(folders), 'of the rounds: a machine with two busy processors went on',
        tree(ROOT / 'crash-busy-1/where.txt'), 'bash tests/rounds/cpu.sh check results/crash-busy-1', folders)

    # Packed series: count.txt says what became of each round, and tests/rounds/test_processors.py counts them again.
    def packed(folder):
        of = {}
        for line in (folder / 'count.txt').read_text(encoding='utf-8').splitlines():
            if re.fullmatch(r'[a-z]+(-[a-z]+)*(-\d+)?', line):
                of[line] = rounds = []
            elif (verdict := line.partition(' ')[0]) in ('RIGHT', 'WRONG', 'INVALID', 'INCOMPLETE'):
                rounds.append((verdict, 'the round was broken off' in line, line.split()[1].startswith('CONTROL-')))
        return of

    processors = ROOT / 'processors'
    of = packed(processors)
    for name, series, what, cell in (
            ('places', ('one-1', 'one-2'), 'one processor went on, crashed at one of 15 places in KVM', 2),
            ('places-two', ('two-1', 'two-2'), 'two processors went on, crashed at one of 15 places in KVM', 2),
            ('interrupt', ('interrupt',), 'one processor went on after a panic in an interrupt', None),
            ('timer-taken', ('apart',), "two processors went on, crashed while KVM took the timer's interrupt", None)):
        # One that was broken off before its crash says nothing about a crash.
        ended = [verdict for one in series for verdict, broken_off, _ in of[one] if not broken_off]
        add(f'counted-{name}', ended.count('RIGHT'), len(ended), f'of the rounds: a machine with {what}',
            'the trees that results/processors names', 'the commands in results/processors/README.md',
            [processors, *([ROOT / 'traps-below/after-a-crash'] if series == ('apart',) else [])], cell)

    # The same for results/registers and results/kernels, by tests/rounds/test_registers.py. A control is no crash that counts.
    held = 'each register of the machine held an odd value, and came back with it'
    for name, page, series, what in (
            ('registers', 'registers', ('places', 'chance', 'replays-one', 'replays-two'), held),
            ('registers-qemu-11.0.3', 'registers', ('shadow-stacks',), f'{held}, those of shadow stacks among them, under QEMU 11.0.3'),
            ('registers-qemu-11.1.4', 'registers', ('shadow-stacks-2', 'shadow-replays-2', 'shadow-nmi'),
             f'{held}, those of shadow stacks among them, under QEMU 11.1.4'),
            ('kernel-44', 'kernels', ('places-44',), 'a machine went on whole on Linux 7.0.0-44-generic'),
            ('kernel-617', 'kernels', ('places-617', 'places-617-rest', 'replays-617'), 'a machine went on whole on Linux 6.17.0-42-generic')):
        all_of = packed(ROOT / page)
        ended = [verdict for one in series for verdict, broken_off, control in all_of.get(one, []) if not (broken_off or control)]
        add(f'counted-{name}', ended.count('RIGHT'), len(ended), f'of the rounds: {what}', f'the trees that results/{page} names',
            f'the commands in results/{page}/README.md', [ROOT / page])

    def same_boot(folder):
        at = float((folder / 'crash.txt').read_text().split()[1])
        rows = [line.split() for line in (folder / 'heard.txt').read_text().splitlines()]
        before = {r[3] for r in rows if float(r[1]) < at and r[3] != 'silence'}
        after = {r[3] for r in rows if float(r[1]) > at and r[3] != 'silence'}
        return len(before) == 1 and after == before

    folders = [ROOT / f'net/late-wait-{i}' for i in (1, 2, 3)]
    add('counted-late-wait-boot', sum(map(same_boot, folders)), len(folders),
        'of the rounds: new callers got the boot ID from before', 'not recorded', 'bash tests/rounds/late.sh', folders)

    # The sizes of virtax' packet tables, each table by its name, out of what the server said.
    tables = ROOT / 'net/tables/tables.txt'
    sizes = {name: int(bytes_) for bytes_, name in
             re.findall(r'^(\d+) bytes for \d+ entries: (\w+)$', tables.read_text(encoding='utf-8'), re.M)}
    source = {k: found['network-tables'][k] for k in ('commit', 'run', 'source_line', 'source_sha256')}
    for name, what, among in (('nodes', 'the connections of nodes', ['VIRTAX_BY_NODES']),
                              ('nets', 'the nets', ['VIRTAX_NETS']),
                              ('connections', 'each of the kinds of connections',
                               ['VIRTAX_ANSWERS', 'VIRTAX_ENTERED', 'VIRTAX_FLOWS', 'VIRTAX_OPENED']),
                              ('seen', 'when a machine was last heard', ['VIRTAX_SEEN'])):
        made = {round(sizes[table] / 1e6) for table in among}
        if len(made) != 1:
            sys.exit(f'facts.py: {tables.as_posix()}: the tables of {what} are not of one size')
        found[f'network-table-{name}'] = dict(source, value=made.pop(), n=len(among), worst=None, unit=f'MB for {what}')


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
    crashes = {run.parents[1] for run in ROOT.glob('*/*/judged')} | {ROOT / name for name in COUNTS if (ROOT / name).exists()}
    for kept in sorted(crashes - {ROOT / 'superseded'}):
        if not (kept / 'again.txt').is_file():
            sys.exit(f'{kept.as_posix()} has crashes and no again.txt: '
                     f'python3 tests/rounds/{COUNTS.get(kept.name, "again.py")} {kept.as_posix()}')
    if ROUNDS.is_dir():
        # By its full name, because the rounds use a part of tests/qemu.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from tests.rounds import record
        counted(lines)
        for made in sorted(ROOT.glob('bench-*/meta.json')):
            subprocess.run([sys.executable, ROUNDS / 'bench.py', '--check', '--run', made.parent.name],
                           check=True, timeout=30)
        # The lines of kept crashes say what the judges say, so both judges are asked again.
        for made in sorted(ROOT.glob('*/again.txt')):
            # A folder whose large files are packed has its own raw.py: it unpacks them elsewhere and asks the same again.py.
            packed = made.parent / 'raw.py'
            ask = [packed, 'again', made.parent] if packed.is_file() else [
                ROUNDS / COUNTS.get(made.parent.name, 'again.py'), made.parent, '--check']
            subprocess.run([sys.executable, *ask], check=True, timeout=1200 if packed.is_file() else 180, stdout=subprocess.DEVNULL)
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
