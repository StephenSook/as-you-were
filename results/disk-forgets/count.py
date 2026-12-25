#!/usr/bin/env python3
# Counts the power cuts from what the virtual servers and their drives wrote, not from the verdicts of the judge: in life 1
# the last block that was confirmed before the cut and what the drives had not flushed, in life 2 what was read back.
#   python3 -I results/disk-forgets/count.py COMMIT > results/disk-forgets/count.txt
#   python3 -I results/disk-forgets/count.py COMMIT results/disk-forgets-2 > results/disk-forgets-2/count.txt
import json, re, sys
from pathlib import Path

COMMIT, *folder = sys.argv[1:]
HERE = Path(*folder).resolve() if folder else Path(__file__).resolve().parent
RUN = f'bash tests/rounds/disk.sh with the orders of results/{HERE.name}/orders.txt'
ORDERS = re.findall(r'^(\S+) +(\d+)  ((?:forget|some-\d+|keep)-\S+)$', (HERE / 'orders.txt').read_text(), re.M)
# The two ends of a refused disk's log: on the server's own drive, and in the pool. Each batch was written on the drive
# before the pool got it, and the next one is written after the one before was confirmed.
ENDS = r"^REFUSED .* ends after (\d+) batches on this server's drive and after (\d+) in the pool,"
DRIVE = r'^DRIVE (data|pool) unflushed=(\d+) kept=(\d+) kept-older=(\d+)'


class Round:
    def __init__(self, row, number, order):
        folder = HERE / row / f'{number}-{order}'
        first, second = ((folder / life).read_text(errors='replace') if (folder / life).exists() else '' for life in '12')
        drives = {name: [int(count) for count in counts] for name, *counts in re.findall(DRIVE, first, re.M)}
        self.cut = bool(re.search(r'^CUT after \d+ s$', first, re.M)) and set(drives) == {'data', 'pool'}
        self.confirmed = max((int(number) for number in re.findall(r'^CONFIRMED (\d+)\.', first, re.M)), default=0)
        self.unflushed, self.own_end = drives, order.endswith('-own-end')
        self.refused = bool(re.search('^REFUSED ', second, re.M))
        self.missing = max((int(pool) - int(drive) for drive, pool in re.findall(ENDS, second, re.M)), default=0)
        read = re.findall(r'^CHECK blocks=(\d+) lost=(\d+)', second, re.M)
        self.lost = int(read[0][1]) if read else None
        if read and int(read[0][0]) != self.confirmed:
            sys.exit(f'{folder}: {self.confirmed} blocks were confirmed, and {read[0][0]} were read')
        self.probe = re.findall(r'^PROBE read flushed=(\d+) unflushed=(\d+) older=(\d+)', second, re.M)


def rounds(*rows):
    return [(order, Round(row, number, order)) for row, number, order in ORDERS if row in rows]


def fact(name, value, unit, n, worst):
    print('FACT ' + json.dumps(dict(id=HERE.name.removeprefix('disk-') + name, value=value, unit=unit, n=n, worst=worst, commit=COMMIT, run=RUN)))


for order, probe in rounds('drives'):
    (flushed, newest, older), = probe.probe
    print(f'{order}: after the cut {flushed} of 2048 flushed sectors were there, and of 2048 that were written twice and not '
          f'flushed {newest} had the newer content, {older} the older')
ours = rounds('row-1', 'row-2')
shown = [each for _, each in ours if each.cut and each.lost is not None]
waiting = [each for each in shown if any(counts[0] for counts in each.unflushed.values())]
print(f'our build: {len(ours)} cuts ordered, {len(shown)} cut and read, {sum(each.refused for _, each in ours)} refused, '
      f'{sum(each.lost for each in shown)} of {sum(each.confirmed for each in shown)} confirmed blocks lost')
print(f'  in {len(waiting)} of them a drive had writes that were not flushed: the server\'s own drive in '
      f'{sum(each.unflushed["data"][0] > 0 for each in shown)}, the pool\'s in '
      f'{sum(each.unflushed["pool"][0] > 0 for each in shown)}')
bare = [each for _, each in rounds('no-flush')]
told = [each for each in bare if each.own_end and each.lost is not None]
if any(each.own_end for each in bare):
    print(f'without the flush, opened with what its own drive has: {sum(each.own_end for each in bare)} cuts ordered, '
          f'{len(told)} cut and read, {sum(each.lost > 0 for each in told)} lost confirmed blocks, '
          f'{sum(each.lost for each in told)} of {sum(each.confirmed for each in told)}')
left = [each for each in bare if not each.own_end]
short = [each for each in left if each.missing >= 2]
print(f'without the flush, opened as usual: {len(left)} cuts ordered, {sum(each.refused for each in left)} refused, '
      f'{sum((each.lost or 0) > 0 for each in left)} lost confirmed blocks')
if short and not told:
    print(f'  in {len(short)} the refusal says that the pool has two batches or more that the drive has not: '
          f'{min(each.missing for each in short)} to {max(each.missing for each in short)} batches')
old = [each for _, each in rounds('no-flush-old-drive')]
print(f'without the flush, on drives that lose nothing: {len(old)} cuts ordered, '
      f'{sum(each.lost is not None for each in old)} cut and read, {sum(each.lost or 0 for each in old)} of '
      f'{sum(each.confirmed for each in old)} confirmed blocks lost')
fact('-blocks-lost', sum(each.lost for each in shown), 'confirmed blocks lost', len(shown),
     max((each.lost for each in shown), default=None))
fact('-blocks-confirmed', sum(each.confirmed for each in shown), 'confirmed blocks', len(shown), None)
fact('-cuts-with-unflushed', len(waiting), 'cuts that found writes not flushed', len(shown), None)
if told:
    fact('-no-flush-that-lost', sum(each.lost > 0 for each in told), 'cuts that lost confirmed blocks', len(told), None)
else:
    fact('-no-flush-that-lack', sum(each in short or bool(each.lost) for each in left),
         'cuts after which the drive lacked confirmed writes', len(left), None)
