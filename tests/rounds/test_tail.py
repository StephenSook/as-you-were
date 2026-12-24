# SPDX-License-Identifier: Apache-2.0
"""What the judge of the disks of a save takes for shown, and what it does not."""
import pytest

import tail

SECTORS = 64
WRITES = '''write a 1 0 8
write b 2 0 8
save-1
write a 3 4 8
zeroes a 4 0 2
write b 5 4 8
discard b 6 0 2
row a 7 40 1
row b 8 40 1
save-2
write a 9 0 8
write b 10 0 8
segments a 2 9
segments b 3 9
turned 3
refused b Newer { at: 4096, sequence: 3 }
refused a Unread(Torn("what it holds"))
put a 4
put b 4
'''


def image(disk, *writes):
    data = bytearray(SECTORS * tail.SECTOR)
    for number, first, sectors in writes:
        for sector in range(first, first + sectors):
            data[sector * tail.SECTOR:(sector + 1) * tail.SECTOR] = (
                tail.text(disk, number, sector) if number else bytes(tail.SECTOR))
    return bytes(data)


@pytest.fixture
def round_of(tmp_path):
    a = image('a', (1, 0, 8), (3, 4, 8), (0, 0, 2), (7, 40, 1))
    b = image('b', (2, 0, 8), (5, 4, 8), (0, 0, 2), (8, 40, 1))
    files = {'writes.txt': WRITES.encode(), 'restored-a': a, 'restored-b': b,
             'pool-a': image('a', (1, 0, 8)), 'pool-b': b}

    def judged(**changed):
        for name, data in {**files, **{name.replace('_', '-'): data for name, data in changed.items()}}.items():
            (tmp_path / name).write_bytes(data)
        return tail.judge(tmp_path)
    judged.files = files
    return judged


def without(line):
    kept = [one for one in WRITES.splitlines() if not one.startswith(line)]
    assert len(kept) < len(WRITES.splitlines())
    return ('\n'.join(kept) + '\n').encode()


def test_a_round_that_shows_it(round_of):
    said, holds = round_of()
    assert holds and said[-2:] == ['REFUSED mixed cut', 'PASS all disks'], said


@pytest.mark.parametrize('sector', [0, 3, 11, 40, 63])
def test_one_wrong_sector_is_found(round_of, sector):
    bad = bytearray(round_of.files['restored-a'])
    bad[sector * tail.SECTOR + 300] ^= 1
    said, holds = round_of(restored_a=bytes(bad))
    assert not holds and any('FAIL disk a as the save has it: 1 of 64' in line for line in said)
    assert 'PASS all disks' not in said


def test_a_write_after_the_save_does_not_belong_there(round_of):
    later = image('a', (1, 0, 8), (3, 4, 8), (7, 40, 1), (9, 0, 8))
    said, holds = round_of(restored_a=later)
    assert not holds and 'PASS all disks' not in said


def test_the_disk_as_the_pool_has_it_alone_is_not_taken(round_of):
    assert not round_of(restored_a=round_of.files['pool-a'])[1]


def test_a_pool_that_lacks_nothing_shows_nothing(round_of):
    assert not round_of(pool_a=round_of.files['restored-a'])[1]


@pytest.mark.parametrize('line', [
    'refused a', 'refused b', 'put a', 'turned', 'segments a', 'zeroes', 'discard', 'row b', 'save-2', 'write a 9'])
def test_what_the_round_did_not_do(round_of, line):
    text = without(line)
    if line == 'write a 9':
        text = text.replace(b'write b 10 0 8\n', b'')
    said, holds = round_of(**{'writes.txt': text})
    assert not holds and 'PASS all disks' not in said, said


def test_a_save_within_one_segment_shows_no_crossing(round_of):
    assert not round_of(**{'writes.txt': WRITES.replace('segments a 2', 'segments a 1').encode()})[1]


def test_an_image_that_is_cut_short(round_of):
    with pytest.raises(ValueError):
        round_of(restored_b=b'')
