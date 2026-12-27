#!/usr/bin/env python3
# The table of every planted fault and every control, from what the self-tests printed. Give it the log of
# a run, or the output of selftest.sh:
#   gh run view <number> --log | python3 tests/ci/faults.py "run <number>" > docs/PLANTED-FAULTS.md
# It ends with 1 when one was not as it has to be, when a group ran fewer checks than it planned, or when
# there is nothing to count.
import re, sys

CHECK = re.compile(r'(?:^|Z )(ok  |FAIL) ([a-z][a-z0-9 -]*): (.+?)( \(control\))?(?:: exit \d+)?\s*$')
TOTAL = re.compile(r'\b([a-z-]+): (\d+) of (\d+) checks of the check ran, (\d+) wrong')


def main(source):
    found, short, groups = {}, [], 0
    for line in sys.stdin.buffer.read().decode('utf-8', 'replace').splitlines():
        line = re.sub(r'\x1b\[[0-9;]*m', '', line)
        total = TOTAL.search(line)
        if total:
            groups += 1
            if total[2] != total[3] or total[4] != '0':
                short.append(f'{total[1]}: {total[2]} of {total[3]} checks ran, {total[4]} wrong')
            continue
        check = CHECK.search(line)
        if check:
            key = (check[2], check[3])
            kind, right = found.get(key, ('planted fault', True))
            if check[4]:
                kind = 'control'
            found[key] = (kind, right and check[1] == 'ok  ')
    if not found or not groups:
        sys.exit('faults: no output of a self-test was given')
    faults = sum(kind == 'planted fault' for kind, _ in found.values())
    wrong = [f'{group}: {name}' for (group, name), (_, right) in found.items() if not right]
    print('# Planted faults')
    print()
    print('Each check of this repository is run on a clean tree and on a tree with a fault put in on purpose.')
    print('A check that stays green on the fault would prove nothing. This table is made by `tests/ci/faults.py`')
    print(f'from what the self-tests printed in {source}: {faults} planted faults and {len(found) - faults} controls,')
    print(f'{len(found) - len(wrong)} as they have to be and {len(wrong)} not.')
    print()
    print('| Check | What was planted | Kind | As it has to be |')
    print('|---|---|---|---|')
    for (group, name), (kind, right) in sorted(found.items()):
        name = name.replace('|', '\\|')
        print(f'| {group} | {name} | {kind} | {"yes" if right else "NO"} |')
    if wrong or short:
        sys.exit('\n'.join(['faults: not all as it has to be', *short, *wrong]))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('faults.py <what ran, for the page>')
    main(sys.argv[1])
