#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Holds the time of each line that a caller got against the packet that brought it. count.py counts the lines and tells how long each
connection was silent, and it takes the times from the caller. Here the Linux under the caller is the witness: it wrote down each packet
by a clock of its own, when it came to the computer.

  against_packets.py <folder>...

It reads asks.txt, listens.txt, asks.pcap, listens.pcap and panics.txt of a series (count.py says what they are), changes nothing, and
uses no line of the loop or of count.py. The two clocks do not show the same time. So the first lines of a connection say how far they
are apart, and from then on that may change by 0.5 ms in each second at most, as Linux sets a clock right.

AGREE means: every line of both connections came within 5 ms of its packet, also the first one after the silence of each crash. A line that somebody
put to another time shows, unless its packet was put there too. Exit code: 0 they agree, 1 they do not, 2 a file is missing or is none
of these."""
import lzma
from pathlib import Path
import statistics
import struct
import sys

NEAR = 5  # ms between a line and its packet
TURNS = 500e-6  # So much faster or slower than the other one a clock may run.
FIRST = 100  # So many lines say how far the clocks are apart.
SILENT = 600  # ms. A crash makes a caller wait longer than this. Until then a last line of the dying Linux can still come.
MOST = 6  # So many faults are named. All are counted.


def read(folder, name):
    if (path := folder / name).exists():
        return path.read_bytes()
    with lzma.open(folder / (name + ".xz")) as file:
        return file.read()


def lines(text):
    """When each line came, in ns, and with which byte of the connection it was whole."""
    came, ends, size = [], [], 0
    for row in text.splitlines():
        if row.endswith(" stopped"):  # The machine's last word to the one that listens.
            break
        _, at, _, line = row.split(" ", 3)
        size += len(line) + 1
        came.append(int(at))
        ends.append(size)
    return came, ends


def arrived(data, ends):
    """When the packet was there that made each of these bytes whole, in ns. A packet that came again brings nothing."""
    if data[:4] != b"\x4d\x3c\xb2\xa1" or struct.unpack_from("<I", data, 20)[0] != 101:
        raise ValueError("a file of packets is not in the form that is read here")
    at, there, first, caller, found = 24, 0, None, None, []
    while at < len(data) and len(found) < len(ends):
        seconds, rest, kept, length = struct.unpack_from("<4I", data, at)
        packet, at = data[at + 16:at + 16 + kept], at + 16 + kept
        inner = (packet[0] & 15) * 4
        source, _, sequence, _, words, flags = struct.unpack_from(">HHIIBB", packet, inner)
        if flags & 2:
            caller, first = (source, first) if not flags & 16 else (caller, sequence)
        elif source != caller and (carried := length - inner - (words >> 4) * 4) > 0:
            if first is None:
                raise ValueError("the packets do not begin with the connection")
            end = (sequence + carried - first - 1) % 2**32
            if there < end < there + 2**20:
                there = end
                while len(found) < len(ends) and ends[len(found)] <= there:
                    found.append(seconds * 10**9 + rest)
    if len(found) < len(ends):
        raise ValueError(f"{len(ends) - len(found)} lines have no packet")
    return found


def apart(came, packets):
    """By how many ms each line came later than its packet, or earlier."""
    between = [line - packet for line, packet in zip(came, packets, strict=True)]
    clocks, before, found = statistics.median(between[:FIRST]), came[0], []
    for now, one in zip(came, between):
        found.append((one - clocks) / 1e6)
        turn = abs(now - before) * TURNS
        clocks, before = clocks + max(-turn, min(turn, one - clocks)), now
    return found


def look(folder):
    """What the files of one series say, and what is wrong in them."""
    panics, said, wrong = [int(row.split()[1]) for row in read(folder, "panics.txt").decode().splitlines()], [], []
    if not panics:
        raise ValueError("panics.txt has no panic")
    for name in ("asks", "listens"):
        came, ends = lines(read(folder, name + ".txt").decode())
        found, after, waited = apart(came, arrived(read(folder, name + ".pcap"), ends)), [], []
        for number, (panic, until) in enumerate(zip(panics, [*panics[1:], came[-1] + 1]), 1):
            at = next((i for i in range(1, len(came)) if panic < came[i] < until and came[i] - came[i - 1] > SILENT * 10**6), None)
            if at is None:
                wrong.append(f"{name}: no line ends a silence after crash {number}")
                continue
            after.append(found[at])
            waited.append((came[at] - panic) / 1e6)
        far = [(at, ms) for at, ms in enumerate(found, 1) if abs(ms) > NEAR]
        wrong += [f"{name}: line {at} came {abs(ms):,.1f} ms {'after' if ms > 0 else 'before'} its packet" for at, ms in far]
        said.append(f"The connection that {name}: {len(found):,} lines, from {-min(found):.3f} ms before their packets to {max(found):.3f} ms after them. "
                    f"The first line after the silence of each of {len(after)} crashes: at most {max(map(abs, after), default=0):.3f} ms from its "
                    f"packet, and {min(waited, default=0):,.0f} to {max(waited, default=0):,.0f} ms after the crash.")
    return said, wrong


def main(folders):
    code = 0 if folders else 2
    for folder in map(Path, folders):
        try:
            said, wrong = look(folder)
        except (OSError, ValueError, IndexError, struct.error, EOFError, lzma.LZMAError) as error:
            print(f"{folder}: NOT READ: {type(error).__name__}: {error}")
            code = 2
            continue
        print("\n".join([f"{folder}:", *said, *(f"  {one}" for one in wrong[:MOST]), *["  ..."] * (len(wrong) > MOST),
                         f"{'NOT IN AGREEMENT' if wrong else 'AGREE'}: {len(wrong)} faults"]))
        code = max(code, 1 if wrong else 0)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
