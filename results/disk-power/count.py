#!/usr/bin/env python3
# Counts the power cuts from what the virtual servers wrote, not from the verdicts of the judge: in life 1 the
# last block that was confirmed before the cut, in life 2 what the server read back of them.
#   python3 -I results/disk-power/count.py > results/disk-power/count.txt
import json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = '9527884d4f0429f0981932650b341990cb52d675'
IMPORTED = '34a012b4f189629e1b08e8d0f232e2cc74b2e916'
RUN = 'bash tests/rounds/disk.sh with the orders of results/disk-power/orders'


def round_of(folder):
    """The confirmed blocks and how many of them were gone, or nothing if the round did not come to its cut."""
    first = (folder / '1').read_text(errors='replace')
    if not re.search(r'^CUT after \d+ s$', first, re.M):
        return None
    confirmed = max(int(number) for number in re.findall(r'^CONFIRMED (\d+)\.', first, re.M))
    (read, lost), = re.findall(r'^CHECK blocks=(\d+) lost=(\d+)', (folder / '2').read_text(errors='replace'), re.M)
    if int(read) != confirmed:
        sys.exit(f'{folder}: {confirmed} blocks were confirmed, and {read} were read')
    return confirmed, int(lost)


def count(*rows):
    found = [round_of(folder.parent) for row in rows for folder in sorted((HERE / row).glob('*/lives'))]
    return found, [each for each in found if each]


def fact(name, value, unit, n, worst, commit=COMMIT, orders='.txt'):
    print('FACT ' + json.dumps(dict(id=name, value=value, unit=unit, n=n, worst=worst, commit=commit, run=RUN + orders)))


kept, shown = count('row-1', 'row-2')
bare, bare_shown = count('not-kept-1-to-3', 'not-kept-4-to-12')
plain, plain_shown = count('unchanged-1-to-2', 'unchanged-3')
print(f'with the kept folder: {len(kept)} cuts ordered, {len(shown)} shown, {sum(c for c, _ in shown)} confirmed blocks, '
      f'{sum(lost for _, lost in shown)} lost')
for name, ordered, cuts in ('without it', bare, bare_shown), ('unchanged v0.1.19', plain, plain_shown):
    print(f'{name}: {len(ordered)} cuts ordered, {len(cuts)} shown, {sum(lost > 0 for _, lost in cuts)} lost confirmed '
          f'blocks, {sum(lost for _, lost in cuts)} of {sum(c for c, _ in cuts)}')
fact('power-cuts-blocks-lost', sum(lost for _, lost in shown), 'confirmed blocks lost', len(shown),
     max(lost for _, lost in shown))
fact('power-cuts-blocks-confirmed', sum(c for c, _ in shown), 'confirmed blocks', len(shown), None)
fact('power-cuts-not-kept-that-lost', sum(lost > 0 for _, lost in bare_shown), 'cuts that lost confirmed blocks',
     len(bare_shown), None)
fact('power-cuts-unchanged-that-lost', sum(lost > 0 for _, lost in plain_shown), 'cuts that lost confirmed blocks',
     len(plain_shown), None, IMPORTED, '-unchanged.txt')
