#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Puts the disks of a machine back to a save on another server, and reads them sector by sector.

  tail.py            plays it (virtax/worker/storage/tests/engine/saved.rs) and judges it
  tail.py FOLDER     judges what a round left there

The storage engines and the pool are real, and the writes come from the round itself: no machine runs.
The save is one of three disks. The round says which write each one was, in the order of the answers.
From that list alone this works out what each disk was at the save, and compares every sector.
A disk that is opened from the pool alone is read out too. The same comparison has to find it wrong
where the pool lacks the save, or it finds nothing at all.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SECTOR = 512
SAVE = 'save-2'
TEST = 'saved::the_disks_of_a_save'


def text(disk, number, sector):
    return f'{disk} {number} {sector} '.encode().ljust(SECTOR, b'.')


def told(lines):
    """What the writes of the list left on each disk at the save, and the rest that the list says."""
    disks, rows, other, kinds = {}, {}, {}, {}
    at_save = None
    for line in lines:
        what, *rest = line.split(' ', 3)
        if what in ('write', 'row', 'zeroes', 'discard'):
            disk, number, *place = line.split()[1:]
            first, sectors = map(int, place)
            if at_save is not None:
                kinds['after'] = kinds.get('after', 0) + 1
                continue
            kinds[what] = kinds.get(what, 0) + 1
            on = disks.setdefault(disk, {})
            for sector in range(first, first + sectors):
                on[sector] = text(disk, number, sector) if what in ('write', 'row') else bytes(SECTOR)
            if what == 'row':
                rows[disk] = first
        elif what == SAVE:
            at_save = disks
        else:
            other.setdefault(what, []).append(rest)
    return at_save, rows, other, kinds


def wrong(image, wanted):
    """The sectors of an image that are not as they should be."""
    data = Path(image).read_bytes()
    if not data or len(data) % SECTOR:
        raise ValueError(f'{image} is no disk: {len(data)} bytes')
    if max(wanted) * SECTOR >= len(data):
        raise ValueError(f'{image} ends before the last write')
    never = bytes(SECTOR)
    return [sector for sector in range(len(data) // SECTOR)
            if data[sector * SECTOR:(sector + 1) * SECTOR] != wanted.get(sector, never)], len(data) // SECTOR


def judge(folder):
    """The lines to print, and whether the round has shown what it is for."""
    folder = Path(folder)
    disks, rows, other, kinds = told((folder / 'writes.txt').read_text().splitlines())
    said, holds = [], True

    def finds(is_so, line):
        nonlocal holds
        holds = holds and is_so
        said.append(line if is_so else f'FAIL {line}')

    if disks is None:
        return ['NOT SHOWN: the round did not come to its save'], False
    put = {disk for disk, *_ in other.get('put', [])}
    finds(put == set(disks) == set(rows) and len(disks) > 1, f'disks of the save {sorted(disks)}, put {sorted(put)}')
    finds(min(kinds.get(kind, 0) for kind in ('write', 'zeroes', 'discard', 'row', 'after')) > 0, f'writes {kinds}')
    turned = sum(int(count) for count, in other.get('turned', []))
    finds(turned > 0, f'writes to the pool that landed before one asked for earlier: {turned}')
    crossed = {disk: int(count) for disk, count, _ in other.get('segments', [])}
    finds(set(crossed) == set(disks) and min(crossed.values()) > 1, f'segments of the log that a save has: {crossed}')
    whole, lacks = True, 0
    for disk, wanted in sorted(disks.items()):
        differ, sectors = wrong(folder / f'restored-{disk}', wanted)
        whole = whole and not differ
        finds(not differ, f'disk {disk} as the save has it: {len(differ)} of {sectors} sectors differ')
        if disk not in rows:
            finds(False, f'disk {disk} has no last row before the save')
            continue
        alone, _ = wrong(folder / f'pool-{disk}', wanted)
        with open(folder / f'pool-{disk}', 'rb') as pool:
            pool.seek(rows[disk] * SECTOR)
            row = pool.read(SECTOR)
        has = row == wanted[rows[disk]]
        lacks += not has
        # The row is the last write before the save: with it the pool has all, without it something is missing.
        finds(has == (not alone), f'disk {disk} from the pool alone: {len(alone)} sectors differ, '
              f'the last confirmed row is {"there" if has else "not there"}')
    finds(0 < lacks < len(disks), f'disks whose pool lacks the save: {lacks} of {len(disks)}')
    refused = {disk: why.split(' ', 1)[0].split('(')[0] for disk, why in
               (' '.join(rest).split(' ', 1) for rest in other.get('refused', []))}
    mixed = sorted(refused.values()) == ['Newer', 'Unread']
    finds(mixed, f'an older save of one disk, and a file of two saves: {refused}')
    if holds and mixed:
        said.append('REFUSED mixed cut')
    if holds and whole:
        said.append('PASS all disks')
    return said, holds


def play(folder):
    subprocess.run(['cargo', 'test', '--locked', '-p', 'virtax-storage', '--test', 'engine', '--',
                    '--ignored', '--exact', TEST],
                   cwd=HERE.parent.parent / 'virtax', env={**os.environ, 'TAIL_OUT': str(folder)}, check=True)


def main(args):
    if len(args) > 1 or args[:1] in (['-h'], ['--help']):
        print(__doc__)
        return 2
    with tempfile.TemporaryDirectory(prefix='tail-') as new:
        if not args:
            play(new)
        said, holds = judge(args[0] if args else new)
    print('\n'.join(said))
    return 0 if holds else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
