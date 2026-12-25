# SPDX-License-Identifier: Apache-2.0
"""The drive of a virtual server that forgets: what is in its file when its power is gone."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import signal
import socket
import struct
import subprocess
import sys
import time

import pytest

SECTOR, SIZE = 512, 1 << 20
READ, WRITE, GOODBYE, FLUSH = range(4)
THROUGH = 1


class Client:
    """A server's side of it, as QEMU has it."""

    def __init__(self, folder, keeps='none', seconds=0):
        self.file, at = folder / 'data.raw', folder / f'socket-{time.monotonic_ns()}'
        if not self.file.exists():
            self.file.write_bytes(b'-' * SIZE)
        self.unflushed = folder / 'unflushed'
        self.drive = subprocess.Popen(
            [sys.executable, '-I', str(Path(__file__).with_name('drive.py')), str(self.file), str(at), str(self.unflushed),
             str(keeps), str(seconds)], stdout=subprocess.PIPE, text=True)
        self.at = socket.socket(socket.AF_UNIX)
        for _ in range(100):
            try:
                self.at.connect(str(at))
                break
            except (FileNotFoundError, ConnectionRefusedError):
                time.sleep(0.05)
        assert self.take(18) == b'NBDMAGICIHAVEOPT\0\3'
        # One option it does not know, then the one that begins.
        self.at.sendall(struct.pack('>I8sII', 3, b'IHAVEOPT', 8, 0) + struct.pack('>8sIIIH', b'IHAVEOPT', 7, 6, 0, 0))
        assert struct.unpack('>QIII', self.take(20))[1:3] == (8, 0x80000001)
        assert struct.unpack('>QIIIHQH', self.take(32))[-3:] == (0, SIZE, 1 | 4 | 8)
        assert struct.unpack('>QIIIHIII', self.take(34))[-4:-1] == (3, SECTOR, 4096)
        assert struct.unpack('>QIII', self.take(20))[1:3] == (7, 1)

    def take(self, length):
        data = b''
        while len(data) < length:
            data += self.at.recv(length - len(data)) or pytest.fail('it is gone')
        return data

    @staticmethod
    def request(kind, sector=0, data=b'', flags=0, length=None):
        length = len(data) if length is None else length
        return struct.pack('>IHHQQI', 0x25609513, flags, kind, 7, sector * SECTOR, length) + data

    def answer(self, length=0):
        magic, error, handle = struct.unpack('>IIQ', self.take(16))
        assert (magic, handle) == (0x67446698, 7)
        return error or self.take(length)

    def do(self, *request, **more):
        self.at.sendall(self.request(*request, **more))
        return self.answer()

    def read(self, sector, count):
        self.at.sendall(self.request(READ, sector, length=count * SECTOR))
        return self.answer(count * SECTOR)

    def cut(self, how=signal.SIGKILL):
        self.drive.send_signal(how)
        said = self.drive.communicate(timeout=10)[0]
        self.at.close()
        return said


def letters(data):
    """One letter for each sector, which is whole."""
    parts = [data[at:at + SECTOR] for at in range(0, len(data), SECTOR)]
    assert all(part == part[:1] * SECTOR for part in parts)
    return b''.join(part[:1] for part in parts).decode()


def test_what_was_not_flushed_is_gone_and_all_else_is_there(tmp_path):
    client = Client(tmp_path)
    assert client.do(WRITE, 0, b'a' * 4 * SECTOR) == b''
    assert client.do(FLUSH) == b''
    assert client.do(WRITE, 2, b'b' * 4 * SECTOR) == b''
    assert client.do(WRITE, 5, b'c' * SECTOR, THROUGH) == b''
    assert client.do(WRITE, 7, b'd' * SECTOR) == b''
    # The server sees its own writes, and only its drive knows what is safe.
    assert letters(client.read(0, 9)) == 'aabbbc-d-'
    assert int(client.unflushed.read_text()) == 4
    assert client.cut() == ''
    assert letters(client.file.read_bytes()[:9 * SECTOR]) == 'aaaa-c---'


def test_a_write_through_is_not_followed_by_an_older_one(tmp_path):
    client = Client(tmp_path)
    client.do(WRITE, 0, b'a' * SECTOR)
    client.do(WRITE, 0, b'b' * SECTOR, THROUGH)
    client.do(FLUSH)
    client.cut()
    assert letters(client.file.read_bytes()[:SECTOR]) == 'b'


def test_a_flush_does_not_cover_a_write_that_was_not_answered_yet(tmp_path):
    client = Client(tmp_path)
    client.do(WRITE, 0, b'a' * SECTOR)
    client.at.sendall(client.request(WRITE, 1, b'b' * SECTOR) + client.request(FLUSH))
    client.answer(), client.answer()
    client.cut()
    assert letters(client.file.read_bytes()[:2 * SECTOR]) == 'a-'


def test_a_part_is_kept_in_any_order_and_the_same_part_for_the_same_seed(tmp_path):
    seen = []
    for run, seed in enumerate((5, 5, 6)):
        (tmp_path / str(run)).mkdir()
        client = Client(tmp_path / str(run), seed)
        client.do(WRITE, 0, b'a' * 100 * SECTOR)
        client.do(FLUSH)
        client.do(WRITE, 0, b'b' * 100 * SECTOR)
        client.do(WRITE, 0, b'c' * 100 * SECTOR)
        said = client.cut(signal.SIGTERM).split()
        kept = letters(client.file.read_bytes()[:101 * SECTOR])
        assert said[:3] == ['unflushed=100', f'kept={kept.count("c")}', f'kept-older={kept.count("b")}']
        assert kept[100] == '-' and set(kept[:100]) == set('abc')
        seen.append(kept)
    assert seen[0] == seen[1] != seen[2]


def test_a_cut_right_after_an_answer_is_not_slept_through(tmp_path):
    """The drive goes from its answer into the wait for the next request, and the cut comes between the two."""
    def ends(number):
        (tmp_path / str(number)).mkdir()
        client = Client(tmp_path / str(number), 'all')
        client.do(WRITE, 0, b'a' * SECTOR)
        return client.cut(signal.SIGTERM)

    with ThreadPoolExecutor(4) as four:
        assert set(four.map(ends, range(120))) == {'unflushed=1 kept=1 kept-older=0 share=1.00\n'}


def test_a_drive_that_keeps_all_and_one_that_keeps_nothing(tmp_path):
    for keeps, there in ('all', 'c'), ('none', 'a'):
        (tmp_path / keeps).mkdir()
        client = Client(tmp_path / keeps, keeps)
        client.do(WRITE, 0, b'a' * 9 * SECTOR)
        client.do(FLUSH)
        client.do(WRITE, 0, b'b' * 9 * SECTOR)
        client.do(WRITE, 0, b'c' * 9 * SECTOR)
        assert client.cut(signal.SIGTERM).startswith(f'unflushed=9 kept={9 * (keeps == "all")} kept-older=0 ')
        assert letters(client.file.read_bytes()[:9 * SECTOR]) == there * 9


def test_a_server_that_ends_in_order_has_lost_nothing_and_one_that_is_killed_has(tmp_path):
    client = Client(tmp_path)
    client.do(WRITE, 0, b'a' * SECTOR)
    client.at.sendall(client.request(GOODBYE))
    assert client.drive.communicate(timeout=10)[0] == '' and client.drive.returncode == 0
    client.at.close()
    client = Client(tmp_path, 'none')
    client.do(WRITE, 1, b'b' * SECTOR)
    client.at.close()
    assert client.drive.communicate(timeout=10)[0].startswith('unflushed=1 kept=0 ')
    assert letters(client.file.read_bytes()[:2 * SECTOR]) == 'a-'


def test_a_flush_that_takes_its_time_has_kept_nothing_before_it_is_over(tmp_path):
    client = Client(tmp_path, seconds=30)
    client.do(WRITE, 0, b'a' * SECTOR)
    client.at.sendall(client.request(FLUSH))
    time.sleep(0.3)
    client.cut()
    assert letters(client.file.read_bytes()[:SECTOR]) == '-'


def test_what_is_not_on_the_drive_is_refused(tmp_path):
    client = Client(tmp_path)
    assert client.do(WRITE, SIZE // SECTOR, b'a' * SECTOR) == 22
    assert client.do(WRITE, 0, b'a') == 22
    assert client.do(4, 0, length=SECTOR) == 22
    assert letters(client.read(SIZE // SECTOR - 1, 1)) == '-'
    client.cut()
