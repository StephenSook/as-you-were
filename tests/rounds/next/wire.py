#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What was on the wire around the longest silence of a server, from a capture made at the caller: when the server asked
for its neighbours, and for each connection that was there before and after, when each segment was sent and answered.

    wire.py <pcap> <the server's address>"""
import struct
import sys

HEAD = {1: 14, 113: 16, 276: 20}
BEFORE, AFTER, LINES = 0.06, 0.5, 40


def frames(path):
    """The time of each packet, its kind and what stands behind the head of its link."""
    with open(path, "rb") as file:
        data = file.read()
    order = "<" if data[:4] in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
    part = 1e9 if struct.unpack(order + "I", data[:4])[0] == 0xA1B23C4D else 1e6
    link = struct.unpack(order + "I", data[20:24])[0] & 0xFFFF
    at = 24
    while at + 16 <= len(data):
        seconds, rest, kept, _ = struct.unpack(order + "4I", data[at : at + 16])
        frame = data[at + 16 : at + 16 + kept]
        at += 16 + kept
        kind = frame[0:2] if link == 276 else frame[HEAD[link] - 2 : HEAD[link]]
        yield seconds + rest / part, int.from_bytes(kind, "big"), frame[HEAD[link] :]


def dotted(address):
    return ".".join(map(str, address))


def main(path, server):
    segments, questions = {}, []
    for time, kind, packet in frames(path):
        if kind == 0x0806 and dotted(packet[14:18]) == server:
            questions.append((time, "asks for" if packet[7] == 1 else "answers", dotted(packet[24:28])))
        if kind != 0x0800 or len(packet) < 40 or packet[9] != 6:
            continue
        head = (packet[0] & 15) * 4
        source, target, sequence, acknowledged, offset, flags = struct.unpack(">HHIIBB", packet[head : head + 14])
        length = struct.unpack(">H", packet[2:4])[0] - head - (offset >> 4) * 4
        back = dotted(packet[12:16]) == server
        flags = "".join(letter for bit, letter in enumerate("FSRPA") if flags >> bit & 1)
        line = time, back, f"{flags:3} {length:5} {sequence % 100000:6} {acknowledged % 100000:6}"
        segments.setdefault((target, source) if back else (source, target), []).append(line)

    heard = sorted(time for lines in segments.values() for time, back, _ in lines if back)
    if len(heard) < 2:
        raise SystemExit(f"{path}: fewer than two packets of {server}")
    silent, start = max((later - sooner, sooner) for sooner, later in zip(heard, heard[1:]))
    count = sum(map(len, segments.values()))
    print(f"the server is silent for {silent:.3f} s; {count} segments on {len(segments)} connections")
    for time, what, whom in questions:
        if -BEFORE < time - start < silent + AFTER:
            print(f"  {time - start:8.3f} server {what} {whom}")
    for (caller, port), lines in segments.items():
        if lines[0][0] > start or lines[-1][0] < start + silent:
            continue
        print(f"{caller} -> {port}: flags, bytes, sequence, acknowledged")
        near = [line for line in lines if -BEFORE < line[0] - start < silent + AFTER]
        for time, back, line in near[:LINES]:
            print(f"  {time - start:8.3f} {'server' if back else 'caller'} {line}")


if __name__ == "__main__":
    main(*sys.argv[1:])
