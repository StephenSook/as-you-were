#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The drive of a virtual server, as a program that forgets.

  drive.py FILE SOCKET UNFLUSHED KEEPS [SECONDS]

It serves FILE as a block device (NBD, one client, on the Unix socket SOCKET). What is written is kept in this
program's memory alone. It goes into FILE when the client flushes, or at once with a write that asks for that (FUA).
UNFLUSHED always holds how many sectors of 512 bytes are written and not flushed.

A power cut is the end of this program: SIGKILL, and all that was not flushed is gone. After SIGTERM it ends itself, and
KEEPS says what goes into FILE before that: "none" of it, "all", or by the chance of a number, a part. Then a sector has
one of the contents that it got since the last flush, or still the one from before it. So writes are kept in any order,
and one write can be there in part. Both is what a drive with a volatile cache may do.
Each flush takes SECONDS, none if it is not said, and nothing else is answered meanwhile.

A flush covers the writes that were answered before it was read here, and no other: a client that does not wait for
its writes before it flushes has no right to them.
"""
import os
import random
import select
import signal
import socket
import struct
import sys
import time

SECTOR = 512
OPTION, ANSWER, REQUEST, REPLY = b'IHAVEOPT', 0x3e889045565a9, 0x25609513, 0x67446698
EXPORT_NAME, ABORT, INFO, GO = 1, 2, 6, 7
ACK, IS, UNSUPPORTED = 1, 3, 0x80000001
READ, WRITE, GOODBYE, FLUSH = 0, 1, 2, 3
FUA = 1
INVALID = 22
MOST = 32 << 20
# It has flags, and takes a flush and FUA. Nothing is said of trimming and of writing zeros, so QEMU writes them.
ABLE = 1 | 4 | 8
# A signal leaves a byte here: see `there_is`.
WOKEN, WAKES = socket.socketpair()


class Cut(Exception):
    """The power is gone."""


class Drive:
    def __init__(self, file, unflushed, seconds=0.0):
        self.file, self.said, self.seconds = file, unflushed, seconds
        self.size = os.fstat(file).st_size
        self.pending = {}  # sector: what it was given since it was last flushed, the newest at the end

    def read(self, at, length):
        data = bytearray(os.pread(self.file, length, at))
        for sector in range(at // SECTOR, (at + length) // SECTOR) if self.pending else ():
            if sector in self.pending:
                start = sector * SECTOR - at
                data[start:start + SECTOR] = self.pending[sector][-1]
        return data

    def write(self, at, data, through):
        parts = {(at + start) // SECTOR: data[start:start + SECTOR] for start in range(0, len(data), SECTOR)}
        if through:
            os.pwrite(self.file, data, at)
            for sector in parts:
                self.pending.pop(sector, None)
        else:
            for sector, part in parts.items():
                self.pending.setdefault(sector, []).append(part)

    def flush(self):
        time.sleep(self.seconds)
        for sector, contents in self.pending.items():
            os.pwrite(self.file, contents[-1], sector * SECTOR)
        self.pending = {}

    def say(self):
        os.pwrite(self.said, b'%012d\n' % len(self.pending), 0)

    def cut(self, keeps):
        """The power goes: what is in FILE afterwards is all there is."""
        chance = random.Random(keeps)
        share = {'none': 0, 'all': 1}.get(keeps, chance.random())
        newest = older = 0
        for sector, contents in sorted(self.pending.items()):
            if chance.random() < share:
                which = -1 if keeps == 'all' else chance.randrange(-len(contents), 0)
                os.pwrite(self.file, contents[which], sector * SECTOR)
                newest += which == -1
                older += which < -1
        return f'unflushed={len(self.pending)} kept={newest} kept-older={older} share={share:.2f}'


def there_is(source):
    """Waits until there is something to take from it, or a signal. A read alone sleeps through a signal that comes just
    before it: Python looks for one between its own steps, and the kernel waits already."""
    select.select([source, WOKEN], [], [])
    return source


def exactly(client, length):
    data = b''
    while len(data) < length:
        more = there_is(client).recv(length - len(data))
        if not more:
            raise EOFError
        data += more
    return data


def agree(client, size):
    """What a client and a server say to each other first. False if the client only asked."""
    client.sendall(b'NBDMAGIC' + OPTION + struct.pack('>H', 1 | 2))
    no_zeros = struct.unpack('>I', exactly(client, 4))[0] & 2
    while True:
        magic, option, length = struct.unpack('>8sII', exactly(client, 16))
        if magic != OPTION:
            raise ValueError('not an option')
        exactly(client, length)

        def answer(kind, data=b'', option=option):
            client.sendall(struct.pack('>QIII', ANSWER, option, kind, len(data)) + data)

        if option == EXPORT_NAME:
            client.sendall(struct.pack('>QH', size, ABLE) + (b'' if no_zeros else bytes(124)))
            return True
        if option in (INFO, GO):
            answer(IS, struct.pack('>HQH', 0, size, ABLE))
            answer(IS, struct.pack('>HIII', 3, SECTOR, 4096, MOST))
            answer(ACK)
            if option == GO:
                return True
        elif option == ABORT:
            answer(ACK)
            return False
        else:
            answer(UNSUPPORTED)


def requests(buffer):
    """The whole requests that are in the buffer, taken out of it."""
    taken = []
    while len(buffer) >= 28:
        magic, flags, kind, handle, at, length = struct.unpack_from('>IHHQQI', buffer)
        if magic != REQUEST:
            raise ValueError('not a request')
        end = 28 + (length if kind == WRITE else 0)
        if len(buffer) < end:
            break
        taken.append((kind, flags, handle, at, length, bytes(buffer[28:end])))
        del buffer[:end]
    return taken


def serve(client, drive):
    """Until the client says goodbye. One that ends without a word is a server whose power is gone."""
    buffer = bytearray()
    while True:
        more = there_is(client).recv(1 << 18)
        if not more:
            raise Cut
        buffer += more
        # All that came at once: no write of these was answered before a flush of these was sent.
        came = requests(buffer)
        for kind, flags, handle, at, length, data in sorted(came, key=lambda request: request[0] != FLUSH):
            if kind == GOODBYE:
                drive.flush()
                drive.say()
                return
            error, answer = 0, b''
            if kind == FLUSH:
                drive.flush()
            elif kind not in (READ, WRITE) or at % SECTOR or length % SECTOR or at + length > drive.size:
                error = INVALID
            elif kind == READ:
                answer = drive.read(at, length)
            else:
                drive.write(at, data, flags & FUA)
            drive.say()
            client.sendall(struct.pack('>IIQ', REPLY, error, handle) + answer)


def main(path, at, unflushed, keeps, seconds='0'):
    file = os.open(path, os.O_RDWR)
    drive = Drive(file, os.open(unflushed, os.O_WRONLY | os.O_CREAT, 0o644), float(seconds))
    drive.say()

    def power_gone(*_):
        raise Cut

    WAKES.setblocking(False)
    signal.set_wakeup_fd(WAKES.fileno(), warn_on_full_buffer=False)
    signal.signal(signal.SIGTERM, power_gone)
    try:
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(at)
            listener.listen(1)
            while True:
                client, _ = there_is(listener).accept()
                with client:
                    if agree(client, drive.size):
                        serve(client, drive)
                        return
    except Cut:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        print(drive.cut(keeps), flush=True)


if __name__ == '__main__':
    main(*sys.argv[1:])
