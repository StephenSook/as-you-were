#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Holds the time of each answer that a caller got against the packet that brought it. The counts take the times from the caller. Here
the Linux under the caller is the witness: it wrote down each packet when it came to the computer.

  against_packets.py <folder>...

A folder is one of two kinds. It reads only, and uses no line of the programs that counted.

A series of tests/hundred: asks.txt, listens.txt, asks.pcap, listens.pcap and panics.txt, as count.py says. There the packets have the
time of another clock. So the first lines of a connection say how far the two clocks are apart, and from then on that may change by
0.5 ms in each second at most, as Linux sets a clock right.

Rounds of tests/rounds, one or a folder of them, each with a folder `judged` and packed as raw.tar.xz or not, as in results/rented-4. There both times are of one
clock, and the caller's are cut to whole ms. An answer is one when it came on both connections. The one to the last question of all is
left out, because the caller did not write down how many bytes it had by then. In a `pulse` the machine speaks by itself, and the caller
can be busy and look later. So only those may be later than their packets.

AGREE means: no answer came 5 ms before its packet, or 100 ms after it, also not the first one after the silence of each crash. A caller
that waits for a processor sees its answer late, and never too early. An answer that somebody put to another time shows, unless its
packet was put there too. Exit code: 0 they agree, 1 they do not, 2 a file is missing or is none
of these."""
import json
import lzma
from pathlib import Path
import statistics
import struct
import sys
import tarfile

EARLY, LATE = 5, 100  # ms between an answer and its packet
TURNS = 500e-6  # So much faster or slower than the other one a clock may run.
FIRST = 100  # So many lines say how far the clocks are apart.
SILENT = 600  # ms. A crash makes a caller wait longer than this. Until then a last answer of the dying Linux can still come.
MOST = 6  # So many faults are named. All are counted.
CALLER, MACHINE = bytes([192, 0, 2, 1]), bytes([192, 0, 2, 2])  # as tests/rounds/packets.py calls them


def read(folder, name):
    if (path := folder / name).exists():
        return path.read_bytes()
    with lzma.open(folder / (name + ".xz")) as file:
        return file.read()


def streams(data):
    """For each connection, by the address that opened it: how many bytes each side had sent without a repeat, and when, in ns."""
    if data[:4] != b"\x4d\x3c\xb2\xa1" or struct.unpack_from("<I", data, 20)[0] != 101:
        raise ValueError("a file of packets is not in the form that is read here")
    at, opened, found, first = 24, {}, {}, {}
    while at < len(data):
        seconds, rest, kept, length = struct.unpack_from("<4I", data, at)
        packet, at = data[at + 16:at + 16 + kept], at + 16 + kept
        inner = (packet[0] & 15) * 4
        source, target, sequence, _, words, flags = struct.unpack_from(">HHIIBB", packet, inner)
        this, other = (packet[12:16], source), (packet[16:20], target)
        if flags & 2:
            if not flags & 16 and opened.setdefault(this[0], (this, other)) != (this, other):
                raise ValueError("one side opened two connections")
            first[this, other] = sequence
            found.setdefault((this, other), [(0, 0)])
        elif (carried := length - inner - (words >> 4) * 4) > 0:
            if (this, other) not in first:
                raise ValueError("the packets do not begin with the connection")
            end, there = (sequence + carried - first[this, other] - 1) % 2**32, found[this, other][-1][1]
            if there < end < there + 2**20:
                found[this, other].append((seconds * 10**9 + rest, end))
    return {who: (found.get(ends, []), found.get(ends[::-1], [])) for who, ends in opened.items()}


def whole(stream, ends):
    """When the packet was there that made each of these bytes whole."""
    found, at = [], 0
    for end in ends:
        while at < len(stream) and stream[at][1] < end:
            at += 1
        if at == len(stream):
            raise ValueError(f"{len(ends) - len(found)} answers have no packet")
        found.append(stream[at][0])
    return found


def apart(came, packets):
    """By how many ms each line came later than its packet, or earlier, when the two clocks are not the same."""
    between = [line - packet for line, packet in zip(came, packets, strict=True)]
    clocks, before, found = statistics.median(between[:FIRST]), came[0], []
    for now, one in zip(came, between):
        found.append((one - clocks) / 1e6)
        turn = abs(now - before) * TURNS
        clocks, before = clocks + max(-turn, min(turn, one - clocks)), now
    return found


def after(came, panic, until):
    """The answer that ends the silence of this crash."""
    return next((i for i in range(1, len(came)) if panic < came[i] < until and came[i] - came[i - 1] > SILENT * 10**6), None)


def far(name, at, ms):
    return f"{name} {at} came {abs(ms):,.1f} ms {'after' if ms > 0 else 'before'} its packet"


def wrong_time(ms):
    return ms < -EARLY or ms > LATE


def words(who, found, its, waited):
    return (f"{who}: {len(found):,} answers, from {-min(found):.3f} ms before their packets to {max(found):.3f} ms after them. The first "
            f"one after the silence of each of {len(its)} crashes: at most {max(map(abs, its), default=0):.3f} ms from its packet, and "
            f"{min(waited, default=0):,.0f} to {max(waited, default=0):,.0f} ms after the crash was seen.")


def series(folder):
    """What the files of a series say, and what is wrong in them."""
    panics, said, wrong = [int(row.split()[1]) for row in read(folder, "panics.txt").decode().splitlines()], [], []
    if not panics:
        raise ValueError("panics.txt has no panic")
    for name in ("asks", "listens"):
        came, ends, its, waited = [], [], [], []
        for row in read(folder, name + ".txt").decode().splitlines():
            if row.endswith(" stopped"):  # The machine's last word to the one that listens.
                break
            _, at, _, line = row.split(" ", 3)
            came.append(int(at))
            ends.append((ends[-1] if ends else 0) + len(line) + 1)
        (_, sent), = streams(read(folder, name + ".pcap")).values()
        found = apart(came, whole(sent, ends))
        for number, (panic, until) in enumerate(zip(panics, [*panics[1:], came[-1] + 1]), 1):
            if (at := after(came, panic, until)) is None:
                wrong.append(f"{name}: no line ends a silence after crash {number}")
            else:
                its.append(found[at])
                waited.append((came[at] - panic) / 1e6)
        wrong += [far(f"{name}: line", at, ms) for at, ms in enumerate(found, 1) if wrong_time(ms)]
        said.append(words(f"The connection that {name}", found, its, waited))
    return said, wrong


def crash_of(folder):
    """The files of the round in this folder in which the server crashed, by their names."""
    files = {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.glob("judged/*-panic/*") if path.is_file()}
    if (folder / "raw.tar.xz").exists():
        with tarfile.open(folder / "raw.tar.xz") as packed:
            files |= {one.name: packed.extractfile(one).read() for one in packed if one.isfile() and "-panic/" in one.name}
    if len({name.rpartition("/")[0] for name in files}) != 1:
        raise ValueError(f"{folder.name} has not one round with a crash")
    return {name.rpartition("/")[2]: data for name, data in files.items()}


def rounds(folders):
    """The same of rounds that run.py played."""
    all_found, spoke, its, waited, wrong = [], [], [], [], []
    for folder in folders:
        files = crash_of(folder)
        answers, bytes_, steps = ([json.loads(row) for row in files[name].splitlines()] for name in ("guest.jsonl", "tcp.jsonl", "events.jsonl"))
        bytes_ = bytes_[1:]  # The first row is from before the first answer.
        if [row["count"] for row in bytes_] != [row["count"] for row in answers][:len(bytes_)] or len(bytes_) < len(answers) - 1:
            raise ValueError(f"{folder.name}: tcp.jsonl has other answers than guest.jsonl")
        wire = streams(files["packets.pcap"])
        packets = [max(pair) for pair in zip(*(whole(sent, [row[name]["read"] for row in bytes_]) for name, sent in (
            ("from_caller", wire[CALLER][1]), ("from_guest", wire[MACHINE][0]))))]
        came = [row["t_ms"] * 10**6 for row in answers][:len(packets)]
        found = [(line - packet) / 1e6 for line, packet in zip(came, packets, strict=True)]
        panic, = (row["data"]["seen_ms"] * 10**6 for row in steps if row["step"] == "panic")
        if (at := after(came, panic, came[-1] + 1)) is None:
            wrong.append(f"{folder.name}: no answer ends a silence after the crash")
        else:
            its.append(found[at])
            waited.append((came[at] - panic) / 1e6)
        for row, ms in zip(answers, found):
            if row["op"] == "pulse" and ms > LATE:
                spoke.append(ms)
            else:
                all_found.append(ms)
                if wrong_time(ms):
                    wrong.append(far(f"{folder.name}: answer", row["count"], ms))
    said = [words(f"{len(folders)} rounds with a crash", all_found, its, waited)]
    if spoke:
        said.append(f"{len(spoke)} more were a word that the machine said by itself. The caller looked {min(spoke):,.0f} to {max(spoke):,.0f} ms later.")
    return said, wrong


def look(folder):
    if (folder / "panics.txt").exists():
        return series(folder)
    if found := [folder] if (folder / "judged").exists() else sorted(path.parent for path in folder.glob("*/judged")):
        return rounds(found)
    raise FileNotFoundError("neither a series nor rounds")


def main(folders):
    code = 0 if folders else 2
    for folder in map(Path, folders):
        try:
            said, wrong = look(folder)
        except (OSError, ValueError, KeyError, IndexError, struct.error, EOFError, lzma.LZMAError, tarfile.TarError) as error:
            print(f"{folder}: NOT READ: {type(error).__name__}: {error}")
            code = 2
            continue
        print("\n".join([f"{folder}:", *said, *(f"  {one}" for one in wrong[:MOST]), *["  ..."] * (len(wrong) > MOST),
                         f"{'NOT IN AGREEMENT' if wrong else 'AGREE'}: {len(wrong)} faults"]))
        code = max(code, 1 if wrong else 0)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
