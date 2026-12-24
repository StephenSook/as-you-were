#!/usr/bin/env python3
# Tests of virtax that are red by chance: is ours worse than unchanged virtax?
#   chance.py list                                    the rows of chance.txt, as JSON for a matrix
#   chance.py run <row> <ours> <unchanged> <results>  runs that row's test in both trees in turns, ten
#                                                     times each (AYW_TIMES), and writes one line per run
#   chance.py judge <folder of results>               the table with both counts
# judge ends with 1 when ours passes less often by more than chance, or when a test did not run as often
# as it should in either tree. The test is Fisher's exact test, one-sided, on the two counts: red at
# p < 0.01, for each test and for the sum over all tests (the same number of runs stands on each side of
# each test). With ten runs, 8 passes against 1 is red (p = 0.003) and 8 against 5 is not (p = 0.17).
import json, os, re, subprocess, sys
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
TIMES = int(os.environ.get('AYW_TIMES', '10'))
LIMIT = 0.01


def rows():
    found = []
    for line in (HERE / 'chance.txt').read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            cells = line.split('\t')
            if len(cells) != 4 or cells[3] not in ('user', 'root'):
                sys.exit(f'chance.txt: a line is package, words, test, user or root: {line}')
            found.append(cells)
    if not found:
        sys.exit('chance.txt names no test')
    return found


def run(row, ours, unchanged, results):
    package, words, test, who = rows()[row]
    command = ['cargo', 'test', '--locked', '-p', package, *([] if words == '-' else words.split())]
    env = dict(os.environ)
    if who == 'root':
        env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUNNER'] = 'sudo -n'
    trees = {'ours': ours, 'unchanged': unchanged}
    for side, tree in trees.items():
        # A tree that does not build is no failed test.
        if subprocess.run([*command, '--no-run'], cwd=tree, env=env).returncode:
            sys.exit(f'chance: {side} does not build {package}')
    with open(results, 'w', encoding='utf-8', newline='\n') as out:
        for number in range(1, TIMES + 1):
            for side in ('ours', 'unchanged') if number % 2 else ('unchanged', 'ours'):
                # virtax marks its tests that need root as ignored.
                ignored = ['--include-ignored'] if who == 'root' else []
                done = subprocess.run([*command, '--', *ignored, '--exact', test], cwd=trees[side], env=env,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                said = done.stdout.decode('utf-8', 'replace')
                if done.returncode == 0 and re.search(rf'^test {re.escape(test)} \.\.\. ok', said, re.M):
                    result = 'passed'
                elif re.search(rf'^test {re.escape(test)} \.\.\. FAILED', said, re.M) or f'    {test}\n' in said:
                    result = 'failed'
                else:
                    result = 'not-run'
                print(f'{side} run {number}: {result}', flush=True)
                if result != 'passed':
                    print('\n'.join(said.splitlines()[-30:]), flush=True)
                out.write(f'{package}\t{test}\t{side}\t{result}\n')
                out.flush()


def fewer(ours, unchanged, n, m):
    """How likely it is that ours passes this seldom or less often, if both pass as often."""
    passed = ours + unchanged
    return sum(comb(n, k) * comb(m, passed - k) for k in range(0, ours + 1) if passed - k <= m) / comb(n + m, passed)


def judge(folder):
    counts = {(row[0], row[2]): {'ours': [0, 0], 'unchanged': [0, 0]} for row in rows()}
    for path in sorted(Path(folder).rglob('*.tsv')):
        for line in path.read_text(encoding='utf-8').splitlines():
            package, test, side, result = line.split('\t')
            if (package, test) in counts and result in ('passed', 'failed'):
                counts[package, test][side][0] += result == 'passed'
                counts[package, test][side][1] += 1
    bad, total = [], {'ours': [0, 0], 'unchanged': [0, 0]}
    print('| Test | Unchanged virtax passed | Ours passed | p |')
    print('|---|---|---|---|')
    for (package, test), sides in counts.items():
        name = f'{package} {test.rsplit("::", 1)[-1]}'
        (a, n), (b, m) = sides['ours'], sides['unchanged']
        if n != TIMES or m != TIMES:
            bad.append(f'{name}: ran {n} times on ours and {m} on unchanged virtax, not {TIMES} on each')
            print(f'| {name} | {b} of {m} | {a} of {n} | not run |')
            continue
        for side in total:
            total[side][0] += sides[side][0]
            total[side][1] += sides[side][1]
        p = fewer(a, b, n, m)
        print(f'| {name} | {b} of {m} | {a} of {n} | {p:.4f} |')
        if p < LIMIT:
            bad.append(f'{name}: ours passed {a} of {n}, unchanged virtax {b} of {m}: worse by more than chance')
    (a, n), (b, m) = total['ours'], total['unchanged']
    if n:
        p = fewer(a, b, n, m)
        print(f'| all of them | {b} of {m} | {a} of {n} | {p:.4f} |')
        if p < LIMIT:
            bad.append(f'all tests together: ours passed {a} of {n}, unchanged virtax {b} of {m}: worse by more than chance')
    print()
    print(f'Fisher\'s exact test, one-sided; red at p < {LIMIT}. Both trees ran on one runner, in turns.')
    if bad:
        sys.stdout.flush()
        sys.exit('\n'.join(f'chance: {b}' for b in bad))


if __name__ == '__main__':
    if sys.argv[1:] == ['list']:
        print(json.dumps(list(range(len(rows())))))
    elif sys.argv[1:2] == ['run'] and len(sys.argv) == 6:
        run(int(sys.argv[2]), *sys.argv[3:])
    elif sys.argv[1:2] == ['judge'] and len(sys.argv) == 3:
        judge(sys.argv[2])
    else:
        sys.exit('chance.py list | run <row> <ours> <unchanged> <results> | judge <folder>')
